"""El informe dice lo que no se pudo comprobar, y no lo da por bueno.

Sin Docker no se buscaban secretos, y el informe salia con un 100 % de
confianza y sin una palabra. NodeGoat, insegura a proposito, sacaba asi mas
nota que Flask.
"""

import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from sqlalchemy import delete

from app.analyzers.base import AnalyzerResult
from app.analyzers.repository import code_patterns, secrets_scan
from app.analyzers.repository.code_quality import CodeQualityAnalyzer
from app.analyzers.repository.secrets_scan import SecretsScanAnalyzer
from app.core.database import SessionLocal
from app.models.analysis import Analysis, Dimension, Finding, Improvement
from app.models.repository import Repository
from app.models.user import User
from app.services import analysis_service, combined_analysis_service
from app.services.comparison_service import compare_analyses
from app.services.comprobaciones import (
    CONFIANZA_SIN_ESENCIAL,
    COMPROBACIONES,
    confianza_del_repositorio,
    sin_comprobar,
)
from app.services.notification_service import build_notifications
from app.services.report_service import build_analysis_report, veredicto_de
from app.utils.sandbox import SandboxResult
from tests.pdf_texto import texto_del_pdf

_SEMGREP_LIMPIO = '{"results": [], "paths": {"scanned": ["/repo/app.py"]}}'
_LEAK = '[{"RuleID": "aws", "Description": "clave de AWS", "File": "/repo/src/a.py", "StartLine": 3}]'


def _resultados(repo_dir, monkeypatch, gitleaks="[]", codigo=0, osv="ok"):
    """Los analizadores de verdad, salvo Gitleaks, Semgrep y la consulta a OSV."""
    monkeypatch.setattr(
        secrets_scan, "run_in_sandbox",
        lambda *a, **k: SandboxResult(stdout=gitleaks, stderr="", exit_code=codigo, timed_out=False),
    )
    monkeypatch.setattr(
        "app.analyzers.repository.dependencies._query_osv",
        lambda paquetes: ([], osv),
    )
    monkeypatch.setattr(
        code_patterns, "run_in_sandbox",
        lambda *a, **k: SandboxResult(stdout=_SEMGREP_LIMPIO, stderr="", exit_code=0, timed_out=False),
    )
    return analysis_service._analizar_lo_que_se_pueda(repo_dir, analysis_service.ANALYZERS)


def _metricas(resultados):
    return {d: m for d, (m, _) in analysis_service._merge_by_dimension(resultados).items()}


@pytest.fixture
def proyecto(tmp_path):
    (tmp_path / "app.py").write_text("def f():\n    return 1\n", encoding="utf-8")
    (tmp_path / "requirements.txt").write_text("flask==3.0.0\n", encoding="utf-8")
    return tmp_path


# --- Que se comprobo ----------------------------------------------------------


def test_cada_analizador_tiene_su_comprobacion():
    """Uno nuevo sin entrada aqui fallaria en silencio, que es lo que se arregla."""
    assert {c.id for c in COMPROBACIONES} == {a.name for a in analysis_service.ANALYZERS}


def test_con_todo_hecho_no_falta_nada(proyecto, monkeypatch):
    resultados = _resultados(proyecto, monkeypatch)
    assert sin_comprobar(_metricas(resultados)) == []
    assert confianza_del_repositorio(resultados) == 100.0


@pytest.mark.parametrize("indice", range(len(analysis_service.ANALYZERS)))
def test_si_un_analizador_revienta_se_nota(proyecto, monkeypatch, indice):
    """La huella de cada uno es suya: si no corre, desaparece."""
    roto = analysis_service.ANALYZERS[indice]
    completos = _resultados(proyecto, monkeypatch)
    resto = [r for i, r in enumerate(completos) if i != indice]
    assert [f["id"] for f in sin_comprobar(_metricas(resto))] == [roto.name]
    assert confianza_del_repositorio(resto) < 100


def test_sin_docker_no_se_calla(proyecto, monkeypatch, caplog):
    def _sin_docker(*a, **k):
        raise FileNotFoundError("docker")

    _resultados(proyecto, monkeypatch)
    monkeypatch.setattr(secrets_scan, "run_in_sandbox", _sin_docker)
    resultados = analysis_service._analizar_lo_que_se_pueda(proyecto, analysis_service.ANALYZERS)

    (falta,) = sin_comprobar(_metricas(resultados))
    assert falta["id"] == "secrets_scan" and falta["essential"]
    assert confianza_del_repositorio(resultados) <= CONFIANZA_SIN_ESENCIAL
    assert "secrets_scan" in caplog.text


def test_un_gitleaks_que_se_cae_no_es_cero_secretos(proyecto, monkeypatch):
    for salida, codigo in (("", 137), ("[]", 1), ("", 0)):
        resultado = _resultados(proyecto, monkeypatch, salida, codigo)
        assert [f["id"] for f in sin_comprobar(_metricas(resultado))] == ["secrets_scan"], (salida, codigo)


def test_la_orden_devuelve_el_codigo_de_gitleaks(proyecto, monkeypatch):
    ordenes = []
    monkeypatch.setattr(
        secrets_scan, "run_in_sandbox",
        lambda imagen, orden, *a, **k: ordenes.append(orden[-1]) or SandboxResult("[]", "", 0, False),
    )
    SecretsScanAnalyzer().analyze(proyecto)
    assert ordenes[0].endswith("exit $codigo") and "echo" not in ordenes[0]


def test_a_medias_se_ensena_lo_encontrado_sin_darlo_por_completo(proyecto, monkeypatch):
    resultados = _resultados(proyecto, monkeypatch, _LEAK, 1)
    assert any(f.severity == "critical" for r in resultados for f in r.findings)
    (falta,) = sin_comprobar(_metricas(resultados))
    assert falta["id"] == "secrets_scan" and "a medias" in falta["detail"]


def test_conocer_la_version_de_pocas_dependencias_no_da_el_apto(proyecto, monkeypatch):
    caido = sin_comprobar(_metricas(_resultados(proyecto, monkeypatch, osv="no se pudo consultar la base de vulnerabilidades")))
    (proyecto / "requirements.txt").write_text("flask==3.0.0\nhttpx\nrich\n", encoding="utf-8")
    parcial = sin_comprobar(_metricas(_resultados(proyecto, monkeypatch)))
    (proyecto / "requirements.txt").write_text("flask\n", encoding="utf-8")
    ninguna = sin_comprobar(_metricas(_resultados(proyecto, monkeypatch, osv="sin versiones exactas que consultar")))
    assert [(f["id"], f["essential"]) for f in caido] == [("dependencies", True)]
    assert [(f["id"], f["essential"]) for f in ninguna] == [("dependencies", True)]
    assert [(f["id"], f["essential"]) for f in parcial] == [("dependencies", True)]
    assert "unas pocas" in parcial[0]["detail"]
    (proyecto / "requirements.txt").write_text("flask==3.0.0\nhttpx==0.27.0\nrich\n", encoding="utf-8")
    assert sin_comprobar(_metricas(_resultados(proyecto, monkeypatch))) == []


# --- Confianza ----------------------------------------------------------------


def test_un_repositorio_vacio_no_tiene_confianza(tmp_path, monkeypatch):
    (tmp_path / "README").write_text("Hola\n", encoding="utf-8")
    assert confianza_del_repositorio(_resultados(tmp_path, monkeypatch)) == 0.0


def test_lo_que_no_se_sabe_leer_baja_la_confianza(tmp_path, monkeypatch):
    # Con una dependencia fijada, para que no mande el tope por lo esencial.
    (tmp_path / "requirements.txt").write_text("flask==3.0.0\n", encoding="utf-8")
    for i in range(4):
        (tmp_path / f"a{i}.go").write_text("package a\n", encoding="utf-8")
    solo_go = confianza_del_repositorio(_resultados(tmp_path, monkeypatch))
    for i in range(4):
        (tmp_path / f"b{i}.py").write_text(f"x = {i}\n", encoding="utf-8")
    mitad = confianza_del_repositorio(_resultados(tmp_path, monkeypatch))
    assert solo_go < mitad < 100


def test_en_un_repositorio_enorme_cuenta_la_muestra_leida(tmp_path, monkeypatch):
    monkeypatch.setattr("app.analyzers.repository.code_quality.MAX_FILES_TO_READ", 1)
    for i in range(4):
        (tmp_path / f"b{i}.py").write_text(f"x = {i}\n", encoding="utf-8")
    assert CodeQualityAnalyzer().analyze(tmp_path).metrics["language_coverage"]["read"] == 0.25


def test_sin_metricas_guardadas_no_se_inventa_nada():
    """Analisis antiguos: no se sabe que se hizo, asi que no se acusa."""
    assert sin_comprobar({"security": {}, "maintainability": {}}) == []


# --- Veredicto y PDF ----------------------------------------------------------


def _filas(metricas):
    return [
        SimpleNamespace(name=n, score=80, weight=0.2, raw_metrics=m, subcharacteristics=None)
        for n, m in metricas.items()
    ]


def _guardado(nota, tipo="repository"):
    ahora = datetime.now(timezone.utc)
    return SimpleNamespace(
        overall_score=nota, confidence_level=None if nota is None else 95, completed_at=ahora, created_at=ahora,
        summary_text=None, commit_hash=None, analysis_type=tipo, status="completed",
    )


def test_sin_buscar_secretos_nunca_es_apto(proyecto, monkeypatch):
    bien = _filas(_metricas(_resultados(proyecto, monkeypatch)))
    mal = _filas(_metricas(_resultados(proyecto, monkeypatch, "", 1)))

    assert veredicto_de(_guardado(85), [], bien)["nivel"] == "apto"
    v = veredicto_de(_guardado(85), [], mal)
    assert (v["nivel"], v["provisional"]) == ("apto_condicionado", True)
    assert any("secretos" in m for m in v["motivos"])


def test_sin_nota_es_no_evaluable_salvo_que_haya_algo_critico():
    critico = SimpleNamespace(severity="critical", type="security", title="Secreto expuesto: x")
    assert veredicto_de(_guardado(None), [])["nivel"] == "no_evaluable"
    assert veredicto_de(_guardado(None), [critico])["nivel"] == "no_apto"


def test_el_pdf_avisa_y_admite_un_analisis_sin_nota(proyecto, monkeypatch):
    mal = _filas(_metricas(_resultados(proyecto, monkeypatch, "", 1)))
    con_nota = texto_del_pdf(build_analysis_report(
        repository_full_name="a/b", analysis=_guardado(85), dimensions=mal, findings=[]))
    sin_nota = texto_del_pdf(build_analysis_report(
        repository_full_name="a/b", analysis=_guardado(None), dimensions=mal, findings=[]))
    assert "Sin comprobar" in con_nota
    assert "No evaluable" in sin_nota
    # La nota de cada parte solo se ensena si hubo codigo que medir.
    assert "(80)" in con_nota and "(80)" not in sin_nota


def test_sin_nota_solo_se_mencionan_los_criticos():
    alto = SimpleNamespace(severity="high", type="activity", title="Sin cambios")
    assert len(veredicto_de(_guardado(None), [alto])["motivos"]) == 1


# --- Con la base de datos -----------------------------------------------------


@pytest.fixture
def cuenta():
    correo = "comprobaciones-fixture@example.com"

    def limpiar():
        with SessionLocal() as db:
            db.execute(delete(User).where(User.email == correo))
            db.commit()

    limpiar()
    with SessionLocal() as db:
        usuario = User(id=uuid.uuid4(), email=correo, password_hash="x")
        db.add(usuario)
        db.flush()
        repo = Repository(id=uuid.uuid4(), user_id=usuario.id, github_id=987654341, name="c",
                          full_name="prueba/c", is_private=False)
        db.add(repo)
        db.commit()
        yield db, usuario, repo
    limpiar()


def _guardar(cuenta, nota, metricas, hallazgos=(), dias=0):
    db, usuario, repo = cuenta
    a = Analysis(id=uuid.uuid4(), user_id=usuario.id, repository_id=repo.id, analysis_type="repository",
                 status="completed", overall_score=nota, triggered_by="monitor",
                 created_at=datetime.now(timezone.utc) - timedelta(days=dias))
    db.add(a)
    db.flush()
    for nombre, m in metricas.items():
        db.add(Dimension(id=uuid.uuid4(), analysis_id=a.id, name=nombre, score=50, weight=0.2, raw_metrics=m))
    for severidad, titulo in hallazgos:
        db.add(Finding(id=uuid.uuid4(), analysis_id=a.id, type="security", severity=severidad, title=titulo,
                       description="x"))
    db.commit()
    return a


def test_un_secreto_que_hoy_no_se_busco_no_esta_resuelto(cuenta, proyecto, monkeypatch):
    bien = _metricas(_resultados(proyecto, monkeypatch))
    mal = _metricas(_resultados(proyecto, monkeypatch, "", 1))
    ayer = _guardar(cuenta, 40, bien, [("critical", "Secreto expuesto: clave"), ("low", "Sin licencia")], dias=1)
    hoy = _guardar(cuenta, 68, mal)

    r = compare_analyses(cuenta[0], ayer, hoy)
    textos = [m.description for m in cuenta[0].query(Improvement).filter_by(comparison_id=r.comparison_id)]
    assert textos == ["Resuelto: Sin licencia"]
    assert r.score_delta == 0
    # Ni se felicita al usuario por 28 puntos que no ha ganado.
    assert build_notifications(cuenta[0], hoy) == []


@pytest.mark.parametrize("nota_del_codigo", [None, 80])
def test_un_combinado_no_disimula_lo_que_le_falta_al_codigo(cuenta, proyecto, monkeypatch, nota_del_codigo):
    """Sin codigo no hay nota conjunta; sin secretos, ni confianza ni resumen limpios."""
    mal = _metricas(_resultados(proyecto, monkeypatch, "", 1))
    from app.models.deployed_app import DeployedApp

    db, usuario, repo = cuenta
    web = DeployedApp(id=uuid.uuid4(), user_id=usuario.id, url="https://example.com")
    db.add(web)
    db.flush()
    a = Analysis(id=uuid.uuid4(), user_id=usuario.id, repository_id=repo.id, app_id=web.id,
                 analysis_type="combined", status="pending")
    db.add(a)
    db.commit()

    def terminar(nota):
        def _correr(ident):
            with SessionLocal() as otra:
                fila = otra.get(Analysis, uuid.UUID(ident))
                fila.status, fila.overall_score, fila.confidence_level = "completed", nota, 100
                if fila.analysis_type == "repository":
                    for nombre, m in mal.items():
                        otra.add(Dimension(id=uuid.uuid4(), analysis_id=fila.id, name=nombre, score=80, weight=0.2,
                                           raw_metrics=m))
                otra.commit()
        return _correr

    monkeypatch.setattr(combined_analysis_service, "run_repository_analysis", terminar(nota_del_codigo))
    monkeypatch.setattr(combined_analysis_service, "run_url_analysis", terminar(72))
    monkeypatch.setattr(combined_analysis_service, "_comprobar_correspondencia", lambda *a: None)
    combined_analysis_service.run_combined_analysis(str(a.id))

    db.expire_all()
    a = db.get(Analysis, a.id)
    assert a.status == "completed"
    assert "sin comprobar: búsqueda de secretos" in a.summary_text
    if nota_del_codigo is None:
        assert (a.overall_score, a.confidence_level) == (None, None)
        assert "72" in a.summary_text
    else:
        assert float(a.overall_score) == 76
        assert float(a.confidence_level) == CONFIANZA_SIN_ESENCIAL
    assert a.raw_data["url_score"] == 72


def test_a_un_repositorio_sin_dependencias_no_se_le_acusa_de_no_fijarlas(tmp_path, monkeypatch):
    (tmp_path / "README").write_text("Hola\n", encoding="utf-8")
    assert sin_comprobar(_metricas(_resultados(tmp_path, monkeypatch))) == []

    (tmp_path / "go.mod").write_text("module a\nrequire x/y v1.0.0\n", encoding="utf-8")
    (tmp_path / "a.go").write_text("package a\n", encoding="utf-8")
    faltan = sin_comprobar(_metricas(_resultados(tmp_path, monkeypatch)))
    assert [f["id"] for f in faltan] == ["dependencies"]
    assert "sepamos leer" in faltan[0]["detail"]


# --- Lo que encontro la revision ------------------------------------------------


def test_lo_que_antes_no_se_buscaba_no_es_nuevo(cuenta, proyecto, monkeypatch):
    """Se avisa del secreto, pero sin decir que acaba de aparecer."""
    bien = _metricas(_resultados(proyecto, monkeypatch))
    mal = _metricas(_resultados(proyecto, monkeypatch, "", 1))
    ayer = _guardar(cuenta, 68, mal, dias=1)
    hoy = _guardar(cuenta, 40, bien, [("critical", "Secreto expuesto: clave")])

    assert compare_analyses(cuenta[0], ayer, hoy).regressions == 0
    (aviso,) = build_notifications(cuenta[0], hoy)
    assert aviso["title"] == "1 riesgo(s) crítico(s) detectado(s)"
    assert "puede llevar tiempo" in aviso["body"]


def test_el_historial_no_resta_notas_que_no_comprobaron_lo_mismo(cuenta, proyecto, monkeypatch):
    from fastapi.testclient import TestClient

    from app.core.security import create_access_token
    from app.main import app

    bien = _metricas(_resultados(proyecto, monkeypatch))
    mal = _metricas(_resultados(proyecto, monkeypatch, "", 1))
    _guardar(cuenta, 40, bien, dias=2)
    _guardar(cuenta, 45, bien, dias=1)
    hoy = _guardar(cuenta, 85, mal)

    navegador = TestClient(app, headers={"Authorization": f"Bearer {create_access_token(cuenta[1].id)}"})
    historial = navegador.get(f"/api/repositories/{cuenta[2].id}/timeline").json()
    assert [(e["delta"], e["comparable"]) for e in historial] == [(None, True), (5.0, False), (None, False)]
    assert navegador.get(f"/api/repositories/{cuenta[2].id}/progress").json()["total_delta"] is None
    previo = navegador.get(f"/api/analyses/{hoy.id}").json()["previous"]
    assert (previo["score"], previo["comparable"]) == (45.0, False)


def test_un_analisis_antiguo_no_ensena_cien_por_cien_sin_secretos(proyecto, monkeypatch):
    from app.services.comprobaciones import confianza_a_ensenar

    mal = _filas(_metricas(_resultados(proyecto, monkeypatch, "", 1)))
    assert confianza_a_ensenar(_guardado(85), mal) == CONFIANZA_SIN_ESENCIAL
