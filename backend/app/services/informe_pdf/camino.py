"""En que orden arreglar y que nota queda tras cada arreglo.

Es el espejo de `frontend/src/lib/simulacion.ts`: los puntos de cada arreglo
vienen de `arreglos.py`, y aqui solo se suman, se ponderan y se aplican los
mismos topes por gravedad que en `scoring_service`.
"""

from dataclasses import dataclass

from app.services.scoring_service import CRITICAL_FINDING_SCORE_CAP, HIGH_FINDING_SCORE_CAP

TOPES = {"critical": CRITICAL_FINDING_SCORE_CAP, "high": HIGH_FINDING_SCORE_CAP}
GRAVES = tuple(TOPES)
# Por debajo de esto el redondeo ensenaria "+0,0".
MINIMO = 0.05


@dataclass(frozen=True)
class Paso:
    numero: int
    arreglo: dict
    # Lo que sube la nota al llegar a el, y en cuanto queda. Nulos si no se
    # puede calcular.
    sube: float | None
    nota: float | None

    @property
    def grave(self) -> bool:
        return self.arreglo["severity"] in GRAVES

    @property
    def se_nota(self) -> bool:
        return self.sube is not None and self.sube >= MINIMO


def origen(nombre: str) -> str:
    lado, separador, _ = nombre.partition(":")
    return lado if separador else ""


class Simulador:
    def __init__(self, tipo: str, nota: float, dimensiones: list, arreglos: list[dict]):
        self.tipo, self.nota, self.arreglos = tipo, nota, arreglos
        cuentan = [d for d in dimensiones if float(d.weight) > 0]
        self.notas = {d.name: float(d.score) for d in cuentan}
        # En el combinado, el codigo y la produccion valen la mitad cada uno.
        total: dict[str, float] = {}
        for d in cuentan:
            total[origen(d.name)] = total.get(origen(d.name), 0.0) + float(d.weight)
        self.lados = list(total)
        self.pesos = {d.name: float(d.weight) / total[origen(d.name)] / len(total) for d in cuentan}

    def puntos(self, arreglo: dict) -> float:
        """Los que suma, antes de aplicar topes."""
        return sum(p * self.pesos.get(d, 0.0) for d, p in arreglo["gains"].items())

    def nota_con(self, hechos: set[str]) -> float:
        if not hechos:
            return self.nota
        notas = dict(self.notas)
        for a in self.arreglos:
            if a["id"] in hechos and (not a["requires"] or a["requires"] in hechos):
                for d, p in a["gains"].items():
                    if d in notas:
                        notas[d] = min(100.0, notas[d] + p)
        quedan = [a for a in self.arreglos if a["id"] not in hechos]
        suma = sum(self._limitado(lado, notas, quedan) for lado in self.lados)
        # Resolver algo nunca baja la nota: el redondeo de los pesos guardados
        # no debe verse como una perdida.
        return max(self.nota, min(suma, _tope(quedan)))

    def _limitado(self, lado: str, notas: dict[str, float], quedan: list[dict]) -> float:
        puntos = sum(n * self.pesos[d] for d, n in notas.items() if origen(d) == lado)
        suyos = [a for a in quedan if origen(a["dimension"]) == lado]
        es_codigo = lado == "codigo" or self.tipo == "repository"
        if es_codigo and any(a["severity"] == "critical" for a in suyos):
            return puntos * _tope(suyos) / 100
        return min(puntos, _tope(suyos) / len(self.lados))


def _tope(quedan: list[dict]) -> float:
    return min([100.0, *(TOPES[a["severity"]] for a in quedan if a["severity"] in TOPES)])


def camino(tipo: str, nota: float | None, dimensiones: list, arreglos: list[dict], simulable: bool) -> list[Paso]:
    """Primero lo grave y despues lo que mas suma. Sin nota no se prometen puntos."""
    if nota is None or not simulable:
        return [Paso(i, a, None, None) for i, a in enumerate(arreglos, 1)]
    simulador = Simulador(tipo, nota, dimensiones, arreglos)
    orden = {"critical": 0, "high": 1}
    pasos: list[Paso] = []
    hechos: set[str] = set()
    antes = nota
    for i, a in enumerate(
        sorted(arreglos, key=lambda a: (orden.get(a["severity"], 2), -simulador.puntos(a))), 1
    ):
        hechos.add(a["id"])
        ahora = simulador.nota_con(hechos)
        pasos.append(Paso(i, a, ahora - antes, ahora))
        antes = ahora
    return pasos
