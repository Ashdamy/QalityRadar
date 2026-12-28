"""Adecuacion funcional: completitud y pertinencia funcional.

Sub-caracteristicas de "Functional Suitability" en ISO/IEC 25010 observables
de forma estatica:

- Completitud funcional: cuanto queda declaradamente sin terminar (marcas
  TODO/FIXME, funciones sin implementar).
- Pertinencia funcional: el proyecto se presenta y se puede evaluar (ejemplos,
  documentacion de API, plantillas de incidencias, versionado).
"""

import ast
import re
from bisect import bisect_left
from collections.abc import Iterator
from pathlib import Path

from app.analyzers.base import AnalyzerResult, FindingData, arbol_de_python, archivos_del_repositorio, leer_texto
from app.analyzers.repository.rutas import es_material_ficticio
from app.analyzers.repository.structure import IGNORED_DIRECTORIES

CODE_EXTENSIONS = {".py", ".js", ".jsx", ".ts", ".tsx", ".java", ".go", ".rb", ".rs", ".php", ".cs", ".kt", ".swift",
                   ".c", ".cpp"}
MAX_FILES_TO_READ = 1500

_PENDING_MARKER = re.compile(r"\b(TODO|FIXME|HACK|XXX)\b")
_STUB = re.compile(
    r"throw new (Error\(\s*['\"`]not implemented|NotImplementedException|UnsupportedOperationException\(\s*\"not impl)"
    r"|\b(todo|unimplemented)!\(|panic\(\"not implemented",
    re.IGNORECASE,
)
_CLASE = re.compile(r"\b(abstract\s+)?class\s+(\w+)(?:[^{\n]{0,200}?\bextends\s+([\w.]+))?")
# Lo que puede empezar una cadena, un comentario o un bloque.
_ABRE = re.compile(r"\"\"\"|\'\'\'|[\"\'`#{}]|//|/\*")
# Lo de dentro de una cadena, sin su cierre. La de comillas simples o dobles no
# salta de linea.
_DENTRO = {
    '"': re.compile(r'(?:\\.|[^"\\\n])*'), "'": re.compile(r"(?:\\.|[^'\\\n])*"), "`": re.compile(r"(?:\\.|[^`\\])*"),
}

API_DOC_FILES = ("openapi.json", "openapi.yaml", "openapi.yml", "swagger.json", "swagger.yaml", "api.md")
EXAMPLE_DIRS = ("examples", "example", "samples", "demo", "demos")


def _solo_lanza_sin_implementar(funcion: ast.AST) -> bool:
    """El cuerpo entero es `raise NotImplementedError`, con o sin docstring."""
    cuerpo = [i for i in funcion.body if not (isinstance(i, ast.Expr) and isinstance(i.value, ast.Constant))]
    if len(cuerpo) != 1 or not isinstance(cuerpo[0], ast.Raise):
        return False
    lanza = cuerpo[0].exc.func if isinstance(cuerpo[0].exc, ast.Call) else cuerpo[0].exc
    return getattr(lanza, "id", "") == "NotImplementedError"


def _nombre(nodo: ast.AST) -> str:
    if isinstance(nodo, ast.Subscript):  # Base[T]
        nodo = nodo.value
    return getattr(nodo, "attr", getattr(nodo, "id", ""))


def _stubs_de_python(text: str) -> tuple[list[str | None], set[str]]:
    """Las funciones sin implementar, cada una con su clase, y las clases de las que se hereda."""
    arbol = arbol_de_python(text)
    if arbol is None:
        return [], set()
    stubs: list[str | None] = []
    bases: set[str] = set()

    # Sin recursion: una suma de 1.500 terminos agotaba la pila.
    pendientes: list[tuple[ast.AST, str | None]] = [(arbol, None)]
    while pendientes:
        nodo, clase = pendientes.pop()
        for hijo in ast.iter_child_nodes(nodo):
            if isinstance(hijo, ast.ClassDef):
                bases.update(_nombre(b) for b in hijo.bases)
                pendientes.append((hijo, hijo.name))
                continue
            if isinstance(hijo, (ast.FunctionDef, ast.AsyncFunctionDef)) and _solo_lanza_sin_implementar(hijo):
                if not any("abstract" in _nombre(d) or _nombre(d) == "overload" for d in hijo.decorator_list):
                    stubs.append(clase)
            pendientes.append((hijo, clase))
    return stubs, bases


def _trozos(text: str) -> Iterator[tuple[str, int, int]]:
    """Los comentarios y las llaves del codigo, saltando las cadenas.

    Un `//` dentro de una URL no es un comentario, y un TODO dentro de una
    cadena no es trabajo pendiente. Va hacia delante y nunca dos veces por el
    mismo sitio: con una sola expresion regular, un archivo lleno de comillas
    sin cerrar tardaba medio minuto.
    """
    fin = len(text)
    # Hasta donde se sabe ya que esa comilla no se cierra.
    sin_cierre: dict[str, int] = {}
    m = _ABRE.search(text)
    while m:
        que, desde = m[0], m.start()
        sigue = m.end()
        if que in "{}":
            yield que, desde, sigue
        elif que in ("#", "//"):
            sigue = text.find("\n", desde)
            sigue = fin if sigue == -1 else sigue
            yield "comentario", desde, sigue
        elif que in ('"""', "'''", "/*"):
            cierre = "*/" if que == "/*" else que
            donde = -1 if desde < sin_cierre.get(que, 0) else text.find(cierre, sigue)
            if donde != -1:
                sigue = donde + len(cierre)
                if que == "/*":
                    yield "comentario", desde, sigue
            else:
                sin_cierre[que] = fin
                # `"""` sin cerrar es una cadena vacia y una comilla suelta.
                sigue = desde + (1 if que == "/*" else 2)
        elif desde >= sin_cierre.get(que, 0):
            dentro = _DENTRO[que].match(text, sigue).end()
            if dentro < fin and text[dentro] == que:
                sigue = dentro + 1
            else:
                sin_cierre[que] = dentro
        m = _ABRE.search(text, sigue)


def _ambitos(text: str, clases: list[re.Match], trozos: list[tuple[str, int, int]]) -> list[tuple[re.Match, int]]:
    """Cada clase con su final. En un lenguaje sin llaves, el del archivo."""
    abiertas: list[int] = []
    cierres: dict[int, int] = {}
    for que, desde, hasta in trozos:
        if que == "{":
            abiertas.append(desde)
        elif que == "}" and abiertas:
            cierres[abiertas.pop()] = hasta
    # La primera llave o punto y coma tras el nombre: si es `{`, abre la clase.
    signos = [m.start() for m in re.finditer(r"[{};]", text)]
    ambitos = []
    for c in clases:
        i = bisect_left(signos, c.end())
        abre = signos[i] if i < len(signos) and text[signos[i]] == "{" else -1
        ambitos.append((c, cierres.get(abre, len(text))))
    return ambitos


def _stubs_de_otros(text: str) -> tuple[list[str | None], set[str]]:
    clases = list(_CLASE.finditer(text))
    bases = {c[3].split(".")[-1] for c in clases if c[3]}
    if _STUB.search(text) is None:
        return [], bases
    trozos = list(_trozos(text))
    ambitos = _ambitos(text, clases, trozos)
    comentarios = [(desde, hasta) for que, desde, hasta in trozos if que == "comentario"]
    stubs: list[str | None] = []
    dentro: list[tuple[re.Match, int]] = []
    c = a = 0
    for m in _STUB.finditer(text):
        while a < len(comentarios) and comentarios[a][1] <= m.start():
            a += 1
        if a < len(comentarios) and comentarios[a][0] <= m.start():
            continue
        # La clase mas interior que sigue abierta en este punto.
        while c < len(ambitos) and ambitos[c][0].start() < m.start():
            dentro.append(ambitos[c])
            c += 1
        while dentro and dentro[-1][1] <= m.start():
            dentro.pop()
        clase = dentro[-1][0] if dentro else None
        if clase is None or not clase[1]:  # en una clase abstracta es lo normal
            stubs.append(clase[2] if clase else None)
    return stubs, bases


def _pendientes(text: str, es_python: bool) -> int:
    comentarios = (text[desde:hasta] for que, desde, hasta in _trozos(text) if que == "comentario")
    # En Python `//` es una division.
    return sum(len(_PENDING_MARKER.findall(c)) for c in comentarios if not (es_python and c.startswith("/")))


class CompletenessAnalyzer:
    name = "completeness"

    def analyze(self, repo_dir: Path) -> AnalyzerResult:
        pending_markers = 0
        files_with_pending: list[str] = []
        stubs: list[str | None] = []
        heredadas: set[str] = set()
        code_files = 0

        for path in archivos_del_repositorio(repo_dir):
            if code_files >= MAX_FILES_TO_READ:
                break
            if not path.is_file() or path.suffix.lower() not in CODE_EXTENSIONS:
                continue
            relative = path.relative_to(repo_dir)
            if any(part in IGNORED_DIRECTORIES for part in relative.parts):
                continue
            # Lo que falta en una prueba, un ejemplo o el manual no le falta al
            # programa, y lo minificado es de terceros.
            if es_material_ficticio(relative.as_posix()) or ".min." in path.name.lower():
                continue
            try:
                text = leer_texto(path)
            except OSError:
                continue
            code_files += 1

            es_python = path.suffix.lower() == ".py"
            found = _pendientes(text, es_python)
            if found:
                pending_markers += found
                files_with_pending.append(str(relative).replace("\\", "/"))
            suyos, bases = _stubs_de_python(text) if es_python else _stubs_de_otros(text)
            stubs += suyos
            heredadas |= bases

        # Un metodo sin implementar en una clase de la que heredan otras es un
        # hueco a proposito: lo rellenan ellas.
        stub_count = sum(1 for clase in stubs if clase not in heredadas)

        has_api_docs = any((repo_dir / name).is_file() for name in API_DOC_FILES) or any(
            (repo_dir / "docs" / name).is_file() for name in API_DOC_FILES
        )
        has_examples = any((repo_dir / name).is_dir() for name in EXAMPLE_DIRS)
        has_issue_templates = (repo_dir / ".github" / "ISSUE_TEMPLATE").exists() or (
            repo_dir / ".github" / "ISSUE_TEMPLATE.md"
        ).is_file()
        has_pr_template = (repo_dir / ".github" / "PULL_REQUEST_TEMPLATE.md").is_file()

        markers_per_file = round(pending_markers / code_files, 2) if code_files else 0.0
        metrics = {
            "completeness_files_scanned": code_files,
            "pending_marker_count": pending_markers,
            "pending_markers_per_file": markers_per_file,
            "unimplemented_stub_count": stub_count,
            "has_api_docs": has_api_docs,
            "has_examples": has_examples,
            "has_issue_templates": has_issue_templates,
            "has_pr_template": has_pr_template,
        }

        findings: list[FindingData] = []
        if markers_per_file > 1.0 and pending_markers > 10:
            findings.append(
                FindingData(
                    type="documentation",
                    severity="medium",
                    title=f"Hay {pending_markers} marcas de trabajo pendiente",
                    description=(
                        f"Una media de {markers_per_file} marcas TODO/FIXME por archivo indica que "
                        "queda bastante funcionalidad declaradamente sin terminar."
                    ),
                    file_path=files_with_pending[0] if files_with_pending else None,
                    recommendation="Convierte las marcas en incidencias rastreables o resuélvelas.",
                )
            )
        if stub_count:
            findings.append(
                FindingData(
                    type="documentation",
                    severity="medium",
                    title=f"Hay {stub_count} funciones sin implementar",
                    description=(
                        "Se encontraron funciones que lanzan un error de 'no implementado'. Quien "
                        "use el proyecto se topará con fallos en funcionalidad que parece existir."
                    ),
                    recommendation="Impleméntalas o retíralas de la interfaz pública.",
                )
            )

        return AnalyzerResult(dimension="functional_suitability", metrics=metrics, findings=findings)
