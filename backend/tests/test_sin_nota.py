"""Análisis terminados pero sin nota ("No evaluable").

Se prueba que nadie lo trate como un 0 ni siga enseñando la nota vieja.
"""

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from app.core.database import SessionLocal
from app.core.security import create_access_token
from app.main import app
from app.models.analysis import (
    Analysis,
    AnalysisComparison,
    Dimension,
    Finding,
    Improvement,
    Regression,
)
from app.models.monitor import Monitor
from app.models.repository import Repository
from app.models.user import User
from app.services import badge_service
from app.services.comparison_service import compare_analyses
from app.services.notification_service import build_notifications

client = TestClient(app)

_EMAIL = "sin-nota-fixture@example.com"


@pytest.fixture
def contexto():
    def _limpiar():
        db = SessionLocal()
        try:
            db.execute(delete(User).where(User.email == _EMAIL))
            db.commit()
        finally:
            db.close()

    _limpiar()
    db = SessionLocal()
    try:
        usuario = User(id=uuid.uuid4(), email=_EMAIL, password_hash="x")
        db.add(usuario)
        db.flush()
        repo = Repository(
            id=uuid.uuid4(), user_id=usuario.id, github_id=987654340,
            name="sin-nota", full_name="prueba/sin-nota", is_private=False,
            badge_token=uuid.uuid4().hex,
        )
        db.add(repo)
        db.commit()
        yield db, usuario, repo
    finally:
        db.close()
        _limpiar()


def _analisis(contexto, nota, *, dias_atras=0, origen="manual", dimensiones=None, hallazgos=()):
    db, usuario, repo = contexto
    fila = Analysis(
        id=uuid.uuid4(), user_id=usuario.id, repository_id=repo.id,
        analysis_type="repository", status="completed", overall_score=nota,
        triggered_by=origen,
        created_at=datetime.now(timezone.utc) - timedelta(days=dias_atras),
    )
    db.add(fila)
    db.flush()
    for nombre, (score, metricas) in (dimensiones or {}).items():
        db.add(Dimension(id=uuid.uuid4(), analysis_id=fila.id, name=nombre,
                         score=score, weight=0.2, raw_metrics=metricas))
    for severidad, titulo in hallazgos:
        db.add(Finding(id=uuid.uuid4(), analysis_id=fila.id, type="security",
                       severity=severidad, title=titulo, description="d"))
    db.commit()
    return fila


def _get(contexto, ruta):
    _, usuario, _ = contexto
    return client.get(ruta, headers={"Authorization": f"Bearer {create_access_token(usuario.id)}"})


# --- Insignia ---------------------------------------------------------------


def test_la_insignia_no_conserva_la_nota_vieja(contexto):
    db, _, repo = contexto
    _analisis(contexto, 90, dias_atras=5)
    _analisis(contexto, None)
    assert badge_service.score_for_token(db, repo.badge_token) is None


def test_la_insignia_recupera_la_nota_cuando_vuelve_a_haberla(contexto):
    db, _, repo = contexto
    _analisis(contexto, None, dias_atras=5)
    _analisis(contexto, 72)
    assert badge_service.score_for_token(db, repo.badge_token) == 72


# --- Comparación ------------------------------------------------------------


@pytest.mark.parametrize("antes,despues", [(80, None), (None, 80), (None, None)])
def test_sin_nota_no_hay_cambios_de_dimensiones_pero_si_de_hallazgos(contexto, antes, despues):
    db = contexto[0]
    previo = _analisis(contexto, antes, dias_atras=5,
                       dimensiones={"reliability": (80, {}), "security": (20, {})},
                       hallazgos=[("high", "El de antes")])
    actual = _analisis(contexto, despues,
                       dimensiones={"reliability": (10, {}), "security": (90, {})},
                       hallazgos=[("high", "El de ahora")])

    resultado = compare_analyses(db, previo, actual)

    assert resultado.score_delta == 0
    assert float(db.get(AnalysisComparison, resultado.comparison_id).score_delta) == 0
    assert (resultado.improvements, resultado.regressions) == (1, 1)  # solo hallazgos
    for modelo in (Improvement, Regression):
        filas = db.scalars(select(modelo).where(modelo.comparison_id == resultado.comparison_id)).all()
        assert [f.evidence["tipo"] for f in filas] == ["hallazgo"]


@pytest.mark.parametrize("antes,despues", [(80, None), (None, 80)])
def test_la_api_de_comparacion_dice_sin_nota(contexto, monkeypatch, antes, despues):
    def _no_debe_llamarse(**kwargs):
        raise AssertionError(f"resumen con puntuaciones inventadas: {kwargs}")

    monkeypatch.setattr("app.api.history.build_summary", _no_debe_llamarse)
    previo = _analisis(contexto, antes, dias_atras=5)
    actual = _analisis(contexto, despues)

    respuesta = _get(contexto, f"/api/analyses/{actual.id}/comparison/{previo.id}")

    assert respuesta.status_code == 200
    cuerpo = respuesta.json()
    assert cuerpo["previous_score"] == antes
    assert cuerpo["current_score"] == despues
    assert cuerpo["score_delta"] is None
    assert cuerpo["trend"] == "sin_nota"
    assert "no tiene nota" in cuerpo["summary_text"]


# --- Histórico --------------------------------------------------------------


def test_el_progreso_no_da_como_actual_una_nota_vieja(contexto):
    _, _, repo = contexto
    _analisis(contexto, 60, dias_atras=10)
    _analisis(contexto, 80, dias_atras=5)
    _analisis(contexto, None)

    p = _get(contexto, f"/api/repositories/{repo.id}/progress").json()

    assert p["total_analyses"] == 3
    assert p["current_score"] is None
    assert p["total_delta"] is None
    assert (p["first_score"], p["best_score"]) == (60, 80)


def test_la_linea_de_tiempo_compara_con_la_ultima_nota_que_hubo(contexto):
    _, _, repo = contexto
    _analisis(contexto, 60, dias_atras=10)
    _analisis(contexto, None, dias_atras=5)
    _analisis(contexto, 70)

    entradas = _get(contexto, f"/api/repositories/{repo.id}/timeline").json()

    assert [(e["overall_score"], e["delta"]) for e in entradas] == [(70, 10), (None, None), (60, None)]


def test_sin_nota_no_hay_benchmark(contexto):
    _, _, repo = contexto
    _analisis(contexto, None, dimensiones={
        "maintainability": (50, {"primary_language": "Python"}),
        "security": (100, {}),
        "reliability": (0, {}),
    })

    assert _get(contexto, f"/api/repositories/{repo.id}/benchmark").status_code == 204


def test_la_vigilancia_no_enseña_la_nota_vieja(contexto):
    db, usuario, repo = contexto
    _analisis(contexto, 90, dias_atras=5)
    ultimo = _analisis(contexto, None)
    db.add(Monitor(id=uuid.uuid4(), user_id=usuario.id, repository_id=repo.id))
    db.commit()

    monitor = _get(contexto, "/api/monitors").json()["monitors"][0]

    assert monitor["latest_analysis_id"] == str(ultimo.id)
    assert monitor["latest_score"] is None


# --- Avisos -----------------------------------------------------------------


@pytest.mark.parametrize("antes,despues", [(90, None), (None, 40)])
def test_sin_nota_no_se_inventan_caidas_ni_subidas(contexto, antes, despues):
    db = contexto[0]
    _analisis(contexto, antes, dias_atras=5,
              dimensiones={"reliability": (80, {"test_ratio": 0.8})})
    actual = _analisis(contexto, despues, origen="monitor",
                       dimensiones={"reliability": (0, {"test_ratio": 0.0})},
                       hallazgos=[("critical", "Secreto nuevo")])

    assert [a["kind"] for a in build_notifications(db, actual)] == ["new_critical"]


def test_el_primer_analisis_vigilado_sin_nota_lo_dice(contexto):
    db = contexto[0]
    primero = _analisis(contexto, None, origen="monitor")

    avisos = build_notifications(db, primero)

    assert [a["kind"] for a in avisos] == ["monitor_baseline"]
    assert "sin nota" in avisos[0]["title"]


def test_el_primer_analisis_manual_sin_nota_no_avisa(contexto):
    db = contexto[0]
    assert build_notifications(db, _analisis(contexto, None)) == []


def test_la_mejor_nota_es_entre_las_que_comprobaron_lo_mismo(contexto):
    """Un 75 sin buscar secretos no es mejor que el 40 de cuando apareció la clave."""
    _, _, repo = contexto
    completo = {"security": (40, {"secret_scan_status": "ok", "secret_scan_available": True})}
    _analisis(contexto, 75, dias_atras=10, dimensiones={"security": (75, {"has_dependency_lockfile": True})})
    _analisis(contexto, 45, dias_atras=5, dimensiones=completo)
    _analisis(contexto, 40, dimensiones=completo)

    p = _get(contexto, f"/api/repositories/{repo.id}/progress").json()

    assert (p["best_score"], p["current_score"], p["first_score"]) == (45, 40, 75)
    assert p["total_delta"] is None
