"""Que clase de archivo es, a juzgar por su ruta.

Lo comparten las dos comprobaciones de credenciales, la propia y la de
Gitleaks: cada una tenia su lista, y un `auth.test.ts` junto al codigo se
libraba de las dos y limitaba la nota a 40.
"""

import re
from pathlib import PurePath

# Rutas donde una credencial es casi siempre material de prueba, no un secreto
# real: proyectos serios incluyen certificados y claves ficticias para probar
# TLS o firmas. Marcarlas como criticas hunde la nota de un proyecto correcto
# y erosiona la confianza en la herramienta.
DIRECTORIOS_DE_PRUEBA = {
    "test", "tests", "__tests__", "spec", "specs", "e2e", "cypress",
    "fixture", "fixtures", "testdata", "test-data", "mocks", "__mocks__",
}
DIRECTORIOS_DE_EJEMPLO = {"example", "examples", "sample", "samples", "benchmark", "benchmarks"}

# Las pruebas tambien viven junto al codigo que prueban, y entonces solo las
# delata el nombre: auth.test.ts, auth_test.go, test_auth.py, AuthTest.java.
_NOMBRE_DE_PRUEBA = re.compile(
    r"^test_|^conftest\.py$|[._](test|spec)\.\w+$|\.(cy|stories|mock|fixture)\.\w+$", re.IGNORECASE
)
# Con mayuscula obligatoria: `latest.php` no es una prueba.
_CLASE_DE_PRUEBA = re.compile(r"[a-z0-9](Test|Tests|TestCase|Spec)\.(java|kt|cs|php|swift|groovy|scala)$")

# La documentacion es el otro sitio donde una credencial casi nunca es real:
# los tutoriales ENSENAN a configurar claves, asi que las escriben. Flask
# recibia cinco criticos por los ejemplos de SECRET_KEY de su propio manual, y
# como un critico limita la nota a 40, ese era su resultado final. Medir eso
# como una fuga es sencillamente falso.
DIRECTORIOS_DE_DOCUMENTACION = {
    "docs", "doc", "documentation", "website", "site", "guide", "guides", "tutorial", "tutorials",
}
NOMBRES_DE_DOCUMENTACION = ("changelog", "readme", "contributing")
EXTENSIONES_DE_DOCUMENTACION = (".md", ".rst", ".txt", ".adoc", ".mdx", ".ipynb")


def _partes(ruta: str) -> tuple[list[str], str]:
    """Los directorios en minuscula, y el nombre del archivo tal cual."""
    *directorios, nombre = ruta.replace("\\", "/").split("/")
    return [d.lower() for d in directorios], nombre


def es_archivo_de_prueba(ruta: str) -> bool:
    """Codigo o datos que existen para probar, no para ejecutarse en produccion."""
    directorios, nombre = _partes(ruta)
    return (
        # `Tienda.Tests/` es la carpeta de pruebas en C#.
        any(d in DIRECTORIOS_DE_PRUEBA or d.endswith((".tests", ".test")) for d in directorios)
        or _NOMBRE_DE_PRUEBA.search(nombre) is not None
        or _CLASE_DE_PRUEBA.search(nombre) is not None
    )


def es_material_ficticio(ruta: str | None, salvo: frozenset[str] = frozenset()) -> bool:
    """Rutas donde una credencial es casi siempre ficticia: pruebas, ejemplos o manual.

    Se comparan directorios enteros y no trozos de texto: `latest/config.py`
    contiene "test/" y no es una prueba. `salvo` son carpetas que quien llama
    no quiere dar por ficticias.
    """
    if not ruta:
        return False
    if es_archivo_de_prueba(ruta):
        return True
    directorios, nombre = _partes(ruta)
    nombre = nombre.lower()
    if "src" in directorios:
        # Dentro del codigo, `samples` o `site` son paquetes del programa:
        # src/main/java/org/springframework/samples/petclinic.
        directorios = directorios[: directorios.index("src")]
    return (
        any(d in (DIRECTORIOS_DE_EJEMPLO | DIRECTORIOS_DE_DOCUMENTACION) - salvo for d in directorios)
        or nombre.startswith(NOMBRES_DE_DOCUMENTACION)
        or nombre.endswith(EXTENSIONES_DE_DOCUMENTACION)
    )


# Donde se deja lo que se copia de otros. `lib` y `libs` no estan: ahi hay
# proyectos que guardan su propio codigo.
_CARPETAS_DE_COPIAS = {
    "vendor", "vendors", "third_party", "third-party", "thirdparty", "external", "externals", "static", "assets",
    "public", "bower_components", "node_modules", "site-packages",
}


def es_parte_del_proyecto(carpeta: PurePath) -> bool:
    """La raiz, o una de las partes en que se divide: `backend/`, `apps/web/`.

    Lo que esta mas adentro, o en una carpeta de copias, suele ser una libreria
    ajena con su propia configuracion, que no dice nada de este proyecto.
    """
    partes = [p.lower() for p in carpeta.parts]
    if len(partes) > 2 or _CARPETAS_DE_COPIAS.intersection(partes):
        return False
    return not es_material_ficticio((carpeta / "x").as_posix())
