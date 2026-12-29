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

from app.analyzers.base import (
    AnalyzerResult,
    FindingData,
    archivos_del_repositorio,
    es_archivo_del_repositorio,
    leer_texto,
)
from app.analyzers.repository.paquetes import tiene_lockfile
from app.analyzers.repository.rutas import es_material_ficticio, es_parte_del_proyecto
from app.analyzers.repository.sin_dependencias import no_usa_dependencias
from app.analyzers.repository.tipo_de_proyecto import es_libreria, se_espera_lockfile, tiene_contenedor
from app.analyzers.repository.structure import IGNORED_DIRECTORIES

CODE_EXTENSIONS = {".py", ".js", ".jsx", ".ts", ".tsx", ".java", ".go", ".rb", ".php", ".cs", ".rs", ".kt"}
MAX_FILES_TO_READ = 1000

# Configuracion leida del entorno: senal de adaptabilidad.
_ENV_ACCESS = re.compile(r"(os\.environ|os\.getenv|process\.env|ENV\[|System\.getenv|os\.Getenv|os\.LookupEnv|getenv\(|env::var|GetEnvironmentVariable|\$_ENV\[)")
# Rutas absolutas de la maquina del autor: rompen la portabilidad.
_ABSOLUTE_PATH = re.compile(r"['\"](?:[A-Za-z]:\\\\?Users\\\\|/home/|/Users/)[^'\"]{3,}['\"]")

_VARIABLE = re.compile(r"^\s*(?:export\s+)?([A-Z][A-Z0-9_]*)\s*=", re.MULTILINE)
_PALABRA = re.compile(r"\w+")
PLANTILLAS_DE_ENTORNO = (".env.example", ".env.sample", ".env.template")
IAC_FILES = ("terraform", "ansible", "helm", "k8s", "kubernetes")


def _sin_pruebas_de_rust(texto: str) -> str:
    """Rust escribe las pruebas al final del archivo, y la documentacion en `///`."""
    codigo = texto.split("#[cfg(test)]", 1)[0]
    return "\n".join(linea for linea in codigo.splitlines() if not linea.lstrip().startswith("//"))


def _hay_plantilla_de_entorno(repo_dir: Path, codigo: list[str]) -> bool:
    """En la raiz o en una de las partes: con `backend/` y `frontend/` va dentro.

    Fuera de la raiz tiene que nombrar alguna variable que el codigo use. Una
    vacia, o la de otro programa, no explica como configurar este.
    """
    if any(es_archivo_del_repositorio(repo_dir / n, repo_dir) for n in PLANTILLAS_DE_ENTORNO):
        return True
    variables: set[str] = set()
    for path in archivos_del_repositorio(repo_dir):
        relativa = path.relative_to(repo_dir)
        if path.name in PLANTILLAS_DE_ENTORNO and path.is_file() and es_parte_del_proyecto(relativa.parent):
            variables.update(v.lower() for v in _VARIABLE.findall(leer_texto(path)))
    # Sin mayusculas: Pydantic declara `jwt_secret` y lee `JWT_SECRET`.
    return any(not variables.isdisjoint(_PALABRA.findall(texto.lower())) for texto in codigo) if variables else False


class PortabilityAnalyzer:
    name = "portability"

    def analyze(self, repo_dir: Path) -> AnalyzerResult:
        files_with_env_config = 0
        hardcoded_paths: list[str] = []
        code_files = 0
        codigo: list[str] = []

        for path in archivos_del_repositorio(repo_dir):
            if code_files >= MAX_FILES_TO_READ:
                break
            if not path.is_file() or path.suffix.lower() not in CODE_EXTENSIONS:
                continue
            relative = path.relative_to(repo_dir)
            if any(part in IGNORED_DIRECTORIES for part in relative.parts):
                continue
            if es_material_ficticio(relative.as_posix()):
                continue
            try:
                text = leer_texto(path)
            except OSError:
                continue
            code_files += 1
            codigo.append(text)

            if _ENV_ACCESS.search(text):
                files_with_env_config += 1
            if _ABSOLUTE_PATH.search(_sin_pruebas_de_rust(text) if path.suffix == ".rs" else text):
                hardcoded_paths.append(str(relative).replace("\\", "/"))

        has_container = tiene_contenedor(repo_dir)
        libreria = es_libreria(repo_dir)
        espera_lockfile = se_espera_lockfile(repo_dir)
        has_lockfile = tiene_lockfile(repo_dir)
        # Sin dependencias no hay versiones que bloquear: pedir un lockfile
        # seria pedir un archivo vacio.
        sin_dependencias = not has_lockfile and no_usa_dependencias(repo_dir)
        has_env_example = _hay_plantilla_de_entorno(repo_dir, codigo)
        has_iac = any((repo_dir / name).exists() for name in IAC_FILES)

        metrics = {
            "has_container_definition": has_container,
            "is_library": libreria,
            "lockfile_expected": espera_lockfile,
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
                    # Molesta a quien lo instala; no es un riesgo que tope la nota.
                    severity="medium",
                    title=f"Hay {len(hardcoded_paths)} rutas absolutas escritas en el código",
                    description=(
                        "El código contiene rutas del sistema de archivos de una máquina concreta. "
                        "En cualquier otro equipo o servidor esas rutas no existen y el proyecto falla."
                    ),
                    file_path=hardcoded_paths[0],
                    recommendation="Sustitúyelas por rutas relativas o valores de configuración.",
                )
            )
        if espera_lockfile and not has_lockfile and not sin_dependencias:
            findings.append(
                FindingData(
                    type="dependency",
                    severity="medium",
                    title="No hay fichero de bloqueo de dependencias",
                    description=(
                        "Sin lockfile, cada instalación puede traer versiones distintas de las "
                        "dependencias: el proyecto funciona en una máquina y falla en otra, y una "
                        "versión nueva con un fallo entra sin que nadie lo decida."
                    ),
                    recommendation="Genera y versiona el lockfile de tu gestor de paquetes.",
                )
            )
        if not has_container and not libreria:
            findings.append(
                FindingData(
                    type="cicd",
                    severity="low",
                    title="No hay definición de contenedor",
                    description=(
                        "Sin Dockerfile ni equivalente, poner el proyecto en marcha depende de "
                        "reproducir a mano el entorno de quien lo escribió."
                    ),
                    recommendation="Añade un Dockerfile que deje el entorno reproducible.",
                )
            )

        return AnalyzerResult(dimension="portability", metrics=metrics, findings=findings)
