"""Ayudas para comparar textos."""

import unicodedata


def sin_tildes(texto: str) -> str:
    """Quita tildes y dieresis, y cambia la enie por n.

    Los titulos de los hallazgos ganaron tildes con el tiempo; los analisis
    viejos guardan los titulos sin ellas. Comparar sin tildes hace que un
    mismo hallazgo se reconozca en los dos.
    """
    descompuesto = unicodedata.normalize("NFD", texto)
    return "".join(c for c in descompuesto if not unicodedata.combining(c))
