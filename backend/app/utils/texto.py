"""Ayudas para comparar textos."""

import re
import unicodedata


def sin_tildes(texto: str) -> str:
    """Quita tildes y dieresis, y cambia la enie por n.

    Los titulos de los hallazgos ganaron tildes con el tiempo; los analisis
    viejos guardan los titulos sin ellas. Comparar sin tildes hace que un
    mismo hallazgo se reconozca en los dos.
    """
    descompuesto = unicodedata.normalize("NFD", texto)
    return "".join(c for c in descompuesto if not unicodedata.combining(c))

# Los titulos de los hallazgos se escriben en plural y las reglas de
# `arreglos` los reconocen asi, tambien en los analisis ya guardados: se
# corrigen al ensenarlos, no al crearlos.
_CON_UNO = {
    "funciones demasiado largas": "función demasiado larga",
    "archivos duplicados": "archivo duplicado",
    "marcas de trabajo pendiente": "marca de trabajo pendiente",
    "funciones sin implementar": "función sin implementar",
    "dependencias vulnerables más": "dependencia vulnerable más",
    "dependencias sin versión fijada": "dependencia sin versión fijada",
    "herramientas de desarrollo": "herramienta de desarrollo",
    "bloques que descartan": "bloque que descarta",
    "capturas de excepción": "captura de excepción",
    "rutas absolutas escritas": "ruta absoluta escrita",
    "secretos expuestos más": "secreto expuesto más",
    "credenciales en archivos": "credencial en archivos",
    "scripts que bloquean": "script que bloquea",
    "hojas de estilo": "hoja de estilo",
    "dominios de terceros": "dominio de terceros",
    "imágenes se cargan": "imagen se carga",
    "imágenes sin": "imagen sin",
    "redirecciones antes": "redirección antes",
    "campos de formulario": "campo de formulario",
    "encabezados principales": "encabezado principal",
    "identificadores duplicados": "identificador duplicado",
    "iframes sin título": "iframe sin título",
    "elementos con tabindex positivo": "elemento con tabindex positivo",
    "enlaces con texto": "enlace con texto",
    "tablas sin celdas": "tabla sin celdas",
    "recursos cargados": "recurso cargado",
    "cookies son accesibles": "cookie es accesible",
    "cookies pueden enviarse": "cookie puede enviarse",
    "cookies sin política": "cookie sin política",
    "scripts externos": "script externo",
    "caracteres": "carácter",
    "archivos": "archivo",
    "niveles": "nivel",
    "dias": "día",
    "días": "día",
}
_UNO = re.compile(rf"(?<![\d.,])1 ({'|'.join(_CON_UNO)})\b")


def concordar(titulo: str) -> str:
    """"Hay 1 funciones" se lee "Hay 1 función"."""
    return _UNO.sub(lambda m: f"1 {_CON_UNO[m[1]]}", titulo)
