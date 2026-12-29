"""Las paginas del informe en PDF.

1. Portada: la nota, que quiere decir, el Nucleo con los problemas numerados y
   lo que no se pudo comprobar.
2. El camino: la nota que se tendria al llegar a cada arreglo, y cada problema
   con el mismo numero que su pin.
3. Que se miro: el terreno y los puntos de cada parte, cuadren o no con la norma.

Se usa ReportLab porque es Python puro: no necesita GTK ni un navegador, asi
que funciona igual en Windows, en Linux y en el contenedor de produccion.
"""

import io
import math
from dataclasses import dataclass
from datetime import datetime
from xml.sax.saxutils import escape

from reportlab.lib.colors import Color
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import (
    BaseDocTemplate, Flowable, Frame, KeepTogether, NextPageTemplate, PageBreak, PageTemplate, Paragraph, Spacer,
    Table, TableStyle,
)

from app.services.informe_pdf import dibujo as d
from app.services.informe_pdf.camino import TOPES, Paso, origen
from app.services.iso25010 import DIMENSION_LABELS
from app.services.scoring_service import HEALTH_INDICATORS
from app.services.veredicto import CONFIANZA_MINIMA, TEXTO_FIJO

ANCHO_HOJA, ALTO_HOJA = A4
MARGEN = 46
ANCHO = ANCHO_HOJA - 2 * MARGEN

GRAVEDAD = {"critical": "Crítico", "high": "Grave", "medium": "Medio", "low": "Leve", "info": "Informativo"}
# Para el dibujo, donde el nombre completo no cabe. Los demas son los de siempre.
_CORTOS = {
    "functional_suitability": "Adecuación", "performance": "Desempeño", "usability": "Interacción",
    "accessibility": "Accesibilidad", "project_activity": "Actividad",
}
# De arriba abajo en el dibujo. Las que no esten van despues.
_ORDEN = ("security", "reliability", "maintainability", "functional_suitability", "portability")
_MESES = (
    "enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
    "noviembre", "diciembre",
)
_LADOS = {"codigo": "En el código", "produccion": "En producción"}
# Que partes quedan en el aire si falto una comprobacion. Es el espejo de
# `DEJA_EN_EL_AIRE` en `frontend/src/lib/aspectos.ts`.
_EN_EL_AIRE = {
    "structure": ("Modularidad",),
    "code_quality": ("Analizabilidad", "Modificabilidad", "Capacidad de prueba"),
    "documentation": ("Pertinencia funcional",),
    "completeness": ("Completitud funcional",),
    "tests": ("Ausencia de fallos",),
    "error_handling": ("Tolerancia a fallos", "Recuperabilidad"),
    "security_basics": ("Confidencialidad",),
    "secrets_scan": ("Confidencialidad",),
    "code_patterns": ("Integridad",),
    "dependencies": ("Integridad",),
    "third_party_code": ("Integridad",),
    "unreadable_code": ("Analizabilidad", "Modificabilidad", "Tolerancia a fallos"),
    "portability": ("Instalabilidad", "Adaptabilidad"),
}
_MAX_LISTA = 6
_MAX_CASOS = 60


@dataclass
class Datos:
    """Todo lo que sale en el informe, ya calculado."""

    titulo: str
    tipo: str
    nota: float | None
    confianza: float | None
    fecha: datetime | None
    commit: str | None
    resumen: str | None
    veredicto: dict | None
    # Las filas de `dimensions`, tambien la de actividad.
    dimensiones: list
    pasos: list[Paso]
    # `{"id", "label", "detail"}`; el aviso de cobertura es uno mas.
    faltan: list[dict]
    notas_por_lado: dict[str, float | None]

    @property
    def iso(self) -> list:
        """Las que entran en la nota."""
        return [f for f in self.dimensiones if _base(f.name) not in HEALTH_INDICATORS]

    @property
    def salud(self) -> list:
        return [f for f in self.dimensiones if _base(f.name) in HEALTH_INDICATORS]

    @property
    def lados(self) -> list[str]:
        return ["codigo", "produccion"] if self.tipo == "combined" else [""]

    def medida(self, fila) -> bool:
        # Sin codigo no se midio nada, aunque llegue un 0; en el combinado, la web si.
        return self.nota is not None or origen(fila.name) == "produccion"

    def del_lado(self, lado: str) -> list:
        return [f for f in self.iso if origen(f.name) == lado]


# -- Texto ----------------------------------------------------------------------


def _base(nombre: str) -> str:
    return nombre.rpartition(":")[2]


def _corto(nombre: str) -> str:
    return _CORTOS.get(_base(nombre)) or DIMENSION_LABELS.get(_base(nombre), _base(nombre))


def _limpio(texto: str | None, tope: int = 1200) -> str:
    """Lo escribe un desconocido: sin marcado, con tope y solo con letras que tenemos."""
    letras = d.letras_que_hay()
    texto = str(texto or "")
    if len(texto) > tope:
        texto = texto[: tope - 1].rstrip() + "…"
    return "".join(c if ord(c) in letras or c == "\n" else " " if c.isspace() else "?" for c in texto)


def _seguro(texto: str | None, tope: int = 1200) -> str:
    return escape(_limpio(texto, tope))


def _a_lo_ancho(texto: str, fuente: str, cuerpo: float, ancho: float) -> str:
    if pdfmetrics.stringWidth(texto, fuente, cuerpo) <= ancho:
        return texto
    while pdfmetrics.stringWidth(texto + "…", fuente, cuerpo) > ancho:
        texto = texto[:-1]
    return texto + "…"


def _decimal(n: float) -> str:
    return f"{n:.1f}".replace(".", ",")


def _puntos(n: float) -> str:
    return _decimal(n).removesuffix(",0")


def _fecha(cuando: datetime | None) -> str:
    return f"{cuando.day} de {_MESES[cuando.month - 1]} de {cuando.year}" if cuando else ""


def _en_color(texto: str, color: Color, fuente: str | None = None) -> str:
    letra = f" name='{fuente}'" if fuente else ""
    return f"<font{letra} color='#{color.hexval()[2:8]}'>{texto}</font>"


def _estilo(fuente: str, cuerpo: float, interlinea: float, color: Color, **extra) -> ParagraphStyle:
    return ParagraphStyle(
        "x", fontName=fuente, fontSize=cuerpo, leading=interlinea, textColor=color, splitLongWords=1, **extra
    )


TITULAR = _estilo(d.SEMI, 25, 28, d.Papel.tinta)
ENTRADA = _estilo(d.NORMAL, 11, 16.5, d.Papel.gris)
CUERPO = _estilo(d.NORMAL, 10, 15, d.Papel.tinta)
GRIS = _estilo(d.NORMAL, 10, 15, d.Papel.gris)
TITULO = _estilo(d.SEMI, 13.5, 17, d.Papel.tinta)
ROTULO = _estilo(d.SEMI, 10, 14, d.Papel.tinta)
SUBE = _estilo(d.SEMI, 10, 14, d.Papel.acento)
CHICO = _estilo(d.NORMAL, 8.5, 12.5, d.Papel.gris)
FINAL = _estilo(d.NORMAL, 9.3, 14, d.Papel.gris)
CODIGO = _estilo(d.MONO, 8, 12, d.Papel.gris, wordWrap="CJK")


def _alto(piezas: list, ancho: float) -> float:
    return sum(p.wrap(ancho, ALTO_HOJA)[1] for p in piezas)


def _colocar(canvas, parrafo: Paragraph, x: float, y: float, ancho: float) -> float:
    """Lo dibuja con su borde de arriba en `y` y devuelve el de abajo."""
    _, alto = parrafo.wrap(ancho, ALTO_HOJA)
    parrafo.drawOn(canvas, x, y - alto)
    return y - alto


# -- Portada --------------------------------------------------------------------


def _frase(datos: Datos) -> str:
    """Que hay detras de la nota. Es la misma de la web."""
    graves = [p for p in datos.pasos if p.grave]
    partes = []
    if datos.veredicto:
        provisional = ", provisional" if datos.veredicto["provisional"] else ""
        partes.append(_en_color(escape(datos.veredicto["etiqueta"]) + provisional + ".", d.Noche.tinta, d.SEMI))
    if datos.nota is None:
        if any(p.arreglo["severity"] == "critical" for p in datos.pasos):
            partes.append("Tiene un problema crítico.")
        partes.append(
            "No pudimos medir lo suficiente, así que no ponemos nota."
            if datos.tipo == "url"
            else "No hay código que podamos leer, así que no ponemos nota."
        )
    elif graves:
        varios = len(graves) > 1
        # Un problema puede reunir varios hallazgos, y el veredicto cuenta estos.
        hallazgos = sum(p.arreglo["serious_count"] for p in graves)
        casos = f" ({hallazgos} hallazgos)" if hallazgos > len(graves) else ""
        partes.append(
            f"{len(graves)} problemas graves{casos} frenan el proyecto."
            if varios
            else f"Un problema grave{casos} frena el proyecto."
        )
        llega = graves[-1].nota
        if llega is not None and round(llega) > round(datos.nota):
            partes.append(f"Si {'los' if varios else 'lo'} resuelves, llegas\u00a0a\u00a0{llega:.0f}.")
    elif any(f.get("essential") for f in datos.faltan):
        partes.append("No vimos problemas graves, pero quedan comprobaciones importantes sin hacer.")
    elif not datos.pasos:
        partes.append("No encontramos ningún problema en lo que medimos.")
    else:
        partes.append("No tiene problemas graves.")
    if datos.nota is not None:
        provisional = bool(datos.veredicto and datos.veredicto["provisional"])
        if datos.confianza is None:
            partes.append("Es provisional porque no se conoce la confianza de la medición." if provisional else "")
        elif provisional and datos.confianza < CONFIANZA_MINIMA:
            partes.append(f"Es provisional porque la confianza de la medición es del {datos.confianza:.0f}\u00a0%.")
        else:
            partes.append(f"Confianza de la medición: {datos.confianza:.0f}\u00a0%.")
    return " ".join(p for p in partes if p)


def _portada(datos: Datos):
    tema = d.Noche

    def dibujar(canvas, _doc):
        canvas.saveState()
        canvas.setFillColor(tema.fondo)
        canvas.rect(0, 0, ANCHO_HOJA, ALTO_HOJA, stroke=0, fill=1)
        canvas.setStrokeColor(tema.cuadricula)
        canvas.setLineWidth(0.4)
        for i in range(1, 22):
            canvas.line(i * 28, 0, i * 28, ALTO_HOJA)
        for i in range(1, 31):
            canvas.line(0, i * 28, ANCHO_HOJA, i * 28)
        d.marca(canvas, MARGEN, ALTO_HOJA - 50, tema)
        canvas.setFillColor(tema.gris)
        canvas.setFont(d.NORMAL, 9)
        canvas.drawRightString(ANCHO_HOJA - MARGEN, ALTO_HOJA - 49.5, _fecha(datos.fecha))

        techo = min(_cifra_y_frase(canvas, datos), ALTO_HOJA - 258)
        suelo = _lo_que_falta(canvas, datos.faltan)
        _nucleos(canvas, datos, techo, suelo)
        canvas.setFillColor(tema.gris)
        canvas.setFont(d.NORMAL, 7.5)
        canvas.drawString(MARGEN, 26, TEXTO_FIJO)
        canvas.restoreState()

    return dibujar


def _cifra_y_frase(canvas, datos: Datos) -> float:
    tema = d.Noche
    cifra = "—" if datos.nota is None else f"{datos.nota:.0f}"
    cuerpo, junto = 176, -9
    texto = canvas.beginText(MARGEN - 9, ALTO_HOJA - 220)
    texto.setFillColor(tema.tinta)
    texto.setFont(d.NEGRITA, cuerpo)
    texto.setCharSpace(junto)
    texto.textOut(cifra)
    texto.setCharSpace(0)  # si no, se queda para todo lo que venga despues
    canvas.drawText(texto)

    x = MARGEN + pdfmetrics.stringWidth(cifra, d.NEGRITA, cuerpo) + junto * len(cifra) + 22
    ancho = ANCHO_HOJA - MARGEN - x
    largo = len(datos.titulo) > 40
    nombre = Paragraph(
        _seguro(datos.titulo, 90),
        _estilo(d.SEMI, 12 if largo else 16, 15 if largo else 20, tema.tinta, wordWrap="CJK" if largo else None),
    )
    y = _colocar(canvas, nombre, x, ALTO_HOJA - 90, ancho)
    return _colocar(canvas, Paragraph(_frase(datos), _estilo(d.NORMAL, 12.5, 18.5, tema.gris)), x, y - 9, ancho) - 20


def _lo_que_falta(canvas, faltan: list[dict]) -> float:
    """En la portada y no al final: cambia cuanto fiarse de la nota. Devuelve donde empieza."""
    if not faltan:
        return MARGEN
    tema, hueco = d.Noche, 24
    ancho = (ANCHO - hueco) / 2
    avisos = [
        [
            Paragraph(_seguro(f["label"]), _estilo(d.SEMI, 9, 12.5, tema.tinta)),
            Paragraph(_seguro(f["detail"], 420), _estilo(d.NORMAL, 8.2, 11.5, tema.gris)),
        ]
        for f in faltan[:4]
    ]
    if len(faltan) > 4:
        otros = ", ".join(_seguro(f["label"].removeprefix("Sin comprobar: ")) for f in faltan[4:])
        avisos[-1][1] = Paragraph(
            f"{_seguro(faltan[3]['detail'], 300)} Tampoco: {otros}.", _estilo(d.NORMAL, 8.2, 11.5, tema.gris)
        )
    filas = [avisos[i : i + 2] for i in range(0, len(avisos), 2)]
    altos = [max(_alto(aviso, ancho) for aviso in fila) for fila in filas]
    y = linea = 48 + sum(altos) + 10 * (len(filas) - 1) + 9
    canvas.setStrokeColor(tema.raya)
    canvas.setLineWidth(0.7)
    canvas.line(MARGEN, linea, ANCHO_HOJA - MARGEN, linea)
    y -= 9
    for fila, alto in zip(filas, altos, strict=True):
        for i, aviso in enumerate(fila):
            cursor = y
            for parrafo in aviso:
                cursor = _colocar(canvas, parrafo, MARGEN + i * (ancho + hueco), cursor, ancho)
        y -= alto + 10
    return linea


def _nucleos(canvas, datos: Datos, techo: float, suelo: float) -> None:
    """Uno, o dos si el analisis tiene codigo y produccion."""
    maximo = max([p.sube or 0 for p in datos.pasos] + [1])
    lados = [lado for lado in datos.lados if datos.del_lado(lado)]
    for i, lado in enumerate(lados):
        filas = sorted(
            datos.del_lado(lado),
            key=lambda f: _ORDEN.index(_base(f.name)) if _base(f.name) in _ORDEN else len(_ORDEN),
        )
        placas = [
            (_corto(f.name), float(f.score) if datos.medida(f) else None, _pasos_de(f, filas, datos.pasos))
            for f in filas
        ]
        columna = ANCHO / len(lados)
        x = MARGEN + i * columna
        arriba = techo
        if lado:
            nota = datos.notas_por_lado.get(lado)
            canvas.setFillColor(d.Noche.tinta)
            canvas.setFont(d.SEMI, 12)
            canvas.drawString(x, techo - 14, _LADOS[lado] + ("" if nota is None else f": {nota:.0f}"))
            arriba -= 26
        # El dibujo ocupa 53..715 a lo ancho, con los nombres.
        escala = min(0.7, (columna - 6) / 662, (arriba - suelo - 6) / d.alto_del_nucleo(len(placas)))
        # Dos Nucleos son mas bajos que uno: se bajan un poco para que no quede todo arriba.
        sobra = arriba - suelo - escala * d.alto_del_nucleo(len(placas)) if lado else 0
        d.nucleo(canvas, x - 53 * escala, arriba - min(24, sobra / 3), escala, placas, maximo)


def _pasos_de(fila, filas: list, pasos: list[Paso]) -> list[Paso]:
    """Cada pin va en una sola placa: la suya o, si no esta, la primera que mejora."""
    nombres = {f.name for f in filas}

    def placa(p: Paso) -> str | None:
        return next((n for n in (p.arreglo["dimension"], *p.arreglo["gains"]) if n in nombres), None)

    return [p for p in pasos if placa(p) == fila.name]


# -- El camino ------------------------------------------------------------------


class Escalera(Flowable):
    """Una torre por arreglo: la nota que se tendria al llegar a el, desde la de hoy."""

    MAXIMO = 7
    ESCALA = 1.75

    def __init__(self, nota: float, pasos: list[Paso]):
        super().__init__()
        self.nota = nota
        # Un grave que no suba nada solo tambien hay que pasarlo.
        self.pasos = [p for p in pasos if p.se_nota or p.grave]
        # Con pocas torres, los nombres caben en menos lineas.
        self.pie = 82 if len(self.pasos) > 3 else 58

    def wrap(self, *_):
        self.width, self.height = ANCHO, self.pie + self.pasos[-1].nota * self.ESCALA + 58
        return self.width, self.height

    def draw(self):
        corte = len(self.pasos) if len(self.pasos) <= self.MAXIMO + 1 else self.MAXIMO
        torres = [("Hoy", self.nota, None)] + [(p.arreglo["title"], p.nota, p) for p in self.pasos[:corte]]
        if resto := self.pasos[corte:]:
            torres.append((f"Y {len(resto)} arreglos más", resto[-1].nota, None))
        paso = ANCHO / len(torres)
        for i, torre in enumerate(torres):
            self._torre(paso * i, paso, *torre, hoy=i == 0)

    def _torre(self, x: float, ancho: float, titulo: str, nota: float, paso: Paso | None, hoy: bool) -> None:
        z, papel = d.Lienzo(self.canv, 0, self.pie, 1), d.Papel
        radio, alto, centro = min(30, ancho * 0.5), max(4, nota * self.ESCALA), x + ancho / 2
        cara, lados = (papel.vacia, papel.lados_vacia) if hoy else (papel.llena, papel.lados_llena)
        z.prisma(centro, -alto, radio, alto, cara, lados, papel.borde if hoy else Color(1, 1, 1, alpha=0.6), 0.8)
        if alto > 45:
            z.texto(centro, -alto + radio * 0.43 + 24, f"{nota:.0f}", d.NEGRITA, 17, papel.tinta if hoy else d.BLANCO, True)
        else:
            z.texto(centro, -alto - radio * 0.5 - 6, f"{nota:.0f}", d.NEGRITA, 17, papel.tinta, True)
        if paso:
            largo = 27 if alto > 45 else 44
            z.pin(centro, -alto, largo, paso.arreglo["severity"], paso.numero, 9)
        rotulo = _estilo(d.SEMI if hoy else d.NORMAL, 7.6, 9.6, papel.tinta, alignment=1)
        titulo = _limpio(titulo, 70)
        # Partir una palabra solo si de verdad no cabe.
        rotulo.splitLongWords = max(pdfmetrics.stringWidth(p, d.SEMI, 7.6) for p in titulo.split() or [""]) > ancho
        y = _colocar(self.canv, Paragraph(escape(titulo), rotulo), x + 1, self.pie - radio * 0.43 - 8, ancho - 2)
        if paso and paso.se_nota:
            sube = _estilo(d.SEMI, 7.6, 10, papel.acento, alignment=1)
            _colocar(self.canv, Paragraph("+" + _decimal(paso.sube), sube), x, y - 1, ancho)


class Cabeza(Flowable):
    """El numero del problema, que es a donde salta su pin."""

    def __init__(self, paso: Paso):
        super().__init__()
        self.paso = paso

    def wrap(self, *_):
        return 24, 19

    def draw(self):
        numero = self.paso.numero
        self.canv.bookmarkHorizontal(d.destino_de(numero), 0, 40)
        self.canv.addOutlineEntry(f"{numero}. {_limpio(self.paso.arreglo['title'], 120)}", d.destino_de(numero), 0)
        d.disco(self.canv, 9.5, 8, numero, self.paso.arreglo["severity"])


def _lista(elementos: list[str], estilo: ParagraphStyle, que: str = "") -> list:
    if not elementos:
        return []
    filas = [Spacer(1, 5)] + [Paragraph(_seguro(e, 200), estilo) for e in elementos[:_MAX_LISTA]]
    if (resto := len(elementos) - _MAX_LISTA) > 0:
        filas.append(Paragraph(f"y {resto}{que} más", CHICO))
    return filas


def _cuanto(paso: Paso) -> Paragraph | None:
    if paso.sube is None:
        return None
    if paso.se_nota:
        return Paragraph(f"+{_decimal(paso.sube)} puntos", SUBE)
    if paso.grave:
        return Paragraph(f"mientras siga, la nota no pasa de {TOPES[paso.arreglo['severity']]:.0f}", CHICO)
    return Paragraph("no cambia la nota", CHICO)


def _problema(paso: Paso, con_lado: bool) -> list:
    """No se parte entre dos hojas; si no cabe en una, se recorta el texto. Los casos, si son muchos, siguen."""
    tabla, casos = _principal(paso, con_lado), _tabla_de_casos(paso.arreglo["items"])
    if casos and tabla.wrap(ANCHO, ALTO_HOJA)[1] + casos.wrap(ANCHO, ALTO_HOJA)[1] < ALTO_HOJA - 120:
        return [KeepTogether([tabla, casos])]
    return [tabla, casos] if casos else [tabla]


def _principal(paso: Paso, con_lado: bool) -> Table:
    for tope in (1200, 500, 200):
        tabla = _tabla_del_problema(paso, con_lado, tope)
        if tabla.wrap(ANCHO, ALTO_HOJA)[1] < ALTO_HOJA - 120:
            break
    return tabla


def _tabla_del_problema(paso: Paso, con_lado: bool, tope: int) -> Table:
    a = paso.arreglo
    donde = "en " + _corto(a["dimension"]).lower()
    if con_lado:
        donde += ", " + _LADOS[origen(a["dimension"])].lower() if origen(a["dimension"]) in _LADOS else ""
    izquierda = [Paragraph(GRAVEDAD.get(a["severity"], ""), ROTULO), Paragraph(donde, GRIS), _cuanto(paso)]
    derecha = [Paragraph(_seguro(a["title"], 300), TITULO), Spacer(1, 4), Paragraph(_seguro(a["description"], tope), GRIS)]
    if a["recommendation"]:
        como = _en_color("Cómo se arregla.", d.Papel.tinta, d.SEMI)
        derecha += [Spacer(1, 5), Paragraph(f"{como} {_seguro(a['recommendation'], tope)}", CUERPO)]
    if a["code"]:
        derecha += [Spacer(1, 5)] + [Paragraph(_seguro(linea) or "&nbsp;", CODIGO) for linea in a["code"].splitlines()]
    if a["requires"]:
        derecha.append(Paragraph("Antes hay que servir la página por HTTPS: sin eso, este arreglo no suma.", CHICO))
    if a["caution"]:
        derecha += [Spacer(1, 4), Paragraph(f"{_en_color('Ojo:', d.Papel.tinta, d.SEMI)} {_seguro(a['caution'])}", CHICO)]
    derecha += _lista(a["places"], CODIGO, " sitios")
    tabla = Table([[Cabeza(paso), [p for p in izquierda if p], derecha]], colWidths=[30, 104, ANCHO - 134])
    tabla.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (1, 0), (1, 0), 10),
        ("TOPPADDING", (0, 0), (-1, -1), 13), ("BOTTOMPADDING", (0, 0), (-1, -1), 14),
        ("LINEABOVE", (0, 0), (-1, 0), 0.6, d.Papel.raya),
    ]))
    return tabla


def _tabla_de_casos(casos: list[dict]) -> Table | None:
    """Una fila por caso, con su arreglo si no es el mismo para todos."""
    if not casos:
        return None
    filas = []
    for c in casos[:_MAX_CASOS]:
        celda = [Paragraph(_seguro(c["title"], 200), ROTULO)]
        if c["description"]:
            celda.append(Paragraph(_seguro(c["description"], 1000), CHICO))
        if c["recommendation"]:
            como = _en_color("Cómo se arregla.", d.Papel.tinta, d.SEMI)
            celda.append(Paragraph(f"{como} {_seguro(c['recommendation'], 1000)}", CHICO))
        filas.append(["", celda + _lista(c["places"], CODIGO, " sitios")])
    if (resto := len(casos) - _MAX_CASOS) > 0:
        filas.append(["", Paragraph(f"Y {resto} casos más, que puedes ver en el informe de la web.", CHICO)])
    tabla = Table(filas, colWidths=[134, ANCHO - 134])
    tabla.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 9),
    ]))
    return tabla


def _camino(datos: Datos) -> list:
    if not datos.pasos:
        return []
    ultima = datos.pasos[-1].nota
    hoja: list = []
    if ultima is not None and any(p.se_nota for p in datos.pasos):
        hoja += [
            Paragraph(f"El camino de {datos.nota:.0f} a {ultima:.0f}", TITULAR), Spacer(1, 9),
            Paragraph(
                "Cada torre es la nota que tendrías al llegar a ese arreglo, haciéndolos en este orden: primero lo "
                "grave y después lo que más suma. El número del pin es el mismo en todo el informe.", ENTRADA,
            ),
            Spacer(1, 4), Escalera(datos.nota, datos.pasos), Spacer(1, 16),
        ]
    else:
        cuantos = len(datos.pasos)
        hoja += [
            Paragraph("Qué arreglar" if cuantos > 1 else "Lo que hay que arreglar", TITULAR), Spacer(1, 9),
            Paragraph(
                ("Primero lo más grave. El número es el mismo que el de su pin en la portada."
                 + ("" if ultima is not None else " En este análisis no se puede calcular cuánto suma cada uno.")),
                ENTRADA,
            ),
            Spacer(1, 16),
        ]
    return hoja + [f for p in datos.pasos for f in _problema(p, datos.tipo == "combined")] + [PageBreak()]


# -- Que se miro ----------------------------------------------------------------


def _parte(sub: dict) -> float | None:
    """De 0 a 1; nulo si no se mide."""
    return min(1.0, (sub["earned"] or 0) / sub["max"]) if sub["measured"] and sub["max"] else None


class Terreno(Flowable):
    """Una pieza por parte, mas alta cuanto mejor esta. Lo que no se mide, un hueco."""

    LADO = 74
    ALTURA = 66

    def __init__(self, filas: list, en_el_aire: set[str], escala: float):
        super().__init__()
        self.escala = escala
        self.piezas: list[tuple] = []
        self.columnas: list[tuple] = []
        # La columna mas larga, en el centro.
        orden: list = []
        for i, f in enumerate(sorted(filas, key=lambda f: -len(f.subcharacteristics))):
            orden.append(f) if i % 2 else orden.insert(0, f)
        entre_filas = self.LADO * math.sqrt(3) / 2
        for c, f in enumerate(orden):
            # Lo mas alto, al fondo: asi ninguna pieza tapa a otra.
            subs = sorted(f.subcharacteristics, key=lambda s: -(-1.0 if _parte(s) is None else _parte(s)))
            x = 92 + c * self.LADO * 1.5
            desfase = 0.5 if (len(subs) + c) % 2 == 0 else 0
            arriba = (desfase - (len(subs) - 1) / 2) * entre_filas
            for i, s in enumerate(subs):
                self.piezas.append((x, arriba + i * entre_filas, _parte(s), s["name"] in en_el_aire, s["iso"]))
            self.columnas.append((x, arriba + (len(subs) - 1) * entre_filas, _corto(f.name)))
        self.techo = min(y - self._alto(p) for _, y, p, *_ in self.piezas) - self.LADO / 2 - 6
        self.suelo = max(y for _, y, _ in self.columnas) + self.LADO / 2 + 34
        self.total = 92 * 2 + (len(self.columnas) - 1) * self.LADO * 1.5

    def _alto(self, parte: float | None) -> float:
        return 0 if parte is None else 5 + parte * self.ALTURA

    def wrap(self, *_):
        self.width, self.height = ANCHO, (self.suelo - self.techo) * self.escala
        return self.width, self.height

    def draw(self):
        z = d.Lienzo(
            self.canv, (ANCHO - self.total * self.escala) / 2, self.height + self.techo * self.escala, self.escala
        )
        for x, y, parte, provisional, iso in sorted(self.piezas, key=lambda p: p[1]):
            if parte is None:
                z.poligono(d.hexagono(x, y, self.LADO * 0.9), borde=d.oklch(0.72, 0.012, 250), grosor=1.5, guiones=[4, 5])
                continue
            alto = self._alto(parte)
            cara, lados = (d.Papel.llena, d.Papel.lados_llena) if parte else (d.Papel.vacia, d.Papel.lados_vacia)
            borde = d.AMBAR if provisional else Color(1, 1, 1, alpha=0.6) if parte else d.Papel.borde
            z.prisma(x, y - alto, self.LADO * 0.95, alto, cara, lados, borde, 3 if provisional else 1)
            if not iso:
                z.poligono(d.hexagono(x, y - alto, self.LADO * 0.58), borde=_FUERA_DE_LA_NORMA, grosor=1.6)
        for x, y, nombre in self.columnas:
            z.texto(x, y + self.LADO / 2 + 24, nombre, d.MEDIA, 17, d.Papel.gris, True)


_FUERA_DE_LA_NORMA = d.oklch(0.35, 0.06, 210, 0.75)


class Leyenda(Flowable):
    def __init__(self, piezas: list[tuple], del_codigo: bool):
        super().__init__()
        papel, medidas = d.Papel, [p for p in piezas if p[2] is not None]
        self.muestras = [("Lo tienes, en más o en menos", {"degradado": papel.llena}, False)]
        if any(p[2] == 0 for p in medidas):
            self.muestras.append(("Lo miramos y falta", {"degradado": papel.vacia, "borde": papel.borde}, False))
        if any(not p[4] for p in medidas) and any(p[4] for p in medidas):
            self.muestras.append(("Cuenta, pero no es de la norma", {"degradado": papel.llena}, True))
        if any(p[3] for p in medidas):
            self.muestras.append(
                ("Provisional: faltó comprobar", {"degradado": papel.llena, "borde": d.AMBAR, "grosor": 1.6}, False)
            )
        if len(medidas) < len(piezas):
            hueco = {"borde": d.oklch(0.62, 0.012, 250), "guiones": [2, 2]}
            como = "leyendo el código" if del_codigo else "mirando la página"
            self.muestras.append((f"No se sabe {como}", hueco, False))

    def _sitios(self):
        x = y = 0.0
        for texto, dibujo, fuera in self.muestras:
            ancho = 21 + pdfmetrics.stringWidth(texto, d.NORMAL, 8)
            if x and x + ancho > ANCHO:
                x, y = 0.0, y + 15
            yield x, y, texto, dibujo, fuera
            x += ancho + 14

    def wrap(self, *_):
        self.width, self.height = ANCHO, 16 + max(y for _, y, *_ in self._sitios())
        return self.width, self.height

    def draw(self):
        z = d.Lienzo(self.canv, 0, self.height - 11, 1)
        for x, y, texto, dibujo, fuera in self._sitios():
            z.poligono(d.hexagono(x + 9, y, 8.5), **dibujo)
            if fuera:
                z.poligono(d.hexagono(x + 9, y, 4.8), borde=_FUERA_DE_LA_NORMA, grosor=0.9)
            z.texto(x + 21, y + 3, texto, d.NORMAL, 8, d.Papel.gris)


def _tabla_de_puntos(datos: Datos, filas: list) -> Table:
    """Todas las partes que suman, tambien las que no son de la norma."""
    hueco = 24
    ancho = (ANCHO - 2 * hueco) / 3
    nombre, valor = _estilo(d.NORMAL, 8.6, 11.5, d.Papel.gris), _estilo(d.NORMAL, 8.6, 11.5, d.Papel.tinta, alignment=2)
    cero = _estilo(d.NORMAL, 8.6, 11.5, d.ROJO, alignment=2)

    def grupo(f) -> Table:
        nota = f"{float(f.score):.0f}" if datos.medida(f) else "—"
        lineas = [[
            Paragraph(_corto(f.name), _estilo(d.SEMI, 10.5, 14, d.Papel.tinta)),
            Paragraph(nota, _estilo(d.NEGRITA, 10.5, 14, d.Papel.tinta, alignment=2)),
        ]]
        for s in f.subcharacteristics or [] if datos.medida(f) else []:
            if s["measured"]:
                marca = "" if s["iso"] else "\u00a0" + _en_color("*", d.Papel.acento)
                puntos = f"{_puntos(s['earned'] or 0)} de {_puntos(s['max'] or 0)}"
                lineas.append([Paragraph(_seguro(s["name"]) + marca, nombre), Paragraph(puntos, valor if s["earned"] else cero)])
        tabla = Table(lineas, colWidths=[ancho - 60, 60])
        tabla.setStyle(TableStyle([
            ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
            ("TOPPADDING", (0, 0), (-1, -1), 2.2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2.2),
            ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, 0), 0.6, d.Papel.raya),
            ("BOTTOMPADDING", (0, 0), (-1, 0), 5),
        ]))
        return tabla

    grupos: list = [grupo(f) for f in filas]
    grupos += [""] * (-len(grupos) % 3)
    tabla = Table(
        [[grupos[i], "", grupos[i + 1], "", grupos[i + 2]] for i in range(0, len(grupos), 3)],
        colWidths=[ancho, hueco, ancho, hueco, ancho],
    )
    tabla.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 13),
    ]))
    return tabla


def _final(datos: Datos) -> list:
    """El terreno, tan grande como se pueda sin dejar los datos del analisis solos en otra hoja."""
    escalas = (0.5,) if len(datos.lados) > 1 else (0.58, 0.5, 0.45, 0.4, 0.58)
    for escala in escalas:
        bloques = [*_lo_mirado(datos, escala), _sobre_el_analisis(datos)]
        if sum(_alto(b, ANCHO) + 12 for b in bloques) < ALTO_HOJA - 108:
            break
    return [f for b in bloques for f in (KeepTogether(b), Spacer(1, 12))]


def _lo_mirado(datos: Datos, escala: float) -> list[list]:
    hoja: list[list] = []
    en_el_aire = {parte for f in datos.faltan for parte in _EN_EL_AIRE.get(_base(f["id"]), ())}
    con_asterisco = False
    for lado in datos.lados:
        filas = sorted(datos.del_lado(lado), key=lambda f: -float(f.score))
        if not filas:
            continue
        dibujadas = [f for f in filas if f.subcharacteristics and datos.medida(f)]
        norma = [s for f in dibujadas for s in f.subcharacteristics if s["iso"]]
        titulo = "Qué miramos"
        if norma:
            titulo = f"Miramos {sum(s['measured'] for s in norma)} de los {len(norma)} aspectos de la norma"
        if lado:
            titulo += " " + _LADOS[lado].lower()
        bloque: list = [Paragraph(titulo, TITULAR), Spacer(1, 9)]
        if dibujadas:
            del_codigo = lado == "codigo" or datos.tipo == "repository"
            terreno = Terreno(dibujadas, en_el_aire if del_codigo else set(), escala)
            bloque += [
                Paragraph("Cuanto más alta la pieza, mejor está.", ENTRADA), terreno, Spacer(1, 10),
                Leyenda(terreno.piezas, del_codigo), Spacer(1, 12),
            ]
            con_asterisco = any(s["measured"] and not s["iso"] for f in dibujadas for s in f.subcharacteristics)
        bloque.append(_tabla_de_puntos(datos, filas))
        if dibujadas and con_asterisco:
            asterisco = _en_color("*", d.Papel.acento)
            bloque.append(Paragraph(f"{asterisco} Cuenta para la nota, aunque no es un aspecto de la norma ISO/IEC 25010.", CHICO))
        hoja.append(bloque)
    return hoja


def _sobre_el_analisis(datos: Datos) -> list:
    def dato(que: str, texto: str) -> list:
        return [Paragraph(f"{_en_color(que, d.Papel.tinta, d.SEMI)} {texto}", FINAL), Spacer(1, 4)]

    bloque: list = [Paragraph("Sobre este análisis", TITULO), Spacer(1, 5)]
    if datos.veredicto:
        motivos = "; ".join(_seguro(m[0].lower() + m[1:] if i else m) for i, m in enumerate(datos.veredicto["motivos"]))
        bloque += dato(f"Por qué «{escape(datos.veredicto['etiqueta'].lower())}».", f"{motivos}.")
    if datos.resumen:
        bloque += dato("Resumen.", _seguro(datos.resumen, 1500))
    if datos.confianza is not None:
        bloque += dato(
            f"Confianza de la medición: {datos.confianza:.0f} %.",
            "Quedaron comprobaciones sin hacer." if datos.faltan else "",
        )
    como = {
        "repository": "Leímos el código sin ejecutarlo.",
        "url": "Miramos la página desde fuera, sin entrar con ninguna cuenta.",
    }.get(datos.tipo, "Leímos el código sin ejecutarlo y miramos la página desde fuera.")
    version = f" Versión <font name='{d.MONO}' size='8'>{_seguro(datos.commit[:8])}</font>." if datos.commit else ""
    bloque += dato("Cómo se hizo.", como + version)
    for f in datos.salud:
        bloque += dato(
            f"{DIMENSION_LABELS.get(_base(f.name), f.name)}: {float(f.score):.0f} de 100.",
            "Dice si el proyecto está vivo, no si está bien hecho: no cuenta para la nota.",
        )
    bloque.append(Paragraph(
        "Indicador interno basado en ISO/IEC 25010:2023. No constituye una certificación oficial, y puede haber avisos "
        "que no apliquen o problemas que no vimos.", FINAL,
    ))
    return bloque


# -- El documento ---------------------------------------------------------------


class _ConTotal(Canvas):
    """Para poder decir «3 de 5» hay que saber cuantas hojas salen."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._hojas: list[dict] = []

    def showPage(self):
        self._hojas.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        for i, hoja in enumerate(self._hojas, 1):
            self.__dict__.update(hoja)
            if i > 1:
                self.setFont(d.NORMAL, 8.5)
                self.setFillColor(d.Papel.gris)
                self.drawRightString(ANCHO_HOJA - MARGEN, 30, f"{i} de {len(self._hojas)}")
            super().showPage()
        super().save()


def generar(datos: Datos) -> bytes:
    d.letras_que_hay()  # registra las fuentes

    def pie(canvas, _doc):
        canvas.saveState()
        d.marca(canvas, MARGEN, 30, d.Papel, 8.5)
        canvas.setFillColor(d.Papel.gris)
        canvas.setFont(d.NORMAL, 8.5)
        canvas.drawString(MARGEN + 76, 30, _a_lo_ancho(_limpio(datos.titulo, 200), d.NORMAL, 8.5, 360))
        canvas.restoreState()

    salida = io.BytesIO()
    documento = BaseDocTemplate(
        salida, pagesize=A4, leftMargin=MARGEN, rightMargin=MARGEN,
        title=f"QalitiRadar: {datos.titulo[:200]}", author="QalitiRadar", lang="es",
    )
    documento.addPageTemplates([
        PageTemplate("portada", [Frame(MARGEN, MARGEN, ANCHO, ALTO_HOJA - 2 * MARGEN)], onPage=_portada(datos)),
        PageTemplate("resto", [Frame(MARGEN, 58, ANCHO, ALTO_HOJA - 108, 0, 0, 0, 0)], onPage=pie),
    ])
    documento.build(
        [NextPageTemplate("resto"), PageBreak(), *_camino(datos), *_final(datos)],
        canvasmaker=_ConTotal,
    )
    return salida.getvalue()
