"""Detecta la presencia y el tipo de tests. Nunca los ejecuta."""

from pathlib import Path

from app.analyzers.base import AnalyzerResult, FindingData, archivos_del_repositorio
from app.analyzers.repository.pruebas import comprueba_algo, prueba_dentro
from app.analyzers.repository.rutas import es_archivo_de_prueba, es_material_ficticio
from app.analyzers.repository.structure import EXTENSION_TO_LANGUAGE, IGNORED_DIRECTORIES

INTEGRATION_MARKERS = {"integration", "integracion"}
E2E_MARKERS = {"e2e", "cypress", "playwright"}
# Sin pantallas no hay recorrido de extremo a extremo que pedir.
EXTENSIONES_DE_INTERFAZ = {".html", ".jsx", ".tsx", ".vue", ".svelte", ".erb", ".twig", ".cshtml", ".ejs", ".hbs"}

# Umbral por debajo del cual la cobertura declarada es simbolica.
LOW_TEST_RATIO = 0.1


def _is_test_file(relative: Path) -> bool:
    """La misma regla que el resto: con una propia, los `_test.go` no contaban."""
    return es_archivo_de_prueba(relative.as_posix())


class TestsAnalyzer:
    name = "tests"

    def analyze(self, repo_dir: Path) -> AnalyzerResult:
        test_files: list[Path] = []
        source_files: list[Path] = []
        has_ui = False
        con_pruebas_dentro = 0
        sin_comprobar_nada = 0

        for path in archivos_del_repositorio(repo_dir):
            if not path.is_file():
                continue
            relative = path.relative_to(repo_dir)
            if any(part in IGNORED_DIRECTORIES for part in relative.parts):
                continue
            ficticio = es_material_ficticio(relative.as_posix())
            if path.suffix.lower() in EXTENSIONES_DE_INTERFAZ and not ficticio:
                has_ui = True
            if path.suffix.lower() not in EXTENSION_TO_LANGUAGE:
                continue
            if _is_test_file(relative):
                # Un archivo vacio o de apoyo no prueba nada.
                if comprueba_algo(path):
                    test_files.append(relative)
                else:
                    sin_comprobar_nada += 1
            elif not ficticio:
                # Los ejemplos y el manual no son codigo que haya que probar.
                source_files.append(relative)
                if path.suffix.lower() == ".rs" and prueba_dentro(path):
                    con_pruebas_dentro += 1

        lowered = [str(p).lower() for p in test_files]
        total_pruebas = len(test_files) + con_pruebas_dentro
        metrics = {
            "test_file_count": total_pruebas,
            "test_files_without_checks": sin_comprobar_nada,
            "source_file_count": len(source_files),
            "test_ratio": round(total_pruebas / len(source_files), 3) if source_files else 0.0,
            "has_integration_tests": any(m in path for path in lowered for m in INTEGRATION_MARKERS),
            "has_e2e_tests": any(m in path for path in lowered for m in E2E_MARKERS),
            "has_ui": has_ui,
        }

        findings: list[FindingData] = []
        if not total_pruebas:
            findings.append(
                FindingData(
                    type="test_coverage",
                    severity="high",
                    title="El proyecto no tiene tests",
                    description=(
                        "Hay archivos de test, pero ninguno comprueba nada, así que no detectan cuándo algo se rompe."
                        if sin_comprobar_nada
                        else "No se encontró ningún archivo de test, así que no hay forma automática de detectar regresiones."
                    ),
                    recommendation="Empieza por tests unitarios de la lógica de negocio más crítica.",
                )
            )
        elif metrics["test_ratio"] < LOW_TEST_RATIO:
            findings.append(
                FindingData(
                    type="test_coverage",
                    severity="medium",
                    title="Muy pocos tests para el tamaño del proyecto",
                    description=(
                        f"Hay {total_pruebas} archivos de test frente a {len(source_files)} de código "
                        f"(proporción {metrics['test_ratio']})."
                    ),
                    recommendation="Amplía la cobertura sobre los módulos que cambian con más frecuencia.",
                )
            )

        return AnalyzerResult(dimension="reliability", metrics=metrics, findings=findings)
