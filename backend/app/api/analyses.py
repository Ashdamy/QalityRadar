import re
import uuid
from datetime import datetime, timezone
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.models.analysis import Analysis, Dimension, Discrepancy, Finding
from app.models.repository import Repository
from app.models.user import User
from app.models.deployed_app import DeployedApp
from app.schemas.analysis import (
    AnalysisListItem,
    AnalysisOut,
    AnteriorOut,
    ArregloOut,
    CombinedOut,
    CorrespondenceOut,
    DimensionOut,
    FindingOut,
    NavegadorOut,
    PlanItemOut,
    SinComprobarOut,
    SonarImportIn,
    SonarOut,
)
from app.services.arreglos import calcular_arreglos
from app.services.rate_limit_service import (
    RateLimitExceeded,
    check_and_reserve,
    check_sonar_import,
    release,
)
from app.services.scoring_service import METODO, calculate_overall_score, score_dimension, subcharacteristics
from app.services.sonar_service import SonarError, clave_valida, obtener_metricas
from app.services.comparison_service import pendientes_de
from app.services.comprobaciones import confianza_a_ensenar, sin_comprobar_de
from app.services.report_service import aviso_de_cobertura, build_analysis_report, veredicto_de
from app.tasks import queue_combined_analysis, queue_repository_analysis, queue_url_analysis
from app.utils.direcciones import limpiar_direcciones, sin_consulta

router = APIRouter(prefix="/api/analyses", tags=["analyses"])

# Orden en que se presentan los hallazgos: lo mas grave primero, para que el
# usuario vea antes lo que de verdad importa.
SEVERITY_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}

# Estados desde los que todavia se puede cancelar.
EN_MARCHA = ("pending", "cloning", "running", "scoring")
# Y desde los que se puede reintentar.
TERMINADOS_MAL = ("failed", "timeout", "cancelled")

# Reintentos que no cuentan para la cuota horaria. Con un corte de red, cobrarle
# al usuario el fallo no tiene sentido; sin tope, seria una forma de saltarse
# los limites de uso.
MAX_FREE_RETRIES = 3

_COLAS = {
    "repository": queue_repository_analysis,
    "url": queue_url_analysis,
    "combined": queue_combined_analysis,
}


def _analisis_propio(db: Session, analysis_id: uuid.UUID, user: User) -> Analysis:
    analysis = db.get(Analysis, analysis_id)
    # 404 tanto si no existe como si es de otro usuario: no se revela que
    # analisis existen en cuentas ajenas.
    if analysis is None or analysis.user_id != user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="análisis no encontrado")
    return analysis


# Va antes que "/{analysis_id}" a proposito: si fuera despues, la ruta con
# parametro se lo tragaria y "" nunca llegaria aqui.
@router.get("", response_model=list[AnalysisListItem])
def list_analyses(
    limit: int = 20,
    offset: int = 0,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[AnalysisListItem]:
    """Los analisis de quien pregunta, del mas reciente al mas antiguo.

    Sin esto no habia forma de volver a un analisis de URL: se llegaba a uno
    por su identificador o por el historico de un repositorio, y los de URL no
    cuelgan de ninguno. Cerrar la pestaña equivalia a perderlo.
    """
    limit = max(1, min(limit, 100))
    offset = max(0, offset)

    analisis = db.scalars(
        select(Analysis)
        .where(Analysis.user_id == current_user.id)
        .order_by(Analysis.created_at.desc())
        .limit(limit)
        .offset(offset)
    ).all()

    # Los objetivos se piden en bloque y no uno por linea: con veinte lineas,
    # una consulta por cada una son veinte viajes a la base para nada.
    repos = _por_id(db, Repository, {a.repository_id for a in analisis})
    apps = _por_id(db, DeployedApp, {a.app_id for a in analisis})

    return [
        AnalysisListItem(
            id=str(a.id),
            analysis_type=a.analysis_type,
            status=a.status,
            target=_nombre_del_objetivo(a, repos, apps),
            overall_score=float(a.overall_score) if a.overall_score is not None else None,
            created_at=a.created_at.isoformat(),
        )
        for a in analisis
    ]


def _por_id(db: Session, modelo, ids: set) -> dict:
    concretos = {i for i in ids if i is not None}
    if not concretos:
        return {}
    return {fila.id: fila for fila in db.scalars(select(modelo).where(modelo.id.in_(concretos)))}


def _nombre_del_objetivo(analysis: Analysis, repos: dict, apps: dict) -> str:
    repositorio = repos.get(analysis.repository_id)
    aplicacion = apps.get(analysis.app_id)
    if analysis.analysis_type == "combined" and repositorio and aplicacion:
        return f"{repositorio.full_name} + {aplicacion.url}"
    if repositorio:
        return repositorio.full_name
    if aplicacion:
        return aplicacion.url
    # El objetivo pudo borrarse; el analisis sigue siendo suyo y tiene que
    # poder abrirlo.
    return "(objetivo eliminado)"


@router.get("/{analysis_id}", response_model=AnalysisOut)
def get_analysis(
    analysis_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AnalysisOut:
    return serialize_para_su_dueno(db, _analisis_propio(db, analysis_id, current_user))


def serialize_para_su_dueno(db: Session, analysis: Analysis) -> AnalysisOut:
    """Anade lo que un informe compartido no debe ensenar."""
    salida = serialize_analysis(db, analysis)
    salida.repository_id = str(analysis.repository_id) if analysis.repository_id else None
    salida.previous = _analisis_anterior(db, analysis)
    return salida


def _analisis_anterior(db: Session, analysis: Analysis) -> AnteriorOut | None:
    """La nota anterior del mismo objetivo, del mismo tipo y del mismo usuario."""
    if analysis.status != "completed":
        return None
    # Cada analisis de una web crea su propia fila en `deployed_apps`: lo que
    # dice que es la misma es la direccion, no el identificador.
    app_row = db.get(DeployedApp, analysis.app_id) if analysis.app_id else None
    anterior = db.scalar(
        select(Analysis)
        .outerjoin(DeployedApp, DeployedApp.id == Analysis.app_id)
        .where(
            Analysis.user_id == analysis.user_id,
            Analysis.analysis_type == analysis.analysis_type,
            Analysis.repository_id.is_not_distinct_from(analysis.repository_id),
            DeployedApp.url.is_not_distinct_from(app_row.url if app_row else None),
            Analysis.status == "completed",
            Analysis.created_at < analysis.created_at,
        )
        .order_by(Analysis.created_at.desc())
        .limit(1)
    )
    if anterior is None:
        return None
    return AnteriorOut(
        score=float(anterior.overall_score) if anterior.overall_score is not None else None,
        created_at=anterior.created_at.isoformat(),
        comparable=pendientes_de(db, anterior) == pendientes_de(db, analysis),
    )


def serialize_analysis(db: Session, analysis: Analysis) -> AnalysisOut:
    dimensions = db.scalars(select(Dimension).where(Dimension.analysis_id == analysis.id)).all()
    findings = db.scalars(select(Finding).where(Finding.analysis_id == analysis.id)).all()
    repository = (
        db.get(Repository, analysis.repository_id) if analysis.repository_id else None
    )
    app_row = db.get(DeployedApp, analysis.app_id) if analysis.app_id else None
    arreglos, simulable = (
        calcular_arreglos(
            analysis_type=analysis.analysis_type,
            dimensiones=dimensions,
            hallazgos=findings,
            browser=(analysis.raw_data or {}).get("browser"),
            sonar=analysis.sonar_metrics,
        )
        if analysis.status == "completed"
        else ([], False)
    )

    return AnalysisOut(
        id=str(analysis.id),
        status=analysis.status,
        overall_score=float(analysis.overall_score) if analysis.overall_score is not None else None,
        confidence_level=confianza_a_ensenar(analysis, dimensions),
        commit_hash=analysis.commit_hash,
        commit_message=analysis.commit_message,
        error_message=analysis.error_message,
        summary_text=limpiar_direcciones(analysis.summary_text),
        summary_source=analysis.summary_source,
        analysis_type=analysis.analysis_type,
        repository_full_name=repository.full_name if repository else None,
        combined=_combined_block(db, analysis),
        coverage_notice=aviso_de_cobertura(dimensions),
        unchecked=(
            [SinComprobarOut(**f) for f in sin_comprobar_de(analysis, dimensions)]
            if analysis.status == "completed"
            else []
        ),
        verdict=veredicto_de(analysis, findings, dimensions),
        sonar=(
            SonarOut(
                project_key=analysis.sonar_project_key,
                imported_at=analysis.sonar_imported_at.isoformat(),
                metrics=analysis.sonar_metrics,
            )
            if analysis.sonar_metrics and analysis.sonar_imported_at
            else None
        ),
        browser=_medicion_en_navegador(analysis),
        fixes=[ArregloOut(**a) for a in arreglos],
        # Sin nota no hay puntos que prometer.
        simulable=simulable and analysis.overall_score is not None,
        created_at=analysis.created_at.isoformat() if analysis.created_at else None,
        # El informe se puede compartir, y la consulta de la direccion puede dar acceso.
        target_url=sin_consulta(app_row.url) if app_row else None,
        dimensions=[
            DimensionOut(
                name=d.name,
                score=float(d.score),
                weight=float(d.weight),
                subcharacteristics=d.subcharacteristics,
            )
            for d in dimensions
        ],
        findings=[
            FindingOut(
                type=f.type,
                severity=f.severity,
                title=f.title,
                description=f.description,
                file_path=f.file_path,
                url=sin_consulta(f.url) if f.url else None,
                recommendation=f.recommendation,
            )
            for f in sorted(findings, key=lambda f: SEVERITY_ORDER.get(f.severity, 99))
        ],
    )


def _medicion_en_navegador(analysis: Analysis) -> NavegadorOut | None:
    datos = (analysis.raw_data or {}).get("browser") if analysis.analysis_type == "url" else None
    if not isinstance(datos, dict) or "status" not in datos:
        return None
    axe = datos.get("axe") or {}
    return NavegadorOut(
        status=datos["status"],
        reason=datos.get("reason"),
        measured_at=datos.get("measured_at"),
        lcp_ms=datos.get("lcp_ms"),
        tbt_ms=datos.get("tbt_ms"),
        cls=datos.get("cls"),
        ratings=datos.get("ratings") or {},
        axe_violations=axe.get("violations") or [],
        axe_passes=axe.get("passes"),
    )


def _combined_block(db: Session, analysis: Analysis) -> CombinedOut | None:
    """Reune los datos propios del modo combinado, si el analisis es de ese tipo.

    Viven en dos sitios: la tabla `discrepancies` y el `raw_data` del analisis.
    Se juntan aqui para que el cliente reciba un unico bloque coherente.
    """
    if analysis.analysis_type != "combined":
        return None

    bruto = analysis.raw_data or {}
    correspondencia = bruto.get("correspondence")
    discrepancia = db.scalar(
        select(Discrepancy).where(Discrepancy.analysis_id == analysis.id)
    )

    return CombinedOut(
        repository_score=bruto.get("repository_score"),
        url_score=bruto.get("url_score"),
        delta=float(discrepancia.delta) if discrepancia else None,
        explanation=discrepancia.explanation if discrepancia else None,
        recommendations=discrepancia.recommendations if discrepancia else None,
        improvement_plan=[PlanItemOut(**item) for item in bruto.get("improvement_plan", [])],
        correspondence=CorrespondenceOut(**correspondencia) if correspondencia else None,
    )


@router.get("/{analysis_id}/report.pdf")
def download_report(
    analysis_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    analysis = _analisis_propio(db, analysis_id, current_user)
    if analysis.status != "completed":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="el análisis todavía no ha terminado",
        )

    repository = db.get(Repository, analysis.repository_id) if analysis.repository_id else None
    app_row = db.get(DeployedApp, analysis.app_id) if analysis.app_id else None
    dimensions = db.scalars(select(Dimension).where(Dimension.analysis_id == analysis.id)).all()
    findings = db.scalars(select(Finding).where(Finding.analysis_id == analysis.id)).all()

    pdf = build_analysis_report(
        repository_full_name=repository.full_name if repository else None,
        url=app_row.url if app_row else None,
        analysis=analysis,
        dimensions=list(dimensions),
        findings=list(findings),
    )

    # Va en una cabecera: solo letras, cifras, puntos y guiones.
    nombre = repository.name if repository else (urlsplit(app_row.url).hostname if app_row else None)
    nombre_base = re.sub(r"[^A-Za-z0-9._-]+", "-", nombre or "analisis")
    fecha = analysis.completed_at.strftime("%Y-%m-%d") if analysis.completed_at else "informe"
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="qalitiradar-{nombre_base}-{fecha}.pdf"'
        },
    )


@router.post("/{analysis_id}/sonar", response_model=AnalysisOut)
def import_sonar_metrics(
    analysis_id: uuid.UUID,
    body: SonarImportIn,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AnalysisOut:
    """Trae de SonarCloud las metricas de un proyecto publico y repuntua.

    Sustituyen a las estimadas en la rubrica de mantenibilidad; la nota global
    se recalcula con el mismo techo por hallazgos graves de siempre. Volver a
    importar reemplaza lo anterior.
    """
    analysis = _analisis_propio(db, analysis_id, current_user)
    if analysis.status != "completed" or analysis.analysis_type != "repository":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Solo se pueden importar métricas a un análisis de repositorio terminado.",
        )
    if (analysis.raw_data or {}).get("method", 1) != METODO:
        # Repuntuar solo una parte dejaria una nota hecha con dos formulas.
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Este análisis se puntuó con una fórmula anterior. Vuelve a analizar el proyecto y después importa las métricas.",
        )
    mantenibilidad = db.scalar(
        select(Dimension).where(Dimension.analysis_id == analysis.id, Dimension.name == "maintainability")
    )
    if mantenibilidad is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Este análisis no tiene mantenibilidad a la que aplicar las métricas.",
        )

    clave = body.project_key.strip()
    try:
        # Una clave mal escrita se rechaza sin gastar cupo: no sale de aqui.
        if clave_valida(clave):
            check_sonar_import(current_user.id)
        metricas = obtener_metricas(clave)
    except RateLimitExceeded as exc:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=exc.message,
            headers={"Retry-After": str(exc.retry_after_seconds)},
        ) from exc
    except SonarError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.mensaje) from exc

    analysis.sonar_project_key = clave
    analysis.sonar_metrics = metricas
    analysis.sonar_imported_at = datetime.now(timezone.utc)

    # Se repuntua desde lo que midieron los analizadores mas lo importado: las
    # metricas propias no se tocan, por si se vuelve a importar otro proyecto.
    entrada = {**(mantenibilidad.raw_metrics or {}), "sonar": metricas}
    mantenibilidad.score = score_dimension("maintainability", entrada, [])
    mantenibilidad.subcharacteristics = subcharacteristics("maintainability", entrada)

    dimensiones = db.scalars(select(Dimension).where(Dimension.analysis_id == analysis.id)).all()
    hallazgos = db.scalars(select(Finding).where(Finding.analysis_id == analysis.id)).all()
    # Un "no evaluable" lo sigue siendo: SonarCloud no aporta el resto.
    if analysis.overall_score is not None:
        analysis.overall_score = calculate_overall_score(
            {d.name: float(d.score) for d in dimensiones}, list(hallazgos)
        )
    db.commit()
    return serialize_para_su_dueno(db, analysis)


@router.post("/{analysis_id}/cancel", status_code=status.HTTP_204_NO_CONTENT)
def cancel_analysis(
    analysis_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    """Cancela un analisis en marcha y devuelve el hueco.

    No se mata la tarea: se marca en la base y el worker lo comprueba en sus
    puntos de control (antes de clonar, al terminar el clonado y antes de
    puntuar). Matar un proceso a medias deja el directorio temporal sin borrar
    y el hueco sin liberar; que el propio trabajo se entere y salga por su pie
    no deja nada a medias.
    """
    analysis = _analisis_propio(db, analysis_id, current_user)
    if analysis.status not in EN_MARCHA:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="este análisis ya terminó",
        )

    analysis.status = "cancelled"
    analysis.completed_at = datetime.now(timezone.utc)
    db.commit()
    # El hueco se devuelve ya: el worker puede tardar en enterarse, y mientras
    # tanto no tiene sentido que la cuenta lo siga teniendo ocupado.
    release(current_user.id, str(analysis.id))


@router.post("/{analysis_id}/retry", status_code=status.HTTP_202_ACCEPTED)
def retry_analysis(
    analysis_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Reintenta un analisis que no llego a terminar.

    Se reutiliza la misma fila en vez de crear otra, para que el enlace y el
    identificador que el usuario ya tenia sigan valiendo.

    Los primeros reintentos no cuentan para la cuota horaria: si fallo por un
    corte de red, cobrarselo al usuario no tiene sentido. El hueco de
    simultaneos si se toma, porque ese protege la maquina.
    """
    analysis = _analisis_propio(db, analysis_id, current_user)
    if analysis.status not in TERMINADOS_MAL:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="solo se reintentan los análisis que no terminaron bien",
        )
    if analysis.analysis_type not in _COLAS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="este análisis no se puede reintentar"
        )

    gratis = analysis.retry_count < MAX_FREE_RETRIES
    try:
        check_and_reserve(current_user.id, str(analysis.id), contar=not gratis)
    except RateLimitExceeded as exc:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=exc.message,
            headers={"Retry-After": str(exc.retry_after_seconds)},
        ) from exc

    analysis.status = "pending"
    analysis.error_message = None
    analysis.started_at = None
    analysis.completed_at = None
    analysis.retry_count += 1
    db.commit()

    _COLAS[analysis.analysis_type](str(analysis.id))
    return {"analysis_id": str(analysis.id), "retry_count": analysis.retry_count}
