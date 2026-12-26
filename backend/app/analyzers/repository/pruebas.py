"""Si un archivo de pruebas prueba algo de verdad.

Contar archivos por su nombre premiaba crearlos vacios: siete archivos sin una
linea subian la nota catorce puntos. Cuenta el que comprueba algo o tiene una
prueba que ejecuta algo: una que solo dibuja la pantalla ya falla si se rompe.
No cuentan los vacios, los de apoyo ni los que solo nombran una palabra.

No se ejecuta nada, asi que `assert 1 == 1` cuenta: que la prueba sea buena
solo lo sabe quien la lee.
"""

import ast
import re
from pathlib import Path

from app.analyzers.base import arbol_de_python, leer_texto

# En estas expresiones, `[ \t]*` y no `\s*`: tras `^`, `\s*` recorre de nuevo
# todas las lineas vacias desde cada una, y un archivo lleno de ellas no acaba.

# Los ejemplos de Go se comprueban contra este comentario.
_SALIDA_ESPERADA = re.compile(r"^[ \t]*// (?:Unordered output|Output):", re.MULTILINE | re.IGNORECASE)
_COMENTARIO = re.compile(r"^[ \t]*(?:#(?!\[|expect|require)|//|/?\*).*$", re.MULTILINE)
# Cargar la biblioteca no es usarla: `require('assert')`, `import static ...assertThat`.
_CARGA = re.compile(r"^[ \t]*(?:import|from|use|using)\b.*$|^.*\brequire[ \t]{0,9}\(?[ \t]{0,9}['\"].*$", re.MULTILINE)
# Llamadas que comprueban algo, en los lenguajes que se leen y sus bibliotecas
# mas usadas: assertEqual(, expect(, ShouldBe(, XCTAssert(, must_equal, verify(,
# assert!(, toMatchSnapshot(, cy.get(, t.Errorf(, CHECK(... Definirla no es usarla.
_COMPRUEBA = re.compile(
    r"(?<!function )(?<!func )(?<!def )(?<!fn )(?<!fun )(?<!void )(?<![\w])"
    r"\w{0,60}(?:assert|expect|should|verif|raises|throws|snapshot|check|require)\w{0,60}[!?]?[ \t]{0,9}\("
    r"|^[ \t]*assert[ \t]+(?!(?:true|1)\b)\S|^[ \t]*(?:assert|refute|expect)_\w+[ \t]+\S"
    # `assert.equal(`, y los casos comunes que se llaman desde varios archivos: `runTests(`.
    r"|\bassert(?:\.\w+){1,3}[ \t]*\(|(?<!function )(?<!def )\brun_?tests?[ \t]*\("
    # Las de Ruby y Chai no llevan parentesis: `x.should be`, `a.should.exist`.
    r"|\.(?:should|must_\w+|wont_\w+|assert\w*|expect\w*|check\w*|require)\b(?![ \t]*=)|\bis_expected\b"
    # Cargar entera una aplicacion de Spring ya falla si algo no encaja.
    r"|@SpringBootTest"
    r"|\bcy\.\w+\(|\b(?:t|test|tap|tester|qunit)\.(?!parallel|helper|run\b|log|skip|todo|describe)\w+\(|\.(?:equal|same|ok|is)\(",
    re.IGNORECASE | re.MULTILINE,
)
_CADENA = r"(?:'[^'\n]{0,300}'|\"[^\"\n]{0,300}\"|`[^`]{0,300}`)"
# Pruebas con algo dentro, aunque no comprueben con una biblioteca.
_PRUEBA_CON_CUERPO = re.compile(
    # JavaScript, Dart, Pest: `it('...', () => {`, `test("...", async function () {`.
    rf"\b(?:it|test|specify)(?:\.(?!skip|todo)\w+)?[ \t]*\(\s{{0,40}}{_CADENA}\s{{0,40}},[^{{;\n]{{0,200}}(?:\{{|=>)\s{{0,200}}(?![\s{{}}])"
    # Java, C#, Kotlin, Rust y PHP: `@Test`, `[Fact]`, `#[test]` y el metodo que sigue.
    r"|(?:@\w*Test\b|\[(?:Fact|Theory|Test|TestMethod|TestCase)\b|#\[(?:\w+::)?test\b)[^{}]{0,400}\{\s{0,200}(?![\s}])"
    # Go, Swift, PHP y el Python que no se deja leer.
    r"|\bfunc(?:tion)?[ \t]+test\w*[ \t]*\([^{}]{0,300}\{\s{0,200}(?![\s}])"
    r"|\bdef[ \t]+test\w*[ \t]*\([^\n]{0,300}:[ \t]*\r?\n\s{0,200}(?!pass\b|\.\.\.|return\b|['\"\s])"
    # Ruby y Elixir: `it "..." do`, `test "..." do`, `def test_x`.
    rf"|\b(?:it|test|specify|scenario)[ \t]+{_CADENA}[^\n]{{0,200}}\bdo\b[^\n]{{0,80}}\n\s{{0,200}}(?!end\b|\s)"
    r"|\bdef[ \t]+test_\w+[ \t]*\r?\n\s{0,200}(?!end\b|\s)",
    re.IGNORECASE,
)
_ASERCION_DE_PYTHON = re.compile(r"assert|expect|should|verif|raises|warns|snapshot|check|fail", re.IGNORECASE)
_NO_PRUEBA_NADA = {"print", "skip"}
# `test_x`, `testX`, pero no el `testapp` que prepara un `conftest.py`.
_NOMBRE_DE_PRUEBA = re.compile(r"test(?:_|[A-Z0-9]|$)")


def comprueba_algo(path: Path) -> bool:
    texto = leer_texto(path)
    return _comprueba_en_python(texto) if path.suffix.lower() == ".py" else _comprueba(texto)


def prueba_dentro(path: Path) -> bool:
    """Rust escribe las pruebas al final del propio archivo."""
    _, marca, pruebas = leer_texto(path).partition("#[cfg(test)]")
    return bool(marca) and _comprueba(pruebas)


def _comprueba(texto: str) -> bool:
    if _SALIDA_ESPERADA.search(texto):
        return True
    codigo = _CARGA.sub("", _COMENTARIO.sub("", texto))
    return _COMPRUEBA.search(codigo) is not None or _PRUEBA_CON_CUERPO.search(codigo) is not None


def _comprueba_en_python(texto: str) -> bool:
    """Con su propia gramatica: ni un comentario ni una cadena prueban nada."""
    # Leer la gramatica cuesta: si no se nombra ninguna de las dos cosas, sobra.
    if not re.search(r"assert|def[ \t]+test|raises|expect", texto, re.IGNORECASE):
        return False
    arbol = arbol_de_python(texto)
    if arbol is None:
        return _comprueba(texto)
    for nodo in ast.walk(arbol):
        if isinstance(nodo, ast.Assert) and not isinstance(nodo.test, ast.Constant):
            return True
        if isinstance(nodo, ast.Call) and _ASERCION_DE_PYTHON.search(_nombre(nodo)):
            return True
        if isinstance(nodo, (ast.FunctionDef, ast.AsyncFunctionDef)) and _NOMBRE_DE_PRUEBA.match(nodo.name):
            if any(_ejecuta_algo(n) for linea in nodo.body for n in ast.walk(linea)):
                return True
    return False


def _nombre(llamada: ast.Call) -> str:
    return getattr(llamada.func, "attr", getattr(llamada.func, "id", ""))


def _ejecuta_algo(nodo: ast.AST) -> bool:
    return isinstance(nodo, ast.Raise) or (isinstance(nodo, ast.Call) and _nombre(nodo) not in _NO_PRUEBA_NADA)
