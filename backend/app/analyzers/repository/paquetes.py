"""Que paquetes usa el proyecto y en que version exacta.

Los manifiestos dicen lo que se pide (`^1.2.3`); los ficheros de bloqueo, lo
que se instala (`1.4.0`). Solo con lo segundo se puede preguntar por
vulnerabilidades, asi que se leen los dos y se cruzan. Y se miran todas las
carpetas: un repositorio con `backend/` y `frontend/` no tiene nada en la raiz.

Todo es interpretar JSON, TOML o texto: no se ejecuta nada del proyecto.
"""

import ast
import json
import re
import sys
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass, replace
from pathlib import Path, PurePosixPath

from app.analyzers.base import arbol_de_python, archivos_del_repositorio, leer_texto, tabla, tabla_de_toml
from app.analyzers.repository.rutas import DIRECTORIOS_DE_EJEMPLO, DIRECTORIOS_DE_PRUEBA, es_archivo_de_prueba
from app.analyzers.repository.structure import IGNORED_DIRECTORIES
from app.analyzers.repository.tipo_de_proyecto import declara_lo_que_instala

# Un package-lock.json pasa con facilidad del mega que basta para el codigo.
MAX_BYTES_DE_BLOQUEO = 10_000_000
MAX_MANIFIESTOS = 50

LOCKFILES = (
    "package-lock.json", "npm-shrinkwrap.json", "yarn.lock", "pnpm-lock.yaml", "bun.lock", "bun.lockb",
    "poetry.lock", "uv.lock", "pdm.lock", "Pipfile.lock",
    "Gemfile.lock", "go.sum", "Cargo.lock", "composer.lock",
)

# Las dependencias de un ejemplo o de la documentacion no son las del proyecto.
_CARPETAS_APARTE = DIRECTORIOS_DE_PRUEBA | DIRECTORIOS_DE_EJEMPLO | {"docs", "doc"}

_REQUISITO_EXACTO = re.compile(r"^\s*([A-Za-z0-9._-]+)\s*(?:\[[^\]]*\])?\s*===?\s*([0-9][A-Za-z0-9._+!-]*)\s*(?:$|[;#,\\\s])")
_REQUISITO = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)\s*(?:$|[\[<>=!~;#@\s])")
_REQUISITOS_DE_DESARROLLO = re.compile(r"(?i)dev|test|lint|doc|ci\b")


@dataclass(frozen=True)
class Paquete:
    ecosystem: str
    name: str
    # None si no se sabe cual se instala: preguntar por otra seria enganoso.
    version: str | None
    # Solo se usa al programar o probar: no llega a quien usa la aplicacion.
    dev: bool = False
    # False si lo trae otro paquete, no el proyecto.
    directo: bool = True
    archivo: str | None = None


def _archivos(repo_dir: Path) -> dict[str, Path]:
    """Los archivos del proyecto por su ruta relativa, sin lo ajeno ni lo accesorio."""
    encontrados: dict[str, Path] = {}
    for path in archivos_del_repositorio(repo_dir):
        relative = path.relative_to(repo_dir)
        if any(p in IGNORED_DIRECTORIES or p.lower() in _CARPETAS_APARTE for p in relative.parts[:-1]):
            continue
        if path.is_file():
            encontrados[relative.as_posix()] = path
    return encontrados


def tiene_lockfile(repo_dir: Path) -> bool:
    """True si el repositorio versiona el fichero de bloqueo de su gestor.

    Lo usan dos caracteristicas: en flexibilidad cuenta para la instalabilidad,
    y en seguridad para la integridad.
    """
    return any(PurePosixPath(ruta).name in LOCKFILES for ruta in _archivos(repo_dir))


def recoger_paquetes(repo_dir: Path) -> list[Paquete]:
    """Todos los paquetes que se conocen, los de produccion primero."""
    archivos = _archivos(repo_dir)
    paquetes: list[Paquete] = []
    manifiestos = 0

    for ruta, path in archivos.items():
        if manifiestos >= MAX_MANIFIESTOS:
            break
        nombre = PurePosixPath(ruta).name
        lector = {
            "package.json": _de_package_json, "pyproject.toml": _de_pyproject, "Pipfile.lock": _de_pipfile_lock,
        }.get(nombre)
        if lector is None and _es_requirements(ruta):
            lector = _de_requirements
        if lector is None:
            continue
        manifiestos += 1
        paquetes.extend(lector(ruta, path, archivos))

    return _sin_repetir(paquetes)


# Declaran dependencias, pero en un formato que `recoger_paquetes` no lee.
_MANIFIESTOS_SIN_LECTOR = {
    "go.mod", "pom.xml", "build.gradle", "build.gradle.kts", "cargo.toml", "composer.json", "gemfile",
    "setup.py", "setup.cfg", "pipfile", "environment.yml", "environment.yaml", "build.sbt", "mix.exs",
    "pubspec.yaml", "package.swift", "packages.config", "directory.packages.props",
}
_PROYECTOS_SIN_LECTOR = (".csproj", ".fsproj", ".vbproj", ".gemspec")


def hay_manifiesto_sin_lector(repo_dir: Path) -> bool:
    """El proyecto si declara lo que usa: es QalitiRadar quien no lo entiende."""
    nombres = (PurePosixPath(ruta).name.lower() for ruta in _archivos(repo_dir))
    return any(n in _MANIFIESTOS_SIN_LECTOR or n.endswith(_PROYECTOS_SIN_LECTOR) for n in nombres)


def _sin_repetir(paquetes: list[Paquete]) -> list[Paquete]:
    """Uno por nombre y version. Si llega por varios caminos, manda el mas serio."""
    unicos: dict[tuple, Paquete] = {}
    for p in sorted(paquetes, key=lambda p: (p.dev, not p.directo)):
        unicos.setdefault((p.ecosystem, p.name.lower(), p.version), p)
    return list(unicos.values())


def _bloqueo(ruta: str, archivos: dict[str, Path], nombres: tuple[str, ...]) -> tuple[str, Path] | None:
    """El fichero de bloqueo mas cercano: en su carpeta o, en un monorepo, mas arriba."""
    for carpeta in PurePosixPath(ruta).parents:
        for nombre in nombres:
            candidata = (carpeta / nombre).as_posix()
            if candidata in archivos:
                return candidata, archivos[candidata]
    return None


def _json(path: Path, tope: int = MAX_BYTES_DE_BLOQUEO) -> dict:
    try:
        datos = json.loads(leer_texto(path, tope))
    except (ValueError, RecursionError):
        return {}
    return datos if isinstance(datos, dict) else {}


# -- JavaScript -------------------------------------------------------------


def _de_package_json(ruta: str, path: Path, archivos: dict[str, Path]) -> list[Paquete]:
    datos = _json(path)
    declarados: dict[str, tuple[str, bool]] = {}
    for seccion, dev in (("devDependencies", True), ("optionalDependencies", False), ("dependencies", False)):
        for nombre, rango in tabla(datos.get(seccion)).items():
            declarados[nombre] = (rango if isinstance(rango, str) else "", dev)
    if not declarados:
        return []

    instalados: dict[str, str] = {}
    paquetes: list[Paquete] = []
    bloqueo = _bloqueo(
        ruta, archivos, ("package-lock.json", "npm-shrinkwrap.json", "yarn.lock", "pnpm-lock.yaml", "bun.lock")
    )
    if bloqueo:
        ruta_bloqueo, path_bloqueo = bloqueo
        nombre = PurePosixPath(ruta_bloqueo).name
        if nombre.endswith(".json"):
            carpeta = PurePosixPath(ruta).parent.relative_to(PurePosixPath(ruta_bloqueo).parent).as_posix()
            instalados, indirectos = _npm(_json(path_bloqueo), "" if carpeta == "." else f"{carpeta}/")
            paquetes = [
                Paquete("npm", n, v, dev=dev, directo=False, archivo=ruta_bloqueo) for n, v, dev in indirectos
            ]
        else:
            texto = leer_texto(path_bloqueo, MAX_BYTES_DE_BLOQUEO)
            leer = {"yarn.lock": _yarn, "pnpm-lock.yaml": _pnpm, "bun.lock": _bun}[nombre]
            instalados = leer(texto, {n: rango for n, (rango, _) in declarados.items()})

    for nombre, (rango, dev) in declarados.items():
        if rango.startswith(("workspace:", "file:", "link:")):
            continue  # es otra carpeta del mismo proyecto
        version = instalados.get(nombre)
        if rango.startswith("npm:"):  # un alias: lo instalado es otro paquete
            nombre, _, rango = rango.removeprefix("npm:").rpartition("@")
        if nombre:
            version = version or _version_exacta_npm(rango)
            paquetes.append(Paquete("npm", nombre, version, dev=dev, archivo=ruta))

    # El bloqueo tambien lista los directos, y ahi no se distinguen.
    directos = {(p.name, p.version) for p in paquetes if p.directo}
    return [p for p in paquetes if p.directo or (p.name, p.version) not in directos]


def _version_exacta_npm(rango: str) -> str | None:
    """Solo si es exacta: `^1.2.3` puede resolver a cualquier 1.x, y preguntar
    por la 1.2.3 daria una respuesta enganosa."""
    limpio = rango.strip().removeprefix("=")
    return limpio if re.fullmatch(r"\d+\.\d+\.\d+(?:-[\w.]+)?", limpio) else None


def _npm(datos: dict, carpeta: str) -> tuple[dict[str, str], list[tuple[str, str, bool]]]:
    """Version de cada paquete al alcance de `carpeta`, y todos los instalados.

    npm es el unico que apunta en cada paquete si solo hace falta para
    desarrollar, tambien en los que traen otros.
    """
    instalados: dict[str, str] = {}
    todos: list[tuple[str, str, bool]] = []

    # Formato 2 y 3: una entrada por ruta de node_modules.
    for clave, entrada in tabla(datos.get("packages")).items():
        entrada = tabla(entrada)
        version = entrada.get("version")
        if "node_modules/" not in clave or entrada.get("link") or not isinstance(version, str):
            continue
        dentro_de, _, alias = clave.rpartition("node_modules/")
        nombre = entrada["name"] if isinstance(entrada.get("name"), str) else alias
        todos.append((nombre, version, bool(entrada.get("dev") or entrada.get("devOptional"))))
        if dentro_de == carpeta or (dentro_de == "" and alias not in instalados):
            instalados[alias] = version
    if todos:
        return instalados, todos

    # Formato 1 (npm 6): arbol anidado. Con pila y no con recursion, que el
    # archivo lo escribe un desconocido.
    pendientes = [(datos.get("dependencies"), True)]
    while pendientes:
        rama, raiz = pendientes.pop()
        for nombre, entrada in tabla(rama).items():
            entrada = tabla(entrada)
            version = entrada.get("version")
            if isinstance(version, str) and version[:1].isdigit():
                todos.append((nombre, version, bool(entrada.get("dev"))))
                if raiz:
                    instalados[nombre] = version
            pendientes.append((entrada.get("dependencies"), False))
    return instalados, todos


# Estos tres formatos son texto muy regular y se leen linea a linea: una
# expresion que abarcara varias tarda una eternidad con un archivo hecho a
# proposito, y el archivo lo escribe un desconocido.
MAX_CARACTERES_POR_LINEA = 2_000


def _lineas(texto: str) -> Iterator[str]:
    for linea in texto.splitlines():
        if linea.strip() and len(linea) <= MAX_CARACTERES_POR_LINEA:
            yield linea.rstrip()


_YARN_VERSION = re.compile(r'  version:? "?([0-9][^"\s]*)')


def _yarn(texto: str, rangos: dict[str, str]) -> dict[str, str]:
    """`"react@^18.0.0", react@18:` y debajo su version. Sirve para yarn 1 y 2+."""
    por_peticion: dict[tuple[str, str], str] = {}
    por_nombre: dict[str, set[str]] = defaultdict(set)
    peticiones: list[str] = []
    for linea in _lineas(texto):
        if linea[0] not in " #":
            peticiones = linea.removesuffix(":").replace('"', "").split(",")
            continue
        version = _YARN_VERSION.match(linea)
        if not version:
            continue
        for peticion in peticiones:
            peticion = peticion.strip()
            # `lodash@npm:^4`: yarn 2 antepone el protocolo.
            nombre, arroba, rango = peticion.partition("@npm:")
            if not arroba:
                nombre, arroba, rango = peticion.rpartition("@")
            if arroba and nombre:
                por_peticion[(nombre, rango)] = version.group(1)
                por_nombre[nombre].add(version.group(1))
        peticiones = []
    return _elegir(rangos, por_peticion, por_nombre)


_PNPM_CLAVE = re.compile(r"^ +'?((?:@[^/'\s]+/)?[^@:'\s/]+)'?:$")
_PNPM_VERSION = re.compile(r"^ +version: '?([0-9][^\s('_]*)")
_PNPM_PAQUETE = re.compile(r"^  '?/?((?:@[^/'\s]+/)?[^@/:'\s]+)[@/]([0-9][^:('_\s]*)")


def _pnpm(texto: str, rangos: dict[str, str]) -> dict[str, str]:
    """Sin interprete de YAML: basta con la clave y la version que lleva debajo."""
    directos: dict[str, set[str]] = defaultdict(set)
    todos: dict[str, set[str]] = defaultdict(set)
    clave = ""
    for linea in _lineas(texto):
        paquete = _PNPM_PAQUETE.match(linea)
        version = _PNPM_VERSION.match(linea)
        if paquete:
            todos[paquete.group(1)].add(paquete.group(2))
        elif version and clave:
            directos[clave].add(version.group(1))
        elif not linea.lstrip().startswith("specifier:"):
            nombre = _PNPM_CLAVE.match(linea)
            clave = nombre.group(1) if nombre else ""
    return {**_elegir(rangos, {}, todos), **_elegir(rangos, {}, directos)}


_BUN_PAQUETE = re.compile(r'^ +"([^"]+)": \["((?:@[^/"]+/)?[^@"]+)@([0-9][^"]*)"')


def _bun(texto: str, rangos: dict[str, str]) -> dict[str, str]:
    """JSON con comas de mas, que el interprete rechaza. Un paquete por linea;
    las claves con ruta ("padre/hijo") son copias anidadas."""
    instalados = {m.group(1): m.group(3) for m in map(_BUN_PAQUETE.match, _lineas(texto)) if m}
    return {nombre: instalados[nombre] for nombre in rangos if nombre in instalados}


def _elegir(
    rangos: dict[str, str], por_peticion: dict[tuple[str, str], str], por_nombre: dict[str, set[str]]
) -> dict[str, str]:
    """La version que corresponde a lo declarado; si hay varias y no se sabe cual, ninguna."""
    elegidas: dict[str, str] = {}
    for nombre, rango in rangos.items():
        if (nombre, rango) in por_peticion:
            elegidas[nombre] = por_peticion[(nombre, rango)]
        elif len(por_nombre.get(nombre, ())) == 1:
            elegidas[nombre] = next(iter(por_nombre[nombre]))
    return elegidas


# -- Python -----------------------------------------------------------------


def _es_requirements(ruta: str) -> bool:
    partes = PurePosixPath(ruta)
    if partes.suffix != ".txt":
        return False
    return "requirements" in partes.name.lower() or partes.parent.name.lower() == "requirements"


def _normalizado(nombre: str) -> str:
    """PEP 503: `Flask_SQLAlchemy` y `flask-sqlalchemy` son el mismo paquete."""
    return re.sub(r"[-_.]+", "-", nombre).lower()


def _de_requirements(ruta: str, path: Path, archivos: dict[str, Path]) -> list[Paquete]:
    dev = _REQUISITOS_DE_DESARROLLO.search(PurePosixPath(ruta).name) is not None
    leidos = [p for p in (_de_requisito(linea, dev=dev, archivo=ruta) for linea in _lineas(leer_texto(path))) if p]
    if dev or "/" in ruta or not declara_lo_que_instala(path.parent):
        return leidos
    # Lo que instala quien usa una libreria va en su `pyproject.toml` o su
    # `setup.py`; el `requirements.txt` es para quien la programa. Salvo lo que
    # el codigo usa: esa es la version con la que se prueba y se recomienda.
    # Que el paquete lo declare no lo cambia, o bastaria nombrarlo para esconderlo.
    usado = _importado(archivos)
    conocidos = {_modulo(p.name) for p in leidos + _declarados(archivos)}
    propios = {parte.lower() for ruta in archivos for parte in PurePosixPath(ruta).with_suffix("").parts}
    # Lo que se importa y no se llama como ningun paquete: `git` es de `gitpython`.
    sin_dueno = {
        m for m in usado - conocidos - propios - {m.lower() for m in sys.stdlib_module_names} if len(m) > 2
    }

    def se_usa(p: Paquete) -> bool:
        junto = _normalizado(p.name).replace("-", "")
        return _modulo(p.name) in usado | _SE_EJECUTAN or any(m.replace("_", "") in junto for m in sin_dueno)

    return [replace(p, dev=not se_usa(p)) for p in leidos]


def _declarados(archivos: dict[str, Path]) -> list[Paquete]:
    """Lo que el propio paquete dice que instala."""
    lista = _de_pyproject("pyproject.toml", archivos["pyproject.toml"], archivos) if "pyproject.toml" in archivos else []
    for nombre in ("setup.py", "setup.cfg"):
        if nombre in archivos:
            # Cada nombre va en su linea o entre comillas.
            trozos = re.split(r"[\n'\"]", _sin_comentarios(leer_texto(archivos[nombre])))
            lista += [p for p in (_de_requisito(t, dev=False, archivo=nombre) for t in trozos) if p]
    return lista


def _sin_comentarios(texto: str) -> str:
    return re.sub(r"#[^\n]*", "", texto)


# La linea entera: en la documentacion hay frases que empiezan por `from the`.
_IMPORTA = re.compile(
    r"^[ \t]*+(?:from[ \t]++(\w++)[\w.]*+[ \t]++import\b"
    r"|import[ \t]++(\w[\w.]*+(?:[ \t]++as[ \t]++\w++)?(?:[ \t]*+,[ \t]*+\w[\w.]*+(?:[ \t]++as[ \t]++\w++)?)*+)"
    r"[ \t]*+(?:[#;\\\\].*)?\r?$)",
    re.MULTILINE,
)
# Los que se instalan con un nombre y se importan con otro.
_MODULOS = {
    "pyyaml": "yaml", "pillow": "pil", "beautifulsoup4": "bs4", "scikit-learn": "sklearn", "pyjwt": "jwt",
    "python-jose": "jose", "pycryptodome": "crypto", "opencv-python": "cv2", "python-dateutil": "dateutil",
    "djangorestframework": "rest_framework", "psycopg2-binary": "psycopg2", "mysqlclient": "mysqldb",
    "python-multipart": "multipart", "protobuf": "google", "pymupdf": "fitz", "scikit-image": "skimage",
}


# Hacen falta para funcionar, pero el codigo no los importa: los servidores se
# lanzan a mano y los controladores los carga la biblioteca de la base de datos.
_SE_EJECUTAN = {
    "gunicorn", "uvicorn", "hypercorn", "daphne", "waitress", "uwsgi", "granian", "gevent", "eventlet", "celery",
    "psycopg", "psycopg2", "asyncpg", "mysqldb", "pymysql", "aiomysql", "aiosqlite", "whitenoise", "supervisor",
}


def _modulo(paquete: str) -> str:
    nombre = _normalizado(paquete)
    return _MODULOS.get(nombre, nombre.replace("-", "_"))


def _importado(archivos: dict[str, Path]) -> set[str]:
    """Los modulos que carga el codigo, sin contar las pruebas."""
    modulos: set[str] = set()
    for ruta, path in archivos.items():
        if path.suffix != ".py" or path.name in ("setup.py", "noxfile.py") or es_archivo_de_prueba(ruta):
            continue
        texto = leer_texto(path)
        for desde, lista in _IMPORTA.findall(texto):
            modulos.update([desde] if desde else (m.strip().split(".")[0].split(" ")[0] for m in lista.split(",")))
        if "_APPS" in texto or "MIDDLEWARE" in texto:
            modulos.update(_complementos_de_django(texto))
    return {m.lower() for m in modulos if m}


def _complementos_de_django(texto: str) -> set[str]:
    """Los que Django carga por su nombre, sin un `import`: `INSTALLED_APPS += ["allauth.account"]`."""
    nombrados: set[str] = set()
    for nodo in ast.walk(arbol_de_python(texto) or ast.Module([], [])):
        if isinstance(nodo, ast.Assign):
            listas, valores = nodo.targets, [nodo.value]
        elif isinstance(nodo, (ast.AnnAssign, ast.AugAssign)) and nodo.value:
            listas, valores = [nodo.target], [nodo.value]
        elif isinstance(nodo, ast.Call) and isinstance(nodo.func, ast.Attribute):  # .append(...)
            listas, valores = [nodo.func.value], nodo.args
        else:
            continue
        if any(getattr(lista, "id", "").endswith(("_APPS", "MIDDLEWARE")) for lista in listas):
            textos = (n.value for v in valores for n in ast.walk(v) if isinstance(n, ast.Constant))
            nombrados.update(t.split(".")[0] for t in textos if isinstance(t, str))
    return nombrados


def _de_requisito(linea: str, *, dev: bool, archivo: str) -> Paquete | None:
    """Convierte "flask>=3.0" o "uvicorn[standard]==0.30.1" en un paquete.

    No lo son las opciones (`-r otro.txt`, y los `--hash` de pip-compile, que
    van sangrados), los comentarios ni las rutas.
    """
    if len(linea) > MAX_CARACTERES_POR_LINEA:
        return None
    exacto = _REQUISITO_EXACTO.match(linea)
    if exacto:
        return Paquete("PyPI", exacto.group(1), exacto.group(2), dev=dev, archivo=archivo)
    nombre = _REQUISITO.match(linea)
    return Paquete("PyPI", nombre.group(1), None, dev=dev, archivo=archivo) if nombre else None


def _de_pyproject(ruta: str, path: Path, archivos: dict[str, Path]) -> list[Paquete]:
    """Lee las dependencias de `pyproject.toml`.

    Es el estandar de Python desde PEP 621 y lo usa practicamente todo lo
    moderno: Flask, FastAPI, Django. Sin esto, esos proyectos reportaban cero
    dependencias declaradas, se quedaban **sin analisis de vulnerabilidades** y
    encima perdian puntos por no declarar lo que si declaran.
    """
    datos = tabla_de_toml(leer_texto(path, MAX_BYTES_DE_BLOQUEO)) or {}
    paquetes: list[Paquete | None] = []

    def anadir(lineas, dev: bool) -> None:
        for linea in lineas if isinstance(lineas, list) else []:
            if isinstance(linea, str):
                paquetes.append(_de_requisito(linea, dev=dev, archivo=ruta))

    # PEP 621, y los grupos de desarrollo de PEP 735.
    proyecto = tabla(datos.get("project"))
    anadir(proyecto.get("dependencies"), dev=False)
    for grupo, lineas in tabla(proyecto.get("optional-dependencies")).items():
        anadir(lineas, dev=_REQUISITOS_DE_DESARROLLO.search(grupo) is not None)
    for lineas in tabla(datos.get("dependency-groups")).values():
        anadir(lineas, dev=True)

    # Poetry no sigue PEP 621: declara las suyas como tabla nombre -> version.
    poetry = tabla(tabla(datos.get("tool")).get("poetry"))
    tablas = [(poetry.get("dependencies"), False), (poetry.get("dev-dependencies"), True)]
    tablas += [(tabla(g).get("dependencies"), n != "main") for n, g in tabla(poetry.get("group")).items()]
    for dependencias, dev in tablas:
        for nombre, especificacion in tabla(dependencias).items():
            if nombre.lower() == "python":
                continue  # es el interprete, no un paquete instalable
            version = especificacion if isinstance(especificacion, str) else ""
            exacta = version[2:].strip() if version.startswith("==") else None
            paquetes.append(Paquete("PyPI", nombre, exacta, dev=dev, archivo=ruta))

    declarados = [p for p in paquetes if p]
    bloqueo = _bloqueo(ruta, archivos, ("poetry.lock", "uv.lock", "pdm.lock"))
    if not declarados or not bloqueo:
        return declarados

    ruta_bloqueo, path_bloqueo = bloqueo
    instalados: dict[str, str] = {}
    indirectos: list[Paquete] = []
    entradas = (tabla_de_toml(leer_texto(path_bloqueo, MAX_BYTES_DE_BLOQUEO)) or {}).get("package")
    for entrada in entradas if isinstance(entradas, list) else []:
        entrada = tabla(entrada)
        nombre, version = entrada.get("name"), entrada.get("version")
        if not isinstance(nombre, str) or not isinstance(version, str):
            continue
        instalados[_normalizado(nombre)] = version
        # Solo Poetry dice para que hace falta cada uno. De los demas no se
        # sabe, y no se da por produccion lo que puede ser una herramienta.
        grupos = entrada.get("groups") or ([entrada["category"]] if "category" in entrada else None)
        if isinstance(grupos, list):
            indirectos.append(
                Paquete("PyPI", nombre, version, dev="main" not in grupos, directo=False, archivo=ruta_bloqueo)
            )
    nombres = {_normalizado(p.name) for p in declarados}
    return [replace(p, version=instalados.get(_normalizado(p.name), p.version)) for p in declarados] + [
        p for p in indirectos if _normalizado(p.name) not in nombres
    ]


def _de_pipfile_lock(ruta: str, path: Path, archivos: dict[str, Path]) -> list[Paquete]:
    datos = _json(path)
    paquetes = []
    for seccion, dev in (("default", False), ("develop", True)):
        for nombre, entrada in tabla(datos.get(seccion)).items():
            version = tabla(entrada).get("version")
            exacta = version[2:] if isinstance(version, str) and version.startswith("==") else None
            paquetes.append(Paquete("PyPI", nombre, exacta, dev=dev, archivo=ruta))
    return paquetes
