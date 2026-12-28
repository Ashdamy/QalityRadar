"""Que se llego a comprobar en un repositorio y que no.

Un analizador que falla no tumba el informe, pero antes tampoco lo decia: sin
Docker no se buscaban secretos y el informe salia igual, con un 100 % de
confianza. Aqui se deduce de las metricas guardadas que comprobaciones
terminaron: cada analizador deja siempre una metrica propia, asi que si no
esta, no termino.

Al salir de lo ya guardado no hace falta migracion y vale tambien para los
analisis antiguos.
"""

import re
from dataclasses import dataclass

from app.analyzers.base import AnalyzerResult
from app.analyzers.repository.code_patterns import es_de_semgrep
from app.services.scoring_service import REPOSITORY_WEIGHTS
from app.utils.texto import sin_tildes


@dataclass(frozen=True)
class Comprobacion:
    id: str
    dimension: str
    # Metrica que deja siempre el analizador cuando termina.
    huella: str
    nombre: str
    # Cuanto pesa dentro de su dimension al calcular la confianza.
    peso: float = 1.0
    # Sin ella no se puede dar nada por apto: es donde aparecen los hallazgos
    # que tumban la nota, y "no se miro" no es "no hay".
    esencial: bool = False
    # Solo entiende Python, JavaScript y TypeScript.
    lee_codigo: bool = False
    # Con ella y sin ella salen notas distintas: no se pueden comparar.
    mueve_la_nota: bool = False


SECRETOS = "secrets_scan"
FALLOS = "code_patterns"
DEPENDENCIAS = "dependencies"
# No es una comprobacion que falle: es codigo que se deja aparte a proposito.
TERCEROS = "third_party_code"
SIN_LEER = "unreadable_code"
# Con mas de esta parte del codigo sin leer no se puede dar nada por apto: lo
# que falta podria ser justo lo que esta mal.
MAXIMO_SIN_LEER = 0.1

COMPROBACIONES: tuple[Comprobacion, ...] = (
    Comprobacion("structure", "maintainability", "code_file_count", "Estructura del proyecto"),
    Comprobacion("code_quality", "maintainability", "analyzed_code_files", "Calidad del código", lee_codigo=True),
    Comprobacion("documentation", "functional_suitability", "has_readme", "Documentación"),
    Comprobacion("completeness", "functional_suitability", "completeness_files_scanned", "Código sin terminar"),
    Comprobacion("tests", "reliability", "test_file_count", "Pruebas automáticas"),
    Comprobacion("error_handling", "reliability", "error_handling_ratio", "Manejo de errores", lee_codigo=True),
    Comprobacion("security_basics", "security", "gitignore_covers_env", "Prácticas de seguridad en el código"),
    Comprobacion(SECRETOS, "security", "secret_scan_status", "Búsqueda de secretos", peso=2.0, esencial=True),
    Comprobacion(
        DEPENDENCIAS, "security", "vulnerability_scan_status", "Vulnerabilidades en las dependencias", esencial=True
    ),
    Comprobacion(
        FALLOS, "security", "code_patterns_status", "Fallos de seguridad en el código", peso=2.0,
        esencial=True, mueve_la_nota=True,
    ),
    Comprobacion("portability", "portability", "has_container_definition", "Instalación y configuración"),
    Comprobacion("cicd", "portability", "has_ci", "Integración continua"),
)

# Sin una comprobacion esencial la nota entera esta en el aire: un solo secreto
# la dejaria en 40. La confianza no puede pasar de aqui.
CONFIANZA_SIN_ESENCIAL = 60.0

_SECRETOS_SIN_MIRAR = (
    "No se pudieron buscar secretos (contraseñas o claves) en el código. "
    "Que no aparezca ninguno en el informe no quiere decir que no los haya."
)
_DEPENDENCIAS_SIN_MIRAR = (
    "No se pudo consultar la base de vulnerabilidades. "
    "Que no aparezca ninguna dependencia vulnerable no quiere decir que no la haya."
)


# Los titulos de lo que solo se ve leyendo el codigo con su gramatica.
_LEE_LA_GRAMATICA = re.compile(
    r"funciones demasiado largas|anidamiento muy profundo|muy pocos comentarios|funciones sin implementar"
    r"|errores en silencio|excepcion sin tipo|codigo dinamico|SQL construido"
)


def _hecha(c: Comprobacion, metricas: dict) -> float:
    """De 0 (no se hizo) a 1 (completa), sin contar los lenguajes."""
    if c.huella not in metricas:
        return 0.0
    if c.id == SECRETOS:
        return 1.0 if metricas.get("secret_scan_available") else 0.0
    if c.id == FALLOS:
        return 1.0 if metricas[c.huella] == "ok" and not metricas.get("code_patterns_unread") else 0.0
    if c.id == DEPENDENCIAS:
        # "ok" ya exige conocer la version de al menos la mitad. Con menos no
        # basta: fijar una de veinte daba el apto.
        return 1.0 if metricas[c.huella] in ("ok", "sin dependencias") else 0.0
    return 1.0


def _es_esencial(c: Comprobacion, metricas: dict, hecha: float) -> bool:
    return c.esencial and hecha == 0 and not (c.id == FALLOS and metricas.get(c.huella) == "sin lenguajes")


def _detalle(c: Comprobacion, metricas: dict) -> str:
    if c.id == SECRETOS:
        if metricas.get("secret_scan_status") == "partial":
            return "La búsqueda de secretos quedó a medias: puede haber más de los que salen en el informe."
        return _SECRETOS_SIN_MIRAR
    if c.id == DEPENDENCIAS:
        estado = str(metricas.get(c.huella, ""))
        if estado.startswith("no se encontraron"):
            return "No encontramos dependencias que sepamos leer, así que no se buscaron vulnerabilidades en ellas."
        if estado.startswith("sin versiones"):
            return "El repositorio no fija la versión de sus dependencias, así que no se pudo saber si son vulnerables."
        if estado.startswith("solo se conoce"):
            return (
                "El repositorio no fija la versión de la mayoría de sus dependencias, "
                "así que solo se buscaron vulnerabilidades en unas pocas."
            )
        return _DEPENDENCIAS_SIN_MIRAR
    if c.id == FALLOS:
        if metricas.get(c.huella) == "sin lenguajes":
            return "No buscamos fallos de seguridad en el código: está en lenguajes que aún no revisamos."
        if metricas.get(c.huella) == "ok":
            grandes = ", ".join(metricas.get("code_patterns_unread", ()))
            return f"No buscamos fallos de seguridad en estos archivos porque son demasiado grandes: {grandes}."
        return "No se buscaron a fondo fallos de seguridad en el código, como inyecciones SQL."
    return f"{c.nombre}: no se pudo comprobar y no se tuvo en cuenta."


def sin_comprobar(metricas_por_dimension: dict[str, dict]) -> list[dict]:
    """Lo que no se comprobo o se comprobo a medias, lo esencial primero.

    `essential` marca lo que impide dar un apto. Un lenguaje para el que no
    hay reglas se cuenta, pero no lo impide: es un limite nuestro, no un fallo.
    """
    if not any(metricas_por_dimension.values()):
        # Analisis antiguos sin metricas guardadas: no se sabe que se hizo.
        return []
    con_codigo = hay_codigo(metricas_por_dimension)
    faltan = []
    for c in COMPROBACIONES:
        metricas = metricas_por_dimension.get(c.dimension) or {}
        hecha = _hecha(c, metricas)
        # Sin codigo ya no hay nota, pero que no haya secretos se quiere saber
        # igual. Lo demas no tenia nada que mirar.
        if hecha < 1 and (con_codigo or c.id == SECRETOS):
            faltan.append(
                {"id": c.id, "label": c.nombre, "essential": _es_esencial(c, metricas, hecha), "detail": _detalle(c, metricas)}
            )
    paquetes = (metricas_por_dimension.get("security") or {}).get("third_party_packages", 0)
    if paquetes:
        cuantos = "un paquete instalado" if paquetes == 1 else f"{paquetes} paquetes instalados"
        faltan.append({
            "id": TERCEROS, "label": "Código de terceros", "essential": False,
            "detail": f"No miramos el código de {cuantos} en la carpeta vendor, porque no es del proyecto. "
                      "Tampoco sabemos leer sus versiones para buscar vulnerabilidades.",
        })
    ilegibles = _ilegibles(metricas_por_dimension)
    if ilegibles:
        n, nombres = ilegibles["count"], ", ".join(ilegibles["files"][:5])
        if n > 5:
            nombres += f" y {n - 5} más"
        faltan.append({
            "id": SIN_LEER, "label": "Código que no se pudo leer",
            "essential": ilegibles["share"] > MAXIMO_SIN_LEER,
            "detail": ("No pudimos leer un archivo de Python" if n == 1 else f"No pudimos leer {n} archivos de Python")
                      + f" ({nombres}): tiene un error de sintaxis o es de otra versión de Python. "
                      "Sus problemas no salen en el informe.",
        })
    return sorted(faltan, key=lambda f: not f["essential"])


def _ilegibles(metricas_por_dimension: dict[str, dict]) -> dict | None:
    cobertura = (metricas_por_dimension.get("maintainability") or {}).get("language_coverage") or {}
    return cobertura.get("unreadable")


def sin_comprobar_de(analysis, dimensions) -> list[dict]:
    """Igual, a partir de las filas guardadas. Una web no pasa por aqui."""
    tipo = getattr(analysis, "analysis_type", None)
    if tipo not in ("repository", "combined"):
        return []
    prefijo = "codigo:" if tipo == "combined" else ""
    metricas = {
        d.name.removeprefix(prefijo): getattr(d, "raw_metrics", None) or {}
        for d in dimensions
        if d.name.startswith(prefijo)
    }
    return [{**f, "id": f"{prefijo}{f['id']}"} for f in sin_comprobar(metricas)]


def confianza_a_ensenar(analysis, dimensions) -> float | None:
    """La guardada, con el tope si falto algo esencial.

    Los analisis antiguos guardaron un 100 % aunque no se buscaran secretos.
    """
    if analysis.confidence_level is None:
        return None
    confianza = float(analysis.confidence_level)
    if any(f["essential"] for f in sin_comprobar_de(analysis, dimensions)):
        return min(confianza, CONFIANZA_SIN_ESENCIAL)
    return confianza


_METODO = "metodo:"


def solo_de_uno(uno: frozenset[str], otro: frozenset[str]) -> frozenset[str]:
    """Lo que `uno` no comprobo. Su metodo y sus archivos sin leer, solo si no son tambien los de `otro`."""
    return frozenset(p for p in uno if not (p.startswith((_METODO, f"{SIN_LEER}:")) and p in otro))


def pendientes_que_mueven_la_nota(analysis, dimensions) -> frozenset[str]:
    """Lo que le falta a un analisis guardado y habria cambiado su nota.

    Dos analisis a los que no les falta lo mismo no son comparables: un
    secreto que ayer se vio y hoy no se busco no esta resuelto, y la nota que
    sube por eso no es una mejora. Vale igual para un analisis anterior a que
    se buscaran fallos con Semgrep.
    """
    mueven = {c.id for c in COMPROBACIONES if c.mueve_la_nota}
    if analysis.analysis_type not in ("repository", "combined"):
        return frozenset()
    faltan = sin_comprobar_de(analysis, dimensions)
    # Con otra formula, la nota cambia sin que cambie el proyecto. Los
    # analisis de antes de apuntarlo son del metodo 1.
    metodo = f"{_METODO}{(getattr(analysis, 'raw_data', None) or {}).get('method', 1)}"
    pendientes = {
        f["id"].removeprefix("codigo:") for f in faltan if f["essential"] or f["id"].removeprefix("codigo:") in mueven
    } - {SIN_LEER}
    # Archivo a archivo: si ayer tampoco se leia el mismo, nada ha cambiado.
    prefijo = "codigo:" if analysis.analysis_type == "combined" else ""
    metricas = {d.name.removeprefix(prefijo): getattr(d, "raw_metrics", None) or {} for d in dimensions
                if d.name.startswith(prefijo)}
    sin_leer = {f"{SIN_LEER}:{ruta}" for ruta in (_ilegibles(metricas) or {}).get("files", ())}
    return frozenset({metodo} | pendientes | sin_leer)


def lo_encontro(comprobacion: str, hallazgo) -> bool:
    """Si un hallazgo guardado salio de esa comprobacion."""
    if comprobacion.startswith(_METODO):
        # Con otras reglas de deteccion, que algo aparezca o desaparezca no
        # quiere decir que el proyecto haya cambiado.
        return True
    if comprobacion.startswith(f"{SIN_LEER}:"):
        # Hablan de todo el codigo y solo nombran un archivo: cualquiera pudo
        # salir del que ya no se lee. Los secretos y el README no dependen de el.
        if lo_encontro(FALLOS, hallazgo):
            return hallazgo.file_path == comprobacion.partition(":")[2]
        return _LEE_LA_GRAMATICA.search(sin_tildes(hallazgo.title)) is not None
    if comprobacion == DEPENDENCIAS:
        return hallazgo.type == "dependency"
    if comprobacion == FALLOS:
        return hallazgo.type == "security" and es_de_semgrep(hallazgo.title)
    titulo = hallazgo.title.lower()
    return hallazgo.type == "security" and (
        titulo.startswith("secreto expuesto") or "secretos expuestos" in titulo or "credenciales en archivos" in titulo
    )


def hay_codigo(metricas_por_dimension: dict[str, dict]) -> bool:
    """False si no hay un solo archivo en los lenguajes que se reconocen.

    Si el analizador de estructura fallo no se sabe, y se da por hecho que si:
    un fallo nuestro no puede convertirse en "tu repositorio esta vacio".
    """
    estructura = metricas_por_dimension.get("maintainability") or {}
    return estructura.get("code_file_count", 1) > 0


def confianza_del_repositorio(results: list[AnalyzerResult]) -> float:
    """Que parte de la nota descansa en algo que de verdad se comprobo (0 a 100).

    Cada comprobacion pesa lo que su dimension pesa en la nota. Las que leen
    codigo cuentan solo por la parte que saben leer. Antes se contaban cuantas
    metricas habia, y un repositorio vacio llegaba al 100 %.
    """
    metricas: dict[str, dict] = {}
    for r in results:
        metricas.setdefault(r.dimension, {}).update(r.metrics)
    if not hay_codigo(metricas):
        return 0.0

    cobertura = metricas.get("maintainability", {}).get("language_coverage") or {}
    ilegibles = _ilegibles(metricas) or {}
    leido = cobertura.get("ratio", 1.0) * cobertura.get("read", 1.0) * (1 - ilegibles.get("share", 0.0))

    total = 0.0
    for dimension, peso in REPOSITORY_WEIGHTS.items():
        suyas = [c for c in COMPROBACIONES if c.dimension == dimension]
        hecho = sum(
            c.peso * _hecha(c, metricas.get(dimension, {})) * (leido if c.lee_codigo else 1.0) for c in suyas
        )
        total += peso * hecho / sum(c.peso for c in suyas)

    confianza = 100.0 * total
    if any(f["essential"] for f in sin_comprobar(metricas)):
        confianza = min(confianza, CONFIANZA_SIN_ESENCIAL)
    return round(min(100.0, confianza), 2)
