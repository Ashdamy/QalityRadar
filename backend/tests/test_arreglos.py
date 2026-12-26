"""Los puntos que se prometen por arreglar algo tienen que ser los que se ganan."""

import ast
import re
import tempfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.analyzers.repository.code_patterns import GRUPOS, _hallazgo
from app.analyzers.repository.dependencies import DependenciesAnalyzer
from app.analyzers.repository.documentation import DocumentationAnalyzer
from app.analyzers.repository.portability import PortabilityAnalyzer
from app.analyzers.repository.security_basics import SecurityBasicsAnalyzer
from app.analyzers.url.page_quality import (
    AccessibilityAnalyzer,
    CompatibilityAnalyzer,
    PerformanceAnalyzer,
    UsabilityAnalyzer,
)
from app.analyzers.url.security_headers import SecurityHeadersAnalyzer
from app.services.arreglos import REGLAS_REPOSITORIO, REGLAS_URL, calcular_arreglos, regla_para
from app.services.medicion_navegador_service import hallazgos_de_axe
from app.services.scoring_service import (
    REPOSITORY_WEIGHTS,
    URL_WEIGHTS,
    score_dimension,
    score_url_dimension,
)
from app.utils.safe_http import FetchResult
from app.utils.texto import concordar, sin_tildes

ANALIZADORES = Path(__file__).parent.parent / "app" / "analyzers"
DE_URL = (SecurityHeadersAnalyzer, PerformanceAnalyzer, AccessibilityAnalyzer, UsabilityAnalyzer, CompatibilityAnalyzer)

_SITIO = {"donde": "a.js:1", "cwe": None, "mensaje": ""}

# Una pagina como example.com: correcta, pero sin casi nada de lo recomendado.
PAGINA = (
    '<!doctype html><html lang="es"><head><title>Dominio de ejemplo</title><meta charset="utf-8">'
    "</head><body><div><p>Este dominio es para ejemplos.</p></div></body></html>"
)


def _descargada(html=PAGINA, headers=None, url="https://ejemplo.test/", segundos=0.4) -> FetchResult:
    return FetchResult(
        url=url, status_code=200, headers=headers or {}, text=html,
        elapsed_seconds=segundos, content_bytes=len(html), redirect_chain=[url],
    )


def _analizar_url(pagina: FetchResult):
    """Dimensiones y hallazgos como los guardaria un analisis de verdad."""
    resultados = [a().analyze(pagina) for a in DE_URL]
    dimensiones = [
        SimpleNamespace(
            name=r.dimension, raw_metrics=r.metrics, weight=URL_WEIGHTS[r.dimension],
            score=score_url_dimension(r.dimension, r.metrics),
        )
        for r in resultados
    ]
    return dimensiones, [_fila(f) for r in resultados for f in r.findings]


def _fila(f):
    return SimpleNamespace(
        type=f.type, severity=f.severity, title=f.title, description=f.description,
        file_path=f.file_path, url=f.url, recommendation=f.recommendation,
    )


def _por_id(arreglos):
    return {a["id"]: a for a in arreglos}


def _notas(dimensiones):
    return {d.name: d.score for d in dimensiones}


# --- Que no se quede ningun hallazgo sin regla ------------------------------------


def _titulos(carpeta: str) -> list[str]:
    """Los titulos escritos en los analizadores, con un 3 en cada hueco."""
    titulos = []
    for archivo in (ANALIZADORES / carpeta).glob("*.py"):
        for nodo in ast.walk(ast.parse(archivo.read_text(encoding="utf-8"))):
            if not (isinstance(nodo, ast.Call) and getattr(nodo.func, "id", "") == "FindingData"):
                continue
            titulo = next(k.value for k in nodo.keywords if k.arg == "title")
            if isinstance(titulo, ast.Constant):
                titulos.append(titulo.value)
            elif isinstance(titulo, ast.JoinedStr):
                titulos.append("".join(
                    str(p.value) if isinstance(p, ast.Constant) else "3" for p in titulo.values
                ))
            else:
                # Los de Semgrep salen de una tabla, no de un texto escrito aqui.
                assert archivo.name == "code_patterns.py", f"titulo que no se sabe leer en {archivo.name}"
                titulos += [_hallazgo(g, s, [_SITIO]).title for g in GRUPOS for s in ("critical", "high", "medium", "low")]
    return titulos


@pytest.mark.parametrize("titulo", _titulos("url"))
def test_cada_hallazgo_de_url_tiene_su_regla(titulo):
    assert regla_para(titulo, url=True) is not None


@pytest.mark.parametrize("titulo", _titulos("repository"))
def test_cada_hallazgo_de_repositorio_tiene_su_regla(titulo):
    assert regla_para(titulo, url=False) is not None


@pytest.mark.parametrize("reglas", [REGLAS_URL, REGLAS_REPOSITORIO])
def test_los_identificadores_no_se_repiten(reglas):
    assert len({r.id for r in reglas}) == len(reglas)


# --- Que los puntos sean de verdad ------------------------------------------------


@pytest.mark.parametrize(
    "arreglo, despues",
    [
        ("csp", {"headers": {"content-security-policy": "default-src 'self'"}}),
        ("hsts", {"headers": {"strict-transport-security": "max-age=31536000; includeSubDomains"}}),
        ("incrustacion", {"headers": {"x-frame-options": "DENY"}}),
        ("nosniff", {"headers": {"x-content-type-options": "nosniff"}}),
        ("cache", {"headers": {"cache-control": "public, max-age=3600"}}),
        ("movil", {"html": PAGINA.replace("</head>", '<meta name="viewport" content="width=device-width"></head>')}),
        ("h1", {"html": PAGINA.replace("<div>", "<div><h1>Ejemplo</h1>")}),
        ("main", {"html": PAGINA.replace("<div>", "<main>").replace("</div>", "</main>")}),
        ("icono", {"html": PAGINA.replace("</head>", '<link rel="icon" href="/i.svg"></head>')}),
        ("descripcion", {"html": PAGINA.replace("</head>", '<meta name="description" content="x"></head>')}),
        ("og", {"html": PAGINA.replace("</head>", '<meta property="og:title" content="x"></head>')}),
    ],
)
def test_los_puntos_prometidos_son_los_que_da_volver_a_analizar(arreglo, despues):
    dimensiones, hallazgos = _analizar_url(_descargada())
    arreglos, simulable = calcular_arreglos(
        analysis_type="url", dimensiones=dimensiones, hallazgos=hallazgos
    )
    assert simulable is True

    nuevas, _ = _analizar_url(_descargada(**despues))
    ganado = {
        d: round(nota - _notas(dimensiones)[d], 2)
        for d, nota in _notas(nuevas).items()
        if nota != _notas(dimensiones)[d]
    }
    assert _por_id(arreglos)[arreglo]["gains"] == ganado


def test_el_codigo_que_se_ofrece_para_copiar_resuelve_el_hallazgo():
    """Se pega cada fragmento tal cual y el hallazgo tiene que desaparecer."""
    _, hallazgos = _analizar_url(_descargada())
    for regla in {regla_para(h.title, url=True).id: regla_para(h.title, url=True) for h in hallazgos}.values():
        if not regla.codigo:
            continue
        if regla.codigo.startswith("<"):
            donde = "</head>" if regla.codigo.startswith(("<meta", "<link")) else "</body>"
            arreglada = _descargada(html=PAGINA.replace(donde, regla.codigo + donde))
        else:
            nombre, valor = regla.codigo.split(": ", 1)
            arreglada = _descargada(headers={nombre.lower(): valor})
        quedan = {regla_para(h.title, url=True).id for h in _analizar_url(arreglada)[1]}
        assert regla.id not in quedan, regla.id


def test_varios_arreglos_suman_lo_mismo_que_todos_a_la_vez():
    """La pantalla suma los puntos de lo marcado: tiene que dar lo mismo."""
    dimensiones, hallazgos = _analizar_url(_descargada())
    arreglos, _ = calcular_arreglos(analysis_type="url", dimensiones=dimensiones, hallazgos=hallazgos)

    juntos = {}
    for d in dimensiones:
        metricas = dict(d.raw_metrics)
        for a in arreglos:
            cambios = next(r for r in REGLAS_URL if r.id == a["id"]).cambia
            metricas.update({k: v for k, v in cambios.items() if k in metricas})
        juntos[d.name] = score_url_dimension(d.name, metricas)

    for nombre, nota in _notas(dimensiones).items():
        assert nota + sum(a["gains"].get(nombre, 0) for a in arreglos) == pytest.approx(juntos[nombre])


def test_sin_https_lo_demas_de_seguridad_depende_de_activarlo():
    dimensiones, hallazgos = _analizar_url(_descargada(url="http://ejemplo.test/"))
    arreglos = _por_id(calcular_arreglos(
        analysis_type="url", dimensiones=dimensiones, hallazgos=hallazgos
    )[0])
    assert arreglos["csp"]["requires"] == "https"
    assert arreglos["csp"]["gains"]["security"] == 21
    assert arreglos["https"]["requires"] is None
    # Lo que no es de seguridad no depende del canal.
    assert arreglos["movil"]["requires"] is None


def test_lo_mas_grave_y_lo_que_mas_puntua_va_primero():
    dimensiones, hallazgos = _analizar_url(_descargada())
    arreglos, _ = calcular_arreglos(analysis_type="url", dimensiones=dimensiones, hallazgos=hallazgos)
    assert [a["id"] for a in arreglos[:2]] == ["csp", "movil"]
    assert arreglos[0]["severity"] == "high"
    bajos = [a["id"] for a in arreglos if a["severity"] == "low"]
    assert bajos[0] == "main"


# --- Analisis que no se pueden simular --------------------------------------------


def test_si_la_nota_guardada_no_se_puede_recalcular_no_se_prometen_puntos():
    """Un analisis puntuado con una rubrica anterior."""
    dimensiones, hallazgos = _analizar_url(_descargada())
    dimensiones[0].score += 10
    arreglos, simulable = calcular_arreglos(
        analysis_type="url", dimensiones=dimensiones, hallazgos=hallazgos
    )
    assert simulable is False
    assert arreglos and all(a["gains"] == {} for a in arreglos)


def test_sin_metricas_guardadas_tampoco():
    dimensiones, hallazgos = _analizar_url(_descargada())
    dimensiones[0].raw_metrics = None
    assert calcular_arreglos(analysis_type="url", dimensiones=dimensiones, hallazgos=hallazgos)[1] is False


# --- Medicion en navegador --------------------------------------------------------


def test_las_violaciones_de_axe_se_arreglan_juntas():
    violaciones = [
        {"id": "color-contrast", "impact": "serious", "nodes": 2, "help": "Contraste"},
        {"id": "image-alt", "impact": "critical", "nodes": 1, "help": "Imagen sin alt"},
    ]
    browser = {"status": "ok", "axe": {"violations": violaciones, "passes": 20}}
    dimensiones, hallazgos = _analizar_url(_descargada())
    for d in dimensiones:
        if d.name in ("performance", "accessibility"):
            d.score = score_url_dimension(d.name, {**d.raw_metrics, "browser": browser})
    hallazgos += [_fila(f) for f in hallazgos_de_axe(violaciones, "https://ejemplo.test/")]

    arreglos, simulable = calcular_arreglos(
        analysis_type="url", dimensiones=dimensiones, hallazgos=hallazgos, browser=browser
    )
    assert simulable is True
    axe = _por_id(arreglos)["axe"]
    assert axe["severity"] == "high"
    assert len(axe["items"]) == 2
    antes = next(d.score for d in dimensiones if d.name == "accessibility")
    assert antes + axe["gains"]["accessibility"] == 100


# --- Repositorios y combinado -----------------------------------------------------


def _analizar_repositorio():
    with tempfile.TemporaryDirectory() as carpeta:
        raiz = Path(carpeta)
        (raiz / "app.py").write_text("import flask\n", encoding="utf-8")
        resultados = [a().analyze(raiz) for a in (DocumentationAnalyzer, PortabilityAnalyzer)]
    dimensiones = [
        SimpleNamespace(
            name=r.dimension, raw_metrics=r.metrics, weight=REPOSITORY_WEIGHTS[r.dimension],
            score=score_dimension(r.dimension, r.metrics, []),
        )
        for r in resultados
    ]
    return dimensiones, [_fila(f) for r in resultados for f in r.findings]


def test_un_arreglo_no_promete_puntos_por_metricas_que_no_se_recogen():
    """En los analisis antiguos, el dato del lockfile no llegaba a seguridad.

    Su nota guardada no lo tuvo en cuenta, asi que tampoco se promete subirla.
    """
    dimensiones, hallazgos = _analizar_repositorio()
    seguridad = {"code_files_scanned": 1}
    dimensiones.append(SimpleNamespace(
        name="security", raw_metrics=seguridad, weight=0.2, score=score_dimension("security", seguridad, [])
    ))
    arreglos = _por_id(calcular_arreglos(
        analysis_type="repository", dimensiones=dimensiones, hallazgos=hallazgos
    )[0])
    assert set(arreglos["lockfile"]["gains"]) == set(arreglos["contenedor"]["gains"]) == {"portability"}


def test_el_lockfile_suma_en_portabilidad_y_en_seguridad():
    dimensiones, hallazgos = _analizar_repositorio()
    with tempfile.TemporaryDirectory() as carpeta:
        raiz = Path(carpeta)
        (raiz / "app.py").write_text("import flask\n", encoding="utf-8")
        resultados = [a().analyze(raiz) for a in (SecurityBasicsAnalyzer, DependenciesAnalyzer)]
    seguridad = {k: v for r in resultados for k, v in r.metrics.items()}
    dimensiones.append(SimpleNamespace(
        name="security", raw_metrics=seguridad, weight=0.2, score=score_dimension("security", seguridad, [])
    ))
    hallazgos += [_fila(f) for r in resultados for f in r.findings]

    arreglos, simulable = calcular_arreglos(
        analysis_type="repository", dimensiones=dimensiones, hallazgos=hallazgos
    )
    assert simulable is True
    # Un solo arreglo, aunque lo puntuen dos caracteristicas.
    assert [a["id"] for a in arreglos].count("lockfile") == 1
    assert _por_id(arreglos)["lockfile"]["gains"].keys() == {"portability", "security"}


def test_las_dependencias_vulnerables_son_un_solo_arreglo():
    """Los 18 puntos llegan cuando no queda ninguna, no uno a uno."""
    metricas = {"code_files_scanned": 3, "vulnerability_scan_status": "ok", "vulnerable_dependency_count": 2}
    dimension = SimpleNamespace(
        name="security", raw_metrics=metricas, weight=0.2, score=score_dimension("security", metricas, [])
    )
    hallazgos = [
        SimpleNamespace(type="dependency", severity="high", title=f"Dependencia vulnerable: {n} 1.0",
                        description="", file_path=None, url=None, recommendation=None)
        for n in ("flask", "jinja2")
    ]
    arreglos, _ = calcular_arreglos(
        analysis_type="repository", dimensiones=[dimension], hallazgos=hallazgos
    )
    assert len(arreglos) == 1
    assert arreglos[0]["title"] == "Dependencias con vulnerabilidades conocidas"
    assert len(arreglos[0]["items"]) == 2
    assert arreglos[0]["gains"] == {"security": 18}


def _dependencia(nombre, sitio, arreglo="Actualiza."):
    return SimpleNamespace(type="dependency", severity="high", title=f"Dependencia vulnerable: {nombre}",
                           description="Tiene un fallo.", file_path=sitio, url=None, recommendation=arreglo)


def _unico_arreglo(*hallazgos):
    arreglos, _ = calcular_arreglos(analysis_type="repository", dimensiones=[], hallazgos=list(hallazgos))
    assert len(arreglos) == 1
    return arreglos[0]


def test_cada_caso_dice_su_arreglo_si_no_es_el_mismo_para_todos():
    a = _unico_arreglo(_dependencia("flask", "a.txt", "Sube a la 3."), _dependencia("jinja2", "b.txt", "Quitala."))
    assert a["recommendation"] is None
    assert [(c["title"], c["recommendation"], c["places"]) for c in a["items"]] == [
        ("flask", "Sube a la 3.", ["a.txt"]), ("jinja2", "Quitala.", ["b.txt"]),
    ]
    assert a["places"] == [] and a["serious_count"] == 2


def test_lo_que_es_igual_para_todos_se_dice_una_vez():
    a = _unico_arreglo(_dependencia("flask", "a.txt"), _dependencia("jinja2", "b.txt"))
    assert (a["description"], a["recommendation"]) == ("Tiene un fallo.", "Actualiza.")
    assert all(c["description"] is None and c["recommendation"] is None for c in a["items"])


def test_el_mismo_fallo_en_varios_sitios_es_un_caso():
    a = _unico_arreglo(_dependencia("flask", "a.txt"), _dependencia("flask", "b.txt"))
    assert a["items"] == [] and a["places"] == ["a.txt", "b.txt"]


def test_en_el_combinado_cada_arreglo_es_de_su_lado():
    de_url, hallazgos_url = _analizar_url(_descargada())
    de_codigo, hallazgos_codigo = _analizar_repositorio()
    for d in de_url:
        d.name = f"produccion:{d.name}"
    for d in de_codigo:
        d.name = f"codigo:{d.name}"
    arreglos, simulable = calcular_arreglos(
        analysis_type="combined", dimensiones=de_codigo + de_url, hallazgos=hallazgos_codigo + hallazgos_url
    )
    assert simulable is True
    por_id = _por_id(arreglos)
    assert por_id["produccion:csp"]["gains"] == {"produccion:security": 21}
    assert por_id["codigo:lockfile"]["gains"].keys() == {"codigo:portability"}
    assert por_id["codigo:lockfile"]["dimension"] == "codigo:portability"


@pytest.mark.parametrize("titulo", _titulos("repository"))
def test_un_titulo_guardado_sin_tildes_sigue_teniendo_su_regla(titulo):
    # Los analisis anteriores a las tildes guardan los titulos sin ellas.
    assert regla_para(sin_tildes(titulo), url=False) is not None


@pytest.mark.parametrize("titulo", _titulos("repository") + _titulos("url"))
def test_con_uno_solo_el_titulo_va_en_singular(titulo):
    assert not re.search(r"(?<!\d)1 \w+s\b", concordar(re.sub(r"\b3\b", "1", titulo)))


def test_concordar_no_toca_los_numeros_que_acaban_en_uno():
    assert concordar("Se ejecuta código dinámico en 1 archivos") == "Se ejecuta código dinámico en 1 archivo"
    assert concordar("Hay 21 funciones sin implementar") == "Hay 21 funciones sin implementar"
    assert concordar("1 imágenes se cargan de inmediato") == "1 imagen se carga de inmediato"
