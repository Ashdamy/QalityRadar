"""El dibujo del informe en PDF: los mismos hexagonos en volumen que la web.

Las medidas del Nucleo y del terreno son las de `Nucleo.tsx` y `Terreno.tsx`,
con la `y` hacia abajo; `Lienzo` las pasa al papel.
"""

import math
from functools import lru_cache
from pathlib import Path

from reportlab.lib.colors import Color
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

# IBM Plex, como la web (licencia OFL, en la misma carpeta).
NORMAL, MEDIA, SEMI, NEGRITA, MONO = (
    "InformeSans-400", "InformeSans-500", "InformeSans-600", "InformeSans-700", "InformeMono-400",
)
_FUENTES = Path(__file__).parent / "fuentes"
BLANCO = Color(1, 1, 1)


@lru_cache(maxsize=1)
def letras_que_hay() -> frozenset[int]:
    """Registra las fuentes una vez y dice que caracteres saben pintar."""
    for nombre in (NORMAL, MEDIA, SEMI, NEGRITA, MONO):
        pdfmetrics.registerFont(TTFont(nombre, str(_FUENTES / f"{nombre}.ttf")))
    return frozenset(pdfmetrics.getFont(NORMAL).face.charToGlyph) & frozenset(pdfmetrics.getFont(MONO).face.charToGlyph)


def oklch(luz: float, croma: float, tono: float, alfa: float = 1.0) -> Color:
    """Los colores de la web estan en oklch; el PDF los quiere en RGB."""
    a, b = croma * math.cos(math.radians(tono)), croma * math.sin(math.radians(tono))
    l = (luz + 0.3963377774 * a + 0.2158037573 * b) ** 3  # noqa: E741 - el nombre de la formula
    m = (luz - 0.1055613458 * a - 0.0638541728 * b) ** 3
    s = (luz - 0.0894841775 * a - 1.291485548 * b) ** 3
    lineal = (
        4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
        -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
        -0.0041960863 * l - 0.7034186147 * m + 1.707614701 * s,
    )
    canales = (12.92 * v if v <= 0.0031308 else 1.055 * v ** (1 / 2.4) - 0.055 for v in lineal)
    return Color(*(min(1.0, max(0.0, c)) for c in canales), alpha=alfa)


class _Tema:
    llena = [oklch(0.9, 0.09, 190), oklch(0.78, 0.13, 195), oklch(0.6, 0.12, 203)]
    lados_llena = [oklch(0.4, 0.08, 208), oklch(0.62, 0.12, 199), oklch(0.52, 0.105, 203)]


class Noche(_Tema):
    """La portada, con el fondo de la web."""

    fondo = oklch(0.115, 0.006, 260)
    cuadricula = oklch(0.2, 0.008, 260, 0.55)
    tinta = oklch(0.95, 0.004, 260)
    gris = oklch(0.68, 0.01, 255)
    raya = oklch(0.36, 0.012, 250)
    acento = oklch(0.78, 0.13, 195)
    vacia = [oklch(0.29, 0.018, 225), oklch(0.23, 0.014, 238), oklch(0.17, 0.01, 250)]
    lados_vacia = [oklch(0.18, 0.01, 240), oklch(0.25, 0.016, 225), oklch(0.2, 0.012, 230)]
    borde = oklch(0.48, 0.03, 215)


class Papel(_Tema):
    """Las paginas de dentro, blancas: se leen y se imprimen."""

    tinta = oklch(0.2, 0.012, 250)
    gris = oklch(0.47, 0.015, 250)
    raya = oklch(0.87, 0.006, 250)
    acento = oklch(0.5, 0.1, 203)
    vacia = [oklch(0.965, 0.006, 215), oklch(0.94, 0.008, 220), oklch(0.9, 0.01, 225)]
    lados_vacia = [oklch(0.76, 0.014, 230), oklch(0.86, 0.01, 225), oklch(0.81, 0.012, 228)]
    borde = oklch(0.68, 0.025, 215)


# El rojo y el ambar, algo mas oscuros que en la pantalla: el numero va encima.
ROJO, AMBAR, _AZUL = oklch(0.58, 0.21, 25), oklch(0.8, 0.15, 78), oklch(0.6, 0.07, 250)

PIN = {"critical": ROJO, "high": ROJO, "medium": AMBAR, "low": _AZUL, "info": _AZUL}


def _color_del_numero(gravedad: str) -> Color:
    return oklch(0.22, 0.04, 78) if gravedad == "medium" else BLANCO


def hexagono(x: float, y: float, radio: float) -> list[tuple[float, float]]:
    return [
        (x + radio * math.cos(i * math.pi / 3), y + radio * 0.5 * math.sin(i * math.pi / 3)) for i in range(6)
    ]


class Lienzo:
    """Dibuja en las coordenadas de la web, con el origen en (x, y) del papel."""

    def __init__(self, canvas, x: float, y: float, escala: float):
        self.c, self.x, self.y, self.escala = canvas, x, y, escala

    def punto(self, x: float, y: float) -> tuple[float, float]:
        return self.x + x * self.escala, self.y - y * self.escala

    def _ruta(self, puntos):
        ruta = self.c.beginPath()
        ruta.moveTo(*self.punto(*puntos[0]))
        for p in puntos[1:]:
            ruta.lineTo(*self.punto(*p))
        ruta.close()
        return ruta

    def poligono(self, puntos, *, relleno=None, degradado=None, borde=None, grosor=1.0, guiones=None):
        c, ruta = self.c, self._ruta(puntos)
        c.saveState()
        if degradado:
            c.saveState()
            c.clipPath(ruta, stroke=0, fill=0)
            xs, ys = [p[0] for p in puntos], [p[1] for p in puntos]
            c.linearGradient(
                *self.punto(min(xs), min(ys)), *self.punto(max(xs), max(ys)), degradado, [0, 0.5, 1]
            )
            c.restoreState()
        if relleno:
            c.setFillColor(relleno)
        if borde:
            c.setStrokeColor(borde)
            c.setLineWidth(grosor * self.escala)
            c.setLineJoin(1)
            if guiones:
                c.setDash([g * self.escala for g in guiones])
        if relleno or borde:
            c.drawPath(ruta, stroke=int(bool(borde)), fill=int(bool(relleno)))
        c.restoreState()

    def prisma(self, x, y, radio, alto, cara, lados, borde=None, grosor=1.0):
        arriba = hexagono(x, y, radio)
        abajo = [(u, v + alto) for u, v in arriba]
        for i, color in enumerate(lados):
            self.poligono([arriba[i], arriba[i + 1], abajo[i + 1], abajo[i]], relleno=color, borde=color, grosor=0.4)
        self.poligono(arriba, degradado=cara, borde=borde, grosor=grosor)

    def linea(self, desde, hasta, color, grosor=1.0):
        self.c.saveState()
        self.c.setStrokeColor(color)
        self.c.setLineWidth(grosor * self.escala)
        self.c.setLineCap(1)
        self.c.line(*self.punto(*desde), *self.punto(*hasta))
        self.c.restoreState()

    def elipse(self, x, y, rx, ry, color):
        self.c.saveState()
        self.c.setFillColor(color)
        self.c.ellipse(*self.punto(x - rx, y + ry), *self.punto(x + rx, y - ry), stroke=0, fill=1)
        self.c.restoreState()

    def texto(self, x, y, texto, fuente, cuerpo, color, centrado=False):
        self.c.setFillColor(color)
        self.c.setFont(fuente, cuerpo * self.escala)
        (self.c.drawCentredString if centrado else self.c.drawString)(*self.punto(x, y), texto)

    def pin(self, x, pie, largo, gravedad, numero, radio):
        """Con el numero dentro; al pulsarlo se salta a su explicacion."""
        color, cabeza = PIN[gravedad], pie - largo
        self.elipse(x, pie, radio * 0.95, radio * 0.48, Color(color.red, color.green, color.blue, alpha=0.3))
        self.linea((x, pie), (x, cabeza), color, 3)
        self.elipse(x, cabeza, radio, radio, color)
        cuerpo = radio * (1.12 if numero < 10 else 0.98)
        self.texto(x, cabeza + radio * 0.37, str(numero), NEGRITA, cuerpo, _color_del_numero(gravedad), centrado=True)
        x0, y0 = self.punto(x - radio - 2, pie + 4)
        x1, y1 = self.punto(x + radio + 2, cabeza - radio - 2)
        self.c.linkRect("", destino_de(numero), (x0, y0, x1, y1), relative=0, thickness=0)


def destino_de(numero: int) -> str:
    return f"problema-{numero}"


def disco(canvas, x, y, numero, gravedad, radio=9.5):
    canvas.setFillColor(PIN[gravedad])
    canvas.circle(x, y, radio, stroke=0, fill=1)
    canvas.setFillColor(_color_del_numero(gravedad))
    canvas.setFont(NEGRITA, radio * 1.12)
    canvas.drawCentredString(x, y - radio * 0.39, str(numero))


def marca(canvas, x, y, tema, cuerpo=11):
    canvas.saveState()
    canvas.setStrokeColor(tema.acento)
    canvas.setLineWidth(0.9)
    for radio in (6.2, 3.9):
        canvas.circle(x + 6.2, y + 3.7, radio, stroke=1, fill=0)
    canvas.setFillColor(tema.acento)
    canvas.circle(x + 6.2, y + 3.7, 1.5, stroke=0, fill=1)
    canvas.setFillColor(tema.tinta)
    canvas.setFont(SEMI, cuerpo)
    canvas.drawString(x + 18, y, "QalitiRadar")
    canvas.restoreState()


# -- El Nucleo ------------------------------------------------------------------

_CENTRO, _RADIO, _SEPARACION, _PRIMERA = 265, 212, 116, 92
# Solo se ve la mitad de delante de cada placa: con mas pines se taparian.
_ANGULOS = (92, 58, 124, 40, 140)


def alto_del_nucleo(placas: int) -> float:
    return _PRIMERA + max(0, placas - 1) * _SEPARACION + 128


def nucleo(canvas, x, y, escala, placas, maximo, tema=Noche):
    """Una placa por caracteristica: `placas` son (nombre, nota o None, pasos).

    El area llena es la nota, y cada pin un problema, mas alto cuanto mas sube
    la nota al llegar a el.
    """
    z = Lienzo(canvas, x, y, escala)
    # En pequeno, los pines no encogen tanto como el dibujo: llevan un numero.
    radio_del_pin = max(11.5, min(17.0, 7.2 / escala))
    # De abajo arriba, para que cada placa tape a la que tiene debajo.
    for i in reversed(range(len(placas))):
        nombre, nota, pasos = placas[i]
        alto = _PRIMERA + i * _SEPARACION
        z.prisma(_CENTRO, alto, _RADIO, 13, tema.vacia, tema.lados_vacia, tema.borde)
        lleno = _RADIO * math.sqrt((nota or 0) / 100)
        if lleno:
            _placa_llena(z, alto - 15, lleno, tema)
        if i:
            _sombra(z, alto)
        visibles = pasos[: len(_ANGULOS)]
        # En el hueco que queda entre lo lleno y el borde.
        distancia = ((_RADIO * 0.9 + min(lleno, _RADIO * 0.86)) / 2 + 4) * 0.97
        for j, paso in enumerate(visibles):
            angulo = math.radians(72 if len(visibles) == 1 else _ANGULOS[j])
            z.pin(
                _CENTRO + distancia * math.cos(angulo),
                alto + distancia * 0.5 * math.sin(angulo),
                24 + 30 * (paso.sube or 0) / maximo,
                paso.arreglo["severity"], paso.numero, radio_del_pin,
            )
        canto = _CENTRO + _RADIO
        z.linea((canto + 16, alto), (canto + 56, alto), tema.borde, 1.2)
        z.texto(canto + 68, alto + 3, "—" if nota is None else f"{nota:.0f}", NEGRITA, 35, tema.tinta)
        z.texto(canto + 68, alto + 25, nombre, MEDIA, max(17.5, 8 / escala), tema.tinta)


def _placa_llena(z: Lienzo, y: float, radio: float, tema) -> None:
    z.prisma(_CENTRO, y, radio, 15, tema.llena, tema.lados_llena)
    z.poligono(hexagono(_CENTRO, y, max(0, radio - 1)), borde=Color(1, 1, 1, alpha=0.55), grosor=1.4)
    # Los radios del radar.
    fino, puntas = oklch(0.2, 0.05, 210, 0.2), hexagono(_CENTRO, y, radio)
    z.poligono(hexagono(_CENTRO, y, radio * 0.66), borde=fino)
    for i in range(3):
        z.linea(puntas[i], puntas[i + 3], fino)


def _sombra(z: Lienzo, y: float) -> None:
    """La de la placa de encima. El PDF no sabe difuminar: son capas muy finas."""
    z.c.saveState()
    z.c.clipPath(z._ruta(hexagono(_CENTRO, y, _RADIO)), stroke=0, fill=0)
    for i in range(30):
        z.elipse(
            _CENTRO, y - _SEPARACION + 40, _RADIO * (1.06 - i * 0.016), _RADIO * (0.56 - i * 0.0095),
            Color(0, 0, 0, alpha=0.036),
        )
    z.c.restoreState()
