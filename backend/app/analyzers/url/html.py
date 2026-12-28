"""Leer el HTML de un desconocido sin que lo pueda usar para atascar el analisis.

Las expresiones de los analizadores buscan `<etiqueta ... >`. Con miles de
etiquetas que nunca se cierran, cada una recorria la pagina hasta el final:
3 MB preparados ocupaban el analisis durante horas.
"""

import re
from collections.abc import Iterator

_ABRE = re.compile(r"<[a-z/!?]", re.IGNORECASE)
# Entre dos `>` hay una etiqueta; el codigo en linea puede traer algun `<` mas.
_MAX_ABIERTAS = 5


def html_manejable(html: str) -> str:
    """El mismo HTML, sin las etiquetas que se abren a montones dentro de otra sin cerrar."""
    trozos = html.split(">")
    # La ultima no llega a cerrarse: el navegador tampoco la tiene en cuenta.
    a_medias = _ABRE.search(trozos[-1])
    if a_medias:
        trozos[-1] = trozos[-1][: a_medias.start()]
    return ">".join(_con_una_etiqueta(t) if t.count("<") > _MAX_ABIERTAS else t for t in trozos)


def _con_una_etiqueta(trozo: str) -> str:
    """Como lo lee un navegador: hasta su `>`, lo demas son atributos de la primera."""
    primera = _ABRE.search(trozo)
    if primera is None:
        return trozo
    return trozo[: primera.end()] + trozo[primera.end() :].replace("<", " ")


def bloques(html: str, etiqueta: str) -> Iterator[str]:
    """Cada `<etiqueta ...>...</etiqueta>`, entero."""
    abre, cierra = re.compile(rf"<{etiqueta}\b", re.IGNORECASE), re.compile(f"</{etiqueta}>", re.IGNORECASE)
    inicio = abre.search(html)
    while inicio:
        fin = cierra.search(html, inicio.end())
        if fin is None:
            return
        yield html[inicio.start() : fin.end()]
        inicio = abre.search(html, fin.end())


def contenido(bloque: str) -> str:
    """Lo que hay entre la etiqueta que abre y la que cierra."""
    return bloque[bloque.index(">") + 1 : bloque.rindex("</")]
