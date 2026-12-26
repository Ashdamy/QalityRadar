"""Las direcciones que se ensenan no llevan claves."""

import pytest

from app.utils.direcciones import limpiar_direcciones, sin_consulta


@pytest.mark.parametrize(("url", "limpia"), [
    ("https://ana:clave@tienda.com:8080/a/?token=x#y", "https://tienda.com:8080/a/"),
    ("https://tienda.com", "https://tienda.com"),
    ("https://[mal?token=x", "https://[mal"),
])
def test_se_quitan_la_consulta_y_el_usuario(url, limpia):
    assert sin_consulta(url) == limpia


@pytest.mark.parametrize(("texto", "limpio"), [
    ("Miramos https://tienda.com/a?token=x&b=2.", "Miramos https://tienda.com/a."),
    ("La web (tienda.com/?k=1) falla", "La web (tienda.com/) falla"),
    ("Entra en https://ana:clave@tienda.com/a, ya", "Entra en https://tienda.com/a, ya"),
    ("¿Va bien? Sí. En main.py? No", "¿Va bien? Sí. En main.py? No"),
    ("Una frase sin direcciones.", "Una frase sin direcciones."),
    ("https://a.com?a=1", "https://a.com"),
    ("https://203.0.113.7/panel?token=x falla", "https://203.0.113.7/panel falla"),
    ("http://localhost:3000/a?k=1", "http://localhost:3000/a"),
    ("http://[::1]:8000/a?k=1", "http://[::1]:8000/a"),
    ("203.0.113.7:8080/a?k=1", "203.0.113.7:8080/a"),
    (None, None),
])
def test_en_un_texto_solo_cambian_las_direcciones(texto, limpio):
    assert limpiar_direcciones(texto) == limpio
