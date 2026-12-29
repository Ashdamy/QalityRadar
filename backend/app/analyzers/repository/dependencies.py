"""Dependencias: vulnerabilidades conocidas y salud del arbol de paquetes.

Diseno deliberado: `npm audit` y `pip-audit` necesitan consultar internet, y
el sandbox corre con la red cortada, que es justo lo que lo hace seguro. En
vez de abrir un resquicio en el aislamiento, se separan las dos tareas:

1. Leer los manifiestos y los ficheros de bloqueo es interpretar texto: no
   ejecuta nada del proyecto analizado, asi que se hace directamente en el
   worker (ver `paquetes.py`).
2. La consulta de vulnerabilidades se hace desde el worker contra la API
   publica de OSV.dev, enviando **solo nombres y versiones de paquetes**.
   Nunca sale codigo del usuario hacia un tercero.

Asi el sandbox conserva `--network=none` intacto.

No todo lo vulnerable pesa igual. Casi cualquier proyecto de JavaScript tiene
algun aviso en las herramientas con las que se programa, que nunca llegan a
quien usa la aplicacion: se cuentan, pero en un solo hallazgo leve. Lo que si
llega a produccion se avisa con la gravedad que publica la propia base.
"""

import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import quote

import httpx

from app.analyzers.base import AnalyzerResult, FindingData
from app.analyzers.repository.paquetes import (
    Paquete,
    hay_manifiesto_sin_lector,
    recoger_paquetes,
    tiene_lockfile,
)
from app.analyzers.repository.sin_dependencias import no_usa_dependencias

OSV_BATCH_URL = "https://api.osv.dev/v1/querybatch"
OSV_VULN_URL = "https://api.osv.dev/v1/vulns/"
OSV_TIMEOUT_SECONDS = 20
# Es el maximo que admite OSV en una consulta. Los de produccion van delante.
MAX_PACKAGES_TO_QUERY = 1000
# Cada ficha es una peticion aparte.
MAX_FICHAS = 80
MAX_REPORTED = 10

# Con menos de la mitad revisado no se puede afirmar que este todo bien.
COBERTURA_MINIMA = 0.5

_ORDEN = {"low": 0, "medium": 1, "high": 2}
# Un fallo critico en una dependencia es grave, pero no es lo mismo que una
# clave expuesta: hace falta que el codigo use justo la parte afectada.
_GRAVEDAD_DE_OSV = {"LOW": "low", "MODERATE": "medium", "MEDIUM": "medium", "HIGH": "high", "CRITICAL": "high"}
_GRAVEDAD_ESCRITA = {"low": "baja", "medium": "media", "high": "alta"}


class DependenciesAnalyzer:
    name = "dependencies"

    def analyze(self, repo_dir: Path) -> AnalyzerResult:
        packages = recoger_paquetes(repo_dir)
        declarados = [p for p in packages if p.directo]
        con_version = [p for p in packages if p.version]
        declarados_con_version = [p for p in declarados if p.version]

        metrics = {
            "declared_dependency_count": len(declarados),
            "pinned_dependency_count": len(declarados_con_version),
            "dependency_ecosystems": sorted({p.ecosystem for p in packages}),
            # La rubrica de seguridad tambien lo puntua, y cada caracteristica
            # solo ve las metricas de sus propios analizadores. El hallazgo, en
            # cambio, lo da solo portabilidad: es un unico problema.
            "has_dependency_lockfile": tiene_lockfile(repo_dir),
            "has_no_dependencies": not packages and no_usa_dependencias(repo_dir),
            "has_unreadable_manifest": not packages and hay_manifiesto_sin_lector(repo_dir),
        }

        findings: list[FindingData] = []

        if not packages:
            metrics["vulnerability_scan_status"] = (
                "sin dependencias"
                if metrics["has_no_dependencies"]
                else "no se encontraron dependencias que se puedan leer"
            )
            return AnalyzerResult(dimension="security", metrics=metrics, findings=findings)

        vulnerable, status = _query_osv(con_version[:MAX_PACKAGES_TO_QUERY])
        if status == "ok" and len(declarados_con_version) < COBERTURA_MINIMA * len(declarados):
            status = f"solo se conoce la versión de {len(declarados_con_version)} de {len(declarados)}"

        en_produccion = [v for v in vulnerable if not v["package"].dev]
        al_programar = [v for v in vulnerable if v["package"].dev]
        _anadir_fichas(en_produccion)
        en_produccion.sort(key=lambda v: (-_ORDEN[v["severity"]], not v["package"].directo))

        metrics["vulnerability_scan_status"] = status
        metrics["checked_dependency_count"] = min(len(con_version), MAX_PACKAGES_TO_QUERY)
        # Lo leve se cuenta en el informe, pero no quita los puntos.
        metrics["vulnerable_dependency_count"] = sum(v["severity"] != "low" for v in en_produccion)
        metrics["vulnerable_dev_dependency_count"] = len(al_programar)
        metrics["vulnerable_dependencies"] = [v["package"].name for v in en_produccion][:20]

        findings.extend(_hallazgo(v) for v in en_produccion[:MAX_REPORTED])
        resto = en_produccion[MAX_REPORTED:]
        if resto:
            findings.append(
                FindingData(
                    type="dependency",
                    severity=resto[0]["severity"],
                    title=f"Hay {len(resto)} dependencias vulnerables más",
                    description=f"En total {len(en_produccion)} dependencias tienen vulnerabilidades conocidas.",
                    recommendation="Revisa el informe completo con la herramienta de auditoría de tu gestor.",
                )
            )
        if al_programar:
            findings.append(_hallazgo_de_desarrollo(al_programar))

        # Una dependencia sin version fijada puede traer cualquier cosa manana.
        sin_fijar = len(declarados) - len(declarados_con_version)
        if sin_fijar and sin_fijar / len(declarados) > 0.5:
            findings.append(
                FindingData(
                    type="dependency",
                    severity="medium",
                    title=f"{sin_fijar} dependencias sin versión fijada",
                    description=(
                        "Más de la mitad de las dependencias no fijan versión. Cada instalación "
                        "puede traer código distinto, y una versión nueva con un fallo entra sin "
                        "que nadie lo decida. Tampoco se puede saber si la que usas es vulnerable."
                    ),
                    recommendation="Fija las versiones y versiona el lockfile.",
                )
            )

        return AnalyzerResult(dimension="security", metrics=metrics, findings=findings)


def _hallazgo(vuln: dict) -> FindingData:
    paquete: Paquete = vuln["package"]
    cuantas = "una vulnerabilidad conocida" if vuln["count"] == 1 else f"{vuln['count']} vulnerabilidades conocidas"
    gravedad = f", de gravedad {_GRAVEDAD_ESCRITA[vuln['severity']]}" if vuln["severity_known"] else ""
    destino = f"la {vuln['fixed']} o una posterior" if vuln["fixed"] else "una versión corregida"
    if paquete.directo:
        origen, arreglo = "", f"Actualiza {paquete.name} a {destino}."
    else:
        origen = " No la declaras tú: la trae otra de tus dependencias."
        arreglo = (
            f"Actualiza la dependencia que trae {paquete.name}, o fuerza {destino} desde tu gestor de paquetes."
        )
    return FindingData(
        type="dependency",
        severity=vuln["severity"],
        title=f"Dependencia vulnerable: {paquete.name} {paquete.version}",
        description=(
            f"La versión usada tiene {cuantas}{gravedad} ({', '.join(vuln['ids'][:3])}). Un atacante puede "
            f"aprovecharla sin necesidad de encontrar un fallo nuevo.{origen}"
        ),
        file_path=paquete.archivo,
        recommendation=arreglo,
    )


def _hallazgo_de_desarrollo(vulnerables: list[dict]) -> FindingData:
    nombres = sorted({v["package"].name for v in vulnerables})
    lista = ", ".join(nombres[:8]) + (f" y {len(nombres) - 8} más" if len(nombres) > 8 else "")
    return FindingData(
        type="dependency",
        severity="low",
        title=f"{len(nombres)} herramientas de desarrollo con vulnerabilidades conocidas",
        description=(
            f"Son {lista}. Solo se usan al programar o probar, así que no llegan a quien usa la "
            "aplicación ni penalizan la nota."
        ),
        file_path=vulnerables[0]["package"].archivo,
        recommendation="Actualízalas cuando toque, por ejemplo con la herramienta de auditoría de tu gestor.",
    )


def _query_osv(packages: list[Paquete]) -> tuple[list[dict], str]:
    """Consulta OSV.dev enviando solo nombres y versiones de paquetes."""
    if not packages:
        return [], "sin versiones exactas que consultar"

    consultas = [{"package": {"name": p.name, "ecosystem": p.ecosystem}, "version": p.version} for p in packages]
    try:
        respuesta = httpx.post(OSV_BATCH_URL, json={"queries": consultas}, timeout=OSV_TIMEOUT_SECONDS)
        respuesta.raise_for_status()
        resultados = respuesta.json().get("results", [])
        # Van en el mismo orden que las consultas. Si falta alguno no se sabe de
        # quien es cada uno, y los ultimos pasarian por limpios sin mirarlos.
        if len(resultados) != len(packages):
            raise ValueError("OSV no respondio a todos los paquetes")
    except (httpx.HTTPError, ValueError, AttributeError):
        # Si la consulta falla se informa, en vez de fingir que no hay
        # vulnerabilidades: la ausencia de datos no es una buena noticia.
        return [], "no se pudo consultar la base de vulnerabilidades"

    vulnerables = []
    for paquete, resultado in zip(packages, resultados, strict=True):
        ids = [v["id"] for v in (resultado or {}).get("vulns") or [] if v.get("id")]
        if ids:
            vulnerables.append({"package": paquete, "count": len(ids), "ids": ids})
    return vulnerables, "ok"


def _anadir_fichas(vulnerables: list[dict]) -> None:
    """Completa cada vulnerable con su gravedad y la version que lo corrige.

    La consulta por lotes solo devuelve identificadores. Si una ficha no se
    puede leer o no dice la gravedad, se trata como alta: no saberlo no es
    motivo para quitarle importancia.
    """
    ids = list(dict.fromkeys(i for v in vulnerables for i in v["ids"]))[:MAX_FICHAS]
    fichas: dict[str, dict] = {}
    if ids:
        with httpx.Client(timeout=OSV_TIMEOUT_SECONDS) as cliente, ThreadPoolExecutor(max_workers=8) as hilos:
            fichas = dict(zip(ids, hilos.map(lambda i: _leer_ficha(cliente, i), ids), strict=True))

    for vuln in vulnerables:
        suyas = [fichas.get(i) or {} for i in vuln["ids"]]
        gravedades = [g for g in map(_gravedad, suyas) if g]
        vuln["severity_known"] = bool(gravedades)
        vuln["severity"] = max(gravedades, key=_ORDEN.__getitem__) if gravedades else "high"
        vuln["fixed"] = _version_corregida(vuln["package"], suyas)


def _leer_ficha(cliente: httpx.Client, identificador: str) -> dict:
    try:
        respuesta = cliente.get(OSV_VULN_URL + quote(identificador, safe=""))
        respuesta.raise_for_status()
        datos = respuesta.json()
    except (httpx.HTTPError, ValueError):
        return {}
    return datos if isinstance(datos, dict) else {}


def _gravedad(ficha: dict) -> str | None:
    escrita = (ficha.get("database_specific") or {}).get("severity")
    return _GRAVEDAD_DE_OSV.get(escrita.upper()) if isinstance(escrita, str) else None


def _version_corregida(paquete: Paquete, fichas: list[dict]) -> str | None:
    """La menor version que corrige todas sus vulnerabilidades, si se sabe.

    Cada ficha puede traer varias, una por rama mantenida: vale la primera
    por encima de la instalada.
    """
    actual = _numeros(paquete.version)
    if actual is None:
        return None
    necesarias = []
    for ficha in fichas:
        corregidas = [
            evento["fixed"]
            for afectado in ficha.get("affected") or []
            if (afectado.get("package") or {}).get("name", "").lower() == paquete.name.lower()
            for rango in afectado.get("ranges") or []
            if rango.get("type") != "GIT"
            for evento in rango.get("events") or []
            if "fixed" in evento
        ]
        posteriores = [v for v in corregidas if (_numeros(v) or ()) > actual]
        if posteriores:
            necesarias.append(min(posteriores, key=_numeros))
        elif ficha.get("affected"):
            return None  # una de ellas aun no tiene arreglo
    return max(necesarias, key=_numeros) if necesarias else None


def _numeros(version: str | None) -> tuple[int, ...] | None:
    """1.10.2 -> (1, 10, 2). Las versiones previas (2.0.0-rc.1) no se recomiendan."""
    if not version or not re.fullmatch(r"v?\d+(\.\d+)*", version):
        return None
    return tuple(int(n) for n in version.removeprefix("v").split("."))
