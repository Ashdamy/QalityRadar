"""Fiabilidad: tolerancia a fallos y recuperabilidad.

Sub-caracteristicas de "Reliability" en ISO/IEC 25010 que se pueden observar
leyendo el codigo:

- Tolerancia a fallos: el codigo contempla que las cosas fallen (manejo de
  errores, timeouts, reintentos) en vez de asumir el camino feliz.
- Recuperabilidad: deja rastro para diagnosticar (logging) y sus cambios de
  estado son reversibles (migraciones, transacciones).
- Madurez: se detectan anti-patrones que degradan la fiabilidad, sobre todo
  los bloques que capturan un error y lo descartan en silencio.
"""

import ast
import re
from pathlib import Path

from app.analyzers.base import AnalyzerResult, FindingData, archivos_del_repositorio, leer_texto
from app.analyzers.repository.rutas import es_material_ficticio
from app.analyzers.repository.tipo_de_proyecto import es_libreria
from app.analyzers.repository.structure import IGNORED_DIRECTORIES

CODE_EXTENSIONS = {
    ".py", ".js", ".jsx", ".ts", ".tsx", ".java", ".go", ".rb", ".php", ".cs", ".kt", ".rs", ".swift",
}
MAX_FILES_TO_READ = 1500

# Manejo de errores explicito.
_TRY = re.compile(
    r"^\s*(try\s*[:{]|catch\s*\(|rescue\b)|\.catch\(|\bcatch\s*[({]|\berr != nil\b|\bResult<|\bdo \{", re.MULTILINE
)
# Capturas que se tragan el error sin hacer nada: el fallo desaparece sin
# rastro, que es peor que no capturarlo.
_SILENT_JS = re.compile(r"catch\s*(\([^)]*\))?\s*\{\s*\}")
# Lo que atrapa cualquier cosa. Ignorar una excepcion concreta es una decision.
_GENERICAS = {"Exception", "BaseException"}

_LOGGING = re.compile(
    r"\b(logging\.|logger\.|winston|pino|structlog|loguru|slog\.|logrus|zap\.|error_log\(|ILogger|LoggerFactory|tracing::"
    r"|log\.(info|warn|error|debug|print|fatal))",
    re.IGNORECASE,
)
_BASE_DE_DATOS = re.compile(
    r"\b(sqlalchemy|django\.db|psycopg|sqlite3|sequelize|mongoose|prisma|typeorm|knex|activerecord|gorm|"
    r"javax\.persistence|jakarta\.persistence|EntityFramework|DbContext|diesel|sqlx|PDO|mysqli)\b"
)
_TIMEOUT = re.compile(r"\btimeout\b", re.IGNORECASE)
_RETRY = re.compile(r"\b(retry|retries|backoff|tenacity)\b", re.IGNORECASE)


def _capturas_de_python(text: str) -> tuple[bool, bool]:
    """(descarta cualquier error en silencio, captura sin tipo)."""
    try:
        arbol = ast.parse(text)
    except (SyntaxError, ValueError, RecursionError):
        return False, False
    lineas = text.splitlines()
    silencio = sin_tipo = False
    for nodo in ast.walk(arbol):
        if not isinstance(nodo, ast.ExceptHandler):
            continue
        sin_tipo = sin_tipo or nodo.type is None
        tipos = nodo.type.elts if isinstance(nodo.type, ast.Tuple) else [nodo.type]
        generica = any(t is None or getattr(t, "id", "") in _GENERICAS for t in tipos)
        vacia = all(
            isinstance(i, ast.Pass) or (isinstance(i, ast.Expr) and isinstance(i.value, ast.Constant)) for i in nodo.body
        )
        # Con un comentario al lado, alguien explico por que se ignora.
        explicada = any("#" in linea for linea in lineas[nodo.lineno - 1 : nodo.end_lineno])
        silencio = silencio or (generica and vacia and not explicada)
    return silencio, sin_tipo


class ErrorHandlingAnalyzer:
    name = "error_handling"

    def analyze(self, repo_dir: Path) -> AnalyzerResult:
        files_with_error_handling = 0
        code_files = 0
        silent_catches: list[str] = []
        bare_excepts: list[str] = []
        files_with_logging = 0
        files_with_timeout = 0
        files_with_retry = 0
        uses_database = False

        for path in archivos_del_repositorio(repo_dir):
            if code_files >= MAX_FILES_TO_READ:
                break
            if not path.is_file() or path.suffix.lower() not in CODE_EXTENSIONS:
                continue
            relative = path.relative_to(repo_dir)
            if any(part in IGNORED_DIRECTORIES for part in relative.parts):
                continue
            # En las pruebas se ignoran errores a proposito, y lo minificado es
            # codigo de terceros.
            if es_material_ficticio(relative.as_posix()) or ".min." in path.name.lower():
                continue

            try:
                text = leer_texto(path)
            except OSError:
                continue
            if not text.strip():
                continue

            code_files += 1
            display = str(relative).replace("\\", "/")

            if _TRY.search(text):
                files_with_error_handling += 1
            if path.suffix.lower() == ".py":
                silencio, sin_tipo = _capturas_de_python(text)
            else:
                silencio, sin_tipo = _SILENT_JS.search(text) is not None, False
            if silencio:
                silent_catches.append(display)
            if sin_tipo:
                bare_excepts.append(display)
            if _BASE_DE_DATOS.search(text):
                uses_database = True
            if _LOGGING.search(text):
                files_with_logging += 1
            if _TIMEOUT.search(text):
                files_with_timeout += 1
            if _RETRY.search(text):
                files_with_retry += 1

        has_migrations = any(
            path.is_dir() and path.name.lower() in ("migrations", "alembic", "migrate", "prisma", "migration", "flyway")
            for path in archivos_del_repositorio(repo_dir)
            if not any(part in IGNORED_DIRECTORIES for part in path.relative_to(repo_dir).parts)
        )
        libreria = es_libreria(repo_dir)

        metrics = {
            "is_library": libreria,
            "uses_database": uses_database,
            "code_files_scanned": code_files,
            "error_handling_ratio": round(files_with_error_handling / code_files, 3) if code_files else 0.0,
            "logging_ratio": round(files_with_logging / code_files, 3) if code_files else 0.0,
            "silent_catch_count": len(silent_catches),
            "silent_catch_ratio": round(len(silent_catches) / code_files, 3) if code_files else 0.0,
            "bare_except_count": len(bare_excepts),
            "uses_timeouts": files_with_timeout > 0,
            "uses_retries": files_with_retry > 0,
            "has_migrations": has_migrations,
        }

        findings: list[FindingData] = []
        if silent_catches:
            findings.append(
                FindingData(
                    type="security",
                    severity="medium",
                    title=f"Hay {len(silent_catches)} bloques que descartan errores en silencio",
                    description=(
                        "Se capturan excepciones sin hacer nada con ellas. El fallo desaparece sin "
                        "dejar rastro, el programa sigue con datos posiblemente inválidos y "
                        "diagnosticar el problema después se vuelve casi imposible."
                    ),
                    file_path=silent_catches[0],
                    recommendation="Registra el error o vuelve a lanzarlo; nunca lo descartes en silencio.",
                )
            )
        if bare_excepts:
            findings.append(
                FindingData(
                    type="security",
                    severity="medium",
                    title=f"Hay {len(bare_excepts)} capturas de excepción sin tipo",
                    description=(
                        "Un `except:` sin tipo atrapa también interrupciones del sistema y errores "
                        "de programación, ocultando fallos que deberían detener el proceso."
                    ),
                    file_path=bare_excepts[0],
                    recommendation="Captura los tipos de excepción concretos que sabes manejar.",
                )
            )
        if code_files >= 5 and metrics["error_handling_ratio"] < 0.1:
            findings.append(
                FindingData(
                    type="security",
                    severity="medium",
                    title="Prácticamente no hay manejo de errores",
                    description=(
                        f"Solo el {metrics['error_handling_ratio']:.0%} de los archivos contempla que "
                        "algo pueda fallar. El código asume el camino feliz y cualquier imprevisto "
                        "termina en una caída."
                    ),
                    recommendation="Maneja los fallos en los límites del sistema: red, disco y entrada del usuario.",
                )
            )
        if code_files >= 5 and files_with_logging == 0 and not libreria:
            findings.append(
                FindingData(
                    type="security",
                    severity="medium",
                    title="El proyecto no registra nada",
                    description=(
                        "No se encontró ninguna llamada a un sistema de logging. Sin registros, "
                        "diagnosticar un fallo en producción depende de reproducirlo a ciegas."
                    ),
                    recommendation="Incorpora logging estructurado en las operaciones importantes.",
                )
            )

        return AnalyzerResult(dimension="reliability", metrics=metrics, findings=findings)
