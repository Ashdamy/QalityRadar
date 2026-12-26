"""Seguridad: confidencialidad e integridad, comprobadas de forma estatica.

Sub-caracteristicas de "Security" en ISO/IEC 25010:

- Confidencialidad: no hay credenciales expuestas en el repositorio.
- Integridad: las dependencias estan fijadas y hay revision de cambios.
- Autenticidad y responsabilidad: se detectan patrones de codigo peligrosos
  que permiten ejecutar contenido no confiable.

Esto NO sustituye a Gitleaks ni a Semgrep (`secrets_scan` y `code_patterns`).
Cubre lo evidente cuando el sandbox no esta disponible, y es deliberadamente conservador: prefiere no avisar antes que llenar
el informe de falsos positivos.
"""

import ast
import re
from pathlib import Path

from app.analyzers.base import (
    AnalyzerResult, FindingData, arbol_de_python, archivos_del_repositorio, es_archivo_del_repositorio, leer_texto,
)
from app.analyzers.repository.rutas import es_archivo_de_prueba, es_material_ficticio
from app.analyzers.repository.tipo_de_proyecto import es_libreria, se_espera_lockfile
from app.analyzers.repository.structure import IGNORED_DIRECTORIES

CODE_EXTENSIONS = {".py", ".js", ".jsx", ".ts", ".tsx", ".java", ".go", ".rb", ".php"}
MAX_FILES_TO_READ = 1000

# Credenciales asignadas literalmente. Se exige una cadena de longitud
# razonable para no marcar ejemplos vacios ni placeholders, y que mezcle letras
# y numeros: `password: "contrasena-incorrecta"` es un texto, no una clave. Lo
# que empieza por "/" es una ruta, como `token = "/api/v1/auth/refresh"`.
_HARDCODED_SECRET = re.compile(
    r"""(?ix)
    \b(api[_-]?key|secret|password|passwd|token|private[_-]?key|access[_-]?key)
    \s*[:=]\s*
    ['"]
    (?!/)
    (?=[A-Za-z/+_\-]*[0-9]) (?=[0-9/+_\-]*[A-Za-z])
    [A-Za-z0-9/+_\-]{16,}['"]
    """
)
# Valores claramente de ejemplo que no deben contar como hallazgo.
_PLACEHOLDER = re.compile(
    r"(?i)(your|example|placeholder|changeme|change[_-]me|xxx+|dummy|sample|test|fake|"
    r"ejemplo|prueba|cambiame|cambia[_-]|<.+>)"
)

# Ejecucion de contenido dinamico. Un metodo que se llame igual no cuenta:
# `regex.exec(texto)` busca en un texto y `modelo.eval()` pone PyTorch en modo
# evaluacion. De los metodos solo interesan los que ejecutan de verdad.
_DANGEROUS_EXEC = re.compile(
    r"""(?x)
    (?<![.\w$>:]) (?<!def\ ) (?<!function\ ) (?<!func\ ) (?: eval | exec ) \( (?!\s*\))
    | \b(?: window | globalThis | builtins ) \. (?: eval | exec ) \(
    | \b(?: child_process | childProcess | cp | getRuntime\(\) ) \. exec \(
    | \bnew\ Function\(
    """
)

# Una consulta SQL de verdad: el principio de una cadena y las palabras que la
# gramatica exige juntas. Con solo "select" o "update" cerca de una variable
# caian el `<select id={...}>` de cualquier formulario y los mensajes como
# `Progress update for ${canal}`. Todo en mayuscula o todo en minuscula, porque
# "Select a file from" es una frase.
_INICIO_SQL = (
    r"(?:(?:SELECT|select)\b(?=[\s\S]{0,300}?\b(?:FROM|from)\b)"
    r"|(?:INSERT\s+INTO|insert\s+into|DELETE\s+FROM|delete\s+from)\b"
    r"|(?:UPDATE|update)\s[^\n]{0,60}?\s(?:SET|set)\b)"
)
# Un nombre en mayusculas es una constante del propio codigo, no datos de fuera.
_CONSTANTE = r"[A-Z][A-Z0-9_]*\b(?![.(\[])"
_LITERAL = r"""(?:"[^"\n]*"|'[^'\n]*'|`[^`\n]*`)"""
_SQL_CONCAT = re.compile(
    rf"""(?x)
    # "SELECT ... " + variable, quiza con mas trozos fijos por medio.
    (?P<comilla>["'`]) \s* {_INICIO_SQL} (?: (?!(?P=comilla)) [^\n] ){{0,300}} (?P=comilla)
      (?: \s*\+\s* (?: {_LITERAL} | {_CONSTANTE} ) ){{0,10}}
      \s*[+%]\s* (?!{_CONSTANTE}) [\w$(]
    # `SELECT ... ${{variable}}`. Con una funcion delante (sql`...`) la
    # biblioteca parametriza, y `$${{n}}` escribe el hueco de un parametro.
    | (?<![\w$)\]]) (?<![^=]>) ` \s* {_INICIO_SQL} [^`\n]{{0,80}}?
      (?<!\$)\$\{{ (?!\s*{_CONSTANTE}\s*\}})
    # Sprintf("SELECT ... %s", variable)
    | (?: [sS]printf | String\.format ) \( \s* ["'`] \s* {_INICIO_SQL} [^"'`]{{0,300}} %[svq]
    """
)
_PARECE_SQL = re.compile(_INICIO_SQL)
_EMPIEZA_POR_SQL = re.compile(rf"\s*{_INICIO_SQL}")


def _ejecuta_texto(path: Path, text: str) -> bool:
    if not _DANGEROUS_EXEC.search(text):
        return False
    tree = arbol_de_python(text) if path.suffix.lower() == ".py" else None
    if tree is None:
        # Ni los comentarios ni la documentacion ejecutan nada.
        return any(
            _DANGEROUS_EXEC.search(linea)
            for linea in text.splitlines()
            if not linea.lstrip().startswith(("#", "//", "*", "/*"))
        )
    return any(_es_eval_de_python(node) for node in ast.walk(tree))


def _es_eval_de_python(node: ast.AST) -> bool:
    if not isinstance(node, ast.Call):
        return False
    funcion = node.func
    if isinstance(funcion, ast.Attribute) and isinstance(funcion.value, ast.Name):
        return funcion.value.id == "builtins" and funcion.attr in {"eval", "exec"}
    return isinstance(funcion, ast.Name) and funcion.id in {"eval", "exec"}


def _concatena_sql(path: Path, text: str) -> bool:
    if path.suffix.lower() == ".py" and _PARECE_SQL.search(text):
        tree = arbol_de_python(text)
        if tree is not None:
            return any(_une_sql_con_variables(node) for node in ast.walk(tree))
    return _SQL_CONCAT.search(text) is not None


def _une_sql_con_variables(node: ast.AST) -> bool:
    """`"SELECT ..." + x` o `"SELECT ... %s" % x`, no `execute("... %s", (x,))`.

    El segundo es una consulta parametrizada, justo lo que se recomienda.
    """
    if not isinstance(node, ast.BinOp) or not isinstance(node.op, (ast.Add, ast.Mod)):
        return False
    piezas = [node.right]
    izquierda = node.left
    while isinstance(izquierda, ast.BinOp) and isinstance(izquierda.op, (ast.Add, ast.Mod)):
        piezas.append(izquierda.right)
        izquierda = izquierda.left
    if not isinstance(izquierda, ast.Constant) or not isinstance(izquierda.value, str):
        return False
    if not _EMPIEZA_POR_SQL.match(izquierda.value):
        return False
    return any(not _es_fijo(pieza) for pieza in piezas)


def _es_fijo(node: ast.AST) -> bool:
    """Un literal o una constante del modulo, que por convencion va en mayusculas."""
    return isinstance(node, ast.Constant) or (isinstance(node, ast.Name) and node.id.isupper())


COMMITTED_SECRET_FILES = (".env", ".env.local", ".env.production", "credentials.json", "id_rsa")


# Sin `\s*` tras `^`: con miles de lineas vacias no acabaria nunca.
_ASIGNACION = re.compile(r"^[ \t]*(?:export[ \t]+)?([\w.\-]+)[ \t]*=[ \t]*(.*)$", re.MULTILINE)
# Ninguna clave es mas larga, y el resto lo puede escribir cualquiera.
_MAX_VALOR = 5_000
_NOMBRE_SECRETO = re.compile(r"SECRET|PASSWORD|PASSWD|TOKEN|API_?KEY|PRIVATE|ACCESS_KEY|DSN", re.IGNORECASE)
# Las palabras del nombre: `DB_PASS` y `dbPass` son lo mismo, y `PASSPORT_ID` no.
_PALABRAS = re.compile(r"[A-ZÑ]+(?![a-zñ])|[A-ZÑ]?[a-zñ]+")
_DE_CLAVE = {"pass", "pwd", "pw", "passphrase", "contrasena", "contraseña", "clave"}
# Estas tambien nombran cosas que no son secretas (`CACHE_KEY=usuarios`): solo
# cuentan si el valor parece generado al azar.
_QUIZA_DE_CLAVE = {"key", "auth", "credential", "credentials", "salt", "cookie", "webhook", "signature"}
_PUBLICAS = {"public", "publishable", "site", "pub"}
# Si el nombre acaba asi, habla de la clave y no la contiene: `COOKIE_DOMAIN`,
# `CACHE_KEY_PREFIX`, `TOKEN_EXPIRES`.
_DESCRIBE = {
    "domain", "prefix", "suffix", "name", "id", "url", "uri", "host", "port", "path", "file", "dir", "header", "ttl",
    "expires", "expire", "expiry", "expiration", "in", "age", "timeout", "lifetime", "minutes", "seconds", "hours", "days",
    "algorithm", "alg", "issuer", "audience", "type", "enabled", "disabled", "required", "size", "length", "version",
    "region", "endpoint", "email", "user", "username", "samesite", "secure", "limit", "scope", "scopes", "callback",
    "redirect", "rounds", "driver", "provider", "method", "mode",
}
# Hechas para ir en el navegador: Stripe, Clerk, Mapbox y PostHog.
_CLAVE_PUBLICA = re.compile(r"pk_(?:live|test)_|pk\.eyJ|phc_")
_SERVIDOR = re.compile(r"\.?(?:[a-z0-9-]+\.)+[a-z]{2,}(?::\d+)?")
# Con estos comienzos es una clave se llame como se llame la variable.
_CLAVE_CONOCIDA = re.compile(
    r"(?:sk|rk)_live_|gh[pousr]_\w{20}|github_pat_|glpat-|AKIA[0-9A-Z]{16}|xox[abprs]-|SG\.[\w-]{16}|sk-[\w-]{20}|-----BEGIN"
)
# El valor entero tiene que ser de relleno: que contenga `change` no basta.
_VALOR_DE_RELLENO = re.compile(
    r"|change[-_ ]?(?:me|this|it)\w*|(?:your|tu)[-_ ]?[a-z_\- ]*|<.*>|\$\{.*|x+|\*+|\.+"
    r"|(?:my|super|dev|test|local)?[-_]?(?:secret|password|passwd|token|key)(?:[-_]?(?:key|here))?"
    r"|postgres|root|admin|user|test|testing|dummy|example|ejemplo|placeholder|none|null|true|false|\d{1,4}",
    re.IGNORECASE,
)
# `postgres://usuario:clave@servidor`: la clave va dentro de la direccion.
_CLAVE_EN_URL = re.compile(r"://[^:/\s@]*:([^@\s]+)@")


def _valor(texto: str) -> str:
    """Lo que hay tras el `=`, sin comillas ni comentario."""
    texto = texto.strip()
    entre_comillas = re.match(r"""(["'])(.*?)\1""", texto)
    return entre_comillas[2].strip() if entre_comillas else re.split(r"(?:^|\s)#", texto)[0].strip()


def _parece_al_azar(valor: str) -> bool:
    """`q83vEjRWeJAS` si; `tienda24_prod`, una ruta o una direccion, no."""
    if len(valor) < 12 or valor.startswith(("/", ".", "~")) or "://" in valor or re.search(r"\s", valor):
        return False
    if _SERVIDOR.fullmatch(valor):
        return False
    # En lo que escribe una persona, las cifras van juntas; al azar, salteadas.
    return any(
        len(re.findall(r"(?<=[A-Za-z])[0-9]|(?<=[0-9])[A-Za-z]", trozo)) >= 3
        for trozo in re.findall(r"[A-Za-z0-9]{8,}", valor.removeprefix("base64:"))
    )


def _es_secreto(nombre: str, valor: str) -> bool:
    """Si esa linea de un `.env` filtra algo, por el nombre y por el valor."""
    if _CLAVE_CONOCIDA.match(valor):
        return True
    if _VALOR_DE_RELLENO.fullmatch(valor) or _CLAVE_PUBLICA.match(valor):
        return False
    palabras = [p.lower() for p in _PALABRAS.findall(nombre)]
    describe = bool(palabras) and palabras[-1] in _DESCRIBE
    if describe and not _parece_al_azar(valor):
        return False
    # `PWD` a secas es la carpeta en la que se esta.
    if _NOMBRE_SECRETO.search(nombre) or (_DE_CLAVE.intersection(palabras) and palabras != ["pwd"]):
        return True
    if describe or _PUBLICAS.intersection(palabras):
        return False
    return bool(_QUIZA_DE_CLAVE.intersection(palabras)) and _parece_al_azar(valor)


def _con_valores_reales(repo_dir: Path, nombres: list[str]) -> bool:
    """False solo si son `.env` y ninguna clave tiene un valor que parezca real."""
    for nombre in nombres:
        if not nombre.startswith(".env") or not es_archivo_del_repositorio(repo_dir / nombre, repo_dir):
            return True
        texto = leer_texto(repo_dir / nombre)
        for variable, valor in _ASIGNACION.findall(texto):
            valor = _valor(valor[:_MAX_VALOR])
            if _es_secreto(variable, valor):
                return True
            if any(not _VALOR_DE_RELLENO.fullmatch(clave) for clave in _CLAVE_EN_URL.findall(valor)):
                return True
    return False


class SecurityBasicsAnalyzer:
    name = "security_basics"

    def analyze(self, repo_dir: Path) -> AnalyzerResult:
        hardcoded: list[str] = []
        dangerous_exec: list[str] = []
        sql_concat: list[str] = []
        code_files = 0

        for path in archivos_del_repositorio(repo_dir):
            if code_files >= MAX_FILES_TO_READ:
                break
            if not path.is_file() or path.suffix.lower() not in CODE_EXTENSIONS:
                continue
            relative = path.relative_to(repo_dir)
            parts = relative.parts
            if any(part in IGNORED_DIRECTORIES for part in parts):
                continue
            display = str(relative).replace("\\", "/")
            # Las pruebas usan credenciales ficticias y trucos a proposito, y lo
            # minificado es codigo de terceros que nadie ha escrito aqui.
            if es_archivo_de_prueba(display) or ".min." in path.name.lower():
                continue
            try:
                text = leer_texto(path)
            except OSError:
                continue
            code_files += 1

            if not es_material_ficticio(display) and any(
                not _PLACEHOLDER.search(match.group(0)) for match in _HARDCODED_SECRET.finditer(text)
            ):
                hardcoded.append(display)
            if _ejecuta_texto(path, text):
                dangerous_exec.append(display)
            if _concatena_sql(path, text):
                sql_concat.append(display)

        committed_secret_files = [
            name for name in COMMITTED_SECRET_FILES if (repo_dir / name).is_file()
        ]
        libreria = es_libreria(repo_dir)
        gitignore = repo_dir / ".gitignore"
        gitignore_text = (
            leer_texto(gitignore)
            if es_archivo_del_repositorio(gitignore, repo_dir)
            else ""
        )
        gitignore_covers_env = ".env" in gitignore_text

        metrics = {
            "code_files_scanned": code_files,
            "is_library": libreria,
            "lockfile_expected": se_espera_lockfile(repo_dir),
            "hardcoded_secret_file_count": len(hardcoded),
            "committed_secret_files": committed_secret_files,
            "gitignore_covers_env": gitignore_covers_env,
            "dangerous_eval_file_count": len(dangerous_exec),
            "sql_concatenation_file_count": len(sql_concat),
        }

        findings: list[FindingData] = []
        if committed_secret_files:
            findings.append(
                FindingData(
                    type="security",
                    # Una plantilla con `changethis` no filtra nada, pero invita a
                    # que el siguiente la rellene y la suba.
                    severity="critical" if _con_valores_reales(repo_dir, committed_secret_files) else "medium",
                    title=f"Hay archivos de credenciales versionados: {', '.join(committed_secret_files)}",
                    description=(
                        "Estos archivos suelen contener claves y contraseñas reales. Al estar en el "
                        "repositorio quedan en el historial de git para siempre, aunque se borren "
                        "después, y son visibles para cualquiera con acceso al código."
                    ),
                    file_path=committed_secret_files[0],
                    recommendation=(
                        "Retíralos del repositorio, añádelos a .gitignore y rota inmediatamente "
                        "todas las credenciales que contuvieran."
                    ),
                )
            )
        if hardcoded:
            findings.append(
                FindingData(
                    type="security",
                    severity="critical",
                    title=f"Hay credenciales escritas en el código en {len(hardcoded)} archivos",
                    description=(
                        "Se encontraron claves o contraseñas asignadas literalmente en el código "
                        "fuente. Quedan en el historial de git y se filtran con cada copia del "
                        "repositorio."
                    ),
                    file_path=hardcoded[0],
                    recommendation="Muévelas a variables de entorno y rota las que estuvieran expuestas.",
                )
            )
        if not gitignore_covers_env and not libreria:
            findings.append(
                FindingData(
                    type="security",
                    severity="medium",
                    title="El .gitignore no protege los archivos .env",
                    description=(
                        "Sin una regla para .env, es cuestión de tiempo que alguien suba por "
                        "accidente un archivo con credenciales reales."
                    ),
                    recommendation="Agrega `.env` al .gitignore.",
                )
            )
        if dangerous_exec:
            findings.append(
                FindingData(
                    type="security",
                    severity="high",
                    title=f"Se ejecuta código dinámico en {len(dangerous_exec)} archivos",
                    description=(
                        "Se usan construcciones como eval o exec. Si alguna recibe datos que vengan "
                        "del usuario, un atacante puede ejecutar código arbitrario en el servidor."
                    ),
                    file_path=dangerous_exec[0],
                    recommendation="Sustitúyelas por alternativas que no evalúen texto como código.",
                )
            )
        if sql_concat:
            findings.append(
                FindingData(
                    type="security",
                    severity="high",
                    title=f"Posible SQL construido por concatenación en {len(sql_concat)} archivos",
                    description=(
                        "Se detectaron consultas SQL formadas uniendo texto con variables, el patrón "
                        "clásico de la inyección SQL."
                    ),
                    file_path=sql_concat[0],
                    recommendation="Usa consultas parametrizadas en lugar de concatenar valores.",
                )
            )

        return AnalyzerResult(dimension="security", metrics=metrics, findings=findings)
