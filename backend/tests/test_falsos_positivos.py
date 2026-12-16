"""Falsos positivos de la seguridad basica.

Cada caso inofensivo de aqui salia como critico o grave en un proyecto real, y
un critico limita la nota a 40. A su lado va siempre el caso peligroso: afinar
una regla no puede consistir en dejar de ver el problema.
"""

import pytest

from app.analyzers.repository.rutas import es_archivo_de_prueba, es_material_ficticio
from app.analyzers.repository.security_basics import SecurityBasicsAnalyzer

# Inventada, y partida para que los escaneres no la tomen por una de verdad.
CLAVE = "a8f5f167f44f" + "4964e6c998dee827110c"


def _metricas(tmp_path, nombre: str, contenido: str) -> dict:
    archivo = tmp_path / nombre
    archivo.parent.mkdir(parents=True, exist_ok=True)
    archivo.write_text(contenido, encoding="utf-8")
    return SecurityBasicsAnalyzer().analyze(tmp_path).metrics


# -- Credenciales -----------------------------------------------------------


@pytest.mark.parametrize(
    "ruta",
    [
        "src/server/repo/supabase.test.ts", "src/auth.spec.js", "pkg/auth_test.go", "test_auth.py",
        "spec/auth_spec.rb", "src/AuthTest.java", "conftest.py", "e2e/cuenta.ts", "src/mocks/usuario.ts",
        "examples/cliente.py", "docs/conf.py",
    ],
)
def test_una_clave_en_pruebas_o_ejemplos_no_cuenta(tmp_path, ruta):
    assert _metricas(tmp_path, ruta, f'api_key = "{CLAVE}"\n')["hardcoded_secret_file_count"] == 0


@pytest.mark.parametrize("ruta", ["src/config.ts", "latest/config.py", "src/contest.py", "app/Latest.php"])
def test_una_clave_en_el_codigo_si_cuenta(tmp_path, ruta):
    assert _metricas(tmp_path, ruta, f'api_key = "{CLAVE}"\n')["hardcoded_secret_file_count"] == 1


@pytest.mark.parametrize(
    "linea",
    [
        'password: "contrasena-incorrecta"',
        'token = "/api/v1/auth/refresh-token"',
        'secret = "NOMBRE_DE_LA_VARIABLE"',
        'password = "clave-de-prueba-123456"',
    ],
)
def test_un_texto_no_es_una_clave(tmp_path, linea):
    assert _metricas(tmp_path, "src/textos.ts", linea)["hardcoded_secret_file_count"] == 0


def test_un_ejemplo_no_tapa_la_clave_que_viene_despues(tmp_path):
    contenido = f'password = "clave-de-prueba-123456"\napi_key = "{CLAVE}"\n'
    assert _metricas(tmp_path, "src/config.py", contenido)["hardcoded_secret_file_count"] == 1


# -- Codigo dinamico --------------------------------------------------------


@pytest.mark.parametrize(
    ("nombre", "linea"),
    [
        ("a.ts", "const m = FECHA_RE.exec(texto);"),
        ("a.ts", "const m = /^x-(\\d+)$/.exec(etiqueta);"),
        ("a.js", "await db.exec(consulta);"),
        ("a.js", "await page.$eval('h1', leer);"),
        ("a.js", "// aqui no se usa eval(texto)"),
        ("a.py", "modelo.eval()"),
        ("a.py", "ast.literal_eval(texto)"),
        ("a.py", "df.eval(expresion)"),
        ("a.py", '"""Nunca llames a eval(texto)."""'),
        ("a.php", "$pdo->exec($consulta);"),
    ],
)
def test_un_metodo_que_se_llama_igual_no_ejecuta_codigo(tmp_path, nombre, linea):
    assert _metricas(tmp_path, nombre, linea + "\n")["dangerous_eval_file_count"] == 0


@pytest.mark.parametrize(
    ("nombre", "linea"),
    [
        ("a.js", "const r = eval(entrada);"),
        ("a.js", "window.eval(entrada);"),
        ("a.js", "const f = new Function(entrada);"),
        ("a.js", "child_process.exec(orden);"),
        ("a.ts", "exec(`ls ${carpeta}`);"),
        ("a.py", "resultado = eval(entrada)"),
        ("a.py", "exec(entrada)"),
        ("a.py", "builtins.eval(entrada)"),
        # Python 2: no se puede leer con la gramatica y se mira el texto.
        ("a.py", "print 'hola'\nresultado = eval(entrada)"),
        ("A.java", "Runtime.getRuntime().exec(orden);"),
        ("a.php", "exec($orden);"),
    ],
)
def test_ejecutar_texto_se_sigue_avisando(tmp_path, nombre, linea):
    assert _metricas(tmp_path, nombre, linea + "\n")["dangerous_eval_file_count"] == 1


def test_lo_minificado_no_cuenta(tmp_path):
    assert _metricas(tmp_path, "static/jquery.min.js", "eval(x)")["dangerous_eval_file_count"] == 0


# -- SQL --------------------------------------------------------------------


@pytest.mark.parametrize(
    ("nombre", "codigo"),
    [
        ("a.tsx", "<select\n  id={`${prefijo}-motivo`}\n>"),
        ("a.ts", "log.info(`Progress update for ${tipo}: ${avance}%`);"),
        ("a.ts", "aviso(`Select a file from ${carpeta}`);"),
        ("a.ts", "const filas = await sql`SELECT * FROM t WHERE id = ${id}`;"),
        ("a.ts", "db.$queryRaw<Fila[]>`SELECT * FROM t WHERE id = ${id}`;"),
        ("a.ts", "const q = `SELECT * FROM t WHERE id = $${n}`;"),
        ("a.ts", "const q = `SELECT * FROM ${TABLA} WHERE id = $1`;"),
        ("a.js", 'const q = "SELECT * FROM t " + "WHERE id = ?";'),
        ("a.py", 'cursor.execute("SELECT * FROM t WHERE id = %s", (id,))'),
        ("a.py", 'cursor.execute("SELECT * FROM " + TABLA)'),
        ("a.py", 'log.warning("Can\'t delete from %s" % ruta)'),
        ("A.java", 'String q = "SELECT * FROM " + TABLA + " WHERE id = ?";'),
    ],
)
def test_lo_que_no_es_sql_inseguro_no_cuenta(tmp_path, nombre, codigo):
    assert _metricas(tmp_path, nombre, codigo + "\n")["sql_concatenation_file_count"] == 0


@pytest.mark.parametrize(
    ("nombre", "codigo"),
    [
        ("a.ts", "db.query(`SELECT * FROM t WHERE id = ${id}`);"),
        ("a.ts", "const q = (id) =>`delete from t where id = ${id}`;"),
        ("a.js", 'db.query("SELECT * FROM t WHERE id = " + req.params.id);'),
        ("a.js", "db.query('UPDATE t SET nombre = ' + nombre);"),
        ("a.js", 'db.query("SELECT * " + "FROM t WHERE id = " + id);'),
        ("a.py", 'cursor.execute("SELECT * FROM t WHERE id = " + id)'),
        ("a.py", 'cursor.execute("SELECT * FROM t WHERE id = %s" % id)'),
        ("a.py", 'cursor.execute("""\n  INSERT INTO t\n  VALUES (%s)\n""" % valor)'),
        ("A.java", 'String q = "SELECT * FROM " + TABLA + " WHERE id = " + id;'),
        ("a.go", 'q := fmt.Sprintf("SELECT * FROM t WHERE id = %s", id)'),
        ("a.rb", 'q = "DELETE FROM t WHERE id = %s" % id'),
    ],
)
def test_el_sql_concatenado_se_sigue_avisando(tmp_path, nombre, codigo):
    assert _metricas(tmp_path, nombre, codigo + "\n")["sql_concatenation_file_count"] == 1


# -- Rutas, que tambien usa Gitleaks ----------------------------------------


@pytest.mark.parametrize("ruta", ["src/auth.test.ts", "pkg/auth_test.go", "src/AuthTest.java", "src\\tests\\a.py"])
def test_las_pruebas_junto_al_codigo_se_reconocen(ruta):
    assert es_archivo_de_prueba(ruta) is True
    assert es_material_ficticio(ruta) is True


@pytest.mark.parametrize("ruta", ["latest/config.py", "src/contest/claves.py", "app/Latest.php", "src/attest.ts"])
def test_contener_la_palabra_test_no_basta(ruta):
    """`latest/` contiene "test/", y eso bastaba para rebajar una clave real."""
    assert es_material_ficticio(ruta) is False
