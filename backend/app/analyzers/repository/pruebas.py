"""Si un archivo de pruebas comprueba algo de verdad.

Contar archivos por su nombre premiaba crearlos vacios: siete archivos sin una
linea subian la nota catorce puntos. Tampoco cuentan los de apoyo, como un
`__init__.py` o un `conftest.py` que no comprueba nada.

En la duda se dice que si. No se ejecuta nada, asi que un `assert True` cuenta:
que la prueba sea buena solo lo sabe quien la lee.
"""

import re
from pathlib import Path

from app.analyzers.base import leer_texto

# Los ejemplos de Go se comprueban contra este comentario.
_SALIDA_ESPERADA = re.compile(r"^\s*// (?:Unordered output|Output):", re.MULTILINE | re.IGNORECASE)
_COMENTARIO = re.compile(r"^\s*(?:#(?!\[|expect|require)|//|/?\*).*$", re.MULTILINE)
# Cargar la biblioteca no es usarla: `require('assert')`, `import static ...assertThat`.
_CARGA = re.compile(r"^\s*(?:import|from|use|using)\b.*$|^.*\brequire\s*\(?\s*['\"].*$", re.MULTILINE)
# Como se comprueba algo en los lenguajes que se leen y sus bibliotecas mas
# usadas: assertEqual, expect(, shouldBe, XCTAssert, must_equal, andExpect,
# pytest.raises, toMatchSnapshot, cy.contains, t.Errorf, CHECK(...
_COMPRUEBA = re.compile(
    r"assert|expect|should|verif|raises|throws|snapshot|must_|check|require(?:\.|_|That)|\bREQUIRE\b"
    # Cargar entera una aplicacion de Spring ya falla si algo no encaja.
    r"|@SpringBootTest"
    r"|\bcy\.|\b(?:t|test|tap|tester|qunit)\.(?!parallel|helper|run\b|log|skip)\w+\(|\.(?:equal|same|ok|is)\(",
    re.IGNORECASE,
)


def comprueba_algo(path: Path) -> bool:
    return _comprueba(leer_texto(path))


def prueba_dentro(path: Path) -> bool:
    """Rust escribe las pruebas al final del propio archivo."""
    _, marca, pruebas = leer_texto(path).partition("#[cfg(test)]")
    return bool(marca) and _comprueba(pruebas)


def _comprueba(texto: str) -> bool:
    if _SALIDA_ESPERADA.search(texto):
        return True
    return _COMPRUEBA.search(_CARGA.sub("", _COMENTARIO.sub("", texto))) is not None
