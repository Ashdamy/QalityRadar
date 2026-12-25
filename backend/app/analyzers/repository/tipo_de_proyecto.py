"""Si el repositorio es una libreria: algo que otros instalan y usan.

A una libreria no se le puede pedir un Dockerfile, migraciones ni un `.env`,
ni que bloquee versiones: eso le toca a quien la usa. Antes se le restaba por
no tenerlos, y Flask o Requests salian peor que un proyecto de fin de curso.

En la duda se dice que no. Tratar una aplicacion como libreria le quitaria
exigencias que si le corresponden.
"""

import ast
import json
import re
import tomllib
from pathlib import Path

from app.analyzers.base import archivos_del_repositorio, es_archivo_del_repositorio, leer_texto
from app.analyzers.repository.rutas import es_material_ficticio

CONTENEDORES = (
    "Dockerfile", "Containerfile", "docker-compose.yml", "docker-compose.yaml", "compose.yml", "compose.yaml",
)
# Si esta alguno, es algo que se arranca, no que se instala.
_DE_APLICACION = (*CONTENEDORES, "manage.py", "Procfile", "artisan", "wsgi.py", "asgi.py", "vercel.json", "fly.toml",
    "app.py", "main.py", "server.js", "index.php", "public/index.php")
# Maven y Gradle fijan las versiones en el propio manifiesto.
_MANIFIESTOS_CON_VERSION_FIJA = ("pom.xml", "build.gradle", "build.gradle.kts")


def _texto(repo_dir: Path, nombre: str) -> str:
    ruta = repo_dir / nombre
    return leer_texto(ruta) if es_archivo_del_repositorio(ruta, repo_dir) else ""


def _tiene(repo_dir: Path, nombre: str) -> bool:
    return es_archivo_del_repositorio(repo_dir / nombre, repo_dir)


def es_libreria(repo_dir: Path) -> bool:
    if any(_tiene(repo_dir, n) for n in _DE_APLICACION) or tiene_contenedor(repo_dir):
        return False
    return any(
        comprobar(repo_dir)
        for comprobar in (_de_npm, _de_python, _de_go, _de_rust, _de_php, _de_ruby)
    )


def _de_npm(repo_dir: Path) -> bool:
    try:
        paquete = json.loads(_texto(repo_dir, "package.json") or "{}")
    except (json.JSONDecodeError, RecursionError):
        return False
    if not isinstance(paquete, dict) or paquete.get("private") or not paquete.get("name"):
        return False
    # `npm init` pone `main` a todo el mundo; `files`, `exports` y `types` solo
    # los escribe quien publica.
    if any(paquete.get(k) for k in ("files", "exports", "types", "typings", "module")):
        return True
    guiones = paquete.get("scripts")
    return bool(paquete.get("main")) and "start" not in (guiones if isinstance(guiones, dict) else {})


# Crear una de estas es montar una web, no publicar un paquete.
_CREA_UNA_WEB = {"Flask", "FastAPI", "Starlette", "Sanic", "Quart", "Litestar", "Bottle", "Dash"}
# Se ejecutan al programar, no son el programa.
_GUIONES_DE_DESARROLLO = {"setup.py", "conftest.py", "noxfile.py", "tasks.py", "fabfile.py", "versioneer.py", "release.py"}
_SE_EJECUTA = re.compile(r"^if\s+__name__\s*==\s*['\"]__main__['\"]", re.MULTILINE)
_CARPETAS_AJENAS = {"node_modules", "venv", ".venv", "vendor", "site-packages"}


def _arranca_con_python(repo_dir: Path) -> bool:
    """Monta una web, o tiene en la raiz un guion que se ejecuta.

    Un `pyproject.toml` de paquete se lo puede poner cualquiera, y muchas
    aplicaciones lo llevan: no basta para darla por libreria.
    """
    for p in archivos_del_repositorio(repo_dir):
        if p.suffix != ".py" or p.name in _GUIONES_DE_DESARROLLO or not p.is_file():
            continue
        relativa = p.relative_to(repo_dir)
        if es_material_ficticio(relativa.as_posix()) or _CARPETAS_AJENAS.intersection(relativa.parts):
            continue
        texto = leer_texto(p)
        if len(relativa.parts) == 1 and _SE_EJECUTA.search(texto):
            return True
        if any(f"{nombre}(" in texto for nombre in _CREA_UNA_WEB) and _crea_una_web(texto):
            return True
    return False


def _crea_una_web(texto: str) -> bool:
    # Con su gramatica y no con el texto: la documentacion de Flask lo escribe
    # por todas partes sin hacerlo.
    try:
        arbol = ast.parse(texto)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return False
    return any(
        isinstance(n, (ast.Assign, ast.AnnAssign))
        and isinstance(n.value, ast.Call)
        and getattr(n.value.func, "id", getattr(n.value.func, "attr", "")) in _CREA_UNA_WEB
        for n in ast.walk(arbol)
    )


def _de_python(repo_dir: Path) -> bool:
    return _es_paquete_de_python(repo_dir) and not _arranca_con_python(repo_dir)


def _es_paquete_de_python(repo_dir: Path) -> bool:
    if re.search(r"\bsetup\s*\(", _texto(repo_dir, "setup.py")):
        return True
    try:
        proyecto = tomllib.loads(_texto(repo_dir, "pyproject.toml"))
    except (tomllib.TOMLDecodeError, RecursionError):
        return False
    # Sin `build-system` no se puede empaquetar: solo guarda configuracion.
    return "build-system" in proyecto and ("project" in proyecto or "poetry" in proyecto.get("tool", {}))


def declara_lo_que_instala(repo_dir: Path) -> bool:
    """Una libreria de Python cuyo paquete dice de que depende."""
    if not es_libreria(repo_dir):
        return False
    return (
        "install_requires" in _texto(repo_dir, "setup.py") + _texto(repo_dir, "setup.cfg")
        or re.search(r"^dependencies\s*=|^\[tool\.poetry\.dependencies\]", _texto(repo_dir, "pyproject.toml"), re.MULTILINE)
        is not None
    )


def _de_go(repo_dir: Path) -> bool:
    if not _tiene(repo_dir, "go.mod") or _tiene(repo_dir, "main.go") or (repo_dir / "cmd").is_dir():
        return False
    return any(
        re.search(r"^package (?!main\b)\w+", leer_texto(p, 20_000), re.MULTILINE)
        for p in sorted(repo_dir.glob("*.go"))
        if es_archivo_del_repositorio(p, repo_dir) and not p.name.endswith("_test.go")
    )


def _de_rust(repo_dir: Path) -> bool:
    if not _tiene(repo_dir, "Cargo.toml") or _tiene(repo_dir, "src/main.rs"):
        return False
    return _tiene(repo_dir, "src/lib.rs") or "[lib]" in _texto(repo_dir, "Cargo.toml")


def _de_php(repo_dir: Path) -> bool:
    try:
        paquete = json.loads(_texto(repo_dir, "composer.json") or "{}")
    except (json.JSONDecodeError, RecursionError):
        return False
    return isinstance(paquete, dict) and bool(paquete.get("name")) and paquete.get("type", "library") == "library"


def _de_ruby(repo_dir: Path) -> bool:
    return any(es_archivo_del_repositorio(p, repo_dir) for p in repo_dir.glob("*.gemspec"))


def se_espera_lockfile(repo_dir: Path) -> bool:
    if es_libreria(repo_dir):
        return False
    return not any(_tiene(repo_dir, n) for n in _MANIFIESTOS_CON_VERSION_FIJA)


def tiene_contenedor(repo_dir: Path) -> bool:
    """En la raiz o una o dos carpetas mas abajo, como en `backend/Dockerfile`."""
    return any(
        p.is_file() and len(p.relative_to(repo_dir).parts) <= 3 and p.name in CONTENEDORES
        for p in archivos_del_repositorio(repo_dir)
    )
