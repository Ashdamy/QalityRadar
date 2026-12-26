"""Que arreglar y cuantos puntos gana cada arreglo.

Los puntos no se estiman: se vuelve a pasar la misma rubrica de scoring_service
sobre las metricas guardadas, cambiando solo lo que el arreglo cambiaria. Si la
rubrica cambia, los puntos cambian con ella, sin una segunda tabla que se quede
desfasada.

Se calcula al leer el analisis, como el veredicto: no hay migracion y vale
tambien para los analisis antiguos. Si con las metricas guardadas no se llega a
la nota guardada (un analisis puntuado con una rubrica anterior), no se prometen
puntos: se listan los arreglos y `simulable` va a False.

Cuanto mejora una metrica: lo justo para que el hallazgo desaparezca, salvo que
la recomendacion pida mas (quien escribe el README que se le pide lo hace con
instalacion y uso). Asi la promesa se queda corta antes que larga.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass, field

from app.analyzers.repository.code_patterns import GRUPOS
from app.services.scoring_service import score_dimension, score_url_dimension
from app.services.medicion_navegador_service import PREFIJO_HALLAZGO as PREFIJO_AXE
from app.utils.texto import concordar, sin_tildes

SEVERIDADES = ("critical", "high", "medium", "low", "info")

# Diferencia admitida entre la nota guardada y la recalculada: solo redondeo.
_TOLERANCIA = 0.05


@dataclass(frozen=True)
class Regla:
    """Como reconocer un hallazgo y que metricas cambia su arreglo."""

    id: str
    titulo: str  # expresion regular sobre el titulo del hallazgo
    dimension: str
    # Un diccionario de metricas, o una funcion que lo calcula a partir de las
    # actuales. Vacio si la rubrica no puntua ese problema.
    cambia: dict | Callable[[dict], dict] = field(default_factory=dict)
    codigo: str | None = None
    # Lo que puede romperse al aplicar el codigo tal cual.
    cuidado: str | None = None
    # Titulo cuando varios hallazgos se arreglan (y puntuan) juntos.
    agrupado: str | None = None


_TITULOS_DE_FALLOS = "|".join(re.escape(sin_tildes(t)) for t, _, _ in GRUPOS.values())
_FALLOS_CONFIRMADOS = rf"^(?:{_TITULOS_DE_FALLOS})$"
_FALLOS_POSIBLES = rf"(?i)^Posible: (?:{_TITULOS_DE_FALLOS})$"


def _axe_resuelto(m: dict) -> dict:
    navegador = m.get("browser") or {}
    axe = navegador.get("axe") or {}
    violaciones = axe.get("violations") or []
    return {
        "browser": {
            **navegador,
            "axe": {**axe, "violations": [], "passes": (axe.get("passes") or 0) + len(violaciones)},
        }
    }


# La primera que encaja gana.
REGLAS_URL: tuple[Regla, ...] = (
    # -- Seguridad ----------------------------------------------------------
    Regla("https", r"^El sitio no usa HTTPS", "security", {"uses_https": True}),
    Regla(
        "hsts", r"^Falta la cabecera HSTS", "security",
        {"has_hsts": True, "hsts_max_age": 31536000, "hsts_includes_subdomains": True},
        codigo="Strict-Transport-Security: max-age=31536000; includeSubDomains",
        cuidado="Incluye includeSubDomains solo si todos tus subdominios funcionan con HTTPS.",
    ),
    Regla(
        "hsts-corto", r"^El HSTS tiene una duración corta", "security", {"hsts_max_age": 31536000},
        codigo="Strict-Transport-Security: max-age=31536000",
    ),
    Regla("contenido-mixto", r"recursos cargados por HTTP", "security", {"mixed_content_count": 0}),
    Regla(
        "csp", r"^Falta la política de seguridad de contenido", "security",
        {
            "has_csp": True, "csp_is_report_only": False, "csp_allows_unsafe_inline": False,
            "csp_allows_unsafe_eval": False, "csp_directives_present": ["default-src"],
        },
        codigo="Content-Security-Policy: default-src 'self'",
        cuidado=(
            "Bloquea los scripts en línea y los de otros dominios. Pruébala antes con "
            "Content-Security-Policy-Report-Only."
        ),
    ),
    Regla("csp-informe", r"^La CSP está en modo solo informe", "security", {"csp_is_report_only": False}),
    Regla("csp-inline", r"^La CSP permite scripts en línea", "security", {"csp_allows_unsafe_inline": False}),
    Regla("csp-eval", r"^La CSP permite evaluar código", "security", {"csp_allows_unsafe_eval": False}),
    Regla(
        "csp-directivas", r"^La CSP deja fuera directivas", "security",
        {"csp_directives_present": ["default-src", "object-src", "base-uri", "frame-ancestors", "form-action"]},
    ),
    Regla(
        "incrustacion", r"^El sitio puede incrustarse", "security", {"has_x_frame_options": True},
        codigo="X-Frame-Options: DENY",
        cuidado="Usa SAMEORIGIN si tu propia web se muestra a sí misma dentro de un iframe.",
    ),
    Regla("cookies-httponly", r"cookies son accesibles desde JavaScript", "security",
          {"cookies_without_httponly": 0}, codigo="Set-Cookie: nombre=valor; HttpOnly"),
    Regla("cookies-secure", r"cookies pueden enviarse sin cifrar", "security",
          {"cookies_without_secure": 0}, codigo="Set-Cookie: nombre=valor; Secure"),
    Regla("cookies-samesite", r"cookies sin política SameSite", "security",
          {"cookies_without_samesite": 0}, codigo="Set-Cookie: nombre=valor; SameSite=Lax"),
    Regla("sri", r"scripts externos sin verificación", "security", {"external_scripts_without_sri": 0}),
    Regla("cors", r"permite peticiones desde cualquier origen", "security", {"cors_allows_any_origin": False}),
    Regla("formulario-http", r"formulario que envía datos por HTTP", "security", {"form_posts_over_http": False}),
    Regla("nosniff", r"^Falta X-Content-Type-Options", "security", {"has_x_content_type_options": True},
          codigo="X-Content-Type-Options: nosniff"),
    Regla("version", r"^El servidor revela su versión", "security",
          {"leaks_server_version": False, "leaks_powered_by": False}),
    # -- Eficiencia ---------------------------------------------------------
    Regla("respuesta-lenta", r"^El servidor tarda", "performance", {"response_seconds": 2.0}),
    Regla("compresion", r"^La respuesta no viaja comprimida", "performance", {"uses_compression": True}),
    Regla("cache", r"^No hay cabeceras de caché", "performance", {"has_cache_control": True},
          codigo="Cache-Control: public, max-age=3600",
          cuidado="No lo uses en páginas con datos de cada usuario: ahí va private o no-store."),
    Regla("scripts-bloqueantes", r"scripts que bloquean el dibujado", "performance",
          {"render_blocking_scripts": 0}, codigo='<script src="/app.js" defer></script>'),
    Regla("estilos", r"hojas de estilo en la cabecera", "performance", {"render_blocking_styles": 2}),
    Regla("terceros", r"dominios de terceros", "performance", {"third_party_origin_count": 4}),
    Regla("lazy", r"imágenes se cargan de inmediato", "performance", {"images_without_lazy_loading": 0},
          codigo='<img src="foto.jpg" loading="lazy" alt="Descripción">'),
    Regla("dimensiones", r"imágenes sin dimensiones", "performance", {"images_without_dimensions": 0},
          codigo='<img src="foto.jpg" width="800" height="600" alt="Descripción">'),
    Regla("html-pesado", r"^El HTML pesa", "performance", {"html_bytes": 250_000}),
    Regla("redirecciones", r"redirecciones antes de llegar", "performance", {"redirect_count": 1}),
    # -- Accesibilidad ------------------------------------------------------
    Regla("axe", "^" + re.escape(PREFIJO_AXE), "accessibility", _axe_resuelto,
          agrupado="Problemas de accesibilidad vistos en un navegador real"),
    Regla("idioma", r"^La página no declara su idioma", "accessibility",
          {"declares_language": True, "declares_content_language": True}, codigo='<html lang="es">'),
    Regla("zoom", r"impide ampliar el contenido", "accessibility", {"blocks_zoom": False},
          codigo='<meta name="viewport" content="width=device-width, initial-scale=1">'),
    Regla("alt", r"imágenes sin texto alternativo", "accessibility", {"images_without_alt": 0},
          codigo='<img src="foto.jpg" alt="Qué se ve en la imagen">'),
    Regla("etiquetas", r"campos de formulario sin etiqueta", "accessibility", {"inputs_without_label": 0},
          codigo='<label for="correo">Correo</label>\n<input id="correo" type="email">'),
    Regla("h1", r"no tiene encabezado principal", "accessibility", {"has_h1": True, "h1_count": 1},
          codigo="<h1>Título de la página</h1>"),
    Regla("h1-varios", r"encabezados principales$", "accessibility", {"h1_count": 1}),
    Regla("jerarquia", r"^La jerarquía de encabezados", "accessibility", {"heading_level_skips": 0}),
    Regla("ids", r"identificadores duplicados", "accessibility", {"duplicate_id_count": 0}),
    Regla("iframes", r"iframes sin título", "accessibility", {"iframes_without_title": 0},
          codigo='<iframe src="…" title="Mapa de la oficina"></iframe>'),
    Regla("tabindex", r"tabindex positivo", "accessibility", {"positive_tabindex_count": 0}),
    Regla("enlaces", r"enlaces con texto poco descriptivo", "accessibility", {"generic_link_text_count": 2}),
    Regla("tablas", r"tablas sin celdas de cabecera", "accessibility", {"tables_without_headers": 0},
          codigo='<th scope="col">Precio</th>'),
    Regla("autoplay", r"multimedia que se reproduce solo", "accessibility", {"has_autoplay_media": False}),
    # -- Interaccion --------------------------------------------------------
    Regla("titulo", r"^La página no tiene título", "usability", {"has_title": True, "title_length": 55},
          codigo="<title>Qué es esta página, en 50 o 60 caracteres</title>"),
    Regla("titulo-largo", r"^El título tiene", "usability", {"title_length": 55}),
    Regla("descripcion", r"^Falta la meta descripción", "usability", {"has_meta_description": True},
          codigo='<meta name="description" content="Qué ofrece esta página">'),
    Regla("icono", r"no declara un icono", "usability", {"has_favicon": True},
          codigo='<link rel="icon" href="/favicon.svg">'),
    Regla("og", r"metadatos para compartir", "usability", {"has_open_graph": True},
          codigo=(
              '<meta property="og:title" content="Título">\n'
              '<meta property="og:description" content="Descripción">\n'
              '<meta property="og:image" content="https://tu-web.com/portada.png">'
          )),
    Regla("main", r"región principal marcada", "usability",
          {"has_main_landmark": True, "uses_semantic_html": True},
          codigo="<main>\n  Contenido principal\n</main>"),
    # -- Compatibilidad -----------------------------------------------------
    Regla("movil", r"no se adapta a móviles", "compatibility", {"has_viewport": True},
          codigo='<meta name="viewport" content="width=device-width, initial-scale=1">'),
    Regla("doctype", r"^Falta la declaración de tipo", "compatibility", {"has_doctype": True},
          codigo="<!DOCTYPE html>"),
    Regla("charset", r"no declara su codificación", "compatibility", {"declares_charset": True},
          codigo='<meta charset="utf-8">'),
    Regla("obsoletas", r"etiquetas HTML obsoletas", "compatibility", {"deprecated_tags": []}),
    Regla("srcset", r"imágenes no se adaptan", "compatibility",
          lambda m: {"responsive_image_count": m.get("image_count", 0)},
          codigo='<img src="foto-800.jpg" srcset="foto-400.jpg 400w, foto-800.jpg 800w" sizes="100vw" alt="Descripción">'),
)

REGLAS_REPOSITORIO: tuple[Regla, ...] = (
    # -- Seguridad ----------------------------------------------------------
    Regla("secretos", r"^Secreto expuesto|secretos expuestos mas$", "security", {"leaked_secret_count": 0},
          agrupado="Secretos expuestos en el código"),
    Regla("secretos-de-prueba", r"credenciales en archivos de prueba", "security"),
    Regla("archivos-de-credenciales", r"^Hay archivos de credenciales versionados", "security",
          {"committed_secret_files": []}),
    Regla("credenciales", r"^Hay credenciales escritas en el codigo", "security",
          {"hardcoded_secret_file_count": 0}),
    Regla("gitignore-env", r"gitignore no protege", "security", {"gitignore_covers_env": True},
          codigo="# .gitignore\n.env\n.env.*\n!.env.example"),
    # Los dos juntos: con un fallo confirmado sin arreglar, la sospecha no suma.
    Regla("fallos-de-codigo", _FALLOS_CONFIRMADOS, "security", {"confirmed_flaw_count": 0},
          agrupado="Fallos de seguridad confirmados en el código"),
    Regla("posibles-fallos", _FALLOS_POSIBLES, "security", {"possible_flaw_count": 0},
          agrupado="Posibles fallos de seguridad en el código"),
    Regla("eval", r"^Se ejecuta codigo dinamico", "security", {"dangerous_eval_file_count": 0}),
    Regla("sql", r"^Posible SQL construido", "security", {"sql_concatenation_file_count": 0}),
    Regla("vulnerabilidades", r"^Dependencia vulnerable|dependencias vulnerables mas$", "security",
          {"vulnerable_dependency_count": 0}, agrupado="Dependencias con vulnerabilidades conocidas"),
    Regla("vulnerabilidades-de-desarrollo", r"^\d+ herramientas de desarrollo con", "security"),
    Regla("sin-fijar", r"dependencias sin version fijada", "security"),
    # -- Fiabilidad ---------------------------------------------------------
    Regla("sin-tests", r"^El proyecto no tiene tests", "reliability", {"test_file_count": 1, "test_ratio": 0.1}),
    Regla("pocos-tests", r"^Muy pocos tests", "reliability", {"test_ratio": 0.1}),
    Regla("errores-en-silencio", r"descartan errores en silencio", "reliability", {"silent_catch_count": 0, "silent_catch_ratio": 0.0}),
    Regla("except-sin-tipo", r"capturas de excepcion sin tipo", "reliability", {"bare_except_count": 0}),
    Regla("sin-manejo-de-errores", r"no hay manejo de errores", "reliability", {"error_handling_ratio": 0.1}),
    Regla("sin-registro", r"^El proyecto no registra nada", "reliability", {"logging_ratio": 0.05}),
    # -- Mantenibilidad -----------------------------------------------------
    Regla("cobertura-parcial", r"^Cobertura parcial de lenguajes", "maintainability"),
    Regla("funciones-largas", r"funciones demasiado largas", "maintainability"),
    Regla("anidamiento", r"anidamiento muy profundo", "maintainability", {"deep_nesting_ratio": 0.0}),
    Regla("comentarios", r"muy pocos comentarios", "maintainability", {"comment_ratio": 0.03}),
    Regla("duplicados", r"archivos duplicados", "maintainability", {"duplicated_file_count": 0}),
    Regla("vacio", r"^Repositorio vacio", "maintainability"),
    Regla("gitignore", r"^Falta \.gitignore", "maintainability", {"has_gitignore": True}),
    Regla("linter", r"linter o formateador", "maintainability", {"has_linter_config": True}),
    Regla("archivo-grande", r"archivos demasiado grandes", "maintainability", {"long_file_ratio": 0.0}),
    Regla("media-de-archivos", r"archivos son grandes de media", "maintainability", {"average_file_lines": 400}),
    # -- Flexibilidad -------------------------------------------------------
    Regla("rutas-absolutas", r"rutas absolutas escritas", "portability", {"hardcoded_absolute_path_count": 0}),
    Regla("lockfile", r"fichero de bloqueo de dependencias", "portability", {"has_dependency_lockfile": True}),
    Regla("contenedor", r"definicion de contenedor", "portability", {"has_container_definition": True}),
    Regla("sin-ci", r"^No hay integracion continua", "portability", {"has_ci": True, "ci_runs_tests": True}),
    Regla("ci-sin-tests", r"integracion continua no ejecuta", "portability", {"ci_runs_tests": True}),
    # -- Adecuacion funcional -----------------------------------------------
    Regla("sin-readme", r"^Falta el README", "functional_suitability",
          {"has_readme": True, "readme_length": 300, "readme_has_install_instructions": True,
           "readme_has_usage_section": True, "readme_has_code_examples": True}),
    Regla("readme-breve", r"^El README es demasiado breve", "functional_suitability",
          {"readme_length": 300, "readme_has_install_instructions": True,
           "readme_has_usage_section": True, "readme_has_code_examples": True}),
    Regla("licencia", r"^Falta la licencia", "functional_suitability", {"has_license": True}),
    Regla("pendientes", r"marcas de trabajo pendiente", "functional_suitability",
          {"pending_markers_per_file": 1.0}),
    Regla("sin-implementar", r"funciones sin implementar", "functional_suitability",
          {"unimplemented_stub_count": 0}),
    # -- Actividad: no entra en la nota -------------------------------------
    Regla("archivado", r"^El repositorio esta archivado", "project_activity"),
    Regla("sin-cambios", r"^Sin cambios desde hace", "project_activity"),
    Regla("sin-descripcion", r"repositorio no tiene descripcion", "project_activity", {"has_description": True}),
)


def regla_para(titulo: str, *, url: bool) -> Regla | None:
    # Sin tildes en los dos lados: los analisis viejos guardan los titulos sin
    # ellas y tienen que seguir encontrando su regla.
    titulo = sin_tildes(titulo)
    for regla in REGLAS_URL if url else REGLAS_REPOSITORIO:
        if re.search(sin_tildes(regla.titulo), titulo):
            return regla
    return None


# Para los hallazgos sin regla: no puntuan, pero hay que decir de que son.
_DIMENSION_POR_TIPO = {
    "security": "security", "dependency": "security", "test_coverage": "reliability",
    "documentation": "functional_suitability", "cicd": "portability", "structure": "maintainability",
    "activity": "project_activity", "performance": "performance", "accessibility": "accessibility",
    "usability": "usability", "seo": "usability", "compatibility": "compatibility",
}


class _Lado:
    """Las dimensiones de un modo (codigo o produccion) y sus metricas."""

    def __init__(self, *, url: bool, prefijo: str, metricas: dict[str, dict]):
        self.url = url
        self.prefijo = prefijo
        self.metricas = metricas

    def nota(self, dimension: str, metricas: dict) -> float:
        if self.url:
            return score_url_dimension(dimension, metricas)
        return score_dimension(dimension, metricas, [])

    def ganancias(self, regla: Regla, sobre: dict | None = None) -> dict[str, float]:
        """Puntos (de 0 a 100) que suma el arreglo en cada dimension.

        `sobre` son metricas que se dan por arregladas antes de medir.
        """
        total: dict[str, float] = {}
        for dimension, originales in self.metricas.items():
            metricas = _con(originales, sobre or {})
            cambios = regla.cambia(metricas) if callable(regla.cambia) else regla.cambia
            gana = self.nota(dimension, _con(metricas, cambios)) - self.nota(dimension, metricas)
            if gana > 0:
                total[f"{self.prefijo}{dimension}"] = round(gana, 2)
        return total


def _con(metricas: dict, cambios: dict) -> dict:
    """Aplica solo los cambios de metricas que esa dimension ya recogia.

    Una clave que no estaba no la pondria tampoco un analisis nuevo, asi que
    contarla seria prometer puntos que no llegarian.
    """
    return {**metricas, **{k: v for k, v in cambios.items() if k in metricas}}


def calcular_arreglos(
    *, analysis_type: str, dimensiones, hallazgos, browser: dict | None = None, sonar: dict | None = None
) -> tuple[list[dict], bool]:
    """Devuelve (arreglos, simulable), lo mas grave y lo que mas puntua primero.

    `dimensiones` y `hallazgos` son filas de las tablas `dimensions` y
    `findings`. `simulable` es False si los puntos no se pueden calcular.
    """
    lados, simulable = _lados(analysis_type, dimensiones, browser, sonar)

    grupos: dict[str, dict] = {}
    for n, hallazgo in enumerate(hallazgos):
        # Los hallazgos de una pagina llevan su direccion; los de codigo, no.
        de_url = analysis_type == "url" or (analysis_type == "combined" and bool(hallazgo.url))
        regla = regla_para(hallazgo.title, url=de_url)
        prefijo = lados[de_url].prefijo
        clave = f"{prefijo}{regla.id if regla else f'otro-{n}'}"
        grupo = grupos.setdefault(clave, {"regla": regla, "de_url": de_url, "hallazgos": []})
        grupo["hallazgos"].append(hallazgo)

    arreglos = [_arreglo(clave, g, lados[g["de_url"]], grupos, simulable) for clave, g in grupos.items()]
    pesos = {d.name: float(d.weight) for d in dimensiones}
    arreglos.sort(
        key=lambda a: (
            SEVERIDADES.index(a["severity"]),
            -sum(pesos.get(d, 0.0) * puntos for d, puntos in a["gains"].items()),
        )
    )
    return arreglos, simulable


def _lados(analysis_type: str, dimensiones, browser, sonar) -> tuple[dict[bool, _Lado], bool]:
    prefijos = {False: "", True: ""}
    if analysis_type == "combined":
        prefijos = {False: "codigo:", True: "produccion:"}

    lados = {url: _Lado(url=url, prefijo=p, metricas={}) for url, p in prefijos.items()}
    simulable = bool(dimensiones)
    for fila in dimensiones:
        de_url = analysis_type == "url" or fila.name.startswith("produccion:")
        lado = lados[de_url]
        nombre = fila.name.removeprefix(lado.prefijo)
        if not fila.raw_metrics:
            simulable = False
            continue
        metricas = dict(fila.raw_metrics)
        # Lo mismo que se anade al repuntuar: ver medicion_navegador_service y
        # el endpoint de SonarCloud.
        if de_url and nombre in ("performance", "accessibility") and (browser or {}).get("status") == "ok":
            metricas["browser"] = browser
        if not de_url and nombre == "maintainability" and sonar:
            metricas["sonar"] = sonar
        lado.metricas[nombre] = metricas
        if abs(lado.nota(nombre, metricas) - float(fila.score)) > _TOLERANCIA:
            simulable = False
    return lados, simulable


def _arreglo(clave: str, grupo: dict, lado: _Lado, grupos: dict, simulable: bool) -> dict:
    regla: Regla | None = grupo["regla"]
    hallazgos = sorted(grupo["hallazgos"], key=lambda h: SEVERIDADES.index(h.severity))
    principal = hallazgos[0]
    varios = len(hallazgos) > 1

    # Sin HTTPS la rubrica de seguridad no mira nada mas. Lo demas se mide como
    # si ya lo hubiera, y solo cuenta cuando ese arreglo tambien este hecho.
    requiere = None
    sobre: dict = {}
    https = f"{lado.prefijo}https"
    if lado.url and clave != https and https in grupos and regla and regla.dimension == "security":
        requiere, sobre = https, {"uses_https": True}

    dimension = regla.dimension if regla else _DIMENSION_POR_TIPO.get(principal.type, "security")
    casos = _casos(hallazgos)
    # Lo que no es igual para todos lo dice cada caso: contar solo lo del
    # primero deja a los demas sin explicar y sin arreglo.
    comun = {"description": principal.description, "recommendation": principal.recommendation}
    for campo in comun:
        if len({c[campo] for c in casos}) > 1:
            comun[campo] = None
        else:
            casos = [{**c, campo: None} for c in casos]
    una_forma = "" if comun["recommendation"] or not any(c["recommendation"] for c in casos) else (
        ", y cada uno se arregla de una forma"
    )
    return {
        "id": clave,
        "severity": principal.severity,
        "title": regla.agrupado if varios and regla and regla.agrupado else concordar(principal.title),
        "description": f"Son {len(casos)} casos{una_forma}." if comun["description"] is None else comun["description"],
        "recommendation": comun["recommendation"],
        "code": regla.codigo if regla else None,
        "caution": regla.cuidado if regla else None,
        "dimension": f"{lado.prefijo}{dimension}",
        "gains": lado.ganancias(regla, sobre) if simulable and regla else {},
        "requires": requiere,
        # Cada caso concreto, con sus sitios, cuando el arreglo reune varios.
        "items": casos if len(casos) > 1 else [],
        "places": casos[0]["places"] if len(casos) == 1 else [],
        "serious_count": sum(h.severity in ("critical", "high") for h in hallazgos),
    }


def _casos(hallazgos: list) -> list[dict]:
    """El mismo fallo en tres archivos es un caso con tres sitios."""
    casos: dict[tuple, dict] = {}
    for h in hallazgos:
        caso = casos.setdefault(
            (h.title, h.recommendation),
            {"title": concordar(h.title), "description": h.description, "recommendation": h.recommendation, "places": []},
        )
        if h.file_path and h.file_path not in caso["places"]:
            caso["places"].append(h.file_path)
    lista = list(casos.values())
    # "Dependencia vulnerable: Django" se queda en "Django" si todos empiezan igual.
    comienzo, separador, _ = lista[0]["title"].partition(": ")
    if len(lista) > 1 and separador and all(c["title"].startswith(comienzo + separador) for c in lista):
        for c in lista:
            c["title"] = c["title"].removeprefix(comienzo + separador)
    return lista
