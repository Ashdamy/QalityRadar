"""Lo que no se puede leer se dice, y nada preparado atasca el analisis."""

import time

import pytest

from app.analyzers.base import tabla_de_toml
from app.analyzers.repository.code_quality import CodeQualityAnalyzer
from app.analyzers.repository.paquetes import recoger_paquetes
from app.analyzers.repository.sin_dependencias import _pyproject_declara
from app.analyzers.repository.tipo_de_proyecto import es_libreria
from app.analyzers.url.html import bloques, contenido, html_manejable
from app.analyzers.url.page_quality import (
    AccessibilityAnalyzer, CompatibilityAnalyzer, PerformanceAnalyzer, UsabilityAnalyzer,
)
from app.analyzers.url.security_headers import SecurityHeadersAnalyzer
from app.services.comprobaciones import SIN_LEER, confianza_del_repositorio, sin_comprobar
from app.services.veredicto import calcular_veredicto
from app.utils.safe_http import FetchResult

BUENO = "def suma(a, b):\n    return a + b\n"
ROTO = "def f(:\n    pass\n"


def _calidad(raiz, archivos):
    for nombre, texto in archivos.items():
        (raiz / nombre).parent.mkdir(parents=True, exist_ok=True)
        (raiz / nombre).write_text(texto, encoding="utf-8")
    return CodeQualityAnalyzer().analyze(raiz)


def _aviso(resultado):
    return next((f for f in sin_comprobar({"maintainability": resultado.metrics}) if f["id"] == SIN_LEER), None)


def test_un_archivo_que_no_se_puede_leer_se_nombra_y_baja_la_confianza(tmp_path):
    entero = _calidad(tmp_path / "a", {"bueno.py": BUENO})
    a_medias = _calidad(tmp_path / "b", {"bueno.py": BUENO, "raro.py": ROTO})

    assert _aviso(entero) is None
    aviso = _aviso(a_medias)
    assert "raro.py" in aviso["detail"] and aviso["essential"]
    assert confianza_del_repositorio([a_medias]) < confianza_del_repositorio([entero])


def test_con_mucho_codigo_sin_leer_no_hay_apto(tmp_path):
    aviso = _aviso(_calidad(tmp_path, {"bueno.py": BUENO, "raro.py": ROTO}))
    assert calcular_veredicto(90, [], 90, [aviso])["nivel"] == "apto_condicionado"


def test_un_archivo_suelto_se_avisa_sin_quitar_el_apto(tmp_path):
    aviso = _aviso(_calidad(tmp_path, {"bueno.py": BUENO * 50, "raro.py": ROTO}))
    assert not aviso["essential"]
    assert calcular_veredicto(90, [], 90, [aviso])["nivel"] == "apto"


def test_las_pruebas_y_los_ejemplos_rotos_no_cuentan(tmp_path):
    assert _aviso(_calidad(tmp_path, {"bueno.py": BUENO, "tests/raro.py": ROTO, "examples/x.py": ROTO})) is None


def test_se_lee_la_sintaxis_de_python_3_12(tmp_path):
    """El servidor usaba 3.11 y daba por rotos los proyectos modernos."""
    moderno = 'type Edad = int\n\n\ndef primero[T](cosas: list[T]) -> T:\n    return cosas[0]\n\n\nx = f"{"a"}"\n'
    assert _aviso(_calidad(tmp_path, {"moderno.py": moderno})) is None


def test_se_lee_la_sintaxis_de_python_3_14(tmp_path):
    moderno = 'try:\n    x = t"{1}"\nexcept KeyError, errores.Otro:\n    pass\n'
    assert _aviso(_calidad(tmp_path, {"moderno.py": moderno})) is None


# --- pyproject.toml ---


def test_una_clave_sin_fin_no_atasca_a_nadie(tmp_path):
    texto = "a." * 100_000 + 'a = 1\n[build-system]\n[project]\nname = "x"\ndependencies = ["flask==2.0"]\n'
    (tmp_path / "pyproject.toml").write_text(texto, encoding="utf-8")
    inicio = time.perf_counter()
    assert es_libreria(tmp_path) is True
    assert _pyproject_declara(texto) is True
    assert [p.name for p in recoger_paquetes(tmp_path)] == ["flask"]
    assert time.perf_counter() - inicio < 5


@pytest.mark.parametrize("texto", ["project = 1\ntool = 2", "[tool]\npoetry = 3", "project = []\n[build-system]", "= mal"])
def test_un_pyproject_raro_no_tumba_el_analisis(tmp_path, texto):
    (tmp_path / "pyproject.toml").write_text(texto, encoding="utf-8")
    es_libreria(tmp_path)
    _pyproject_declara(texto)
    recoger_paquetes(tmp_path)


def test_lo_que_no_es_toml_no_es_nada():
    assert tabla_de_toml("= mal") is None
    assert tabla_de_toml("a = 1") == {"a": 1}


def test_un_complemento_de_django_se_usa_sin_importarlo(tmp_path):
    archivos = {
        "pyproject.toml": '[build-system]\n[project]\nname = "x"\ndependencies = ["django"]\n',
        "x/settings.py": 'INSTALLED_APPS = [\n    "django.contrib.admin",\n    "allauth.account",\n]\nZONA = "black"\n',
        "requirements.txt": "django-allauth==0.50\nblack==24.1.0\n",
    }
    for nombre, texto in archivos.items():
        (tmp_path / nombre).parent.mkdir(exist_ok=True)
        (tmp_path / nombre).write_text(texto, encoding="utf-8")
    dev = {p.name: p.dev for p in recoger_paquetes(tmp_path) if p.archivo == "requirements.txt"}
    assert dev == {"django-allauth": False, "black": True}


# --- paginas web ---


def test_una_pagina_normal_no_se_toca():
    html = '<html lang="es"><a title="1 < 2" href="/x">hola</a><script>if (a<b && c<d) f()</script></html>\n'
    assert html_manejable(html) == html


def test_los_bloques_son_los_mismos_que_se_ven():
    html = '<TABLE><tr></TABLE> <table a="1">x</table> <table>sin cerrar'
    assert list(bloques(html, "table")) == ["<TABLE><tr></TABLE>", '<table a="1">x</table>']
    assert contenido('<a href="x">hola <b>tú</b></a>') == "hola <b>tú</b>"


@pytest.mark.parametrize(
    "trozo",
    ["<script ", '<script src="', "<table ", "<a>", "<title>", "<label ", "<", '<link rel="icon', "<html "],
)
def test_una_pagina_preparada_no_atasca_el_analisis(trozo):
    texto = trozo * (500_000 // len(trozo))
    pagina = FetchResult(url="https://x.test/", status_code=200, headers={}, text=texto,
                         elapsed_seconds=0.1, content_bytes=len(texto))
    inicio = time.perf_counter()
    for analizador in (PerformanceAnalyzer, AccessibilityAnalyzer, UsabilityAnalyzer, CompatibilityAnalyzer,
                       SecurityHeadersAnalyzer):
        analizador().analyze(pagina)
    assert time.perf_counter() - inicio < 15
