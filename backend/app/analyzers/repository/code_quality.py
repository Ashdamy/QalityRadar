"""Calidad del codigo: analizabilidad, modularidad y modificabilidad.

Estas son sub-caracteristicas de mantenibilidad en ISO/IEC 25010. Se miden
leyendo el codigo, nunca ejecutandolo: Python se analiza con el modulo `ast`
de la libreria estandar (que parsea sin evaluar) y JavaScript/TypeScript con
heuristicas de texto, porque no hay parser de JS en el entorno.
"""

import ast
import hashlib
import re
from collections import Counter
from pathlib import Path

from app.analyzers.base import AnalyzerResult, FindingData, arbol_de_python, archivos_del_repositorio, leer_texto
from app.analyzers.repository.rutas import es_material_ficticio
from app.analyzers.repository.structure import EXTENSION_TO_LANGUAGE, IGNORED_DIRECTORIES

PYTHON_EXTENSIONS = {".py"}
JS_EXTENSIONS = {".js", ".jsx", ".ts", ".tsx"}
LENGUAJES_ANALIZABLES = {"Python", "JavaScript", "TypeScript"}
# De estos solo se cuentan comentarios y anidamiento, que se leen igual en todos.
OTROS_CON_LLAVES = {".java", ".go", ".rs", ".php", ".cs", ".c", ".cpp", ".kt", ".swift"}

# Por debajo de esta proporcion de codigo analizado, la nota de
# mantenibilidad habla de una parte pequena del proyecto y hay que decirlo.
COBERTURA_MINIMA = 0.70

# Una funcion mas larga que esto suele hacer demasiadas cosas a la vez.
LONG_FUNCTION_LINES = 60
# Por debajo de esta proporcion de comentarios el codigo es dificil de seguir.
LOW_COMMENT_RATIO = 0.03
# Anidamiento por encima del cual el flujo se vuelve dificil de razonar.
DEEP_NESTING = 5
# Contando llaves entran tambien la clase, la funcion y los objetos literales.
DEEP_NESTING_LLAVES = 8

# Se limita el numero de archivos leidos para que un monorepo enorme no
# dispare el tiempo de analisis; la muestra sigue siendo representativa.
MAX_FILES_TO_READ = 1500
MAX_SIN_LEER_NOMBRADOS = 50

_JS_FUNCTION = re.compile(r"\b(function\b|=>|\bclass\b)")
_JS_COMMENT = re.compile(r"^\s*(//|/\*|\*)")
_TS_TYPE_HINT = re.compile(r":\s*(string|number|boolean|void|Promise|[A-Z]\w+)")


_ANY = re.compile(r"(?::|\bas|<)\s*any\b|@ts-(?:ignore|nocheck)")


class CodeQualityAnalyzer:
    name = "code_quality"

    def analyze(self, repo_dir: Path) -> AnalyzerResult:
        function_lengths: list[int] = []
        long_functions: list[tuple[str, str, int]] = []
        max_nesting = 0
        deeply_nested: list[tuple[str, int]] = []
        comment_lines = 0
        code_lines = 0
        annotated_functions = 0
        total_functions = 0
        documented_functions = 0
        # No todo se puede medir en todos los lenguajes, y una proporcion solo
        # vale sobre lo que se midio.
        documentable_functions = 0
        annotatable_functions = 0
        nesting_files = 0
        content_hashes: dict[str, list[str]] = {}
        # Los de Python que su gramatica rechaza, con sus lineas de codigo.
        sin_leer: dict[str, int] = {}
        files_read = 0

        # Todo el codigo fuente por lenguaje, analizable o no: sin esto no hay
        # forma de saber cuanto del proyecto quedo sin mirar.
        por_lenguaje: Counter[str] = Counter()

        for path in archivos_del_repositorio(repo_dir):
            if not path.is_file():
                continue
            relative = path.relative_to(repo_dir)
            if any(part in IGNORED_DIRECTORIES for part in relative.parts):
                continue
            suffix = path.suffix.lower()
            lenguaje = EXTENSION_TO_LANGUAGE.get(suffix)
            if lenguaje:
                por_lenguaje[lenguaje] += 1
            # Las pruebas, los ejemplos y lo minificado no son el codigo que hay
            # que mantener: un archivo de pruebas de 3000 lineas no es un problema.
            if es_material_ficticio(relative.as_posix()) or ".min." in path.name.lower():
                continue
            if suffix not in PYTHON_EXTENSIONS | JS_EXTENSIONS | OTROS_CON_LLAVES:
                continue
            # Se sigue recorriendo para contar, pero no se lee mas alla del tope.
            if files_read >= MAX_FILES_TO_READ:
                continue

            text = _read(path)
            if not text.strip():
                continue
            files_read += suffix not in OTROS_CON_LLAVES
            nesting_files += 1
            display = str(relative).replace("\\", "/")

            # Duplicacion exacta: dos archivos con identico contenido.
            digest = hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()
            content_hashes.setdefault(digest, []).append(display)

            if suffix in PYTHON_EXTENSIONS:
                stats = _analyse_python(text, display)
                if not stats["readable"]:
                    sin_leer[display] = stats["code_lines"]
            else:
                stats = _analyse_javascript(text, display)
                if suffix in OTROS_CON_LLAVES:
                    stats["total_functions"] = stats["annotated_functions"] = 0
                elif suffix in (".ts", ".tsx"):
                    # En TypeScript todo tiene tipo, escrito o deducido, menos
                    # donde se renuncia a el con `any`.
                    total = stats["annotatable_functions"] = stats["total_functions"]
                    stats["annotated_functions"] = max(0, total - len(_ANY.findall(text)))
                else:
                    stats["annotated_functions"] = 0

            documentable_functions += stats["documentable_functions"]
            annotatable_functions += stats["annotatable_functions"]
            function_lengths.extend(stats["function_lengths"])
            long_functions.extend(stats["long_functions"])
            comment_lines += stats["comment_lines"]
            code_lines += stats["code_lines"]
            total_functions += stats["total_functions"]
            annotated_functions += stats["annotated_functions"]
            documented_functions += stats["documented_functions"]
            if stats["max_nesting"] > max_nesting:
                max_nesting = stats["max_nesting"]
            if stats["max_nesting"] > (DEEP_NESTING if suffix in PYTHON_EXTENSIONS else DEEP_NESTING_LLAVES):
                deeply_nested.append((display, stats["max_nesting"]))

        duplicated = {h: paths for h, paths in content_hashes.items() if len(paths) > 1}
        duplicated_files = sum(len(paths) - 1 for paths in duplicated.values())

        average_function_lines = (
            round(sum(function_lengths) / len(function_lengths), 1) if function_lengths else 0.0
        )
        comment_ratio = round(comment_lines / code_lines, 4) if code_lines else 0.0
        annotation_ratio = (
            round(annotated_functions / annotatable_functions, 3) if annotatable_functions else 0.0
        )
        documentation_ratio = (
            round(documented_functions / documentable_functions, 3) if documentable_functions else 0.0
        )

        metrics = {
            "analyzed_code_files": files_read,
            "total_functions": total_functions,
            "measured_function_count": len(function_lengths),
            "documentable_function_count": documentable_functions,
            "annotatable_function_count": annotatable_functions,
            "code_line_count": code_lines,
            "average_function_lines": average_function_lines,
            "long_function_count": len(long_functions),
            "max_nesting_depth": max_nesting,
            "deeply_nested_file_count": len(deeply_nested),
            "deep_nesting_ratio": round(len(deeply_nested) / nesting_files, 3) if nesting_files else 0.0,
            "comment_ratio": comment_ratio,
            "type_annotation_ratio": annotation_ratio,
            "function_documentation_ratio": documentation_ratio,
            "duplicated_file_count": duplicated_files,
        }

        findings: list[FindingData] = []

        total_fuente = sum(por_lenguaje.values())
        if total_fuente:
            analizables = sum(n for lang, n in por_lenguaje.items() if lang in LENGUAJES_ANALIZABLES)
            fuera = {lang: n for lang, n in por_lenguaje.most_common() if lang not in LENGUAJES_ANALIZABLES}
            cobertura = round(analizables / total_fuente, 3)
            # Una sola clave: scoring_service la excluye del recuento de
            # evidencia, porque dice cuanto se miro, no como es el codigo.
            metrics["language_coverage"] = {
                "ratio": cobertura,
                "unanalyzed": fuera,
                # En un repositorio enorme solo se lee una muestra.
                "read": round(min(1.0, MAX_FILES_TO_READ / analizables), 3) if analizables else 1.0,
            }
            if sin_leer:
                # Con sintaxis de otra version de Python o mal escritos: de sus
                # funciones y sus errores no se sabe nada, y callarlo subia la nota.
                metrics["language_coverage"]["unreadable"] = {
                    "count": len(sin_leer),
                    "files": sorted(sin_leer, key=sin_leer.get, reverse=True)[:MAX_SIN_LEER_NOMBRADOS],
                    "share": round(sum(sin_leer.values()) / code_lines, 3) if code_lines else 0.0,
                }
            if cobertura < COBERTURA_MINIMA:
                lista = ", ".join(f"{lang} ({n} archivos)" for lang, n in fuera.items())
                findings.append(
                    FindingData(
                        type="structure",
                        severity="info",
                        title="Cobertura parcial de lenguajes",
                        description=(
                            f"La calidad del código (funciones, comentarios, anidamiento, tipos) "
                            f"solo se pudo analizar en el {cobertura:.0%} de los archivos de código "
                            f"fuente: el analizador entiende Python, JavaScript y TypeScript. "
                            f"Quedaron fuera: {lista}. La nota de mantenibilidad habla sobre todo "
                            "de la parte analizada."
                        ),
                        recommendation=(
                            "Toma la nota de mantenibilidad con cautela: no refleja el código en "
                            "esos lenguajes. La confianza del análisis ya se ha rebajado por ello."
                        ),
                    )
                )
        if long_functions:
            worst = max(long_functions, key=lambda item: item[2])
            findings.append(
                FindingData(
                    type="structure",
                    severity="medium" if len(long_functions) > 3 else "low",
                    title=f"Hay {len(long_functions)} funciones demasiado largas",
                    description=(
                        f"La más larga es `{worst[1]}` con {worst[2]} líneas. Las funciones muy "
                        "extensas concentran varias responsabilidades y son difíciles de probar."
                    ),
                    file_path=worst[0],
                    recommendation="Extrae bloques con sentido propio a funciones más pequeñas.",
                )
            )
        if deeply_nested:
            worst_nest = max(deeply_nested, key=lambda item: item[1])
            findings.append(
                FindingData(
                    type="structure",
                    severity="medium",
                    title="Código con anidamiento muy profundo",
                    description=(
                        f"Se alcanzan {worst_nest[1]} niveles de anidamiento. Cada nivel adicional "
                        "multiplica los caminos posibles y dificulta razonar sobre el código."
                    ),
                    file_path=worst_nest[0],
                    recommendation="Usa retornos tempranos o extrae la lógica interna a funciones.",
                )
            )
        if code_lines > 200 and comment_ratio < LOW_COMMENT_RATIO:
            findings.append(
                FindingData(
                    type="structure",
                    severity="low",
                    title="Código con muy pocos comentarios",
                    description=(
                        f"Solo el {comment_ratio:.1%} de las líneas son comentarios. Las decisiones "
                        "no evidentes quedan sin explicar para quien mantenga el código."
                    ),
                    recommendation="Documenta el porque de las decisiones no obvias.",
                )
            )
        if duplicated_files:
            ejemplo = next(iter(duplicated.values()))
            findings.append(
                FindingData(
                    type="structure",
                    severity="medium",
                    title=f"Hay {duplicated_files} archivos duplicados",
                    description=(
                        "Se encontraron archivos con contenido idéntico. Un cambio en uno se olvida "
                        "fácilmente en el otro, y las correcciones se aplican a medias."
                    ),
                    file_path=ejemplo[0],
                    recommendation="Extrae el contenido común a un único módulo compartido.",
                )
            )

        return AnalyzerResult(dimension="maintainability", metrics=metrics, findings=findings)


def _read(path: Path) -> str:
    return leer_texto(path)


def _analyse_python(text: str, display: str) -> dict:
    stats = _empty_stats()
    lines = text.splitlines()
    stats["comment_lines"] = sum(1 for line in lines if line.strip().startswith("#"))
    stats["code_lines"] = sum(1 for line in lines if line.strip())

    tree = arbol_de_python(text)
    stats["readable"] = tree is not None
    if tree is None:
        return stats

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            stats["total_functions"] += 1
            length = (node.end_lineno or node.lineno) - node.lineno + 1
            stats["function_lengths"].append(length)
            if length > LONG_FUNCTION_LINES:
                stats["long_functions"].append((display, node.name, length))
            if node.returns is not None or any(a.annotation for a in node.args.args):
                stats["annotated_functions"] += 1
            stats["annotatable_functions"] += 1
            documentacion = ast.get_docstring(node, clean=False)
            # Lo privado y lo de tres lineas se explica con su nombre.
            if not node.name.startswith("_") and length > 5:
                stats["documentable_functions"] += 1
                stats["documented_functions"] += documentacion is not None
            stats["comment_lines"] += len((documentacion or "").splitlines())
        elif isinstance(node, (ast.ClassDef, ast.Module)):
            stats["comment_lines"] += len((ast.get_docstring(node, clean=False) or "").splitlines())

    stats["max_nesting"] = _python_nesting(tree)
    return stats


def _python_nesting(tree: ast.AST) -> int:
    nesting_nodes = (ast.If, ast.For, ast.While, ast.With, ast.Try, ast.AsyncFor, ast.AsyncWith)

    # Sin recursion: una suma de 1.500 terminos agotaba la pila.
    mas_hondo, pendientes = 0, [(tree, 0)]
    while pendientes:
        nodo, nivel = pendientes.pop()
        mas_hondo = max(mas_hondo, nivel)
        pendientes += [(h, nivel + isinstance(h, nesting_nodes)) for h in ast.iter_child_nodes(nodo)]
    return mas_hondo


def _analyse_javascript(text: str, display: str) -> dict:
    """Heuristica de texto: no hay parser de JS disponible en el entorno."""
    stats = _empty_stats()
    lines = text.splitlines()
    stats["comment_lines"] = sum(1 for line in lines if _JS_COMMENT.match(line))
    stats["code_lines"] = sum(1 for line in lines if line.strip())
    stats["total_functions"] = sum(1 for line in lines if _JS_FUNCTION.search(line))
    stats["annotated_functions"] = sum(1 for line in lines if _TS_TYPE_HINT.search(line))
    # Se acota para que la proporcion nunca supere 1 pese a ser una heuristica.
    stats["annotated_functions"] = min(stats["annotated_functions"], stats["total_functions"])

    depth = 0
    max_depth = 0
    for line in lines:
        stripped = line.strip()
        if _JS_COMMENT.match(stripped):
            continue
        depth += stripped.count("{") - stripped.count("}")
        max_depth = max(max_depth, depth)
    stats["max_nesting"] = max(0, max_depth)
    return stats


def _empty_stats() -> dict:
    return {
        "function_lengths": [],
        "long_functions": [],
        "comment_lines": 0,
        "code_lines": 0,
        "total_functions": 0,
        "annotated_functions": 0,
        "documented_functions": 0,
        "documentable_functions": 0,
        "annotatable_functions": 0,
        "max_nesting": 0,
    }
