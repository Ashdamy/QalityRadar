"""Deteccion de secretos con Gitleaks, ejecutado dentro del sandbox.

A diferencia del analizador de seguridad basica, que solo mira el arbol de
archivos actual con expresiones regulares propias, Gitleaks aplica cientos de
reglas mantenidas por la comunidad. Se ejecuta en el contenedor aislado
porque analiza codigo ajeno, aunque no lo ejecute.

Nota sobre el alcance: el clon es superficial (--depth 1), asi que se analiza
el estado actual del repositorio, no todo su historial. Un secreto borrado en
un commit anterior sigue estando en el historial de GitHub y este analisis no
lo vera; se advierte en el propio hallazgo para no dar una falsa tranquilidad.
"""

import json
import re
from pathlib import Path

from app.analyzers.base import AnalyzerResult, FindingData
from app.analyzers.repository.rutas import es_material_ficticio
from app.utils.sandbox import WORKDIR_IN_CONTAINER, run_in_sandbox

ANALYZER_IMAGE = "qaliti/analyzer:latest"
GITLEAKS_TIMEOUT_SECONDS = 240
REPORT_PATH = "/tmp/gitleaks.json"

# Se limita cuantos hallazgos distintos se reportan: un repositorio con cientos
# de coincidencias no necesita cientos de tarjetas para entender el problema.
MAX_REPORTED_SECRETS = 10


class SecretsScanAnalyzer:
    name = "secrets_scan"

    def analyze(self, repo_dir: Path) -> AnalyzerResult:
        result = run_in_sandbox(
            ANALYZER_IMAGE,
            [
                "sh",
                "-c",
                # Con `--exit-code 0`, encontrar secretos no es un error y
                # cualquier otro codigo si: se devuelve tal cual. Antes un
                # Gitleaks que se caia pasaba por "cero secretos".
                f"gitleaks detect --source /repo --no-git --report-format json "
                f"--report-path {REPORT_PATH} --exit-code 0 >/dev/null 2>&1; "
                f"codigo=$?; cat {REPORT_PATH} 2>/dev/null; exit $codigo",
            ],
            repo_dir,
            timeout_seconds=GITLEAKS_TIMEOUT_SECONDS,
        )

        if result.timed_out:
            return AnalyzerResult(
                dimension="security",
                metrics={"secret_scan_status": "timeout", "secret_scan_available": False},
                findings=[],
            )
        leaks = _parse_report(result.stdout)
        completo = result.exit_code == 0
        # Si se quedo a medias pero ya habia encontrado algo, eso se ensena.
        if not completo and not leaks:
            return AnalyzerResult(
                dimension="security",
                metrics={"secret_scan_status": "error", "secret_scan_available": False},
                findings=[],
            )
        if leaks is None:
            return AnalyzerResult(
                dimension="security",
                metrics={"secret_scan_status": "unreadable", "secret_scan_available": False},
                findings=[],
            )

        leaks = [leak for leak in leaks if not _es_un_nombre(leak)]
        # Lo de prueba se informa con gravedad baja en vez de ignorarse: si de
        # verdad hubiera una credencial real ahi, sigue viendose.
        reales = [leak for leak in leaks if not es_material_ficticio(_strip_container_prefix(leak.get("File")))]
        de_prueba = [leak for leak in leaks if es_material_ficticio(_strip_container_prefix(leak.get("File")))]

        metrics = {
            "secret_scan_status": "ok" if completo else "partial",
            "secret_scan_available": completo,
            # El recuento que puntua excluye el material de prueba.
            "leaked_secret_count": len(reales),
            "test_fixture_secret_count": len(de_prueba),
            "leaked_secret_rules": sorted({leak.get("RuleID", "desconocida") for leak in reales}),
        }

        findings: list[FindingData] = []
        for leak in reales[:MAX_REPORTED_SECRETS]:
            rule = leak.get("Description") or leak.get("RuleID") or "secreto"
            # Gitleaks informa la ruta dentro del contenedor (/repo/...); al
            # usuario le sirve la ruta relativa a su propio repositorio.
            file_path = _strip_container_prefix(leak.get("File"))
            line = leak.get("StartLine")
            ubicacion = f"{file_path}:{line}" if file_path and line else file_path
            findings.append(
                FindingData(
                    type="security",
                    severity=_gravedad(leak),
                    title=f"Secreto expuesto: {rule}",
                    description=(
                        "Gitleaks detectó una credencial en el código. Cualquiera con acceso al "
                        "repositorio puede usarla. Además, este análisis solo revisa el estado "
                        "actual: si la credencial estuvo antes en otro archivo, sigue en el "
                        "historial de git aunque hoy no aparezca."
                    ),
                    file_path=ubicacion,
                    recommendation=(
                        "Rota la credencial de inmediato, retírala del código y muévela a una "
                        "variable de entorno. Rotarla es lo primero: borrarla del archivo no la "
                        "invalida."
                    ),
                )
            )

        if len(reales) > MAX_REPORTED_SECRETS:
            findings.append(
                FindingData(
                    type="security",
                    severity=min((_gravedad(leak) for leak in reales[MAX_REPORTED_SECRETS:]), key=("critical", "high").index),
                    title=f"Hay {len(reales) - MAX_REPORTED_SECRETS} secretos expuestos más",
                    description=(
                        f"Se detectaron {len(reales)} credenciales en total. Se listan las primeras "
                        f"{MAX_REPORTED_SECRETS}; el resto sigue el mismo patrón."
                    ),
                    recommendation="Revisa el repositorio completo con Gitleaks en local.",
                )
            )

        if de_prueba:
            ubicaciones = sorted({_strip_container_prefix(leak.get("File")) or "?" for leak in de_prueba})
            findings.append(
                FindingData(
                    type="security",
                    severity="low",
                    title=f"Hay {len(de_prueba)} credenciales en archivos de prueba",
                    description=(
                        "Se detectaron credenciales en rutas de tests o material de ejemplo, donde "
                        "casi siempre son ficticias y están puestas a propósito. No penalizan la "
                        "puntuación, pero conviene confirmar que ninguna es real."
                    ),
                    file_path=ubicaciones[0],
                    recommendation="Verifica que sean ficticias; si alguna es real, rótala y retírala.",
                )
            )

        return AnalyzerResult(dimension="security", metrics=metrics, findings=findings)


# Estas dos reglas no reconocen el formato de ningun proveedor: ven un texto
# largo junto a una palabra como `token` o `key`.
_REGLAS_QUE_ADIVINAN = frozenset({"generic-api-key", "curl-auth-header"})
# Una migracion de Django, o un texto que dice el mismo que hay que cambiarlo.
# Que este hecho de palabras no basta: `correct-horse-battery` es una clave.
_NO_ES_CLAVE = re.compile(
    r"\d{4}_[a-z0-9]+(?:_[a-z0-9]+)*"
    r"|(?:your|my)[_\- ](?:[a-z]+[_\- ])*(?:key|token|secret|password)(?:[_\- ]here)?"
    r"|(?:change|replace)[_\- ]?(?:me|this)",
    re.IGNORECASE,
)
_OTRA_VARIABLE = re.compile(r"[A-Z][A-Z0-9_]*=\S*")


def _gravedad(leak: dict) -> str:
    """Critica si se reconoce la credencial; alta si solo lo parece."""
    return "high" if leak.get("RuleID") in _REGLAS_QUE_ADIVINAN else "critical"


def _es_un_nombre(leak: dict) -> bool:
    """`0018_remove_ping_body` o `your-api-key` no son una clave.

    Tampoco lo es una variable vacia cuyo "valor" es la linea siguiente.
    """
    if leak.get("RuleID") not in _REGLAS_QUE_ADIVINAN:
        return False
    secreto = (leak.get("Secret") or "").strip()
    if _NO_ES_CLAVE.fullmatch(secreto):
        return True
    vacia = re.search(r"=[ \t]*\r?\n\s*" + re.escape(secreto), leak.get("Match") or "")
    return vacia is not None and _OTRA_VARIABLE.fullmatch(secreto) is not None


def _strip_container_prefix(file_path: str | None) -> str | None:
    """Convierte /repo/src/config.py en src/config.py."""
    if not file_path:
        return None
    normalizado = file_path.replace("\\", "/")
    prefijo = f"{WORKDIR_IN_CONTAINER}/"
    if normalizado.startswith(prefijo):
        return normalizado[len(prefijo):]
    return normalizado


def _parse_report(stdout: str) -> list[dict] | None:
    """Gitleaks escribe JSON; devuelve None si la salida no es interpretable.

    Vacia tampoco lo es: sin secretos escribe `[]`, nunca nada.
    """
    text = stdout.strip()
    if not text:
        return None
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return None
    if data is None:
        return []
    if not isinstance(data, list):
        return None
    return data
