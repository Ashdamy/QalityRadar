"""El informe en PDF: el camino de la nota y que ningun analisis lo rompa."""

import re
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from app.services.informe_pdf.camino import camino
from app.services.informe_pdf.dibujo import letras_que_hay
from app.services.report_service import build_analysis_report
from tests.pdf_texto import paginas_del_pdf


def _fila(nombre, nota, peso=0.5, partes=None):
    return SimpleNamespace(name=nombre, score=nota, weight=peso, raw_metrics=None, subcharacteristics=partes)


def _parte(nombre, puntos, maximo, iso=True):
    return {"name": nombre, "earned": puntos, "max": maximo, "measured": puntos is not None, "iso": iso}


def _arreglo(clave, gravedad, sube, dimension="security", **otros):
    return {"id": clave, "severity": gravedad, "gains": sube, "dimension": dimension, "requires": None, **otros}


def _hallazgo(gravedad="medium", titulo="Falta la licencia", **otros):
    return SimpleNamespace(**{
        "severity": gravedad, "type": "security", "title": titulo, "description": "Una frase.", "file_path": None,
        "url": None, "recommendation": "Haz esto.", **otros,
    })


def _analisis(nota=50, tipo="repository", **otros):
    ahora = datetime.now(timezone.utc)
    return SimpleNamespace(**{
        "overall_score": nota, "confidence_level": None if nota is None else 90, "completed_at": ahora,
        "created_at": ahora, "summary_text": None, "commit_hash": None, "analysis_type": tipo, **otros,
    })


def _paginas(analisis, filas=(), hallazgos=(), nombre="ana/tienda", url=None) -> list[str]:
    """Lo escrito en cada pagina, un trozo por linea y sin las ordenes de dibujo."""
    return ["\n".join(re.findall(r"\((.*?)\) Tj", p)) for p in _dibujos(analisis, filas, hallazgos, nombre, url)]


def _dibujos(analisis, filas=(), hallazgos=(), nombre="ana/tienda", url=None) -> list[str]:
    pdf = build_analysis_report(
        repository_full_name=nombre, url=url, analysis=analisis, dimensions=list(filas), findings=list(hallazgos)
    )
    return paginas_del_pdf(pdf)


SEGURIDAD = [_parte("Confidencialidad", 20, 50), _parte("Integridad", 0, 40), _parte("Extra", 5, 10, iso=False),
             _parte("No repudio", None, None)]


# --- El camino ----------------------------------------------------------------


def test_primero_lo_grave_y_despues_lo_que_mas_suma():
    filas = [_fila("security", 60), _fila("reliability", 60)]
    pasos = camino("repository", 60, filas, [
        _arreglo("poco", "medium", {"security": 4}),
        _arreglo("mucho", "low", {"security": 20}),
        _arreglo("grave", "high", {"security": 2}),
    ], True)

    assert [p.arreglo["id"] for p in pasos] == ["grave", "mucho", "poco"]
    assert [p.numero for p in pasos] == [1, 2, 3]
    assert [round(p.nota, 1) for p in pasos] == [61, 71, 73]


def test_mientras_quede_un_grave_la_nota_no_pasa_de_su_tope():
    filas = [_fila("security", 90), _fila("reliability", 90)]
    primero, segundo = camino("repository", 70, filas, [
        _arreglo("uno", "high", {"security": 5}), _arreglo("dos", "high", {"security": 5}),
    ], True)

    assert primero.nota == 70 and not primero.se_nota
    assert segundo.nota == 95


def test_un_critico_en_el_codigo_escala_la_nota_en_vez_de_cortarla():
    """Lo mismo que hace `scoring_service` al puntuar."""
    filas = [_fila("security", 40), _fila("reliability", 60)]
    primero, segundo = camino("repository", 20, filas, [
        _arreglo("a", "critical", {"security": 10}), _arreglo("b", "critical", {"security": 10}),
    ], True)

    assert primero.nota == pytest.approx(55 * 0.4)
    assert segundo.nota == pytest.approx(60)


def test_en_el_combinado_cada_lado_vale_la_mitad():
    filas = [_fila("codigo:security", 60, 1), _fila("produccion:security", 80, 1)]
    (paso,) = camino("combined", 70, filas, [
        _arreglo("x", "low", {"produccion:security": 10}, "produccion:security")
    ], True)
    assert paso.sube == pytest.approx(5)


@pytest.mark.parametrize(("nota", "simulable"), [(None, True), (50, False)])
def test_sin_poder_calcularlo_no_se_prometen_puntos(nota, simulable):
    (paso,) = camino("repository", nota, [], [_arreglo("x", "low", {})], simulable)
    assert paso.sube is None and paso.nota is None


# --- Las paginas --------------------------------------------------------------


@pytest.mark.parametrize("tipo", ["repository", "url", "combined"])
@pytest.mark.parametrize("nota", [None, 0, 100])
@pytest.mark.parametrize("hallazgos", [[], [_hallazgo("critical"), _hallazgo("low")]])
def test_sale_para_cualquier_analisis(tipo, nota, hallazgos):
    lados = ["codigo:", "produccion:"] if tipo == "combined" else [""]
    for partes in (None, [], SEGURIDAD):
        filas = [_fila(f"{lado}{n}", nota or 0, partes=partes) for lado in lados for n in ("security", "otra_nueva")]
        analisis = _analisis(nota, tipo, raw_data={"repository_score": nota, "url_score": 40})
        portada, *resto = _paginas(analisis, filas, hallazgos)
        assert "ana/tienda" in portada
        assert any("arreglar" in p for p in resto) == bool(hallazgos)
        assert "Sobre este an" in resto[-1]


def test_la_portada_pone_nota_problemas_y_lo_que_no_se_miro():
    portada = _paginas(
        _analisis(62), [_fila("security", 70), _fila("functional_suitability", 54)],
        [_hallazgo("high"), _hallazgo(titulo="Otra cosa")],
    )[0]

    assert "Un problema grave frena el" in portada
    assert {"62", "70", "54", "1", "2"} <= set(portada.splitlines())


def test_el_espaciado_del_numero_grande_no_se_contagia():
    """En el PDF dura hasta que otro lo cambie: encimaba las letras de toda la portada."""
    espaciados = re.findall(r"(-?[\d.]+) Tc", _dibujos(_analisis(62))[0])
    assert espaciados == ["-9", "0"]


def test_un_analisis_sin_problemas_no_lleva_hoja_de_arreglos():
    texto = "".join(_paginas(_analisis(100), [_fila("security", 100, partes=SEGURIDAD)]))
    assert "arreglar" not in texto and "El camino" not in texto


def test_lo_que_suma_sin_ser_de_la_norma_se_distingue():
    texto = "".join(_paginas(_analisis(25), [_fila("security", 25, partes=SEGURIDAD)]))
    assert "Miramos 2 de los 3 aspectos de la norma" in texto
    assert "Cuenta para la nota, aunque no es un aspecto de la norma" in texto


def test_textos_enormes_raros_o_con_marcado_no_lo_rompen():
    malo = _hallazgo(
        "high", "<b>&" + "sin_espacios" * 30, description="日本 \U0001F600 <font size=900>" + "largo " * 3000,
        recommendation="<para>" + "x" * 5000, file_path="/a/" + "b" * 900,
    )
    paginas = _paginas(
        _analisis(50, summary_text="</para>" * 900), [_fila("security", 50, partes=SEGURIDAD)], [malo] * 9,
        nombre="<b>" + "w" * 600,
    )
    texto = "".join(paginas)
    assert "font size=900" in texto  # escrito, no interpretado


def test_las_fuentes_tienen_lo_que_se_escribe_en_espanol():
    assert not {c for c in "áéíóúüñÁÉÍÓÚÑ¿¡«»—…\u00a0*" if ord(c) not in letras_que_hay()}


def test_la_direccion_sale_sin_la_consulta():
    """Puede llevar una clave, y el PDF se comparte."""
    texto = "".join(_paginas(_analisis(tipo="url"), nombre=None, url="https://yo:clave@tienda.com/a/?token=secreto"))
    assert "tienda.com/a" in texto
    assert not re.search("secreto|clave", texto)
