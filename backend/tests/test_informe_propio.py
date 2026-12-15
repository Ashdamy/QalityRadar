"""Lo que el informe ensena a su dueno y no a quien recibe el enlace."""

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import delete

from app.api.analyses import serialize_analysis, serialize_para_su_dueno
from app.core.database import SessionLocal
from app.models.analysis import Analysis
from app.models.deployed_app import DeployedApp
from app.models.user import User

_EMAIL = "informe-propio-fixture@example.com"
_AHORA = datetime.now(timezone.utc)


@pytest.fixture
def db():
    sesion = SessionLocal()
    sesion.execute(delete(User).where(User.email == _EMAIL))
    sesion.commit()
    try:
        yield sesion
    finally:
        sesion.rollback()
        sesion.execute(delete(User).where(User.email == _EMAIL))
        sesion.commit()
        sesion.close()


@pytest.fixture
def analizar(db):
    """Guarda un analisis de una URL como lo hace la API: con su propia fila de aplicacion."""
    usuario = User(id=uuid.uuid4(), email=_EMAIL, password_hash="x")
    db.add(usuario)
    db.flush()

    def _analizar(url: str, nota: float | None, hace_dias: int, status: str = "completed") -> Analysis:
        aplicacion = DeployedApp(id=uuid.uuid4(), user_id=usuario.id, name="x", url=url)
        db.add(aplicacion)
        db.flush()
        analisis = Analysis(
            id=uuid.uuid4(),
            user_id=usuario.id,
            app_id=aplicacion.id,
            analysis_type="url",
            status=status,
            overall_score=nota,
            created_at=_AHORA - timedelta(days=hace_dias),
        )
        db.add(analisis)
        db.commit()
        return analisis

    return _analizar


def test_la_nota_anterior_es_la_ultima_de_la_misma_direccion(db, analizar):
    analizar("https://uno.example/", 40, 5)
    analizar("https://uno.example/", 56, 3)
    analizar("https://otra.example/", 90, 2)
    analizar("https://uno.example/", None, 1, status="failed")
    actual = analizar("https://uno.example/", 58, 0)

    salida = serialize_para_su_dueno(db, actual)

    assert salida.previous.score == 56
    assert salida.target_url == "https://uno.example/"


def test_el_primer_analisis_no_tiene_anterior(db, analizar):
    assert serialize_para_su_dueno(db, analizar("https://uno.example/", 58, 0)).previous is None


def test_el_informe_compartido_no_ensena_el_historico(db, analizar):
    analizar("https://uno.example/", 40, 5)
    actual = analizar("https://uno.example/", 58, 0)

    salida = serialize_analysis(db, actual)

    assert salida.previous is None
    assert salida.repository_id is None
