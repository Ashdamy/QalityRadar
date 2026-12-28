"""Direcciones que se ensenan a otros: en el PDF, en un enlace compartido o a un modelo."""

import re
from urllib.parse import urlsplit, urlunsplit

# Una direccion con consulta dentro de una frase. Sin `https://` tiene que
# parecer un dominio o una IP, o se borraria el final de una pregunta.
_CON_CONSULTA = re.compile(r"(https?://[^\s?#]+|[\w.-]+\.(?:[a-z]{2,}|\d{1,3})(?::\d+)?(?:/[^\s?#]*)?)[?#][^\s]*[^\s.,;:!?)\]}\"'»]", re.IGNORECASE)
_CON_USUARIO = re.compile(r"(https?://)[^\s/@]+@", re.IGNORECASE)


def sin_consulta(url: str) -> str:
    """Quita la consulta y el usuario: `?token=` o `ana:clave@` pueden dar acceso a la pagina."""
    try:
        partes = urlsplit(url)
    except ValueError:
        return url.split("?")[0].split("#")[0]
    return urlunsplit((partes.scheme, partes.netloc.rpartition("@")[2], partes.path, "", ""))


def limpiar_direcciones(texto: str | None) -> str | None:
    """Lo mismo, en un texto que las nombra: el modelo que resume puede repetirlas."""
    return texto and _CON_CONSULTA.sub(r"\1", _CON_USUARIO.sub(r"\1", texto))
