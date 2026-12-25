"""Semgrep: lo confirmado limita la nota, lo dudoso solo avisa."""

import json
import shutil
import subprocess

import pytest

from app.analyzers.base import FindingData
from app.analyzers.repository import code_patterns
from app.analyzers.repository.code_patterns import GRUPOS, CodePatternsAnalyzer, es_de_semgrep, reconciliar
from app.analyzers.repository.secrets_scan import ANALYZER_IMAGE, SecretsScanAnalyzer
from app.services.arreglos import regla_para
from app.services.comprobaciones import pendientes_que_mueven_la_nota, sin_comprobar
from app.services.scoring_service import score_dimension
from app.utils.sandbox import SandboxResult


def _caso(grupo="inyeccion-sql", certeza="alta", severidad="ERROR", ruta="/repo/src/db.js", linea=4):
    return {
        "check_id": "opt.reglas.x", "path": ruta, "start": {"line": linea},
        "extra": {"message": "Aviso.", "severity": severidad,
                  "metadata": {"grupo": grupo, "certeza": certeza, "cwe": "CWE-89"}},
    }


def _analizar(monkeypatch, tmp_path, casos=(), codigo=0, vencido=False, mirados=("/repo/src/db.js",), crudo=None):
    salida = crudo if crudo is not None else json.dumps({"results": list(casos), "paths": {"scanned": list(mirados)}})
    monkeypatch.setattr(code_patterns, "run_in_sandbox", lambda *a, **k: SandboxResult(salida, "", codigo, vencido))
    return CodePatternsAnalyzer().analyze(tmp_path)


@pytest.mark.parametrize(
    "grupo, certeza, severidad, gravedad",
    [
        ("inyeccion-sql", "alta", "ERROR", "critical"), ("ssrf", "alta", "ERROR", "high"),
        ("inyeccion-sql", "media", "ERROR", "medium"), ("inyeccion-sql", "alta", "WARNING", "medium"),
        ("inyeccion-sql", "media", "WARNING", "low"),
    ],
)
def test_solo_lo_confirmado_es_grave(monkeypatch, tmp_path, grupo, certeza, severidad, gravedad):
    r = _analizar(monkeypatch, tmp_path, [_caso(grupo, certeza, severidad)])
    assert r.metrics["confirmed_flaw_count"] == (gravedad in ("critical", "high"))
    (f,) = r.findings
    assert f.severity == gravedad
    assert f.file_path == "src/db.js:4"
    assert f.title.startswith("Posible: ") == (gravedad not in ("critical", "high"))


def test_varios_sitios_del_mismo_fallo_son_un_hallazgo(monkeypatch, tmp_path):
    r = _analizar(monkeypatch, tmp_path, [_caso(linea=n) for n in range(1, 9)] + [_caso(linea=1)])
    (f,) = r.findings
    assert "8 sitios" in f.description and "3 más" in f.description
    assert r.metrics["confirmed_flaw_count"] == 8


def test_los_ejemplos_y_las_pruebas_no_cuentan(monkeypatch, tmp_path):
    r = _analizar(monkeypatch, tmp_path, [_caso(ruta="/repo/tests/a.js"), _caso(ruta="/repo/docs/a.py")])
    assert r.findings == [] and r.metrics["confirmed_flaw_count"] == 0


@pytest.mark.parametrize("como", [{"codigo": 2}, {"vencido": True}, {"crudo": ""}, {"crudo": "{}"}])
def test_si_no_termina_no_dice_que_este_limpio(monkeypatch, tmp_path, como):
    r = _analizar(monkeypatch, tmp_path, **como)
    assert r.metrics["code_patterns_status"] in ("error", "timeout")
    assert "confirmed_flaw_count" not in r.metrics
    faltan = {f["id"]: f for f in sin_comprobar({"security": r.metrics, "maintainability": {"code_file_count": 3}})}
    assert faltan["code_patterns"]["essential"] is False


def test_un_lenguaje_sin_reglas_se_dice(monkeypatch, tmp_path):
    r = _analizar(monkeypatch, tmp_path, mirados=())
    (f,) = [
        f for f in sin_comprobar({"security": r.metrics, "maintainability": {"code_file_count": 3}})
        if f["id"] == "code_patterns"
    ]
    assert "lenguajes que aún no revisamos" in f["detail"]


# --- La nota ------------------------------------------------------------------

_LIMPIO = {
    "code_files_scanned": 5, "code_patterns_status": "ok", "confirmed_flaw_count": 0, "possible_flaw_count": 0,
    "dangerous_eval_file_count": 0, "sql_concatenation_file_count": 0,
}


def _seguridad(**cambios):
    return score_dimension("security", {**_LIMPIO, **cambios}, [])


def test_la_nota_baja_mas_cuanto_mas_seguro_es_el_fallo():
    assert _seguridad() - _seguridad(possible_flaw_count=3) == 12
    assert _seguridad() - _seguridad(confirmed_flaw_count=1) == 24


def test_sin_semgrep_se_puntua_como_antes():
    """La nota de un analisis guardado no puede cambiar al recalcularla."""
    viejo = {k: v for k, v in _LIMPIO.items() if "flaw" not in k and k != "code_patterns_status"}
    assert score_dimension("security", viejo, []) == _seguridad()
    assert score_dimension("security", {**viejo, "dangerous_eval_file_count": 1}, []) == _seguridad() - 12


# --- Convivencia con la comprobacion por texto ---------------------------------


def _por_texto(titulo="Se ejecuta código dinámico en 2 archivos"):
    return FindingData(type="security", severity="high", title=titulo, description="x")


def test_un_eval_sin_datos_de_fuera_deja_de_ser_grave():
    (f,) = reconciliar(_LIMPIO | {"code_flaw_groups": []}, [_por_texto()])
    assert f.severity == "medium"


def test_lo_que_ya_dice_semgrep_no_se_repite():
    assert reconciliar(_LIMPIO | {"code_flaw_groups": ["ejecucion-codigo"]}, [_por_texto()]) == []


def test_si_semgrep_no_corrio_no_se_rebaja_nada():
    assert reconciliar({"code_patterns_status": "timeout"}, [_por_texto()]) == [_por_texto()]


@pytest.mark.parametrize("grupo", GRUPOS)
def test_cada_fallo_se_reconoce_despues_por_su_titulo(monkeypatch, tmp_path, grupo):
    """De eso dependen los arreglos y no dar por nuevo lo que antes no se buscaba."""
    for certeza, regla in (("alta", "fallos-de-codigo"), ("media", "posibles-fallos")):
        (f,) = _analizar(monkeypatch, tmp_path, [_caso(grupo=grupo, certeza=certeza)]).findings
        assert es_de_semgrep(f.title), f.title
        assert regla_para(f.title, url=False).id == regla


def test_una_nota_con_semgrep_no_se_compara_con_una_sin_el():
    from types import SimpleNamespace as N

    def pendientes(metricas):
        fila = N(name="security", raw_metrics=metricas)
        return pendientes_que_mueven_la_nota(N(analysis_type="repository"), [fila])

    assert pendientes(_LIMPIO) != pendientes({"code_files_scanned": 5})


# --- Con el contenedor de verdad -------------------------------------------------


def _hay_imagen() -> bool:
    if shutil.which("docker") is None:
        return False
    return subprocess.run(["docker", "image", "inspect", ANALYZER_IMAGE], capture_output=True).returncode == 0


con_imagen = pytest.mark.skipif(not _hay_imagen(), reason="Falta la imagen del analizador")


@pytest.fixture
def proyecto(tmp_path):
    # El contenedor corre como `nobody` y la carpeta de pytest es solo del dueno.
    for carpeta in (tmp_path, *list(tmp_path.parents)[:2]):
        carpeta.chmod(0o755)
    (tmp_path / "app.js").write_text(
        "const app = require('express')();\n"
        "app.get('/', (req, res) => {\n"
        "  eval(req.query.codigo); // nosemgrep\n"
        "});\n",
        encoding="utf-8",
    )
    return tmp_path


@con_imagen
def test_semgrep_funciona_en_el_sandbox_y_no_se_deja_enganar(proyecto):
    (proyecto / ".semgrepignore").write_text("*\n", encoding="utf-8")
    r = CodePatternsAnalyzer().analyze(proyecto)
    assert r.metrics["code_patterns_status"] == "ok"
    assert [f.title for f in r.findings if f.severity == "critical"] == [GRUPOS["ejecucion-codigo"][0]]


@con_imagen
def test_gitleaks_funciona_en_el_sandbox(proyecto):
    limpio = SecretsScanAnalyzer().analyze(proyecto)
    assert (limpio.metrics["secret_scan_status"], limpio.metrics["leaked_secret_count"]) == ("ok", 0)

    (proyecto / "config.js").write_text('const k = "AKIA' + 'Z7QWERTYUIOPLKJ2";\n', encoding="utf-8")
    assert SecretsScanAnalyzer().analyze(proyecto).metrics["leaked_secret_count"] == 1
