"""Orquesta el ciclo de vida completo de un analisis de repositorio.

El codigo del usuario nunca se ejecuta: se clona de forma superficial, se leen
sus archivos, y el clon se borra siempre al terminar. En base de datos solo
quedan metricas y hallazgos, nunca codigo fuente.
"""

import logging
import uuid
from datetime import datetime, timezone

from celery.exceptions import SoftTimeLimitExceeded
from sqlalchemy.orm import Session

from app.analyzers.base import AnalyzerResult, FindingData
from app.analyzers.repository.activity import ActivityAnalyzer
from app.analyzers.repository.cicd import CicdAnalyzer
from app.analyzers.repository.code_patterns import CodePatternsAnalyzer, reconciliar
from app.analyzers.repository.code_quality import CodeQualityAnalyzer
from app.analyzers.repository.dependencies import DependenciesAnalyzer
from app.analyzers.repository.completeness import CompletenessAnalyzer
from app.analyzers.repository.documentation import DocumentationAnalyzer
from app.analyzers.repository.error_handling import ErrorHandlingAnalyzer
from app.analyzers.repository.portability import PortabilityAnalyzer
from app.analyzers.repository.secrets_scan import SecretsScanAnalyzer
from app.analyzers.repository.security_basics import SecurityBasicsAnalyzer
from app.analyzers.repository.structure import StructureAnalyzer
from app.analyzers.repository.tests_analyzer import TestsAnalyzer
from app.core.database import SessionLocal
from app.utils.crypto import decrypt_token
from app.utils.url_validation import UnsafeUrlError
from app.services.notification_service import persist_notifications
from app.services.rate_limit_service import release
from app.models.analysis import Analysis, Dimension, Finding
from app.models.repository import Repository
from app.models.user import User
from app.core.config import get_settings
from app.services.comparison_service import compare_analyses, find_previous_analysis
from app.services.summary_service import build_analysis_summary
from app.services.veredicto import SIN_CODIGO
from app.services.repo_service import ErrorDeClonado, clone_repository, read_head_commit
from app.services.comprobaciones import confianza_del_repositorio, hay_codigo, sin_comprobar
from app.services.scoring_service import (
    METODO,
    calculate_overall_score,
    dimension_weight,
    score_dimension,
    subcharacteristics,
)

logger = logging.getLogger(__name__)

ANALYZERS = (
    StructureAnalyzer(),        # mantenibilidad: estructura
    CodeQualityAnalyzer(),      # mantenibilidad: legibilidad y modularidad
    DocumentationAnalyzer(),    # adecuacion funcional: documentacion
    CompletenessAnalyzer(),     # adecuacion funcional: completitud
    TestsAnalyzer(),            # fiabilidad: cobertura de pruebas
    ErrorHandlingAnalyzer(),    # fiabilidad: tolerancia a fallos
    SecurityBasicsAnalyzer(),   # seguridad: confidencialidad e integridad
    PortabilityAnalyzer(),      # portabilidad: adaptabilidad e instalabilidad
    CicdAnalyzer(),             # portabilidad: automatizacion de integracion
    SecretsScanAnalyzer(),      # seguridad: Gitleaks dentro del sandbox
    CodePatternsAnalyzer(),     # seguridad: Semgrep dentro del sandbox
    DependenciesAnalyzer(),     # seguridad: vulnerabilidades conocidas
)


def _sigue_vivo(db: Session, analysis: Analysis) -> bool:
    """False si el usuario cancelo, o se dio por colgado, mientras esto corria.

    Se mira en la base y no en el objeto en memoria porque quien cancela es
    otro proceso: la peticion HTTP toca su propia sesion, y aqui hace falta
    volver a leer para enterarse.
    """
    db.refresh(analysis)
    return analysis.status not in ("cancelled", "timeout")


def _analizar_lo_que_se_pueda(repo_dir, analizadores) -> list[AnalyzerResult]:
    """Ejecuta cada analizador por separado y se queda con los que respondan.

    Antes iban en una sola comprension de lista: uno que lanzara —un
    repositorio con algo que no se previo, una llamada a GitHub que falla— se
    llevaba por delante el analisis entero, y el usuario se quedaba sin nada
    habiendo gastado su cuota, el clonado y el contenedor.

    Un informe incompleto es aceptable si lo dice: `comprobaciones` ve que
    falta la metrica del que fallo, baja la confianza y avisa al usuario. Aqui
    ademas queda la traza, porque sin ella nadie se entera de que el servidor
    se quedo sin Docker.
    """
    resultados: list[AnalyzerResult] = []
    for analizador in analizadores:
        try:
            resultados.append(analizador.analyze(repo_dir))
        except SoftTimeLimitExceeded:
            # No es un fallo del analizador: se acabo el tiempo del analisis.
            raise
        except Exception:  # noqa: BLE001 - uno que falle no puede parar al resto
            logger.exception("fallo el analizador %s", getattr(analizador, "name", analizador))
    return resultados


def run_repository_analysis(analysis_id: str) -> None:
    db = SessionLocal()
    try:
        analysis = db.get(Analysis, uuid.UUID(analysis_id))
        if analysis is None:
            return
        repository = db.get(Repository, analysis.repository_id)
        if repository is None:
            _mark_failed(db, analysis, "el repositorio ya no existe")
            return

        if not _sigue_vivo(db, analysis):
            return

        analysis.status = "cloning"
        analysis.started_at = datetime.now(timezone.utc)
        db.commit()

        clone_url = f"https://github.com/{repository.full_name}"
        try:
            # La rama que se pidio al lanzar el analisis; si no se pidio
            # ninguna, la de por defecto del repositorio.
            rama = analysis.branch or repository.default_branch
            with clone_repository(clone_url, rama) as repo_dir:
                # Clonar tarda, y en ese rato da tiempo a arrepentirse.
                if not _sigue_vivo(db, analysis):
                    return

                analysis.status = "running"
                db.commit()

                commit_hash, commit_message = read_head_commit(repo_dir)
                results = _analizar_lo_que_se_pueda(
                    repo_dir,
                    # La actividad no esta en un clon superficial: se consulta a
                    # GitHub, y por eso este analizador necesita el nombre del
                    # repositorio y se construye aqui.
                    [*ANALYZERS, ActivityAnalyzer(repository.full_name, _token_de(db, repository))],
                )
        except SoftTimeLimitExceeded:
            raise
        except Exception as exc:  # noqa: BLE001 - se guarda un mensaje seguro
            _mark_failed(db, analysis, _safe_error_message(exc))
            return

        if not _sigue_vivo(db, analysis):
            return

        if not results:
            # Ninguno pudo con este repositorio. Eso ya no es un informe
            # incompleto, es no tener informe.
            _mark_failed(db, analysis, "no se pudo analizar el repositorio")
            return

        analysis.status = "scoring"
        db.commit()

        # Varios analizadores pueden alimentar la misma dimension (por ejemplo
        # estructura y calidad de codigo aportan ambos a mantenibilidad), asi
        # que primero se fusionan sus metricas y hallazgos y luego se puntua
        # la dimension una sola vez: `dimensions` es unica por analisis y
        # nombre.
        merged = _merge_by_dimension(results)
        metricas = {dim: metrics for dim, (metrics, _) in merged.items()}
        evaluable = hay_codigo(metricas)
        if not evaluable:
            # A un README suelto no se le reprocha no tener pruebas ni CI.
            merged = {
                dim: (metrics, [] if dim in ("reliability", "portability") else findings)
                for dim, (metrics, findings) in merged.items()
            }

        dimension_scores: dict[str, float] = {}
        for dimension, (metrics, findings) in merged.items():
            score = score_dimension(dimension, metrics, findings)
            dimension_scores[dimension] = score
            db.add(
                Dimension(
                    id=uuid.uuid4(),
                    analysis_id=analysis.id,
                    name=dimension,
                    score=score,
                    # La actividad se guarda con peso 0: se ensena, no puntua.
                    weight=dimension_weight(dimension),
                    raw_metrics=metrics,
                    subcharacteristics=subcharacteristics(dimension, metrics),
                )
            )
            for finding in findings:
                db.add(
                    Finding(
                        id=uuid.uuid4(),
                        analysis_id=analysis.id,
                        type=finding.type,
                        severity=finding.severity,
                        title=finding.title,
                        description=finding.description,
                        file_path=finding.file_path,
                        recommendation=finding.recommendation,
                    )
                )

        all_findings = [finding for _, findings in merged.values() for finding in findings]
        # Sin codigo no hay nota: un 1 diria "esta muy mal", y lo cierto es
        # que no hay nada que medir.
        analysis.overall_score = calculate_overall_score(dimension_scores, all_findings) if evaluable else None
        analysis.confidence_level = confianza_del_repositorio(results) if evaluable else None
        analysis.commit_hash = commit_hash
        analysis.commit_message = commit_message
        analysis.branch = rama
        analysis.raw_data = {**metricas, "method": METODO}
        analysis.status = "completed"
        analysis.completed_at = datetime.now(timezone.utc)

        # Resumen en prosa del analisis. Se genera aqui, no al consultarlo,
        # porque depende de datos que ya no cambian y asi la primera vista no
        # espera por el modelo. Un fallo cae a la plantilla, nunca deja el
        # analisis sin resumen.
        if evaluable:
            analysis.summary_text, analysis.summary_source = build_analysis_summary(
                target_name=repository.full_name,
                is_url=False,
                overall_score=float(analysis.overall_score),
                dimensions=[(dim, score) for dim, score in dimension_scores.items()],
                findings=[(f.severity, f.title) for f in all_findings],
                unchecked=[f["label"] for f in sin_comprobar(metricas) if f["essential"]],
                api_key=get_settings().huggingface_api_key or None,
            )
        else:
            analysis.summary_text, analysis.summary_source = SIN_CODIGO + ".", "plantilla"

        repository.last_analyzed_at = analysis.completed_at
        db.commit()

        # Regla de negocio del spec: cada analisis nuevo se compara
        # automaticamente con el anterior. Si es el primero no hay con que
        # comparar, y un fallo aqui no debe invalidar un analisis ya completado.
        previous = find_previous_analysis(db, analysis)
        if previous is not None:
            try:
                compare_analyses(db, previous, analysis)
            except Exception:  # noqa: BLE001
                logger.exception("no se pudo comparar el analisis %s con el anterior", analysis_id)
                db.rollback()

        _avisar_de_cambios(db, analysis)
    except SoftTimeLimitExceeded:
        _cerrar_si_sigue_en_marcha(db, analysis_id, "timeout", _MENSAJE_SIN_TIEMPO)
    except Exception as exc:  # noqa: BLE001
        # Sin esto, un fallo al puntuar o al guardar deja el analisis en marcha
        # para siempre. Se cierra y se deja que Celery registre la traza.
        _cerrar_si_sigue_en_marcha(db, analysis_id, "failed", _safe_error_message(exc))
        raise
    finally:
        # Se libera el hueco de analisis simultaneos pase lo que pase: si no,
        # un fallo dejaria la cuenta bloqueada hasta que caducara el TTL.
        _liberar_hueco(db, analysis_id)
        db.close()


def _merge_by_dimension(
    results: list[AnalyzerResult],
) -> dict[str, tuple[dict, list[FindingData]]]:
    """Agrupa los resultados de varios analizadores por dimension."""
    merged: dict[str, tuple[dict, list[FindingData]]] = {}
    for result in results:
        metrics, findings = merged.setdefault(result.dimension, ({}, []))
        metrics.update(result.metrics)
        findings.extend(result.findings)
    if "security" in merged:
        metrics, findings = merged["security"]
        merged["security"] = (metrics, reconciliar(metrics, findings))
    return merged


def _token_de(db: Session, repository: Repository) -> str | None:
    """El token de GitHub del dueno, si tiene uno que se pueda leer.

    Sin token GitHub admite 60 peticiones por hora para todo el servidor.
    """
    user = db.get(User, repository.user_id)
    if user is None or user.github_access_token_encrypted is None:
        return None
    try:
        return decrypt_token(user.github_access_token_encrypted)
    except Exception:  # noqa: BLE001 - clave de cifrado cambiada: se sigue sin el
        logger.warning("no se pudo descifrar un token de GitHub; se sigue sin el")
        return None


def _cerrar_si_sigue_en_marcha(db: Session, analysis_id: str, status: str, message: str) -> None:
    db.rollback()
    analysis = db.get(Analysis, uuid.UUID(analysis_id))
    if analysis is not None and analysis.status in ("pending", "cloning", "running", "scoring"):
        _mark_failed(db, analysis, message, status)


def _mark_failed(db: Session, analysis: Analysis, message: str, status: str = "failed") -> None:
    analysis.status = status
    analysis.error_message = message
    analysis.completed_at = datetime.now(timezone.utc)
    db.commit()


# Los unicos errores cuyo texto se le ensena a alguien: los escribe este
# proyecto, pensando en quien los va a leer.
_ERRORES_CON_MENSAJE_PROPIO = (ErrorDeClonado, UnsafeUrlError, ValueError)

_MENSAJE_GENERICO = "el análisis falló por un error inesperado"
_MENSAJE_SIN_TIEMPO = "El análisis llegó al tiempo máximo. A veces basta con volver a intentarlo."


def _safe_error_message(exc: Exception) -> str:
    """Mensaje apto para mostrar al usuario: sin rutas internas ni credenciales.

    Antes se mostraba `str(exc)` salvo que contuviera una ruta temporal. Esa
    lista negra solo tapaba lo que ya se conocia: el fallo de una libreria
    llega con lo que la libreria quiera contar, y los de base de datos y Redis
    traen dentro el host, el usuario y a veces la contrasena.

    Ahora el criterio esta al reves: por defecto no se ensena nada del error, y
    solo pasan los que levanta este proyecto. Cuesta un mensaje menos concreto
    de vez en cuando; el otro criterio cuesta enterarse por un informe fallido
    de en que host esta la base de datos y con que usuario se entra.
    """
    if not isinstance(exc, _ERRORES_CON_MENSAJE_PROPIO):
        return _MENSAJE_GENERICO

    text = str(exc)
    # Incluso los propios: el stderr de git trae la ruta del directorio
    # temporal, que no le dice nada a nadie y si dice donde estamos.
    if "/tmp/" in text or "\\Temp\\" in text or "qaliti-clone-" in text:
        return "el análisis falló al preparar el repositorio"
    return text[:300] or _MENSAJE_GENERICO


def _liberar_hueco(db, analysis_id: str) -> None:
    """Devuelve el hueco de simultaneos al terminar (bien o mal)."""
    try:
        fila = db.get(Analysis, uuid.UUID(analysis_id))
        if fila is not None:
            release(fila.user_id, analysis_id)
    except Exception:  # noqa: BLE001
        # Nunca debe tapar el resultado real del analisis.
        logger.warning("no se pudo liberar el hueco del analisis %s", analysis_id, exc_info=True)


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
