"""El veredicto y los avisos de un analisis, y su informe en PDF.

El PDF se construye a partir de los datos ya persistidos del analisis; no se
vuelve a analizar nada. El dibujo esta en `informe_pdf`.
"""

from urllib.parse import urlsplit

from app.analyzers.repository.code_quality import COBERTURA_MINIMA
from app.services.arreglos import calcular_arreglos
from app.services.comprobaciones import confianza_a_ensenar, sin_comprobar_de
from app.services.informe_pdf import generar
from app.services.informe_pdf.camino import camino
from app.services.informe_pdf.informe import Datos
from app.services.veredicto import TEXTO_FIJO, calcular_veredicto, veredicto_sin_nota


def veredicto_de(analysis, findings, dimensions=()) -> dict | None:
    """Veredicto de un analisis terminado, con el texto fijo. Lo usan la API y el PDF."""
    if getattr(analysis, "status", "completed") != "completed":
        return None
    if analysis.overall_score is None:
        veredicto = veredicto_sin_nota(findings)
    else:
        veredicto = calcular_veredicto(
            analysis.overall_score, findings, analysis.confidence_level, sin_comprobar_de(analysis, dimensions)
        )
    return {**veredicto, "aviso": TEXTO_FIJO}


def aviso_de_cobertura(dimensions) -> str | None:
    """Aviso si la calidad del codigo solo pudo analizarse en parte del proyecto.

    Lo usan el PDF y la API. Sale de las metricas de mantenibilidad que deja
    el analizador de calidad de codigo; los analisis anteriores no las tienen.
    """
    for d in dimensions:
        if d.name.rsplit(":", 1)[-1] != "maintainability":
            continue
        cobertura = (getattr(d, "raw_metrics", None) or {}).get("language_coverage")
        if not isinstance(cobertura, dict) or cobertura.get("ratio", 1) >= COBERTURA_MINIMA:
            continue
        fuera = ", ".join(f"{lang} ({n} archivos)" for lang, n in cobertura.get("unanalyzed", {}).items())
        return (
            f"Cobertura parcial de lenguajes: la calidad del código solo se pudo analizar en el "
            f"{cobertura['ratio']:.0%} de los archivos de código fuente. Quedaron fuera: {fuera}. "
            "La nota de mantenibilidad habla sobre todo de la parte analizada, y la confianza se "
            "ha rebajado por ello."
        )
    return None


def _direccion_legible(url: str) -> str:
    """Sin la consulta: puede llevar claves, y el PDF se comparte."""
    partes = urlsplit(url)
    return f"{partes.hostname or url}{partes.path.rstrip('/')}"


def build_analysis_report(
    *, repository_full_name: str | None, analysis, dimensions: list, findings: list, url: str | None = None
) -> bytes:
    """Devuelve el PDF del análisis como bytes."""
    bruto = getattr(analysis, "raw_data", None) or {}
    tipo = getattr(analysis, "analysis_type", None) or "repository"
    nota = float(analysis.overall_score) if analysis.overall_score is not None else None
    arreglos, simulable = calcular_arreglos(
        analysis_type=tipo, dimensiones=dimensions, hallazgos=findings,
        browser=bruto.get("browser"), sonar=getattr(analysis, "sonar_metrics", None),
    )
    faltan = [{**f, "label": f"Sin comprobar: {f['label'][0].lower()}{f['label'][1:]}"} for f in sin_comprobar_de(analysis, dimensions)]
    if aviso := aviso_de_cobertura(dimensions):
        etiqueta, _, detalle = aviso.partition(": ")
        # Lo esencial va primero; esto, justo despues.
        puesto = sum(f["essential"] for f in faltan)
        faltan.insert(puesto, {"id": "cobertura", "label": etiqueta, "essential": False, "detail": detalle[0].upper() + detalle[1:]})
    return generar(Datos(
        titulo=repository_full_name or (_direccion_legible(url) if url else "Informe de calidad"),
        tipo=tipo,
        nota=nota,
        confianza=confianza_a_ensenar(analysis, dimensions),
        fecha=analysis.completed_at or analysis.created_at,
        commit=analysis.commit_hash,
        resumen=analysis.summary_text,
        veredicto=veredicto_de(analysis, findings, dimensions),
        dimensiones=list(dimensions),
        pasos=camino(tipo, nota, dimensions, arreglos, simulable),
        faltan=faltan,
        notas_por_lado={"codigo": bruto.get("repository_score"), "produccion": bruto.get("url_score")},
    ))
