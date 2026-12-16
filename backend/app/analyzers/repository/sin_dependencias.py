"""Saber si un proyecto, de verdad, no usa codigo de terceros.

Que no se encuentren dependencias no quiere decir que no las haya: pueden
estar en un manifiesto que no se sabe leer (go.mod, pom.xml), en una
subcarpeta, o no estar declaradas en ningun sitio (un `import flask` a secas).
Un proyecto sin dependencias no tiene nada que auditar ni versiones que
bloquear y merece esos puntos, pero solo si se puede comprobar. Ante la duda
la respuesta es que no consta.
"""

import ast
import json
import re
import sys
import tomllib
from pathlib import Path, PurePath

from app.analyzers.base import archivos_del_repositorio, leer_texto
from app.analyzers.repository.structure import EXTENSION_TO_LANGUAGE, IGNORED_DIRECTORIES

MAX_FILES_TO_READ = 1000

PYTHON = {".py"}
JAVASCRIPT = {".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".mts", ".cts"}
HTML = {".html", ".htm"}
# Codigo que tambien importa paquetes y que aqui no se sabe leer.
CODIGO_SIN_LEER = {".vue", ".svelte", ".astro", ".ipynb", ".scala", ".dart", ".ex", ".exs", ".lua", ".pl", ".r"}

# Manifiestos que no se interpretan: si hay uno, no se puede afirmar nada.
MANIFIESTOS_SIN_LEER = {
    "pipfile", "environment.yml", "environment.yaml", "gemfile", "go.mod", "cargo.toml", "pom.xml",
    "build.gradle", "build.gradle.kts", "composer.json", "package.swift", "pubspec.yaml",
    "bower.json", "deno.json", "deno.jsonc", "import_map.json", ".gitmodules",
}

_IMPORT_JS = re.compile(
    r"""(?x)
    (?: \bfrom | \bimport | \b(?:require|import)\s*\( )
    \s* ["'`] ([^"'`\n]+) ["'`]
    """
)
_SCRIPT_DE_FUERA = re.compile(r"""(?i)<script\b[^<>]{0,500}\bsrc\s*=\s*["']?(?:https?:)?//""")

_MODULOS_DE_NODE = {
    "assert", "async_hooks", "buffer", "child_process", "cluster", "console", "constants", "crypto",
    "dgram", "diagnostics_channel", "dns", "domain", "events", "fs", "http", "http2", "https",
    "inspector", "module", "net", "os", "path", "perf_hooks", "process", "punycode", "querystring",
    "readline", "repl", "stream", "string_decoder", "timers", "tls", "tty", "url", "util", "v8", "vm",
    "wasi", "worker_threads", "zlib",
}


def no_usa_dependencias(repo_dir: Path) -> bool:
    """True solo si hay codigo, se ha podido leer todo y nada viene de fuera."""
    archivos: list[tuple[Path, PurePath]] = []
    for path in archivos_del_repositorio(repo_dir):
        relative = path.relative_to(repo_dir)
        if any(part in IGNORED_DIRECTORIES for part in relative.parts) or not path.is_file():
            continue
        archivos.append((path, relative))

    # Primero los manifiestos: son pocos y casi siempre responden ya.
    if any(_declara_dependencias(path) for path, _ in archivos):
        return False

    codigo = [(p, r) for p, r in archivos if p.suffix.lower() in PYTHON | JAVASCRIPT | HTML]
    if len(codigo) > MAX_FILES_TO_READ:
        return False

    # En Python un modulo propio se importa por su nombre, igual que uno ajeno.
    propios = {r.stem for _, r in codigo if r.suffix.lower() in PYTHON}
    propios.update(parte for _, r in codigo if r.suffix.lower() in PYTHON for parte in r.parts[:-1])

    hay_codigo = False
    for path, _ in codigo:
        suffix = path.suffix.lower()
        hay_codigo = hay_codigo or suffix not in HTML
        if _importa_de_fuera(suffix, leer_texto(path), propios):
            return False
    return hay_codigo


def _declara_dependencias(path: Path) -> bool:
    """True si el archivo declara dependencias o si podria y no se sabe leer."""
    nombre = path.name.lower()
    suffix = path.suffix.lower()

    if nombre in MANIFIESTOS_SIN_LEER or suffix in CODIGO_SIN_LEER or suffix in {".csproj", ".fsproj", ".gemspec"}:
        return True
    if suffix in EXTENSION_TO_LANGUAGE and suffix not in PYTHON | JAVASCRIPT:
        return True  # Java, Go, PHP...: no se miran sus imports

    if nombre == "package.json":
        return _package_json_declara(leer_texto(path))
    if nombre == "pyproject.toml":
        return _pyproject_declara(leer_texto(path))
    if nombre in {"setup.py", "setup.cfg"}:
        return "install_requires" in leer_texto(path)
    if "requirements" in nombre and suffix in {".txt", ".in"}:
        return any(
            linea.strip() and not linea.strip().startswith("#") for linea in leer_texto(path).splitlines()
        )
    return False


def _package_json_declara(texto: str) -> bool:
    try:
        datos = json.loads(texto)
    except ValueError:
        return True
    if not isinstance(datos, dict):
        return True
    return any(
        datos.get(seccion)
        for seccion in ("dependencies", "devDependencies", "peerDependencies", "optionalDependencies")
    )


def _pyproject_declara(texto: str) -> bool:
    try:
        datos = tomllib.loads(texto)
    except tomllib.TOMLDecodeError:
        return True
    proyecto = datos.get("project") or {}
    herramientas = datos.get("tool") or {}
    poetry = herramientas.get("poetry") or {}
    if proyecto.get("dependencies") or proyecto.get("optional-dependencies") or datos.get("dependency-groups"):
        return True
    # `dynamic` las lee de otro sitio que aqui no se sigue.
    if "dependencies" in (proyecto.get("dynamic") or []):
        return True
    if poetry.get("group") or poetry.get("dev-dependencies"):
        return True
    return any(nombre.lower() != "python" for nombre in poetry.get("dependencies") or {})


def _importa_de_fuera(suffix: str, texto: str, propios: set[str]) -> bool:
    if suffix in HTML:
        return _SCRIPT_DE_FUERA.search(texto) is not None
    if suffix in JAVASCRIPT:
        return any(not _es_propio_de_js(m.group(1)) for m in _IMPORT_JS.finditer(texto))

    try:
        tree = ast.parse(texto)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return True
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modulos = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            modulos = [node.module or ""]
        else:
            continue
        for modulo in modulos:
            raiz = modulo.split(".", 1)[0]
            if raiz not in sys.stdlib_module_names and raiz not in propios:
                return True
    return False


def _es_propio_de_js(modulo: str) -> bool:
    # `@/`, `~/` y `#` son atajos a carpetas del propio proyecto; un paquete
    # con ambito lleva nombre tras la arroba (`@types/node`).
    if modulo.startswith((".", "/", "@/", "~/", "#", "node:")) and not modulo.startswith("//"):
        return True
    return modulo.split("/", 1)[0] in _MODULOS_DE_NODE
