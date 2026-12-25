"""Histórico de análisis y comparación entre ellos."""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.core.config import get_settings
from app.models.analysis import Analysis, AnalysisComparison, Dimension, Improvement, Regression
from app.models.benchmark_data import BenchmarkData
from app.models.repository import Repository
from app.models.user import User
from app.schemas.analysis import (
    BenchmarkItemOut,
    BenchmarkOut,
    ChangeOut,
    ComparisonOut,
    ProgressOut,
    TimelineEntry,
)
from app.services.comparison_service import DIMENSION_LABELS, compare_analyses, notas_comparables
from app.services.comprobaciones import pendientes_que_mueven_la_nota
from app.services.summary_service import build_summary

router = APIRouter(prefix="/api", tags=["history"])

_RESUMEN_SIN_NOTA = (
    "Uno de los dos análisis no tiene nota, así que no se pueden comparar las puntuaciones."
)
_RESUMEN_NO_COMPARABLE = (
    "Los dos análisis no comprobaron lo mismo o no puntuaron con las mismas reglas, así que "
    "compararlos engañaría. Repite el análisis para tener una comparación fiable."
)


def _owned_repository(db: Session, repository_id: uuid.UUID, user: User) -> Repository:
    repository = db.get(Repository, repository_id)
    # 404 tanto si no existe como si es de otro usuario: no se revela que
    # repositorios hay en cuentas ajenas.
    if repository is None or repository.user_id != user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="repositorio no encontrado")
    return repository


def _completed_analyses(db: Session, repository_id: uuid.UUID) -> list[Analysis]:
    return list(
        db.scalars(
            select(Analysis)
            .where(Analysis.repository_id == repository_id, Analysis.status == "completed")
            .order_by(Analysis.created_at.asc())
        ).all()
    )


@router.get(
    "/repositories/{repository_id}/benchmark",
    response_model=BenchmarkOut,
    responses={204: {"description": "Sin análisis o sin referencia para su lenguaje"}},
)
def get_benchmark(
    repository_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Compara el ultimo analisis con la referencia de su lenguaje principal.

    Los valores de referencia son SIMULADOS (migracion 0009): la respuesta lo
    dice con `is_simulated` para que nadie los ensene como datos reales.
    Sin analisis, sin lenguaje detectado o sin referencia para ese lenguaje,
    204: mejor no ensenar nada que comparar contra algo que no existe.
    """
    _owned_repository(db, repository_id, current_user)
    ultimo = db.scalars(
        select(Analysis)
        .where(
            Analysis.repository_id == repository_id,
            Analysis.status == "completed",
            Analysis.analysis_type == "repository",
        )
        .order_by(Analysis.created_at.desc())
        .limit(1)
    ).first()
    # Sin nota tampoco se compara con la referencia: sus dimensiones no salen de
    # codigo que se haya podido leer.
    if ultimo is None or ultimo.overall_score is None:
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    dimensiones = {d.name: d for d in db.scalars(select(Dimension).where(Dimension.analysis_id == ultimo.id))}
    # El lenguaje principal lo detecta el analizador de estructura, que
    # alimenta la mantenibilidad.
    mantenibilidad = dimensiones.get("maintainability")
    lenguaje = (mantenibilidad.raw_metrics or {}).get("primary_language") if mantenibilidad else None
    if not lenguaje:
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    referencias = db.scalars(
        select(BenchmarkData).where(BenchmarkData.language == lenguaje.lower())
    ).all()
    items = [
        BenchmarkItemOut(
            dimension=ref.dimension,
            label=DIMENSION_LABELS.get(ref.dimension, ref.dimension),
            score=float(dimensiones[ref.dimension].score),
            reference=float(ref.avg_score),
            delta=round(float(dimensiones[ref.dimension].score) - float(ref.avg_score), 2),
        )
        for ref in referencias
        if ref.dimension in dimensiones
    ]
    if not items:
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    return BenchmarkOut(
        language=lenguaje,
        is_simulated=any(ref.is_simulated for ref in referencias),
        source=referencias[0].source,
        items=sorted(items, key=lambda i: i.dimension),
    )


def _pendientes(db: Session, analyses: list[Analysis]) -> dict[uuid.UUID, frozenset[str]]:
    """Las comprobaciones esenciales que le faltan a cada uno, en una consulta."""
    dimensiones: dict[uuid.UUID, list[Dimension]] = {a.id: [] for a in analyses}
    for d in db.scalars(select(Dimension).where(Dimension.analysis_id.in_(list(dimensiones)))):
        dimensiones[d.analysis_id].append(d)
    return {a.id: pendientes_que_mueven_la_nota(a, dimensiones[a.id]) for a in analyses}


@router.get("/repositories/{repository_id}/timeline", response_model=list[TimelineEntry])
def get_timeline(
    repository_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[TimelineEntry]:
    _owned_repository(db, repository_id, current_user)

    analyses = list(
        db.scalars(
            select(Analysis)
            .where(Analysis.repository_id == repository_id)
            .order_by(Analysis.created_at.asc())
        ).all()
    )

    # Una nota que sube porque dejaron de buscarse secretos no es una mejora:
    # solo se resta entre analisis que comprobaron lo mismo.
    pendientes = _pendientes(db, analyses)
    actual = next((a for a in reversed(analyses) if a.status == "completed"), None)

    entradas: list[TimelineEntry] = []
    anterior: Analysis | None = None
    for analysis in analyses:
        score = float(analysis.overall_score) if analysis.overall_score is not None else None
        delta = (
            round(score - float(anterior.overall_score), 2)
            if score is not None and anterior is not None and pendientes[anterior.id] == pendientes[analysis.id]
            else None
        )
        entradas.append(
            TimelineEntry(
                id=str(analysis.id),
                status=analysis.status,
                overall_score=score,
                commit_hash=analysis.commit_hash,
                commit_message=analysis.commit_message,
                created_at=analysis.created_at.isoformat(),
                delta=delta,
                comparable=actual is None or pendientes[analysis.id] == pendientes[actual.id],
            )
        )
        if score is not None:
            anterior = analysis

    # Lo mas reciente primero, que es como se lee un historial.
    entradas.reverse()
    return entradas


@router.get("/repositories/{repository_id}/progress", response_model=ProgressOut)
def get_progress(
    repository_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProgressOut:
    _owned_repository(db, repository_id, current_user)
    completados = _completed_analyses(db, repository_id)

    if not completados:
        return ProgressOut(total_analyses=0)

    puntuaciones = [(a, float(a.overall_score)) for a in completados if a.overall_score is not None]
    if not puntuaciones:
        return ProgressOut(total_analyses=len(completados))

    primero = puntuaciones[0][1]
    # La actual es la del ultimo analisis, aunque no tenga nota: una anterior ya
    # no describe el proyecto.
    ultima = completados[-1].overall_score
    actual = float(ultima) if ultima is not None else None
    pendientes = _pendientes(db, completados)
    # La mejor, entre las que comprobaron lo mismo que la ultima nota: un 75 sin
    # buscar secretos no es mejor que el 40 de cuando aparecio la clave.
    referencia = pendientes[puntuaciones[-1][0].id]
    mejor_analisis, mejor = max((p for p in puntuaciones if pendientes[p[0].id] == referencia), key=lambda par: par[1])
    comparables = pendientes[puntuaciones[0][0].id] == pendientes[completados[-1].id]
    dias = (completados[-1].created_at - completados[0].created_at).days

    return ProgressOut(
        total_analyses=len(completados),
        current_score=actual,
        best_score=mejor,
        best_score_at=mejor_analisis.created_at.isoformat(),
        first_score=primero,
        total_delta=round(actual - primero, 2) if actual is not None and comparables else None,
        days_tracked=dias,
    )


@router.get("/analyses/{analysis_id}/comparison/{other_id}", response_model=ComparisonOut)
def get_comparison(
    analysis_id: uuid.UUID,
    other_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ComparisonOut:
    uno = db.get(Analysis, analysis_id)
    otro = db.get(Analysis, other_id)
    if uno is None or otro is None or uno.user_id != current_user.id or otro.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="análisis no encontrado")
    if uno.id == otro.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="hay que comparar dos análisis distintos",
        )
    if uno.repository_id != otro.repository_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="solo se comparan análisis del mismo repositorio",
        )

    # La comparacion es dirigida: el mas antiguo es el punto de partida, para
    # que "mejora" y "regresion" signifiquen siempre lo mismo.
    previo, actual = (uno, otro) if uno.created_at <= otro.created_at else (otro, uno)

    comparison = db.scalar(
        select(AnalysisComparison).where(
            AnalysisComparison.analysis_1_id == previo.id,
            AnalysisComparison.analysis_2_id == actual.id,
        )
    )
    if comparison is None:
        # Comparar dos analisis cualesquiera del historial es un caso valido:
        # se calcula al vuelo si no existia.
        resultado = compare_analyses(db, previo, actual)
        comparison = db.get(AnalysisComparison, resultado.comparison_id)

    mejoras = db.scalars(
        select(Improvement).where(Improvement.comparison_id == comparison.id)
    ).all()
    regresiones = db.scalars(
        select(Regression).where(Regression.comparison_id == comparison.id)
    ).all()

    con_nota = previo.overall_score is not None and actual.overall_score is not None

    origen = None
    resumen = comparison.summary_text
    comparables = notas_comparables(db, previo, actual)
    if not comparables:
        resumen = _RESUMEN_NO_COMPARABLE if con_nota else _RESUMEN_SIN_NOTA
    elif resumen is None:
        repository = db.get(Repository, actual.repository_id)
        dias = (actual.created_at - previo.created_at).days
        texto, origen = build_summary(
            repository_name=repository.full_name if repository else "el proyecto",
            previous_score=float(previo.overall_score),
            current_score=float(actual.overall_score),
            days_between=dias,
            improvements=[m.description for m in mejoras],
            regressions=[r.description for r in regresiones],
            api_key=getattr(get_settings(), "huggingface_api_key", None) or None,
        )
        comparison.summary_text = resumen = texto
        db.commit()

    # Si no son comparables, el 0 guardado en la base es de relleno: no se ensena.
    delta = float(comparison.score_delta) if comparables else None
    return ComparisonOut(
        id=str(comparison.id),
        analysis_1_id=str(previo.id),
        analysis_2_id=str(actual.id),
        previous_score=float(previo.overall_score) if previo.overall_score is not None else None,
        current_score=float(actual.overall_score) if actual.overall_score is not None else None,
        score_delta=delta,
        trend=(
            "sin_nota" if not con_nota
            else "no_comparable" if delta is None
            else "mejorando" if delta > 0 else "empeorando" if delta < 0 else "estable"
        ),
        summary_text=resumen,
        summary_source=origen,
        improvements=[_to_change(m) for m in mejoras],
        regressions=[_to_change(r, severity=True) for r in regresiones],
    )


def _to_change(row, severity: bool = False) -> ChangeOut:
    return ChangeOut(
        dimension=DIMENSION_LABELS.get(row.dimension, row.dimension),
        previous_score=float(row.previous_score) if row.previous_score is not None else None,
        current_score=float(row.current_score) if row.current_score is not None else None,
        delta=float(row.delta),
        description=row.description,
        severity=getattr(row, "severity", None) if severity else None,
    )
