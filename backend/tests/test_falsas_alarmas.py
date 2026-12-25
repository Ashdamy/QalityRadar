"""Pruebas que describen falsas alarmas de los analizadores.

Cada caso escribe un archivo realista y compara la metrica esperada.
Es normal que varias fallen: marcan lo que hay que corregir.
"""

from pathlib import Path

import pytest

from app.analyzers.repository.completeness import CompletenessAnalyzer
from app.analyzers.repository.error_handling import ErrorHandlingAnalyzer


def _escribir(tmp_path: Path, ruta: str, contenido: str) -> Path:
    archivo = tmp_path / ruta
    archivo.parent.mkdir(parents=True, exist_ok=True)
    archivo.write_text(contenido, encoding="utf-8")
    return tmp_path


# --- completeness: funciones sin implementar (stubs) ---


@pytest.mark.parametrize(
    "ruta,contenido",
    [
        (
            "servicio.py",
            "from abc import ABC, abstractmethod\n\n"
            "class Base(ABC):\n"
            "    @abstractmethod\n"
            "    def guardar(self, dato):\n"
            "        raise NotImplementedError\n",
        ),
        (
            "base.py",
            "class Animal:\n"
            "    def hablar(self):\n"
            "        raise NotImplementedError\n\n"
            "class Perro(Animal):\n"
            "    def hablar(self):\n"
            "        return 'guau'\n",
        ),
        (
            "compat.py",
            "def obtener_nombre(obj):\n"
            "    try:\n"
            "        return obj.nombre()\n"
            "    except NotImplementedError:\n"
            "        return str(obj)\n",
        ),
        (
            "notas.py",
            "def ejemplo():\n"
            "    # TODO interno: raise NotImplementedError si falta algo\n"
            "    guia = \"usa raise NotImplementedError en bases\"\n"
            "    return guia\n",
        ),
        (
            "tests/test_algo.py",
            "def test_pendiente():\n"
            "    raise NotImplementedError\n",
        ),
        (
            "docs/ejemplo.py",
            "def demo():\n"
            "    raise NotImplementedError\n",
        ),
        (
            "repo.ts",
            "abstract class BaseRepo {\n"
            "  abstract save(data: string): void;\n"
            "  load(id: string): string {\n"
            "    throw new Error('not implemented');\n"
            "  }\n"
            "}\n"
            "class SqlRepo extends BaseRepo {\n"
            "  save(data: string): void { console.log(data); }\n"
            "  load(id: string): string { return id; }\n"
            "}\n",
        ),
    ],
    ids=[
        "no_cuenta_metodo_abstractmethod",
        "no_cuenta_override_de_clase_base_en_mismo_archivo",
        "no_cuenta_except_notimplementederror",
        "no_cuenta_stub_en_comentario_o_cadena",
        "no_cuenta_archivo_en_tests",
        "no_cuenta_archivo_en_docs",
        "no_cuenta_throw_not_implemented_en_clase_base_ts",
    ],
)
def test_completitud_no_cuenta_stub_falso_positivo(tmp_path, ruta, contenido):
    raiz = _escribir(tmp_path, ruta, contenido)
    resultado = CompletenessAnalyzer().analyze(raiz)
    assert resultado.metrics["unimplemented_stub_count"] == 0


def test_completitud_si_cuenta_funcion_suelta_sin_implementar(tmp_path):
    raiz = _escribir(
        tmp_path,
        "pagos.py",
        "def cobrar(monto):\n"
        "    raise NotImplementedError\n",
    )
    resultado = CompletenessAnalyzer().analyze(raiz)
    assert resultado.metrics["unimplemented_stub_count"] == 1
    assert len(resultado.findings) == 1


# --- completeness: marcas TODO/FIXME ---


@pytest.mark.parametrize(
    "ruta,contenido,esperado",
    [
        (
            "mensajes.py",
            "AYUDA = \"TODO: completa este texto visible al usuario\"\n"
            "def mostrar():\n    return AYUDA\n",
            0,
        ),
        (
            "tests/test_pendiente.py",
            "# TODO: cubrir caso borde\n"
            "def test_algo():\n    assert True\n",
            0,
        ),
        (
            "tareas.py",
            "def procesar():\n    # TODO: validar entrada\n    return True\n",
            1,
        ),
        (
            "ui.ts",
            "export function cargar() {\n  // FIXME: manejar error de red\n  return fetch('/api');\n}\n",
            1,
        ),
    ],
    ids=[
        "no_cuenta_todo_en_cadena_de_texto",
        "no_cuenta_todo_en_prueba",
        "si_cuenta_todo_en_comentario_python",
        "si_cuenta_fixme_en_comentario_js",
    ],
)
def test_completitud_marcas_pendientes(tmp_path, ruta, contenido, esperado):
    raiz = _escribir(tmp_path, ruta, contenido)
    resultado = CompletenessAnalyzer().analyze(raiz)
    assert resultado.metrics["pending_marker_count"] == esperado


# --- error_handling: errores descartados en silencio ---


@pytest.mark.parametrize(
    "ruta,contenido,esperado_silencioso,esperado_bare",
    [
        (
            "plugin.py",
            "def cargar_plugin():\n"
            "    try:\n"
            "        import modulo_opcional\n"
            "    except ImportError:\n"
            "        pass\n"
            "    return None\n",
            0,
            0,
        ),
        (
            "cache.py",
            "def obtener(cache, clave):\n"
            "    try:\n"
            "        return cache[clave]\n"
            "    except KeyError:\n"
            "        pass\n"
            "    return None\n",
            0,
            0,
        ),
        (
            "cliente.ts",
            "export async function ping(url: string) {\n"
            "  try {\n"
            "    await fetch(url);\n"
            "  } catch (e) {\n"
            "    // se ignora: el ping es best-effort y no bloquea la UI\n"
            "  }\n"
            "}\n",
            0,
            0,
        ),
        (
            "tests/test_api.py",
            "def test_algo():\n"
            "    try:\n"
            "        hacer()\n"
            "    except Exception:\n"
            "        pass\n",
            0,
            0,
        ),
        (
            "vendor.min.js",
            "function a(){try{b()}catch(e){}}\n",
            0,
            0,
        ),
        (
            "servicio.py",
            "def procesar():\n"
            "    try:\n"
            "        guardar()\n"
            "    except Exception:\n"
            "        pass\n",
            1,
            0,
        ),
        (
            "tarea.py",
            "def correr():\n"
            "    try:\n"
            "        hacer()\n"
            "    except:\n"
            "        pass\n",
            1,
            1,
        ),
        (
            "web.ts",
            "export function cargar() {\n"
            "  try {\n"
            "    return JSON.parse('{}');\n"
            "  } catch (e) {}\n"
            "}\n",
            1,
            0,
        ),
    ],
    ids=[
        "no_cuenta_except_importerror_pass_opcional",
        "no_cuenta_except_keyerror_pass_concreto",
        "no_cuenta_catch_js_con_comentario_explicativo",
        "no_cuenta_archivo_de_prueba",
        "no_cuenta_archivo_minificado",
        "si_cuenta_except_exception_pass",
        "si_cuenta_bare_except_pass",
        "si_cuenta_catch_js_vacio",
    ],
)
def test_manejo_errores_capturas_silenciosas(
    tmp_path, ruta, contenido, esperado_silencioso, esperado_bare
):
    raiz = _escribir(tmp_path, ruta, contenido)
    resultado = ErrorHandlingAnalyzer().analyze(raiz)
    assert resultado.metrics["silent_catch_count"] == esperado_silencioso
    assert resultado.metrics["bare_except_count"] == esperado_bare


# --- secretos: lo que Gitleaks supone frente a lo que reconoce ---


@pytest.mark.parametrize(
    "regla,secreto,trozo,es_nombre",
    [
        ("generic-api-key", "0018_remove_ping_body", 'api", "0018_remove_ping_body"', True),
        ("curl-auth-header", "your-api-key", 'curl --header "X-Api-Key: your-api-key"', True),
        ("generic-api-key", "OPSGENIE_ENABLED=True", "NTFY_SH_TOKEN=\nOPSGENIE_ENABLED=True", True),
        ("generic-api-key", "bdd335500c81ba1f279f9dd8198d", 'secret = "bdd335500c81ba1f279f9dd8198d"', False),
        ("generic-api-key", "correct-horse-battery-staple", 'k="correct-horse-battery-staple"', False),
        ("generic-api-key", "987654-123456-789012", 'k="987654-123456-789012"', False),
        ("generic-api-key", "sk_live_98x7z6a5b4", "API_KEY=sk_live_98x7z6a5b4\nEMPTY=\nNEXT=1", False),
        ("generic-api-key", "a8f5-k2Jd9-qPz81", 'key = "a8f5-k2Jd9-qPz81"', False),
        # Una regla que si reconoce el formato no se descarta nunca.
        ("aws-access-token", "clave_de_aws", "clave_de_aws", False),
    ],
)
def test_un_nombre_no_es_un_secreto(regla, secreto, trozo, es_nombre):
    from app.analyzers.repository.secrets_scan import _es_un_nombre

    assert _es_un_nombre({"RuleID": regla, "Secret": secreto, "Match": trozo}) is es_nombre


def test_una_clave_reconocida_pesa_mas_que_una_supuesta():
    from app.analyzers.repository.secrets_scan import _gravedad

    assert _gravedad({"RuleID": "private-key"}) == "critical"
    assert _gravedad({"RuleID": "generic-api-key"}) == "high"


def test_las_rutas_de_las_pruebas_de_rust_no_cuentan(tmp_path):
    from app.analyzers.repository.portability import PortabilityAnalyzer

    _escribir(tmp_path, "src/lib.rs", 'pub fn f() {}\n#[cfg(test)]\nmod t { const R: &str = "/home/ana/cosas"; }\n')
    assert PortabilityAnalyzer().analyze(tmp_path).metrics["hardcoded_absolute_path_count"] == 0
    _escribir(tmp_path, "src/otro.rs", 'const R: &str = "/home/ana/cosas";\n')
    assert PortabilityAnalyzer().analyze(tmp_path).metrics["hardcoded_absolute_path_count"] == 1


def test_el_readme_en_la_carpeta_de_github_cuenta(tmp_path):
    from app.analyzers.repository.documentation import DocumentationAnalyzer

    _escribir(tmp_path, ".github/README.md", "# Proyecto\n")
    assert DocumentationAnalyzer().analyze(tmp_path).metrics["has_readme"] is True


def test_el_requirements_de_una_libreria_es_para_programarla(tmp_path):
    from app.analyzers.repository.paquetes import recoger_paquetes

    _escribir(tmp_path, "requirements.txt", "cryptography==41.0.0\n")
    assert [p.dev for p in recoger_paquetes(tmp_path)] == [False]
    _escribir(tmp_path, "pyproject.toml", '[build-system]\nrequires = ["hatchling"]\n[project]\nname = "x"\ndependencies = []\n')
    assert [p.dev for p in recoger_paquetes(tmp_path)] == [True]


# --- atajos: nada de esto mejora el proyecto, asi que no puede subir la nota ---


@pytest.mark.parametrize(
    "linea,real",
    [
        ("API_KEY=9x2K_exchange_prod_78aF3m", True),
        ("JWT_SECRET=prod_stripe_secret", True),
        ("DB_PASSWORD=test9f8a7b6c5d4e", True),
        ("DATABASE_URL=postgres://app:R3alP4ss99@db.prod.com/main", True),
        ("DB_PASSWORD='ab #9f8a7b'", True),
        ("SECRET_KEY=changethis", False),
        ("DB_PASSWORD=  # ponla aqui", False),
        ("DATABASE_URL=postgres://postgres:postgres@localhost/x", False),
    ],
)
def test_un_env_versionado_con_claves_reales_se_reconoce(tmp_path, linea, real):
    from app.analyzers.repository.security_basics import _con_valores_reales

    _escribir(tmp_path, ".env", linea + "\n")
    assert _con_valores_reales(tmp_path, [".env"]) is real


@pytest.mark.parametrize(
    "archivos",
    [
        {"setup.py": ""},
        {"setup.py": "from setuptools import setup\nsetup(name='x')\n", "docker/Dockerfile": "FROM python\n"},
        {"composer.json": '{"name": "a/b"}', "index.php": "<?php\n"},
        {"package.json": '{"name": "assets", "main": "x.js"}', "app.py": "import flask\n"},
    ],
)
def test_una_aplicacion_no_pasa_por_libreria(tmp_path, archivos):
    from app.analyzers.repository.tipo_de_proyecto import es_libreria

    for ruta, texto in archivos.items():
        _escribir(tmp_path, ruta, texto)
    assert es_libreria(tmp_path) is False


@pytest.mark.parametrize(
    "orden,prueba",
    [
        ("mvn clean package -DskipTests", False),
        ("gradle build -x test", False),
        ("echo hola # pytest", False),
        ("mvn verify", True),
        ("pytest -q", True),
    ],
)
def test_el_ci_prueba_solo_si_ejecuta_las_pruebas(tmp_path, orden, prueba):
    from app.analyzers.repository.cicd import CicdAnalyzer

    _escribir(tmp_path, ".github/workflows/ci.yml", f"jobs:\n  a:\n    steps:\n      - run: {orden}\n")
    assert CicdAnalyzer().analyze(tmp_path).metrics["ci_runs_tests"] is prueba


def test_un_docs_vacio_no_es_un_manual(tmp_path):
    from app.analyzers.repository.documentation import DocumentationAnalyzer

    _escribir(tmp_path, "docs/a.md", "")
    assert DocumentationAnalyzer().analyze(tmp_path).metrics["has_docs_folder"] is False


def test_una_clase_abstracta_no_tapa_lo_que_viene_despues(tmp_path):
    _escribir(tmp_path, "a.js", 'abstract class Foo {}\nfunction bar() {\n  throw new Error("not implemented");\n}\n')
    assert CompletenessAnalyzer().analyze(tmp_path).metrics["unimplemented_stub_count"] == 1


def test_any_no_cuenta_como_tipo(tmp_path):
    from app.analyzers.repository.code_quality import CodeQualityAnalyzer

    _escribir(tmp_path, "a.ts", "function f(x: any) {\n  return x;\n}\n")
    assert CodeQualityAnalyzer().analyze(tmp_path).metrics["type_annotation_ratio"] == 0


def test_no_capturar_nada_no_suma_en_fiabilidad():
    from app.services.scoring_service import score_dimension

    vacio = {"code_files_scanned": 5, "error_handling_ratio": 0.0, "test_file_count": 0}
    assert score_dimension("reliability", vacio, []) == 0
