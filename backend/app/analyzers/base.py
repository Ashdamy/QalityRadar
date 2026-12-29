"""Contrato comun de los analizadores.

Cada analizador recibe el directorio del repositorio ya clonado y devuelve
metricas crudas mas hallazgos concretos con evidencia. Ninguno ejecuta codigo
del repositorio: solo leen archivos.
"""

import ast
import re
import tomllib
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol


@dataclass(frozen=True)
class FindingData:
    type: str
    severity: str
    title: str
    description: str
    file_path: str | None = None
    # Los analizadores de URL ubican el hallazgo por direccion, no por archivo.
    url: str | None = None
    recommendation: str | None = None


@dataclass
class AnalyzerResult:
    dimension: str
    metrics: dict
    findings: list[FindingData] = field(default_factory=list)


class Analyzer(Protocol):
    name: str

    def analyze(self, repo_dir: Path) -> AnalyzerResult: ...


def esta_dentro(path: Path, repo_dir: Path) -> bool:
    """True si `path`, ya resuelto, sigue estando bajo el repositorio clonado."""
    try:
        return path.resolve().is_relative_to(repo_dir.resolve())
    except OSError:
        # Un enlace roto o una cadena de enlaces demasiado larga: si no se
        # puede comprobar, no se lee.
        return False


# Sobra para codigo fuente. Lo que pasa de aqui son paquetes minificados o
# datos, que no aportan nada a estas metricas.
MAX_BYTES_POR_ARCHIVO = 1_000_000


def leer_texto(path: Path, tope: int = MAX_BYTES_POR_ARCHIVO) -> str:
    """Lee un archivo del repositorio con un tope de tamano.

    Los analizadores limitan **cuantos** archivos leen, pero no cuanto pesa
    cada uno. Un repositorio con un solo archivo de 500 MB hacia que
    `read_text` lo cargara entero en memoria del worker, y despues cinco
    analizadores lo recorrieran con expresiones regulares.

    El worker no tiene limite de memoria: el de 512 MB es del contenedor del
    sandbox, que es otra cosa y no interviene aqui. Asi que bastaba un
    repositorio publico para tumbarlo, y con el a todos los analisis en curso.

    Devuelve cadena vacia si el archivo no se puede leer, que es como se venia
    tratando: un archivo ilegible no es motivo para abortar el analisis.
    """
    try:
        with path.open("rb") as fichero:
            crudo = fichero.read(tope)
    except OSError:
        return ""
    # `pip freeze > requirements.txt` en PowerShell escribe UTF-16: leido como
    # UTF-8 sale una letra si y otra no, y el proyecto parece no tener nada.
    codificacion = "utf-16" if crudo.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
    # `replace` tambien cubre el caracter partido por la mitad al cortar.
    return crudo.decode(codificacion, errors="replace")


_PREFIJO_F = re.compile(r"\b(?:[fF]([rR]?)|([rR])[fF])(?=[\"'])")
_PREFIJO_T = re.compile(r"\b(?:[tT]([rR]?)|([rR])[tT])(?=[\"'])")
_EXCEPT_SIN_PARENTESIS = re.compile(r"^([ \t]*+except\*?[ \t]++)([\w.]++(?:[ \t]*+,[ \t]*+[\w.]++)++)(?=[ \t]*+:)", re.MULTILINE)
# `type A[T = int]`: el tipo por defecto es de 3.13.
_CORCHETES = r"\[[^\[\]]{0,500}+\]"
for _ in range(3):  # `dict[str, list[set[int]]]`
    _CORCHETES = rf"\[(?:[^\[\]]|{_CORCHETES}){{0,500}}+\]"
_TIPOS_GENERICOS = re.compile(
    rf"^([ \t]*+(?:(?:async[ \t]++)?def|class|type)[ \t]++\w++)({_CORCHETES})", re.MULTILINE
)
_TIPO_POR_DEFECTO = re.compile(rf"=[^,\[\]]*+(?:{_CORCHETES})?+")
_NOMBRE_SIN_FIN = re.compile(r"(?:\.[\s\\]*+\w++(?:[\s\\]*+(?=\.))?+){200,}+")
# Un archivo de 1 MB con mil `f"{a}"` no llega; el triple tarda ya segundos.
_COSTE_MAXIMO = 1_000_000_000


def arbol_de_python(texto: str) -> ast.Module | None:
    """El codigo segun su propia gramatica, o nada si no se puede leer. No lo ejecuta.

    Dos cosas atascan al interprete durante minutos: miles de `f"{a}"` y un
    nombre `a.a.a...` sin fin. Se simplifican en vez de saltarse el archivo, o
    bastaria una de ellas para esconder todos sus defectos.
    """
    prefijo = "f"
    if texto.count("{") * len(texto) > _COSTE_MAXIMO:
        prefijo, texto = "", _PREFIJO_F.sub(r"\1\2", texto)
    texto = _NOMBRE_SIN_FIN.sub(".a", texto)
    arbol = _interpretar(texto)
    if arbol is None:
        # El servidor va por detras de los proyectos: esto ya vale en Python 3.13 y 3.14.
        como_antes = _EXCEPT_SIN_PARENTESIS.sub(r"\1(\2)", _PREFIJO_T.sub(prefijo + r"\1\2", texto))
        como_antes = _TIPOS_GENERICOS.sub(lambda m: m[1] + _TIPO_POR_DEFECTO.sub("", m[2]), como_antes)
        arbol = _interpretar(como_antes) if como_antes != texto else None
    return arbol


def _interpretar(texto: str) -> ast.Module | None:
    try:
        return ast.parse(texto)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return None


def tabla_de_toml(texto: str) -> dict | None:
    """Lo que dice un archivo TOML, o nada si no se puede leer."""
    lineas = texto.split("\n")
    try:
        return tomllib.loads("\n".join("" if _clave_sin_fin(linea) else linea for linea in lineas))
    except (tomllib.TOMLDecodeError, RecursionError):
        return None


def _clave_sin_fin(linea: str) -> bool:
    """`a.a.a.a...`: el interprete tarda minutos. Se quita esa linea, no el archivo entero."""
    return linea.count(".") > 1000 and re.sub(r"\"[^\"]*\"|'[^']*'", "", linea).partition("#")[0].count(".") > 1000


def tabla(valor) -> dict:
    """El archivo lo escribe un desconocido: donde va una tabla puede haber otra cosa."""
    return valor if isinstance(valor, dict) else {}


def es_archivo_del_repositorio(path: Path, repo_dir: Path) -> bool:
    """Para los archivos que se leen por nombre y no recorriendo.

    `package.json`, `requirements.txt`, `pyproject.toml`, el README y el
    `.gitignore` se abren por su ruta, sin pasar por el recorrido. Un enlace
    con cualquiera de esos nombres apuntando fuera del clon los llevaria a
    leer un archivo del worker igual que en el recorrido.
    """
    return path.is_file() and not path.is_symlink() and esta_dentro(path, repo_dir)


def archivos_del_repositorio(repo_dir: Path) -> Iterator[Path]:
    """Recorre los archivos del repositorio clonado sin salir de el.

    Aqui esta la unica trampa de leer codigo ajeno. El repositorio lo escribe
    un desconocido, y puede traer un enlace simbolico: `config.py -> /app/.env`
    hace que el analizador lea el fichero de secretos del propio worker, y
    despues informe de lo que encontro dentro. El codigo analizado nunca se
    ejecuta, pero si se lee, y leer el archivo equivocado basta.

    Importa que estos analizadores corren **en el worker, no en el contenedor
    aislado**: lo que alcanzan es la maquina de verdad.

    Dos comprobaciones y no una: se descartan los enlaces, y ademas se
    confirma que la ruta resuelta sigue dentro del clon. La segunda no depende
    de como recorra los enlaces la version de Python que toque.

    El orden es estable para que dos analisis del mismo repositorio recorran
    los archivos igual.
    """
    for path in sorted(repo_dir.rglob("*")):
        if path.is_symlink() or not esta_dentro(path, repo_dir):
            continue
        yield path
