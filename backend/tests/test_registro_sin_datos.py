"""Los errores de la base van al registro del servidor: sin los datos de nadie."""

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.core.database import engine


def test_un_error_de_la_base_no_lleva_los_valores():
    with engine.connect() as conexion, pytest.raises(DBAPIError) as fallo:
        conexion.execute(text("INSERT INTO tabla_que_no_existe (ip) VALUES (:ip)"), {"ip": "203.0.113.7"})
    assert "203.0.113.7" not in str(fallo.value)
