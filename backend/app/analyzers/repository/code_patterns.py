"""Fallos de seguridad en el codigo, buscados con Semgrep dentro del sandbox.

Las reglas son propias (`analyzer/reglas`) y van dentro de la imagen: la
licencia de las del registro de Semgrep no permite usarlas en un servicio como
este, y el contenedor no tiene red para bajarlas.

Cada regla declara su certeza. Es alta solo si se siguio el dato desde la
peticion hasta el punto peligroso; entonces el hallazgo limita la nota. Es
critico si entrega el servidor o la base de datos, y alto si no. Lo demas avisa sin hundirla: un proyecto bueno no puede pagar por una
sospecha.
"""

import json
import os
import re
import shlex
from collections import defaultdict
from dataclasses import replace
from pathlib import Path

from app.analyzers.base import AnalyzerResult, FindingData, es_archivo_del_repositorio, leer_texto
from app.analyzers.repository.rutas import es_archivo_de_prueba, es_material_ficticio
from app.analyzers.repository.secrets_scan import ANALYZER_IMAGE, _strip_container_prefix
from app.utils.sandbox import run_in_sandbox

# Con los 240 de Gitleaks cabe en el limite de la tarea (570).
SEMGREP_TIMEOUT_SECONDS = 200
REGLAS_EN_LA_IMAGEN = "/opt/reglas"
REPORT_PATH = "/tmp/semgrep.json"
MAX_UBICACIONES = 5
MAX_BYTES = 1_000_000
# Para que la orden no se haga interminable.
MAX_EXCLUIDAS = 500

_JS = frozenset({".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx"})
_CON_REGLAS = _JS | {".py", ".php", ".java", ".go"}
# Suelen traer copias de librerias o codigo generado, pero tambien pueden traer
# el servidor: se excluyen solo si no hay nada que mirar dentro.
_CARPETAS_DUDOSAS = ("vendor", "dist", "build")
# Donde empieza todo fallo confirmado en JavaScript. Una libreria de navegador
# compilada no lee peticiones.
_LEE_PETICIONES = re.compile(rb"\b(req|request|ctx)\s*\.\s*(query|body|params|headers|cookies|request)\b")
# La carpeta de la propia web se llama asi a menudo; no es un manual.
_CARPETAS_DE_LA_WEB = frozenset({"site", "website"})

# El proyecto analizado no puede esconder nada: ni con comentarios `nosemgrep`
# ni con su propio `.semgrepignore`.
_ORDEN = (
    f"semgrep scan --config {REGLAS_EN_LA_IMAGEN} --metrics off --disable-version-check --oss-only "
    "--disable-nosem --no-git-ignore --x-ignore-semgrepignore-files "
    "--exclude node_modules --exclude .git --exclude '*.min.*' {excluir}"
    f"--jobs 1 --max-memory 350 --timeout 5 --timeout-threshold 3 --max-target-bytes {MAX_BYTES} "
    f"--json --output {REPORT_PATH} /repo >/dev/null 2>&1; "
    f"codigo=$?; cat {REPORT_PATH} 2>/dev/null; exit $codigo"
)

# (titulo, que pasa, como se arregla)
GRUPOS: dict[str, tuple[str, str, str]] = {
    "inyeccion-sql": (
        "Inyección SQL",
        "Un atacante puede leer o cambiar toda la base de datos escribiendo SQL en un campo.",
        "Usa consultas parametrizadas: el valor va aparte, nunca dentro del texto de la consulta.",
    ),
    "inyeccion-nosql": (
        "Inyección NoSQL",
        "Un atacante puede cambiar la consulta enviando un objeto donde se esperaba un texto.",
        "Convierte cada valor a su tipo (texto o número) antes de usarlo en la consulta.",
    ),
    "inyeccion-comandos": (
        "Ejecución de comandos del sistema",
        "Un atacante puede ejecutar cualquier comando en el servidor.",
        "Pasa los argumentos como lista y sin intérprete de comandos, y admite solo valores conocidos.",
    ),
    "ejecucion-codigo": (
        "Ejecución de código que llega de fuera",
        "Un atacante puede ejecutar su propio código en el servidor.",
        "No evalúes texto como código. Para leer datos usa un formato como JSON.",
    ),
    "xss": (
        "XSS: se muestra HTML sin limpiar",
        "Un atacante puede meter código en la página y actuar en nombre de quien la visite.",
        "Escapa los datos antes de mostrarlos, o usa una plantilla que lo haga sola.",
    ),
    "ruta-de-archivo": (
        "Acceso a archivos fuera de lugar",
        "Con una ruta como ../../ un atacante puede leer archivos que no debería.",
        "Quédate solo con el nombre del archivo y comprueba que sigue dentro de la carpeta permitida.",
    ),
    "deserializacion": (
        "Deserialización insegura",
        "Leer objetos que vienen de fuera puede ejecutar código en el servidor.",
        "Usa un formato de solo datos, como JSON.",
    ),
    "ssrf": (
        "Peticiones a direcciones elegidas por el usuario",
        "Un atacante puede usar tu servidor para llegar a servicios internos.",
        "Admite solo una lista de dominios conocidos.",
    ),
    "redireccion-abierta": (
        "Redirección abierta",
        "Un enlace a tu web puede acabar llevando a una página falsa.",
        "Redirige solo a rutas propias o a una lista de destinos conocidos.",
    ),
    "criptografia-debil": (
        "Criptografía débil",
        "MD5, SHA-1 y similares se rompen con facilidad.",
        "Para contraseñas usa Argon2 o bcrypt; para lo demás, SHA-256 o AES-GCM.",
    ),
    "tls-desactivado": (
        "Certificados sin comprobar",
        "Cualquiera en medio de la conexión puede leer o cambiar lo que se envía.",
        "Deja activada la comprobación de certificados.",
    ),
    "configuracion-insegura": (
        "Configuración insegura",
        "Una opción pensada para desarrollar deja la aplicación expuesta en producción.",
        "Revisa la opción y hazla depender del entorno.",
    ),
}

# Confirmados, dejan el servidor o todos los datos en manos de quien quiera:
# tan graves como una clave publicada.
GRUPOS_CRITICOS = frozenset({"inyeccion-sql", "inyeccion-comandos", "ejecucion-codigo", "deserializacion"})
CONFIRMADAS = ("critical", "high")
EN_EJEMPLOS = "ejemplo"

_ORDEN_GRAVEDAD = {"critical": 0, "high": 1, "medium": 2, "low": 3, EN_EJEMPLOS: 4}


def _gravedad(grupo: str, certeza: str, severidad: str) -> str:
    if severidad == "ERROR":
        if certeza != "alta":
            return "medium"
        return "critical" if grupo in GRUPOS_CRITICOS else "high"
    return "medium" if certeza == "alta" else "low"


# Las rutas las escribe un desconocido y van a una orden: solo estas letras.
_PAQUETE = re.compile(r"[A-Za-z0-9_][\w.~-]*(?:/[A-Za-z0-9_][\w.~-]*)+")
_MAX_BYTES_DE_LISTA = 10_000_000


def _de_terceros(vendor: Path, repo_dir: Path) -> list[Path]:
    """Las carpetas de `vendor` que son paquetes instalados por Go o Composer.

    Se fia de la lista que escribe cada gestor, cruzada con lo que declara el
    proyecto. Lo que hay en `vendor` y no esta en ella es codigo suyo.
    """
    def texto(ruta: Path) -> str:
        return leer_texto(ruta, _MAX_BYTES_DE_LISTA) if es_archivo_del_repositorio(ruta, repo_dir) else ""

    go = texto(vendor.parent / "go.mod")
    nombres = [n for n in re.findall(r"^# (\S+) v", texto(vendor / "modules.txt"), re.MULTILINE) if n in go]
    try:
        lista = json.loads(texto(vendor / "composer" / "installed.json") or "[]")
    except (ValueError, RecursionError):
        lista = []
    # Desde Composer 2 la lista va dentro de `packages`.
    lista = lista.get("packages") if isinstance(lista, dict) else lista
    declarado = texto(vendor.parent / "composer.lock") or texto(vendor.parent / "composer.json")
    for paquete in lista if isinstance(lista, list) else []:
        nombre = paquete.get("name") if isinstance(paquete, dict) else None
        if isinstance(nombre, str) and f'"{nombre}"' in declarado:
            nombres.append(nombre)
    return [vendor / n for n in dict.fromkeys(nombres) if _PAQUETE.fullmatch(n) and (vendor / n).is_dir()]


def _que_mirar(repo_dir: Path) -> tuple[list[str], list[str], list[str]]:
    """(carpetas a excluir, paquetes de terceros, archivos demasiado grandes)."""
    con_codigo: set[str] = set()
    terceros: list[str] = []
    ajenas: set[Path] = set()
    carpetas_vistas: list[str] = []
    grandes: list[str] = []
    for raiz, carpetas, archivos in os.walk(repo_dir):
        carpeta = Path(raiz)
        for c in list(carpetas):
            if c in ("node_modules", ".git"):
                carpetas.remove(c)
                continue
            if c == "vendor":
                ajenas.update(_de_terceros(carpeta / c, repo_dir))
            relativa = (carpeta / c).relative_to(repo_dir).as_posix()
            if carpeta / c in ajenas:
                carpetas.remove(c)
                terceros.append(relativa)
            else:
                carpetas_vistas.append(relativa)
        for nombre in archivos:
            ruta = carpeta / nombre
            if ruta.suffix.lower() not in _CON_REGLAS or ".min." in nombre.lower() or ruta.is_symlink():
                continue
            relativa = ruta.relative_to(repo_dir)
            dudosas = (set(_CARPETAS_DUDOSAS) - con_codigo).intersection(relativa.parts[:-1])
            try:
                grande = ruta.stat().st_size > MAX_BYTES
                if not (grande or dudosas):
                    continue
                if es_material_ficticio(relativa.as_posix(), salvo=_CARPETAS_DE_LA_WEB):
                    continue
                if ruta.suffix.lower() in _JS and not _LEE_PETICIONES.search(ruta.read_bytes()):
                    continue
            except OSError:
                continue
            if grande:
                grandes.append(relativa.as_posix())
            else:
                con_codigo |= dudosas
    excluir = [c for c in _CARPETAS_DUDOSAS if c not in con_codigo]
    if "vendor" not in excluir:
        # Semgrep excluye por como termina la ruta: si otra carpeta termina
        # igual, se mira todo y lo ajeno se quita despues.
        excluir += [t for t in terceros if not any(v.endswith(f"/{t}") for v in carpetas_vistas)][:MAX_EXCLUIDAS]
    return excluir, terceros, sorted(grandes)


class CodePatternsAnalyzer:
    name = "code_patterns"

    def analyze(self, repo_dir: Path) -> AnalyzerResult:
        excluir, terceros, grandes = _que_mirar(repo_dir)
        orden = _ORDEN.replace("{excluir}", "".join(f"--exclude {shlex.quote(c)} " for c in excluir))
        result = run_in_sandbox(
            ANALYZER_IMAGE, ["sh", "-c", orden], repo_dir, timeout_seconds=SEMGREP_TIMEOUT_SECONDS
        )
        if result.timed_out:
            return _sin_resultado("timeout")
        informe = _leer(result.stdout)
        if result.exit_code != 0 or informe is None:
            return _sin_resultado("error")

        # Las pruebas hacen cosas inseguras a proposito y no cuentan. En los
        # ejemplos y el manual solo se avisa de lo confirmado, sin quitar nota.
        casos: dict[tuple[str, str], list[dict]] = defaultdict(list)
        for r in informe["results"]:
            ruta = _strip_container_prefix(r["path"])
            extra = r.get("extra", {})
            meta = extra.get("metadata", {})
            if es_archivo_de_prueba(ruta) or ruta.startswith(tuple(f"{t}/" for t in terceros)) or meta.get("grupo") not in GRUPOS:
                continue
            gravedad = _gravedad(meta["grupo"], meta.get("certeza", "media"), extra.get("severity", "WARNING"))
            ejemplo = es_material_ficticio(ruta, salvo=_CARPETAS_DE_LA_WEB)
            if gravedad not in CONFIRMADAS and (ejemplo or set(_CARPETAS_DUDOSAS).intersection(ruta.split("/")[:-1])):
                continue
            if ejemplo:
                gravedad = EN_EJEMPLOS
            sitio = {"donde": f"{ruta}:{r['start']['line']}", "cwe": meta.get("cwe"), "mensaje": extra.get("message", "")}
            if sitio not in casos[(meta["grupo"], gravedad)]:
                casos[(meta["grupo"], gravedad)].append(sitio)

        mirados = informe.get("paths", {}).get("scanned", [])
        metrics = {
            "code_patterns_status": "ok" if mirados else "sin lenguajes",
            "code_patterns_files": len(mirados),
            "code_patterns_unread": grandes[:MAX_UBICACIONES],
            # Se dicen en el informe: no se mira ni su codigo ni su version.
            "third_party_packages": len(terceros),
            # Confirmados: se siguio el dato. Son los que quitan todos los puntos.
            "confirmed_flaw_count": sum(len(v) for (_, g), v in casos.items() if g in CONFIRMADAS),
            "possible_flaw_count": sum(len(v) for (_, g), v in casos.items() if g == "medium"),
            "code_flaw_groups": sorted({grupo for grupo, _ in casos}),
        }
        findings = [
            _hallazgo(grupo, gravedad, sitios)
            for (grupo, gravedad), sitios in sorted(casos.items(), key=lambda c: (_ORDEN_GRAVEDAD[c[0][1]], c[0][0]))
        ]
        return AnalyzerResult(dimension="security", metrics=metrics, findings=findings)


def _sin_resultado(estado: str) -> AnalyzerResult:
    return AnalyzerResult(dimension="security", metrics={"code_patterns_status": estado})


def _hallazgo(grupo: str, gravedad: str, sitios: list[dict]) -> FindingData:
    titulo, riesgo, arreglo = GRUPOS[grupo]
    lista = ", ".join(s["donde"] for s in sitios[:MAX_UBICACIONES])
    resto = len(sitios) - MAX_UBICACIONES
    detalle = f"{sitios[0]['mensaje']} {riesgo}".strip()
    if gravedad == EN_EJEMPLOS:
        detalle += " Está en una carpeta de ejemplos o documentación, así que no baja la nota: comprueba que no se publica."
    elif gravedad not in CONFIRMADAS:
        detalle += " Es una sospecha: conviene mirarlo a mano."
    if len(sitios) > 1:
        detalle += f" Aparece en {len(sitios)} sitios: {lista}" + (f" y {resto} más." if resto > 0 else ".")
    if sitios[0]["cwe"]:
        detalle += f" ({sitios[0]['cwe']})"
    return FindingData(
        type="security",
        severity="low" if gravedad == EN_EJEMPLOS else gravedad,
        title=titulo if gravedad in CONFIRMADAS else f"Posible: {titulo[0].lower() + titulo[1:] if not titulo.startswith('XSS') else titulo}",
        description=detalle,
        file_path=sitios[0]["donde"],
        recommendation=arreglo,
    )


def es_de_semgrep(titulo: str) -> bool:
    """Si un hallazgo guardado salio de aqui, por su titulo."""
    titulo = titulo.removeprefix("Posible: ").lower()
    return any(titulo == t.lower() for t, _, _ in GRUPOS.values())


def _leer(stdout: str) -> dict | None:
    try:
        datos = json.loads(stdout)
    except json.JSONDecodeError:
        return None
    return datos if isinstance(datos, dict) and isinstance(datos.get("results"), list) else None


def reconciliar(metrics: dict, findings: list[FindingData]) -> list[FindingData]:
    """Quita lo que ya dice Semgrep y rebaja lo que no pudo confirmar.

    La comprobacion por texto da por grave cualquier `eval`. Si Semgrep miro el
    codigo y no vio llegar datos de fuera, es una sospecha, no un fallo.
    """
    if metrics.get("code_patterns_status") != "ok":
        return findings
    grupos = set(metrics.get("code_flaw_groups", ()))
    salida = []
    for f in findings:
        propio = next((g for inicio, g in _POR_TEXTO.items() if f.title.startswith(inicio)), None)
        if propio is None:
            salida.append(f)
        elif not grupos & propio:
            salida.append(replace(f, severity="medium"))
    return salida


_POR_TEXTO = {
    "Se ejecuta código dinámico": {"ejecucion-codigo", "inyeccion-comandos"},
    "Posible SQL construido": {"inyeccion-sql"},
}
