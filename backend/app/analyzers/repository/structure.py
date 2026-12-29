"""Detecta lenguajes, mide el tamano del codigo e infiere la forma del proyecto.

Ademas de contar archivos, recoge senales reales de mantenibilidad: tamano de
los archivos, presencia de .gitignore, de un manifiesto de dependencias y de
configuracion de linter o formateador. Sin estas senales la dimension de
mantenibilidad no se puede puntuar de forma honesta.
"""

import json
from collections import Counter
from pathlib import Path

from app.analyzers.base import AnalyzerResult, FindingData, archivos_del_repositorio, es_archivo_del_repositorio, leer_texto

from app.analyzers.repository.pruebas import comprueba_algo, prueba_dentro
from app.analyzers.repository.rutas import es_archivo_de_prueba, es_material_ficticio, es_parte_del_proyecto

# Directorios que no son codigo del proyecto y distorsionarian el conteo.
IGNORED_DIRECTORIES = {
    ".git", "node_modules", ".venv", "venv", "__pycache__", "dist", "build",
    ".next", "out", "target", "vendor", ".mypy_cache", ".pytest_cache",
}

EXTENSION_TO_LANGUAGE = {
    ".py": "Python", ".js": "JavaScript", ".jsx": "JavaScript",
    ".ts": "TypeScript", ".tsx": "TypeScript", ".java": "Java",
    ".rb": "Ruby", ".go": "Go", ".rs": "Rust", ".php": "PHP",
    ".cs": "C#", ".c": "C", ".cpp": "C++", ".kt": "Kotlin", ".swift": "Swift",
}

FRONTEND_MARKERS = {"frontend", "client", "web", "ui"}
BACKEND_MARKERS = {"backend", "server", "api"}

DEPENDENCY_MANIFESTS = (
    "setup.py", "build.gradle.kts", "Package.swift",
    "package.json", "requirements.txt", "pyproject.toml", "Pipfile", "Gemfile",
    "go.mod", "Cargo.toml", "pom.xml", "build.gradle", "composer.json",
)

# Nombres exactos y prefijos de configuracion de linters/formateadores.
LINTER_CONFIG_NAMES = {
    ".eslintrc", ".eslintrc.json", ".eslintrc.js", "eslint.config.js",
    "eslint.config.mjs", ".prettierrc", ".prettierrc.json", "prettier.config.js",
    ".flake8", "setup.cfg", "tox.ini", ".pylintrc", "ruff.toml", ".ruff.toml",
    ".rubocop.yml", ".golangci.yml", ".golangci.yaml", ".editorconfig", ".eslintrc.yml", ".eslintrc.yaml",
    ".eslintrc.cjs", "eslint.config.cjs", "eslint.config.ts", "biome.json", "biome.jsonc", ".prettierrc.js",
    ".prettierrc.yml", ".prettierrc.yaml", ".oxlintrc.json", ".pre-commit-config.yaml", "phpstan.neon", "phpstan.neon.dist",
    ".php-cs-fixer.php", ".php-cs-fixer.dist.php", "phpcs.xml", "phpcs.xml.dist", "pint.json", "rustfmt.toml", ".rustfmt.toml",
    "clippy.toml", "checkstyle.xml", "detekt.yml", ".swiftlint.yml", ".clang-format", ".clang-tidy", ".standard.yml",
}

# Los que se configuran dentro del manifiesto en vez de en su propio archivo.
LINTERS_EN_EL_MANIFIESTO = ("eslint", "prettier", "standard", "xo", "biome", "@biomejs/biome", "oxlint", "jshint")

# Un archivo por encima de esto es dificil de mantener y de revisar.
LARGE_FILE_LINES = 1000
# A partir de aqui ya cuesta tenerlo entero en la cabeza.
LONG_FILE_LINES = 600
# Media por encima de la cual el codigo tiende a estar poco descompuesto.
HIGH_AVERAGE_FILE_LINES = 400


class StructureAnalyzer:
    name = "structure"

    def analyze(self, repo_dir: Path) -> AnalyzerResult:
        languages: Counter[str] = Counter()
        extensions: Counter[str] = Counter()
        total_files = 0
        top_level_dirs: set[str] = set()
        code_line_counts: list[int] = []
        test_files = 0
        largest_file: tuple[str, int] = ("", 0)
        max_depth = 0
        carpetas_de_codigo: list[Path] = []
        con_linter: set[Path] = set()
        con_manifiesto: set[Path] = set()

        for path in archivos_del_repositorio(repo_dir):
            relative = path.relative_to(repo_dir)
            if any(part in IGNORED_DIRECTORIES for part in relative.parts):
                continue
            if path.is_dir():
                if len(relative.parts) == 1:
                    top_level_dirs.add(relative.parts[0].lower())
                max_depth = max(max_depth, len(relative.parts))
                continue

            total_files += 1
            extensions[path.suffix.lower()] += 1
            if es_parte_del_proyecto(relative.parent):
                if path.name in DEPENDENCY_MANIFESTS:
                    con_manifiesto.add(relative.parent)
                if _configura_un_linter(path, repo_dir):
                    con_linter.add(relative.parent)
            language = EXTENSION_TO_LANGUAGE.get(path.suffix.lower())
            if language:
                languages[language] += 1
                posix = relative.as_posix()
                test_files += es_archivo_de_prueba(posix) and comprueba_algo(path)
                if es_material_ficticio(posix) or ".min." in path.name.lower():
                    # Es codigo, pero no el que hay que mantener.
                    continue
                if path.suffix.lower() == ".rs" and prueba_dentro(path):
                    test_files += 1
                lines = _count_lines(path)
                code_line_counts.append(lines)
                carpetas_de_codigo.append(relative.parent)
                if lines > largest_file[1]:
                    largest_file = (str(relative).replace("\\", "/"), lines)

        average_lines = round(sum(code_line_counts) / len(code_line_counts), 1) if code_line_counts else 0.0
        has_gitignore = (repo_dir / ".gitignore").is_file()
        has_manifest = _cubre_el_codigo(con_manifiesto, carpetas_de_codigo)
        has_linter_config = _cubre_el_codigo(con_linter, carpetas_de_codigo)

        metrics = {
            "total_files": total_files,
            "code_file_count": sum(languages.values()),
            "source_file_count_measured": len(code_line_counts),
            "languages": dict(languages),
            "extensions": dict(extensions),
            "primary_language": languages.most_common(1)[0][0] if languages else None,
            "project_shape": self._infer_shape(top_level_dirs),
            "average_file_lines": average_lines,
            "largest_file_lines": largest_file[1],
            "largest_file_path": largest_file[0] or None,
            "long_file_ratio": (
                round(sum(1 for n in code_line_counts if n > LONG_FILE_LINES) / len(code_line_counts), 3)
                if code_line_counts else 0.0
            ),
            # Para la capacidad de prueba, que es mantenibilidad: sin pruebas no
            # se puede cambiar nada con tranquilidad.
            "test_file_ratio": round(test_files / len(code_line_counts), 3) if code_line_counts else 0.0,
            "files_over_1000_lines": sum(1 for n in code_line_counts if n > LARGE_FILE_LINES),
            "max_directory_depth": max_depth,
            "top_level_directory_count": len(top_level_dirs),
            "has_gitignore": has_gitignore,
            "has_dependency_manifest": has_manifest,
            "has_linter_config": has_linter_config,
        }

        findings: list[FindingData] = []
        if total_files == 0:
            findings.append(
                FindingData(
                    type="structure",
                    severity="high",
                    title="Repositorio vacío",
                    description="No se encontró ningún archivo analizable en el repositorio.",
                    recommendation="Verifica que la rama analizada sea la correcta.",
                )
            )
        if not has_gitignore and total_files > 0:
            findings.append(
                FindingData(
                    type="structure",
                    severity="medium",
                    title="Falta .gitignore",
                    description=(
                        "Sin .gitignore es fácil acabar subiendo dependencias, artefactos de "
                        "compilación o archivos con credenciales al repositorio."
                    ),
                    recommendation="Agrega un .gitignore adecuado al lenguaje del proyecto.",
                )
            )
        if con_linter and not has_linter_config and len(code_line_counts) >= 5:
            donde = ", ".join(f"`{c.as_posix()}/`" for c in sorted(con_linter))
            findings.append(
                FindingData(
                    type="structure",
                    severity="low",
                    title="El linter o formateador no alcanza a la mitad del código",
                    description=(
                        f"Solo hay configuración en {donde}. El estilo del resto del código no está "
                        "verificado de forma automática."
                    ),
                    recommendation="Configura también un linter para las demás partes del proyecto.",
                )
            )
        elif not has_linter_config and len(code_line_counts) >= 5:
            findings.append(
                FindingData(
                    type="structure",
                    severity="low",
                    title="Sin configuración de linter o formateador",
                    description=(
                        "No se encontró configuración de linter ni de formateador, así que el "
                        "estilo del código no está verificado de forma automática."
                    ),
                    recommendation="Añade un linter (ESLint, Ruff, RuboCop...) y su configuración.",
                )
            )
        if largest_file[1] > LARGE_FILE_LINES:
            findings.append(
                FindingData(
                    type="structure",
                    severity="medium",
                    title="Hay archivos demasiado grandes",
                    description=(
                        f"El archivo más grande tiene {largest_file[1]} líneas. Los archivos muy "
                        "extensos son difíciles de entender, revisar y probar."
                    ),
                    file_path=largest_file[0],
                    recommendation="Divide el archivo en módulos con una responsabilidad clara cada uno.",
                )
            )
        if average_lines > HIGH_AVERAGE_FILE_LINES:
            findings.append(
                FindingData(
                    type="structure",
                    severity="medium",
                    title="Los archivos son grandes de media",
                    description=(
                        f"La media es de {average_lines} líneas por archivo, señal de que el código "
                        "está poco descompuesto."
                    ),
                    recommendation="Extrae responsabilidades a módulos más pequeños.",
                )
            )

        return AnalyzerResult(dimension="maintainability", metrics=metrics, findings=findings)

    def _infer_shape(self, top_level_dirs: set[str]) -> str:
        has_frontend = bool(top_level_dirs & FRONTEND_MARKERS)
        has_backend = bool(top_level_dirs & BACKEND_MARKERS)
        if has_frontend and has_backend:
            return "fullstack"
        if has_frontend:
            return "frontend"
        if has_backend:
            return "backend"
        return "unknown"


def _count_lines(path: Path) -> int:
    """Cuenta lineas sobre el texto ya acotado.

    Antes se recorria el archivo linea a linea, que acota la memoria salvo en
    el caso que importa: un archivo de 500 MB sin un solo salto de linea es
    una unica linea, y entraba entera en memoria.
    """
    return len(leer_texto(path).splitlines())


def _cubre_el_codigo(carpetas: set[Path], codigo: list[Path]) -> bool:
    """Si lo que hay en esas carpetas alcanza a la mitad del codigo o mas.

    Un proyecto con `backend/` y `frontend/` lo configura todo dentro de cada
    parte y no en la raiz. Pero que solo lo tenga una parte pequena no acredita
    al resto: un archivo cuenta si la configuracion esta en su carpeta o en una
    de las que lo contienen.
    """
    if Path(".") in carpetas:
        return True
    cubiertos = sum(1 for c in codigo if c in carpetas or not carpetas.isdisjoint(c.parents))
    return cubiertos > 0 and cubiertos * 2 >= len(codigo)


def _configura_un_linter(path: Path, repo_dir: Path) -> bool:
    if path.name in LINTER_CONFIG_NAMES:
        return True
    if path.name == "pyproject.toml":
        return _pyproject_declares_tooling(path, repo_dir)
    return path.name == "package.json" and _package_json_declares_linter(path, repo_dir)


def _package_json_declares_linter(ruta: Path, repo_dir: Path) -> bool:
    if not es_archivo_del_repositorio(ruta, repo_dir):
        return False
    try:
        paquete = json.loads(leer_texto(ruta))
    except (json.JSONDecodeError, RecursionError):
        return False
    if not isinstance(paquete, dict):
        return False
    desarrollo = paquete.get("devDependencies")
    return "eslintConfig" in paquete or any(
        n in (desarrollo if isinstance(desarrollo, dict) else {}) for n in LINTERS_EN_EL_MANIFIESTO
    )


def _pyproject_declares_tooling(pyproject: Path, repo_dir: Path) -> bool:
    """pyproject.toml suele contener la config de ruff/black en vez de un archivo aparte."""
    if not es_archivo_del_repositorio(pyproject, repo_dir):
        return False
    content = leer_texto(pyproject).lower()
    return any(tool in content for tool in ("[tool.ruff", "[tool.black", "[tool.flake8", "[tool.pylint"))
