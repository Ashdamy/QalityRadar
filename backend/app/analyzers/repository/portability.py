"""Flexibilidad (ISO 25010:2023; antes portabilidad): adaptabilidad e instalabilidad.

Sub-caracteristicas de "Portability" en ISO/IEC 25010:

- Adaptabilidad: el proyecto se adapta a otro entorno sin tocar el codigo
  (configuracion por variables de entorno, sin rutas absolutas del autor).
- Instalabilidad: se puede poner en marcha en otra maquina (contenedor,
  fichero de dependencias con versiones fijadas, instrucciones).
- Reemplazabilidad: usa interfaces estandar en vez de acoplarse a un unico
  proveedor.
"""

import re
from pathlib import Path

from app.analyzers.base import AnalyzerResult, FindingData, archivos_del_repositorio, leer_texto
from app.analyzers.repository.sin_dependencias import no_usa_dependencias
from app.analyzers.repository.structure import IGNORED_DIRECTORIES

CODE_EXTENSIONS = {".py", ".js", ".jsx", ".ts", ".tsx", ".java", ".go", ".rb"}
MAX_FILES_TO_READ = 1000

# Configuracion leida del entorno: senal de adaptabilidad.
_ENV_ACCESS = re.compile(r"(os\.environ|os\.getenv|process\.env|ENV\[|System\.getenv)")
# Rutas absolutas de la maquina del autor: rompen la portabilidad.
_ABSOLUTE_PATH = re.compile(r"['\"](?:[A-Za-z]:\\\\?Users\\\\|/home/|/Users/)[^'\"]{3,}['\"]")

LOCKFILES = (
    "package-lock.json", "yarn.lock", "pnpm-lock.yaml", "poetry.lock",
    "Pipfile.lock", "Gemfile.lock", "go.sum", "Cargo.lock", "composer.lock",
)
CONTAINER_FILES = ("Dockerfile", "docker-compose.yml", "docker-compose.yaml", "Containerfile")
IAC_FILES = ("terraform", "ansible", "helm", "k8s", "kubernetes", ".github/workflows")


def tiene_lockfile(repo_dir: Path) -> bool:
    """True si el repositorio versiona el fichero de bloqueo de su gestor.

    Lo usan dos caracteristicas: aqui cuenta para la instalabilidad, y en
    seguridad para la integridad (ver `dependencies.py`).
    """
    return any((repo_dir / name).is_file() for name in LOCKFILES)


class PortabilityAnalyzer:
    name = "portability"

    def analyze(self, repo_dir: Path) -> AnalyzerResult:
        files_with_env_config = 0
        hardcoded_paths: list[str] = []
        code_files = 0

        for path in archivos_del_repositorio(repo_dir):
            if code_files >= MAX_FILES_TO_READ:
                break
            if not path.is_file() or path.suffix.lower() not in CODE_EXTENSIONS:
                continue
            relative = path.relative_to(repo_dir)
            if any(part in IGNORED_DIRECTORIES for part in relative.parts):
                continue
            try:
                text = leer_texto(path)
            except OSError:
                continue
            code_files += 1

            if _ENV_ACCESS.search(text):
                files_with_env_config += 1
            if _ABSOLUTE_PATH.search(text):
                hardcoded_paths.append(str(relative).replace("\\", "/"))

        has_container = any((repo_dir / name).is_file() for name in CONTAINER_FILES)
        has_lockfile = tiene_lockfile(repo_dir)
        # Sin dependencias no hay versiones que bloquear: pedir un lockfile
        # seria pedir un archivo vacio.
        sin_dependencias = not has_lockfile and no_usa_dependencias(repo_dir)
        has_env_example = any(
            (repo_dir / name).is_file() for name in (".env.example", ".env.sample", ".env.template")
        )
        has_iac = any((repo_dir / name).exists() for name in IAC_FILES)

        metrics = {
            "has_container_definition": has_container,
            "has_dependency_lockfile": has_lockfile,
            "has_no_dependencies": sin_dependencias,
            "has_env_example": has_env_example,
            "has_infrastructure_as_code": has_iac,
            "uses_environment_config": files_with_env_config > 0,
            "hardcoded_absolute_path_count": len(hardcoded_paths),
        }

        findings: list[FindingData] = []
        if hardcoded_paths:
            findings.append(
                FindingData(
                    type="cicd",
                    severity="high",
                    title=f"Hay {len(hardcoded_paths)} rutas absolutas escritas en el codigo",
                    description=(
                        "El codigo contiene rutas del sistema de archivos de una maquina concreta. "
                        "En cualquier otro equipo o servidor esas rutas no existen y el proyecto falla."
                    ),
                    file_path=hardcoded_paths[0],
                    recommendation="Sustituyelas por rutas relativas o valores de configuracion.",
                )
            )
        if not has_lockfile and not sin_dependencias:
            findings.append(
                FindingData(
                    type="dependency",
                    severity="medium",
                    title="No hay fichero de bloqueo de dependencias",
                    description=(
                        "Sin lockfile, cada instalacion puede traer versiones distintas de las "
                        "dependencias: el proyecto funciona en una maquina y falla en otra, y una "
                        "version nueva con un fallo entra sin que nadie lo decida."
                    ),
                    recommendation="Genera y versiona el lockfile de tu gestor de paquetes.",
                )
            )
        if not has_container:
            findings.append(
                FindingData(
                    type="cicd",
                    severity="low",
                    title="No hay definicion de contenedor",
                    description=(
                        "Sin Dockerfile ni equivalente, poner el proyecto en marcha depende de "
                        "reproducir a mano el entorno de quien lo escribio."
                    ),
                    recommendation="Anade un Dockerfile que deje el entorno reproducible.",
                )
            )

        return AnalyzerResult(dimension="portability", metrics=metrics, findings=findings)
