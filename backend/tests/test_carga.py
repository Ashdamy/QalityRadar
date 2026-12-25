"""Lo que se rompe cuando hay mas de un usuario, mas de un worker o un fallo a medias.

Con una persona y un analisis cada vez nada de esto se nota. Con carga, cada
uno deja algo perdido: un commit que no se analiza, un hueco ocupado, un
contenedor vivo o un analisis que dice "analizando" para siempre.
"""

import subprocess
import threading
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

import httpx
import pytest
import redis
from celery.exceptions import SoftTimeLimitExceeded
from sqlalchemy import delete, select

from app.analyzers.repository import activity
from app.core.database import SessionLocal
from app.models.analysis import Analysis
from app.models.monitor import Monitor
from app.models.repository import Repository
from app.models.user import User
from app.services import analysis_service, monitor_service
from app.services import rate_limit_service as limites
from app.tasks import monitoring
from app.utils import sandbox

_EMAIL = "carga-fixture@example.com"


@pytest.fixture
def contexto():
    def _limpiar():
        with SessionLocal() as db:
            db.execute(delete(User).where(User.email == _EMAIL))
            db.commit()
        limites._client().delete(limites._GLOBAL_RUNNING_KEY)

    _limpiar()
    with SessionLocal() as db:
        usuario = User(id=uuid.uuid4(), email=_EMAIL, password_hash="x")
        db.add(usuario)
        db.flush()
        repo = Repository(
            id=uuid.uuid4(), user_id=usuario.id, github_id=987654999,
            name="carga", full_name="prueba/carga", is_private=False,
        )
        db.add(repo)
        db.commit()
        yield db, usuario.id, repo.id
    _limpiar()


def _analisis(db, user_id, repo_id, **campos) -> uuid.UUID:
    fila = Analysis(
        id=uuid.uuid4(), user_id=user_id, repository_id=repo_id, analysis_type="repository", **campos
    )
    db.add(fila)
    db.commit()
    return fila.id


def _hace(minutos: int) -> datetime:
    return datetime.now(timezone.utc) - timedelta(minutes=minutos)


# --------------------------------------------------------------------------
# Vigilancia
# --------------------------------------------------------------------------


@pytest.fixture
def vigilado(contexto, monkeypatch):
    db, user_id, repo_id = contexto
    monitor = monitor_service.create_monitor(db, user_id, repository_id=repo_id)
    monitor.last_commit_sha = "a" * 40
    db.commit()
    # Solo el de esta prueba: la base puede tener otros.
    monkeypatch.setattr(
        monitor_service, "due_monitors", lambda s: [s.get(Monitor, monitor.id)]
    )
    monkeypatch.setattr(monitor_service, "fetch_latest_commit_sha", lambda *_: "b" * 40)
    return db, user_id, monitor


def test_un_commit_sin_hueco_no_se_pierde(vigilado, monkeypatch):
    """Si no hay hueco, el cambio tiene que seguir pendiente en la vuelta siguiente."""
    db, user_id, monitor = vigilado
    encolados = []
    monkeypatch.setattr(monitoring, "queue_repository_analysis", encolados.append)

    otro = str(uuid.uuid4())
    limites.check_and_reserve_monitor(user_id, otro)
    assert monitoring.check_monitors_task()["disparados"] == 0

    limites.release(user_id, otro)
    assert monitoring.check_monitors_task()["disparados"] == 1
    assert len(encolados) == 1
    db.refresh(monitor)
    assert monitor.last_commit_sha == "b" * 40


def test_el_worker_encuentra_el_analisis_en_cuanto_se_encola(vigilado, monkeypatch):
    """Encolar antes de confirmar deja al worker buscando una fila que no existe."""
    visto = []

    def _como_el_worker(analysis_id):
        with SessionLocal() as otra_sesion:
            visto.append(otra_sesion.get(Analysis, uuid.UUID(analysis_id)) is not None)

    monkeypatch.setattr(monitoring, "queue_repository_analysis", _como_el_worker)
    monitoring.check_monitors_task()
    assert visto == [True]


# --------------------------------------------------------------------------
# Analisis colgados
# --------------------------------------------------------------------------


def _estado(analysis_id) -> str:
    with SessionLocal() as db:
        return db.get(Analysis, analysis_id).status


def test_un_analisis_que_murio_a_medias_se_cierra_y_libera_el_hueco(contexto):
    from app.services.recovery_service import close_stuck_analyses

    db, user_id, repo_id = contexto
    colgado = _analisis(db, user_id, repo_id, status="running", started_at=_hace(60))
    limites.check_and_reserve(user_id, str(colgado))

    close_stuck_analyses(db)

    assert _estado(colgado) == "timeout"
    assert limites.current_usage(user_id)["running"] == 0


def test_no_se_toca_lo_que_sigue_en_marcha_ni_lo_terminado(contexto):
    from app.services.recovery_service import close_stuck_analyses

    db, user_id, repo_id = contexto
    vivo = _analisis(db, user_id, repo_id, status="running", started_at=_hace(5))
    hecho = _analisis(db, user_id, repo_id, status="completed", started_at=_hace(60))

    close_stuck_analyses(db)

    assert _estado(vivo) == "running"
    assert _estado(hecho) == "completed"


def test_uno_en_cola_solo_se_cierra_si_su_reserva_ya_no_existe(contexto):
    """Un reintento conserva la fecha de creacion original: por ella sola
    pareceria llevar dias en cola recien pulsado el boton."""
    from app.services.recovery_service import close_stuck_analyses

    db, user_id, repo_id = contexto
    perdido = _analisis(db, user_id, repo_id, status="pending", created_at=_hace(600))
    reintentado = _analisis(db, user_id, repo_id, status="pending", created_at=_hace(600))
    limites.check_and_reserve(user_id, str(reintentado))

    close_stuck_analyses(db)

    assert _estado(perdido) == "timeout"
    assert _estado(reintentado) == "pending"


def test_la_recuperacion_esta_programada():
    from app.worker import celery_app

    celery_app.loader.import_default_modules()
    programadas = {t["task"] for t in celery_app.conf.beat_schedule.values()}
    assert "qalitiradar.close_stuck_analyses" in programadas
    assert programadas <= set(celery_app.tasks)


@contextmanager
def _clon_de_mentira(*_):
    yield None


def test_al_agotar_el_tiempo_se_cierra_como_timeout(contexto, monkeypatch):
    """El aviso de Celery es una excepcion mas: el `except` de cada analizador
    se lo tragaba, y 30 segundos despues llegaba el corte sin aviso."""
    db, user_id, repo_id = contexto
    analysis_id = _analisis(db, user_id, repo_id, status="pending")

    class Lento:
        def analyze(self, _):
            raise SoftTimeLimitExceeded()

    monkeypatch.setattr(analysis_service, "clone_repository", _clon_de_mentira)
    monkeypatch.setattr(analysis_service, "read_head_commit", lambda _: ("", ""))
    monkeypatch.setattr(analysis_service, "ANALYZERS", (Lento(),))
    analysis_service.run_repository_analysis(str(analysis_id))
    assert _estado(analysis_id) == "timeout"


def test_un_fallo_al_puntuar_no_deja_el_analisis_en_marcha(contexto, monkeypatch):
    db, user_id, repo_id = contexto
    analysis_id = _analisis(db, user_id, repo_id, status="pending")

    def _romper(*_):
        raise RuntimeError("fallo interno")

    monkeypatch.setattr(analysis_service, "clone_repository", _clon_de_mentira)
    monkeypatch.setattr(analysis_service, "read_head_commit", lambda _: ("", ""))
    monkeypatch.setattr(analysis_service, "_analizar_lo_que_se_pueda", lambda *_: [object()])
    monkeypatch.setattr(analysis_service, "_merge_by_dimension", _romper)
    with pytest.raises(RuntimeError):
        analysis_service.run_repository_analysis(str(analysis_id))

    with SessionLocal() as otra:
        fila = otra.scalar(select(Analysis).where(Analysis.id == analysis_id))
        assert fila.status == "failed"
        assert "fallo interno" not in fila.error_message


# --------------------------------------------------------------------------
# Limites con peticiones a la vez
# --------------------------------------------------------------------------


def test_peticiones_a_la_vez_no_se_saltan_el_limite(monkeypatch):
    user_id = uuid.uuid4()
    salida = threading.Barrier(12)
    aceptadas = []
    contar = redis.Redis.zcard

    def _contar_despacio(self, clave):
        # Da tiempo a que todas cuenten antes de que ninguna se apunte.
        total = contar(self, clave)
        time.sleep(0.02)
        return total

    monkeypatch.setattr(redis.Redis, "zcard", _contar_despacio)

    def _pedir():
        salida.wait()
        try:
            marca = str(uuid.uuid4())
            limites.check_and_reserve(user_id, marca)
            aceptadas.append(marca)
        except limites.RateLimitExceeded:
            pass

    hilos = [threading.Thread(target=_pedir) for _ in range(12)]
    try:
        for h in hilos:
            h.start()
        for h in hilos:
            h.join()
        assert len(aceptadas) == limites.MAX_CONCURRENT
    finally:
        for marca in aceptadas:
            limites.release(user_id, marca)
        limites._client().delete(limites._HISTORY_KEY.format(user_id=user_id))


# --------------------------------------------------------------------------
# Contenedores y GitHub
# --------------------------------------------------------------------------


def test_al_agotar_el_tiempo_se_mata_el_contenedor(tmp_path, monkeypatch):
    """Matar el cliente de docker no mata el contenedor, que seguiria con sus 512 MB."""
    ordenes = []

    def _ejecutar(orden, **kwargs):
        ordenes.append(orden)
        if orden[1] == "run":
            raise subprocess.TimeoutExpired(orden, kwargs["timeout"])

    monkeypatch.setattr(sandbox.subprocess, "run", _ejecutar)
    assert sandbox.run_in_sandbox("alpine:3.20", ["sh"], tmp_path, timeout_seconds=1).timed_out

    nombre = ordenes[0][ordenes[0].index("--name") + 1]
    assert ordenes[1] == ["docker", "rm", "-f", nombre]


def test_un_token_revocado_no_deja_sin_datos_de_actividad(monkeypatch):
    """Sin token son 60 peticiones por hora para todo el servidor; con uno que
    ya no vale, GitHub responde 401 aunque el repositorio sea publico."""
    cabeceras = []

    def _get(url, headers, timeout):
        cabeceras.append(headers.get("Authorization"))
        if headers.get("Authorization"):
            return httpx.Response(401)
        return httpx.Response(200, json={"stargazers_count": 7})

    monkeypatch.setattr(activity.httpx, "get", _get)
    resultado = activity.ActivityAnalyzer("prueba/carga", "gho_revocado").analyze()
    assert resultado.metrics["stars"] == 7
    assert cabeceras == ["Bearer gho_revocado", None]


def test_el_analisis_consulta_github_con_el_token_del_usuario(contexto, monkeypatch):
    from app.utils.crypto import encrypt_token

    db, user_id, repo_id = contexto
    db.get(User, user_id).github_access_token_encrypted = encrypt_token("gho_del_usuario")
    db.commit()
    analysis_id = _analisis(db, user_id, repo_id, status="pending")

    usados = []
    monkeypatch.setattr(analysis_service, "clone_repository", _clon_de_mentira)
    monkeypatch.setattr(analysis_service, "read_head_commit", lambda _: ("", ""))
    monkeypatch.setattr(
        analysis_service, "_analizar_lo_que_se_pueda",
        lambda _, analizadores: usados.append(analizadores[-1]._token) or [],
    )
    analysis_service.run_repository_analysis(str(analysis_id))
    assert usados == ["gho_del_usuario"]
