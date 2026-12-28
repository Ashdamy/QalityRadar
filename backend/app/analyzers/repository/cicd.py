"""CI/CD: automatizacion de la integracion y el despliegue.

Aporta a portabilidad (instalabilidad reproducible) y es senal indirecta de
fiabilidad: un proyecto que ejecuta sus pruebas en cada cambio detecta las
regresiones antes de que lleguen a produccion.

Se leen los ficheros de configuracion; nunca se ejecutan.
"""

import re
from pathlib import Path

from app.analyzers.base import AnalyzerResult, FindingData, archivos_del_repositorio, esta_dentro, leer_texto

# Rutas donde vive la configuracion de los sistemas de CI mas usados.
CI_LOCATIONS = {
    "GitHub Actions": (".github/workflows",),
    "GitLab CI": (".gitlab-ci.yml",),
    "CircleCI": (".circleci/config.yml",),
    "Travis CI": (".travis.yml",),
    "Jenkins": ("Jenkinsfile",),
    "Azure Pipelines": ("azure-pipelines.yml",),
    "Drone": (".drone.yml",),
    "Bitbucket Pipelines": ("bitbucket-pipelines.yml",),
}

# Indicios de que el pipeline ejecuta pruebas y no solo compila o despliega.
_EJECUTA_PRUEBAS = re.compile(
    r"\b(pytest|jest|vitest|rspec|phpunit|pest|tox|nox|unittest|ctest)\b"
    # `npm run test-ci`, `pnpm test:unit`, `npm t`
    r"|\b(npm|yarn|pnpm|bun|deno|composer|uv|poetry|hatch|rake|task|just)( run)? (ci-)?(test|t\b)"
    r"|\b(go|cargo|dotnet|swift|mix|flutter) (\S+ )?test"
    r"|\bmake \S{0,200}(test|check|ci)\b"
    r"|\b(mvn|mvnw|gradle|gradlew)\b[^\n]{0,500}\b(test|check|verify|build|install|package)\b"
    r"|\bscripts?/\S{0,200}test"
)
# Compila saltandose las pruebas a proposito.
_SIN_PRUEBAS = re.compile(r"^.*(?:-dskiptests(?!=false)|-dmaven\.test\.skip(?!=false)|\s-x\s+\S*test).*$", re.MULTILINE)
# La misma prueba en varias versiones o sistemas.
_MATRIZ = re.compile(r"^[ \t]*(matrix|parallel)[ \t]*:", re.MULTILINE)
LINT_KEYWORDS = ("lint", "eslint", "ruff", "flake8", "rubocop", "golangci", "prettier", "black")
DEPLOY_KEYWORDS = ("deploy", "publish", "release", "docker push", "vercel", "netlify",
                   "kubectl", "helm", "terraform apply")


class CicdAnalyzer:
    name = "cicd"

    def analyze(self, repo_dir: Path) -> AnalyzerResult:
        detected: list[str] = []
        config_texts: list[str] = []

        for system, locations in CI_LOCATIONS.items():
            for location in locations:
                target = repo_dir / location
                if target.is_symlink() or not esta_dentro(target, repo_dir):
                    # Un `.github` enlazado sacaria la lectura fuera del clon.
                    continue
                if target.is_dir():
                    archivos = [
                        p
                        for p in archivos_del_repositorio(target)
                        if p.suffix.lower() in {".yml", ".yaml"}
                    ]
                    if archivos:
                        detected.append(system)
                        config_texts.extend(_read(p) for p in archivos)
                elif target.is_file():
                    detected.append(system)
                    config_texts.append(_read(target))

        # Lo comentado no se ejecuta.
        blob = re.sub(r"(^|\s)#[^\n]*", r"\1", "\n".join(config_texts).lower())
        runs_tests = _EJECUTA_PRUEBAS.search(_SIN_PRUEBAS.sub("", blob)) is not None
        runs_lint = any(k in blob for k in LINT_KEYWORDS)
        has_deploy = any(k in blob for k in DEPLOY_KEYWORDS)

        metrics = {
            "has_ci": bool(detected),
            "ci_systems": sorted(set(detected)),
            "ci_config_file_count": len(config_texts),
            "ci_runs_tests": runs_tests,
            "ci_runs_lint": runs_lint,
            "ci_has_deploy_stage": has_deploy,
            "ci_has_matrix": runs_tests and _MATRIZ.search(blob) is not None,
        }

        findings: list[FindingData] = []
        if not detected:
            findings.append(
                FindingData(
                    type="cicd",
                    severity="medium",
                    title="No hay integración continua configurada",
                    description=(
                        "No se encontró configuración de CI. Nada comprueba automáticamente los "
                        "cambios antes de que se integren, así que una regresión solo se detecta "
                        "cuando alguien la sufre."
                    ),
                    recommendation="Añade un flujo de CI que al menos ejecute las pruebas en cada cambio.",
                )
            )
        elif not runs_tests:
            findings.append(
                FindingData(
                    type="cicd",
                    severity="medium",
                    title="La integración continua no ejecuta pruebas",
                    description=(
                        f"Se detectó {', '.join(sorted(set(detected)))}, pero su configuración no "
                        "parece ejecutar la batería de pruebas. Un pipeline que no prueba no "
                        "protege de regresiones."
                    ),
                    recommendation="Añade un paso que ejecute las pruebas en cada cambio.",
                )
            )

        return AnalyzerResult(dimension="portability", metrics=metrics, findings=findings)


def _read(path: Path) -> str:
    return leer_texto(path)
