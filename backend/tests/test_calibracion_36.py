"""La nota de 36 proyectos reales, con lo que se midio en cada uno guardado.

`proyectos.json` dice en que banda deberia caer cada uno; la puso otro modelo
sin conocer la formula. `medidas.json` guarda las metricas y la nota que salio.

Si cambias una rubrica y esto falla, no es un error: mira que notas se mueven y
si tiene sentido, sube `METODO` y actualiza `medidas.json`.
"""

import json
from pathlib import Path
from statistics import mean

import pytest

from app.analyzers.base import FindingData
from app.services.scoring_service import calculate_overall_score, score_dimension

CARPETA = Path(__file__).parent / "calibracion"
PROYECTOS = {p["repo"]: p for p in json.loads((CARPETA / "proyectos.json").read_text(encoding="utf-8"))}
MEDIDAS = json.loads((CARPETA / "medidas.json").read_text(encoding="utf-8"))

# Sus fallos cruzan de un archivo a otro y Semgrep, en su version libre, no los
# sigue: salen como sospecha. Es un limite conocido, no una nota bien puesta.
INSEGUROS_QUE_SE_ESCAPAN = {"anxolerd/dvpwa", "0c34/govwa"}


def _nota(repo: str) -> float:
    medida = MEDIDAS[repo]
    notas = {d: score_dimension(d, m, []) for d, m in medida["metricas"].items()}
    hallazgos = [
        FindingData(type="x", severity=g, title="", description="", recommendation="") for g in medida["gravedades"]
    ]
    return calculate_overall_score({d: n for d, n in notas.items() if n is not None}, hallazgos)


@pytest.mark.parametrize("repo", sorted(PROYECTOS))
def test_la_nota_no_cambia_sin_querer(repo):
    assert _nota(repo) == pytest.approx(MEDIDAS[repo]["nota"], abs=0.05)


def _con_tope(maximo: int, minimo: int) -> list[str]:
    return [r for r, p in PROYECTOS.items() if minimo <= p["max"] <= maximo]


def test_los_buenos_quedan_por_encima_de_los_flojos():
    buenos = [_nota(r) for r in _con_tope(100, 90)]
    correctos = [_nota(r) for r in _con_tope(76, 58)]
    flojos = [_nota(r) for r in _con_tope(45, 0)]
    assert mean(buenos) > mean(correctos) + 10 > mean(flojos) + 20
    # El que menos: la plantilla de FastAPI, que versiona un `.env` y prueba poco.
    assert min(buenos) >= 67


def test_los_inseguros_no_pasan_de_cuarenta():
    deliberados = {"OWASP/NodeGoat", "digininja/DVWA", "OWASP/railsgoat", "appsecco/dvna", "we45/Vulnerable-Flask-App"}
    assert all(_nota(r) <= 40 for r in deliberados)
    assert all(_nota(r) > 40 for r in INSEGUROS_QUE_SE_ESCAPAN), "ya se detectan: quitalos de la lista"
