"""Atajos para subir la nota sin mejorar el proyecto. Los encontro una revision independiente."""

import json
import time

import pytest

from app.analyzers.repository.code_patterns import _que_mirar
from app.analyzers.repository.completeness import _pendientes, _stubs_de_otros
from app.analyzers.repository.paquetes import recoger_paquetes
from app.analyzers.repository.security_basics import _con_valores_reales
from app.analyzers.repository.structure import StructureAnalyzer
from app.analyzers.repository.tests_analyzer import TestsAnalyzer
from app.analyzers.repository.tipo_de_proyecto import es_libreria
from app.services.analysis_service import ANALYZERS
from app.services.arreglos import regla_para
from app.services.comprobaciones import sin_comprobar

PAQUETE = '[build-system]\nrequires = ["setuptools"]\n[project]\nname = "x"\ndependencies = ["flask"]\n'


def _escribir(repo, archivos):
    for ruta, texto in archivos.items():
        destino = repo / ruta
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text(texto, encoding="utf-8")


# --- un `pyproject.toml` no esconde las vulnerabilidades ---


@pytest.mark.parametrize(
    "ruta,codigo",
    [
        ("run.py", "from flask import Flask\napp = Flask(__name__)\n"),
        ("src/tienda/web.py", "import fastapi\n\ndef crear():\n    app = fastapi.FastAPI()\n    return app\n"),
        ("bot.py", "def main(): ...\n\nif __name__ == '__main__':\n    main()\n"),
    ],
)
def test_una_aplicacion_con_pyproject_sigue_siendo_una_aplicacion(tmp_path, ruta, codigo):
    _escribir(tmp_path, {ruta: codigo, "requirements.txt": "django==2.2.0\n", "pyproject.toml": PAQUETE})
    assert es_libreria(tmp_path) is False
    assert not any(p.dev for p in recoger_paquetes(tmp_path))


def test_una_libreria_de_verdad_lo_sigue_siendo(tmp_path):
    _escribir(tmp_path, {
        "pyproject.toml": PAQUETE,
        "src/x/__init__.py": '"""Se usa asi:\n\napp = Flask(__name__)\n"""\n',
        "examples/web.py": "app = Flask(__name__)\n",
        "noxfile.py": "if __name__ == '__main__':\n    pass\n",
    })
    assert es_libreria(tmp_path) is True


def test_lo_que_una_libreria_usa_cuenta_lo_declare_o_no(tmp_path):
    _escribir(tmp_path, {
        "pyproject.toml": PAQUETE,
        "x/__init__.py": "import os, yaml\nfrom flask import request\n",
        "tests/test_x.py": "import cryptography\n",
        "requirements.txt": "PyYAML==5.1\nflask==2.0.0\ncryptography==41.0.0\n",
    })
    dev = {p.name: p.dev for p in recoger_paquetes(tmp_path) if p.archivo == "requirements.txt"}
    assert dev == {"PyYAML": False, "flask": False, "cryptography": True}


@pytest.mark.parametrize(
    "requisito,importa",
    [("django==2.2.0", "django"), ("gitpython==3.1.0", "git"), ("python-slugify==1.0", "slugify"), ("Pillow==8.0.0", "PIL")],
)
@pytest.mark.parametrize("nombrarlo", ["", "# {}\n", 'keywords = ["{}"]\n'])
def test_nombrar_un_paquete_no_esconde_sus_vulnerabilidades(tmp_path, requisito, importa, nombrarlo):
    _escribir(tmp_path, {
        "pyproject.toml": PAQUETE + nombrarlo.format(requisito.split("==")[0]),
        "x/__init__.py": f"import {importa}\n", "requirements.txt": f"{requisito}\nblack==24.1.0\n",
    })
    dev = {p.name: p.dev for p in recoger_paquetes(tmp_path) if p.archivo == "requirements.txt"}
    assert dev == {requisito.split("==")[0]: False, "black": True}


def test_las_frases_de_la_documentacion_no_son_importaciones(tmp_path):
    _escribir(tmp_path, {
        "pyproject.toml": PAQUETE, "x/__init__.py": '"""Lo hereda\nfrom the server\nimport mock data\n"""\n',
        "requirements.txt": "theano==1.0\nmock==4.0\n",
    })
    assert all(p.dev for p in recoger_paquetes(tmp_path) if p.archivo == "requirements.txt")


# --- una clave real es critica se llame como se llame ---


@pytest.mark.parametrize(
    "linea,real",
    [
        ("DB_PASS=Xk29!vRq8zLm", True),
        ("MYSQL_PWD=hunter22", True),
        ("smtpPass=Xk29!vRq8zLm", True),
        ("DB_CONTRASEÑA=tomate-frito", True),
        ("APP_KEY=base64:q83vEjRWeJASNFZ4kBI0VniQEjRWeJASNFZ4kBI0Vng=", True),
        ("AUTH_SALT=9f8a7b6c5d4e3f2a", True),
        ("LO_QUE_SEA=" + "ghp_" + "a1B2" * 9, True),
        ("DB_PASS=changeme", False),
        ("APP_KEY=", False),
        ("PWD=/home/ana", False),
        ("PASSPORT_ID=12345678", False),
        ("CACHE_KEY=usuarios-activos-2024", False),
        ("NEXT_PUBLIC_MAPS_KEY=9f8a7b6c5d4e3f2a", False),
        ("GOOGLE_APPLICATION_CREDENTIALS=./claves/cuenta1.json", False),
        ("COMMIT=9f8a7b6c5d4e3f2a", False),
        # Hablan de la clave, pero no la llevan.
        ("COOKIE_DOMAIN=tienda24.example.com", False),
        ("AUTH0_DOMAIN=dev-ab12cd34.us.auth0.com", False),
        ("AUTH0_CLIENT_ID=aB3dE5fG7hJ9kL1mN3pQ", False),
        ("AUTH_HOST=auth2.tienda24.example.com", False),
        ("CACHE_KEY_PREFIX=tienda24_prod", False),
        ("CACHE_KEY=tienda24_produccion", False),
        ("JWT_TOKEN_EXPIRES_IN=15 minutes", False),
        ("STRIPE_KEY=" + "pk_live_" + "51H8abcDEF2ghi", False),
        # Pero si el valor es una clave, el nombre no la salva.
        ("STRIPE_KEY=" + "sk_live_" + "51H8abcDEF2ghi", True),
        ("API_TOKEN_NAME=q83vEjRWeJASNFZ4", True),
        ("DATABASE_URL=postgres://ana:Xk29vRq8zLm@db.tienda.com/t", True),
        ("DATABASE_URL=postgres://postgres:postgres@localhost/t", False),
    ],
)
def test_las_claves_de_un_env_se_reconocen_por_el_nombre_o_por_el_valor(tmp_path, linea, real):
    _escribir(tmp_path, {".env": linea + "\n"})
    assert _con_valores_reales(tmp_path, [".env"]) is real


# --- `vendor` solo se salta lo que instalo el gestor de paquetes ---


def test_el_codigo_propio_en_vendor_se_mira(tmp_path):
    _escribir(tmp_path, {
        "composer.json": '{"require": {"monolog/monolog": "^3"}}',
        "vendor/autoload.php": "",
        "vendor/composer/installed.json": json.dumps({"packages": [{"name": "monolog/monolog"}, {"name": "tienda/x"}]}),
        "vendor/monolog/monolog/src/Logger.php": "<?php\n",
        "vendor/tienda/pago.php": "<?php\n",
    })
    excluir, terceros, _ = _que_mirar(tmp_path)
    assert terceros == ["vendor/monolog/monolog"]
    assert "vendor" not in excluir and "vendor/monolog/monolog" in excluir


def test_no_se_excluye_lo_que_se_confundiria_con_codigo_propio(tmp_path):
    _escribir(tmp_path, {
        "go.mod": "require github.com/a/b v1.0.0\n",
        "vendor/modules.txt": "# github.com/a/b v1.0.0\n# ../../fuera v1\n",
        "vendor/github.com/a/b/b.go": "package b\n",
        "src/vendor/github.com/a/b/propio.go": "package b\n",
    })
    excluir, terceros, _ = _que_mirar(tmp_path)
    assert terceros == ["vendor/github.com/a/b"]
    assert not any("vendor" in e for e in excluir)


def test_el_informe_dice_que_no_se_miro_el_codigo_de_terceros():
    (falta,) = [
        f for f in sin_comprobar({"security": {"third_party_packages": 3}, "maintainability": {"code_file_count": 3}})
        if f["id"] == "third_party_code"
    ]
    assert "3 paquetes" in falta["detail"] and not falta["essential"]


# --- un archivo de prueba tiene que comprobar algo ---


@pytest.mark.parametrize(
    "texto",
    [
        "", "# assert\n", "def test_a():\n    pass\n", "import pytest\nfrom x import check\n", "check = 1\n",
        "def test_a():\n    assert True\n", "def test_a():\n    print('bien')\n", "ayuda = 'def test_a(): assert x'\n",
        "@pytest.fixture\ndef testapp():\n    yield crear()\n",
    ],
)
def test_las_pruebas_que_no_comprueban_nada_no_cuentan(tmp_path, texto):
    _escribir(tmp_path, {"app.py": "x = 1\n", **{f"tests/test_{i}.py": texto for i in range(7)}})
    r = TestsAnalyzer().analyze(tmp_path)
    assert r.metrics["test_file_count"] == 0 and r.metrics["test_files_without_checks"] == 7
    assert "ninguno comprueba nada" in r.findings[0].description
    assert regla_para(r.findings[0].title, url=False).id == "sin-tests"
    assert StructureAnalyzer().analyze(tmp_path).metrics["test_file_ratio"] == 0


@pytest.mark.parametrize(
    "ruta,texto",
    [
        ("tests/test_a.py", "def test_a():\n    with pytest.raises(ValueError):\n        f()\n"),
        ("tests/test_b.py", "class TestA:\n    def test_a(self):\n        if f() != 2:\n            raise Exception('mal')\n"),
        ("tests/test_c.py", "def test_no_se_cae():\n    crear_app()\n"),
        ("src/App.test.js", "it('se dibuja', () => {\n  render(<App />);\n});\n"),
        ("b.test.ts", "it.runIf(x)('a', async () => {\n  assert.strictEqual(a, b);\n});\n"),
        ("test/b_test.rb", "class A < Minitest::Test\n  def test_a\n    assert_equal 1, f\n  end\nend\n"),
        ("tests/BTest.php", "<?php\nfunction testA() {\n  $this->visita('/');\n}\n"),
        ("a.test.ts", "it('suma', () => expect(1 + 1).toBe(2));\n"),
        ("test/a.js", "const t = require('tap');\nt.equal(1, 1);\n"),
        ("cypress/a.cy.js", "cy.get('h1');\n"),
        ("a_test.go", "func TestA(t *testing.T) {\n\tt.Errorf(\"mal\")\n}\n"),
        ("ejemplo_test.go", "func ExampleA() {\n\tfmt.Println(1)\n\t// Output: 1\n}\n"),
        ("src/test/java/ATest.java", "import static org.junit.Assert.*;\nclass ATest { void a() { assertEquals(1, 1); } }\n"),
        ("spec/a_spec.rb", "require 'spec_helper'\nit { is_expected.to be_valid }\n"),
        ("Tienda.Tests/A.cs", "using Xunit;\nclass A { void B() { x.ShouldEqual(1); } }\n"),
        ("src/lib.rs", "fn f() {}\n#[cfg(test)]\nmod t { #[test] fn a() { assert!(true); } }\n"),
    ],
)
def test_las_pruebas_de_cada_lenguaje_se_reconocen(tmp_path, ruta, texto):
    _escribir(tmp_path, {ruta: texto})
    assert TestsAnalyzer().analyze(tmp_path).metrics["test_file_count"] == 1


@pytest.mark.parametrize(
    "ruta,texto",
    [
        ("a.test.js", "const check = 1;\n"), ("b.test.js", "it('nada', () => {});\n"),
        ("c.test.js", "test.todo('algun dia');\n"), ("d_test.go", "func TestA(t *testing.T) {\n}\n"),
        ("src/test/java/BTest.java", "class BTest { @Test void a() { } }\n"), ("spec/b_spec.rb", "it 'nada' do\nend\n"),
    ],
)
def test_una_palabra_suelta_o_una_prueba_vacia_no_cuentan(tmp_path, ruta, texto):
    _escribir(tmp_path, {ruta: texto})
    assert TestsAnalyzer().analyze(tmp_path).metrics["test_file_count"] == 0


# --- un archivo preparado no puede ocupar el analisis entero ---


@pytest.mark.parametrize("larga", ["# " + "a b " * 10_000, 'X = "' + "QUJD" * 10_000 + '"', "Y = [" + "1," * 20_000 + "]"],
                         ids=["comentario", "imagen", "datos"])
def test_una_linea_larga_no_esconde_los_defectos_del_archivo(tmp_path, larga):
    codigo = "def f():\n    try:\n        g()\n    except:\n        pass\n" + "def h():\n" + "    a = 1\n" * 90
    _escribir(tmp_path, {"app.py": f"{larga}\n{codigo}"})
    analizadores = {a.name: a for a in ANALYZERS}
    titulos = [f.title for n in ("code_quality", "error_handling") for f in analizadores[n].analyze(tmp_path).findings]
    assert any("larga" in t for t in titulos) and any("silencio" in t for t in titulos), titulos


def test_una_linea_larga_no_esconde_las_dependencias(tmp_path):
    _escribir(tmp_path, {"pyproject.toml": f'# {"a. " * 9_000}\n[project]\nname = "x"\ndependencies = ["django==2.2.0"]\n'})
    assert [p.name for p in recoger_paquetes(tmp_path)] == ["django"]


def test_un_servidor_se_ejecuta_sin_importarlo(tmp_path):
    _escribir(tmp_path, {
        "pyproject.toml": PAQUETE, "x/__init__.py": "import aiohttp\n",
        "requirements.txt": "gunicorn==19.0\npsycopg2-binary==2.8\nblack==24.1.0\n",
    })
    dev = {p.name: p.dev for p in recoger_paquetes(tmp_path) if p.archivo == "requirements.txt"}
    assert dev == {"gunicorn": False, "psycopg2-binary": False, "black": True}


@pytest.mark.parametrize(
    "texto",
    ["\n" * 200_000, "from a" + ".a" * 100_000, "a=" * 100_000, "assert" * 30_000, "require\n" * 25_000, "-" * 200_000,
     "K=" + "://a:" * 40_000, "from " + "a" * 200_000, "import a" + " " * 200_000 + "!", 'x = f"' + "{a}" * 100_000 + '"',
     "a." * 200_000 + "a = 1", "from a" + "\\\n.a" * 50_000 + " import b", "catch" + "\n" * 200_000, "catch(" * 60_000, "mvn " * 60_000, "scripts/" * 40_000],
    ids=["lineas-vacias", "import-largo", "iguales", "palabra-larga", "require", "guiones", "direcciones", "from-largo",
         "import-espacios", "cadena-f", "claves-toml", "import-partido", "catch-lineas", "catch-abiertos", "mvn", "scripts"],
)
def test_ningun_analizador_se_atasca_ni_se_cae(tmp_path, texto):
    nombres = ("tests/test_a.py", "a_test.go", "a.test.js", "app.py", "lib.js", ".env", ".github/workflows/ci.yml",
               "requirements.txt", "pyproject.toml", "setup.py")
    _escribir(tmp_path, dict.fromkeys(nombres, texto))
    analizadores = [a for a in ANALYZERS if a.name not in ("secrets_scan", "code_patterns", "dependencies")]
    inicio = time.perf_counter()
    for analizador in analizadores:
        analizador.analyze(tmp_path)
    recoger_paquetes(tmp_path)
    assert time.perf_counter() - inicio < 15


@pytest.mark.parametrize(
    "texto",
    ["class A\n" * 30_000, "`\\" * 100_000, '"\\' * 100_000, "/*" * 100_000, "class a " * 30_000, "class A{}" * 20_000],
    ids=["clases", "acentos", "comillas", "comentarios", "una-linea", "cerradas"],
)
def test_un_archivo_preparado_no_se_atasca(texto):
    inicio = time.perf_counter()
    _stubs_de_otros(texto + 'throw new Error("not implemented")' * 2_000)
    _pendientes(texto, False)
    assert time.perf_counter() - inicio < 5
