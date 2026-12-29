"""Orquesta el analisis de una aplicacion desplegada (Modo 2 del producto).

A diferencia del analisis de repositorio, aqui no se clona ni se ejecuta
nada: se descarga la pagina publica una sola vez y todos los analizadores
trabajan sobre esa misma respuesta. Descargarla varias veces seria molesto
para el servidor ajeno y daria medidas inconsistentes entre analizadores.

La descarga pasa por `fetch_public_page`, que valida cada salto de
redireccion contra SSRF.
"""

import logging
import uuid
from datetime import datetime, timezone

import httpx
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.analyzers.url.page_quality import (
    AccessibilityAnalyzer,
    CompatibilityAnalyzer,
    PerformanceAnalyzer,
    UsabilityAnalyzer,
)
from app.analyzers.url.security_headers import SecurityHeadersAnalyzer
from app.core.config import get_settings
from app.core.database import SessionLocal
from app.services.notification_service import persist_notifications
from app.services.rate_limit_service import release
from app.models.analysis import Analysis, Dimension, Finding
from app.models.deployed_app import DeployedApp
from app.services.scoring_service import (
    URL_WEIGHTS,
    calculate_confidence,
    calculate_url_overall_score,
    score_url_dimension,
    subcharacteristics,
)
from app.services.medicion_navegador_service import marcar_pendiente
from app.services.summary_service import build_analysis_summary
from app.utils.safe_http import fetch_public_page
from app.utils.url_validation import UnsafeUrlError
from app.utils.direcciones import sin_consulta

logger = logging.getLogger(__name__)

ANALYZERS = (
    SecurityHeadersAnalyzer(),
    PerformanceAnalyzer(),
    AccessibilityAnalyzer(),
    UsabilityAnalyzer(),
    CompatibilityAnalyzer(),
)


def run_url_analysis(analysis_id: str) -> None:
    db = SessionLocal()
    try:
        analysis = db.get(Analysis, uuid.UUID(analysis_id))
        if analysis is None:
            return
        app_row = db.get(DeployedApp, analysis.app_id) if analysis.app_id else None
        if app_row is None:
            _mark_failed(db, analysis, "la aplicación ya no existe")
            return

        analysis.status = "running"
        analysis.started_at = datetime.now(timezone.utc)
        db.commit()

        try:
            fetched = fetch_public_page(app_row.url)
        except UnsafeUrlError as exc:
            # El motivo aqui SI se muestra: explica por que rechazamos la URL.
            _mark_failed(db, analysis, str(exc))
            return
        except httpx.RequestError:
            _mark_failed(db, analysis, "no se pudo conectar con la dirección indicada")
            return

        if fetched.status_code >= 400:
            _mark_failed(
                db,
                analysis,
                f"la dirección respondió con el código {fetched.status_code}",
            )
            return

        # Cada analizador por su cuenta: uno que falle no puede llevarse por
        # delante el informe entero. La puntuacion se normaliza sobre los pesos
        # de lo realmente medido y la confianza baja sola.
        results = []
        for analyzer in ANALYZERS:
            try:
                results.append(analyzer.analyze(fetched))
            except Exception:  # noqa: BLE001
                logger.exception("fallo el analizador %s", getattr(analyzer, "name", analyzer))
                continue

        if not results:
            _mark_failed(db, analysis, "no se pudo analizar la dirección")
            return

        analysis.status = "scoring"
        db.commit()

        # Cada analizador cubre ya su propia dimension, incluida usabilidad.
        metricas_por_dimension = {r.dimension: r.metrics for r in results}

        todos_los_hallazgos = [f for r in results for f in r.findings]

        dimension_scores: dict[str, float] = {}
        for dimension, metrics in metricas_por_dimension.items():
            if dimension not in URL_WEIGHTS:
                continue
            score = score_url_dimension(dimension, metrics)
            dimension_scores[dimension] = score
            db.add(
                Dimension(
                    id=uuid.uuid4(),
                    analysis_id=analysis.id,
                    name=dimension,
                    score=score,
                    weight=URL_WEIGHTS[dimension],
                    raw_metrics=metrics,
                    subcharacteristics=subcharacteristics(dimension, metrics, url=True),
                )
            )

        for finding in todos_los_hallazgos:
            db.add(
                Finding(
                    id=uuid.uuid4(),
                    analysis_id=analysis.id,
                    type=finding.type,
                    severity=finding.severity,
                    title=finding.title,
                    description=finding.description,
                    url=finding.url,
                    recommendation=finding.recommendation,
                )
            )

        analysis.overall_score = calculate_url_overall_score(dimension_scores, todos_los_hallazgos)
        analysis.confidence_level = calculate_confidence(results)
        analysis.raw_data = metricas_por_dimension
        analysis.summary_text, analysis.summary_source = build_analysis_summary(
            target_name=sin_consulta(app_row.url),
            is_url=True,
            overall_score=float(analysis.overall_score or 0),
            dimensions=[(dim, score) for dim, score in dimension_scores.items()],
            findings=[(f.severity, f.title) for f in todos_los_hallazgos],
            api_key=get_settings().huggingface_api_key or None,
        )
        analysis.status = "completed"
        analysis.completed_at = datetime.now(timezone.utc)
        app_row.last_analyzed_at = analysis.completed_at
        # Segundo tiempo: el estatico se entrega ya y la medicion en navegador
        # real se anexa cuando termine, sin que el usuario espere por ella.
        medir_despues = get_settings().navegador_real and analysis.analysis_type == "url"
        if medir_despues:
            marcar_pendiente(analysis)
        db.commit()

        if medir_despues:
            _encolar_medicion(db, analysis)
        _avisar_de_cambios(db, analysis)
    finally:
        # Se libera el hueco de analisis simultaneos pase lo que pase: si no,
        # un fallo dejaria la cuenta bloqueada hasta que caducara el TTL.
        _liberar_hueco(db, analysis_id)
        db.close()


def _mark_failed(db: Session, analysis: Analysis, message: str) -> None:
    analysis.status = "failed"
    analysis.error_message = message[:300]
    analysis.completed_at = datetime.now(timezone.utc)
    db.commit()


def _liberar_hueco(db, analysis_id: str) -> None:
    """Devuelve el hueco de simultaneos al terminar (bien o mal)."""
    try:
        fila = db.get(Analysis, uuid.UUID(analysis_id))
        if fila is not None:
            release(fila.user_id, analysis_id)
    except Exception:  # noqa: BLE001
        # Nunca debe tapar el resultado real del analisis.
        logger.warning("no se pudo liberar el hueco del analisis %s", analysis_id, exc_info=True)


def _encolar_medicion(db, analysis) -> None:
    """Si no se puede encolar, se dice: un "midiendo" que nunca acaba es peor."""
    from app.tasks.analyze_repository import queue_medicion_navegador

    try:
        queue_medicion_navegador(str(analysis.id))
    except Exception:  # noqa: BLE001
        logger.exception("no se pudo encolar la medicion en navegador")
        analysis.raw_data = {
            **(analysis.raw_data or {}),
            "browser": {"status": "failed", "reason": "No se pudo programar la medición en navegador."},
        }
        flag_modified(analysis, "raw_data")
        db.commit()


def _avisar_de_cambios(db, analysis) -> None:
    """Deja avisos si el proyecto ha empeorado respecto al analisis anterior.

    Nunca debe tumbar el analisis: el resultado ya esta guardado y es lo que
    le importa al usuario.
    """
    try:
        persist_notifications(db, analysis)
    except Exception:  # noqa: BLE001
        logger.exception("no se pudieron guardar los avisos de un analisis")
        db.rollback()
