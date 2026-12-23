"""Detecta empeoramientos relevantes y deja un aviso al usuario.

Se avisa de lo que empeora, no de lo que mejora: un aviso que salta por
cualquier cosa deja de leerse, y entonces tampoco sirve cuando importa.

Las cuatro condiciones salen del spec:

- la puntuacion cae mas de 10 puntos,
- aparecen riesgos criticos que antes no estaban,
- se introducen vulnerabilidades de seguridad,
- la cobertura de pruebas se desploma.

Todas comparan con el analisis anterior **del mismo objetivo**. Sin ese
anterior no hay nada que comparar y no se avisa: el primer analisis de un
proyecto no es un empeoramiento, por mala que sea la nota.

Hay una excepcion a lo de avisar solo de lo malo: los analisis que lanza la
vigilancia. El usuario no los pidio y no estaba delante, asi que se le cuenta
como fue aunque haya ido bien; es lo unico que convierte la vigilancia en algo
util en vez de en un proceso invisible. Los que pide a mano no llevan ese
aviso: el resultado ya lo tiene en pantalla.
"""

import uuid

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.analysis import Analysis, Dimension, Finding
from app.services.comparison_service import notas_comparables, pendientes_de
from app.services.comprobaciones import lo_encontro, solo_de_uno
from app.utils.texto import sin_tildes

# Umbral del spec. Por debajo, la variacion es ruido entre commits.
SCORE_DROP_THRESHOLD = 10.0
# Una caida de cobertura menor cabe en anadir codigo nuevo sin sus pruebas
# todavia; a partir de aqui ya es un cambio de habito.
COVERAGE_DROP_THRESHOLD = 15.0


def build_notifications(db: Session, analysis: Analysis) -> list[dict]:
    """Compara con el analisis anterior y devuelve los avisos que procedan."""
    anterior = _analisis_anterior(db, analysis)
    if anterior is None:
        # No hay con que comparar. Solo se dice algo si el analisis lo lanzo la
        # vigilancia: es la confirmacion de que el proyecto quedo enganchado y
        # cual es el punto de partida.
        return _aviso_de_punto_de_partida(analysis)

    avisos: list[dict] = []
    # Si en uno se buscaron secretos y en el otro no, la nota cambia sin que
    # haya cambiado el proyecto.
    comparables = notas_comparables(db, anterior, analysis)
    if comparables:
        _avisar_por_caida_de_nota(analysis, anterior, avisos)
    _avisar_por_hallazgos_nuevos(db, analysis, anterior, avisos)
    _avisar_por_caida_de_cobertura(db, analysis, anterior, avisos)
    if comparables and analysis.triggered_by == "monitor":
        _avisar_del_analisis_automatico(analysis, anterior, avisos)
    return avisos


def persist_notifications(db: Session, analysis: Analysis) -> int:
    """Guarda los avisos del analisis. Devuelve cuantos creo.

    No debe hacer fallar al analisis: si algo va mal aqui, el resultado ya
    esta calculado y es lo que de verdad le importa al usuario.
    """
    from app.models.notification import Notification

    creados = 0
    for aviso in build_notifications(db, analysis):
        db.add(
            Notification(
                id=uuid.uuid4(),
                user_id=analysis.user_id,
                analysis_id=analysis.id,
                **aviso,
            )
        )
        try:
            db.commit()
            creados += 1
        except IntegrityError:
            # El indice unico (analysis_id, kind) impide duplicar un aviso si
            # la tarea se reintenta. No es un error: ya estaba.
            db.rollback()
    return creados


def _aviso_de_punto_de_partida(analysis: Analysis) -> list[dict]:
    if analysis.triggered_by != "monitor":
        return []
    if analysis.overall_score is None:
        # Callar dejaria al usuario sin saber si la vigilancia quedo activa.
        return [
            {
                "kind": "monitor_baseline",
                "severity": "info",
                "title": "Vigilancia activa: todavía sin nota",
                "body": (
                    "No hemos encontrado código que podamos leer, así que no hay "
                    "puntuación de partida. Se analizará solo cada vez que subas cambios."
                ),
            }
        ]
    return [
        {
            "kind": "monitor_baseline",
            "severity": "info",
            "title": f"Vigilancia activa: partes de {float(analysis.overall_score):.0f}",
            "body": (
                "Este es el punto de partida. A partir de ahora se analizará solo cada "
                "vez que subas cambios, y te contaremos como evoluciona."
            ),
        }
    ]


def _avisar_del_analisis_automatico(
    actual: Analysis, anterior: Analysis, avisos: list[dict]
) -> None:
    """Cuenta como fue un analisis que el usuario no pidio.

    Si la nota no se movio no se dice nada: un aviso diario de "sigue igual"
    ensena a ignorar la campana, y entonces tampoco se lee el dia que importa.
    """
    if actual.overall_score is None or anterior.overall_score is None:
        return

    ahora = float(actual.overall_score)
    antes = float(anterior.overall_score)
    diferencia = round(ahora - antes, 1)
    if abs(diferencia) < 1:
        return

    subio = diferencia > 0
    # Una caida grande ya genera su propio aviso, mas explicito; repetirla aqui
    # seria contar dos veces lo mismo.
    if not subio and abs(diferencia) > SCORE_DROP_THRESHOLD:
        return

    avisos.append(
        {
            "kind": "monitor_result",
            "severity": "good" if subio else "medium",
            "title": (
                f"{'Ha subido' if subio else 'Ha bajado'} {abs(diferencia):.0f} "
                f"punto{'s' if abs(diferencia) >= 2 else ''}: ahora {ahora:.0f}"
            ),
            "body": (
                "Se ha analizado solo al detectar cambios. "
                + (
                    "Lo que has tocado ha mejorado la calidad del proyecto."
                    if subio
                    else "Merece la pena mirar qué ha cambiado."
                )
            ),
        }
    )


def _analisis_anterior(db: Session, analysis: Analysis) -> Analysis | None:
    """El analisis completado inmediatamente anterior del mismo objetivo."""
    consulta = select(Analysis).where(
        Analysis.id != analysis.id,
        Analysis.status == "completed",
        Analysis.analysis_type == analysis.analysis_type,
        Analysis.created_at < analysis.created_at,
    )
    if analysis.repository_id is not None:
        consulta = consulta.where(Analysis.repository_id == analysis.repository_id)
    elif analysis.app_id is not None:
        consulta = consulta.where(Analysis.app_id == analysis.app_id)
    else:
        return None

    return db.scalars(consulta.order_by(Analysis.created_at.desc()).limit(1)).first()


def _avisar_por_caida_de_nota(actual: Analysis, anterior: Analysis, avisos: list[dict]) -> None:
    if actual.overall_score is None or anterior.overall_score is None:
        return
    caida = float(anterior.overall_score) - float(actual.overall_score)
    if caida <= SCORE_DROP_THRESHOLD:
        return
    avisos.append(
        {
            "kind": "score_drop",
            "severity": "high",
            "title": f"La puntuación ha bajado {caida:.0f} puntos",
            "body": (
                f"Has pasado de {float(anterior.overall_score):.0f} a "
                f"{float(actual.overall_score):.0f}. Revisa qué ha cambiado desde el "
                "análisis anterior."
            ),
        }
    )


def _nuevos(actuales: set[str], anteriores: set[str]) -> set[str]:
    # Sin tildes: un titulo que gano tildes no es un problema nuevo.
    vistos = {sin_tildes(t) for t in anteriores}
    return {t for t in actuales if sin_tildes(t) not in vistos}


def _titulos(db: Session, analysis_id: uuid.UUID, severidades: set[str]) -> set[str]:
    return {
        titulo
        for titulo, severidad in db.execute(
            select(Finding.title, Finding.severity).where(Finding.analysis_id == analysis_id)
        )
        if severidad in severidades
    }


_SIN_MIRAR_ANTES = "El análisis anterior no pudo comprobarlo todo, así que puede llevar tiempo ahí: "


def _de_lo_que_no_se_miraba(db: Session, actual: Analysis, anterior: Analysis) -> set[str]:
    """Titulos de hoy que salen de algo que el analisis anterior no comprobo."""
    pendientes = solo_de_uno(pendientes_de(db, anterior), pendientes_de(db, actual))
    if not pendientes:
        return set()
    hallazgos = db.scalars(select(Finding).where(Finding.analysis_id == actual.id))
    return {f.title for f in hallazgos if any(lo_encontro(c, f) for c in pendientes)}


def _avisar_por_hallazgos_nuevos(
    db: Session, actual: Analysis, anterior: Analysis, avisos: list[dict]
) -> None:
    # Se comparan por titulo y no por cantidad: que el total no suba no
    # significa que no haya aparecido un problema nuevo, porque puede haberse
    # arreglado otro a la vez.
    criticos_nuevos = _nuevos(
        _titulos(db, actual.id, {"critical"}), _titulos(db, anterior.id, {"critical"})
    )
    # Si antes no se buscaba, se avisa igual, pero sin decir que es de ahora.
    antes_sin_mirar = _de_lo_que_no_se_miraba(db, actual, anterior)
    if criticos_nuevos:
        recientes = criticos_nuevos - antes_sin_mirar
        avisos.append(
            {
                "kind": "new_critical",
                "severity": "critical",
                "title": f"{len(criticos_nuevos)} riesgo(s) crítico(s) "
                + ("nuevo(s)" if recientes else "detectado(s)"),
                "body": (
                    "Ha aparecido desde el análisis anterior: " if recientes == criticos_nuevos else _SIN_MIRAR_ANTES
                )
                + "; ".join(sorted(criticos_nuevos)[:3]),
            }
        )

    seguridad_actual = {
        titulo
        for titulo, tipo, severidad in db.execute(
            select(Finding.title, Finding.type, Finding.severity).where(
                Finding.analysis_id == actual.id
            )
        )
        if tipo in ("security", "secret", "dependency") and severidad in ("critical", "high")
    }
    seguridad_anterior = {
        titulo
        for titulo, tipo, severidad in db.execute(
            select(Finding.title, Finding.type, Finding.severity).where(
                Finding.analysis_id == anterior.id
            )
        )
        if tipo in ("security", "secret", "dependency") and severidad in ("critical", "high")
    }
    nuevas = _nuevos(seguridad_actual, seguridad_anterior)
    # Si ya se avisó por critico, no se repite el mismo problema con otra
    # etiqueta.
    if nuevas and not criticos_nuevos:
        avisos.append(
            {
                "kind": "new_vulnerability",
                "severity": "high",
                "title": f"{len(nuevas)} problema(s) de seguridad "
                + ("nuevo(s)" if nuevas - antes_sin_mirar else "detectado(s)"),
                "body": (_SIN_MIRAR_ANTES if nuevas & antes_sin_mirar else "Se ha introducido desde el análisis anterior: ")
                + "; ".join(sorted(nuevas)[:3]),
            }
        )


def _cobertura(db: Session, analysis_id: uuid.UUID) -> float | None:
    """Saca la cobertura declarada de las metricas de la dimension de pruebas."""
    dimension = db.scalars(
        select(Dimension).where(
            Dimension.analysis_id == analysis_id, Dimension.name.in_(("reliability", "codigo:reliability"))
        )
    ).first()
    if dimension is None or not dimension.raw_metrics:
        return None
    # La metrica se llama `test_ratio` y es una proporcion (0.4 = 40%).
    valor = dimension.raw_metrics.get("test_ratio")
    return float(valor) * 100 if isinstance(valor, (int, float)) else None


def _avisar_por_caida_de_cobertura(
    db: Session, actual: Analysis, anterior: Analysis, avisos: list[dict]
) -> None:
    # Sin nota no habia codigo legible: un 0% de pruebas no seria una caida.
    if actual.overall_score is None or anterior.overall_score is None:
        return
    ahora = _cobertura(db, actual.id)
    antes = _cobertura(db, anterior.id)
    if ahora is None or antes is None:
        return
    caida = antes - ahora
    if caida <= COVERAGE_DROP_THRESHOLD:
        return
    avisos.append(
        {
            "kind": "coverage_drop",
            "severity": "medium",
            "title": "La proporción de pruebas ha caído",
            "body": (
                f"Ha pasado de {antes:.0f}% a {ahora:.0f}% respecto al código fuente. "
                "Suele indicar código nuevo sin pruebas."
            ),
        }
    )
