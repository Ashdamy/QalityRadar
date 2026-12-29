"""Que paquetes se revisan, en que version y con que gravedad se avisa.

Antes solo se miraban las versiones exactas de la raiz: en un proyecto normal
de JavaScript, con todo declarado como `^1.2.3`, no se revisaba casi nada. Y
si algo salia, era siempre grave. Ninguna prueba de aqui sale a internet.
"""

import json
import time

import httpx
import pytest

from app.analyzers.repository import dependencies
from app.analyzers.repository.dependencies import DependenciesAnalyzer, _version_corregida
from app.analyzers.repository.paquetes import Paquete, recoger_paquetes, tiene_lockfile
from app.services.arreglos import regla_para


def _crear(raiz, archivos: dict):
    for nombre, contenido in archivos.items():
        destino = raiz / nombre
        destino.parent.mkdir(parents=True, exist_ok=True)
        texto = contenido if isinstance(contenido, str) else json.dumps(contenido)
        destino.write_text(texto, encoding="utf-8")
    return raiz


def _versiones(raiz, **filtro) -> dict[str, str | None]:
    return {
        p.name: p.version
        for p in recoger_paquetes(raiz)
        if all(getattr(p, campo) == valor for campo, valor in filtro.items())
    }


MANIFIESTO = {"dependencies": {"lodash": "^4.17.0", "@babel/core": "^7.0.0"}, "devDependencies": {"vite": "^5.0.0"}}
INSTALADAS = {"lodash": "4.17.21", "@babel/core": "7.24.0", "vite": "5.2.1"}


# -- La version sale del fichero de bloqueo ---------------------------------


@pytest.mark.parametrize(
    ("nombre", "contenido"),
    [
        (
            "package-lock.json",
            {
                "lockfileVersion": 3,
                "packages": {
                    "": MANIFIESTO,
                    "node_modules/lodash": {"version": "4.17.21"},
                    "node_modules/@babel/core": {"version": "7.24.0"},
                    "node_modules/vite": {"version": "5.2.1", "dev": True},
                    "node_modules/vite/node_modules/lodash": {"version": "3.0.0", "dev": True},
                },
            },
        ),
        (
            "package-lock.json",
            {
                "lockfileVersion": 1,
                "dependencies": {
                    "lodash": {"version": "4.17.21"},
                    "@babel/core": {"version": "7.24.0", "dependencies": {"lodash": {"version": "3.0.0"}}},
                    "vite": {"version": "5.2.1", "dev": True},
                },
            },
        ),
        (
            "yarn.lock",
            '# yarn lockfile v1\n\n"@babel/core@^7.0.0", "@babel/core@^7.1.0":\n  version "7.24.0"\n'
            '  resolved "https://x"\n\nlodash@^3.0.0:\n  version "3.0.0"\n\nlodash@^4.17.0:\n'
            '  version "4.17.21"\n\nvite@^5.0.0:\n  version "5.2.1"\n',
        ),
        (
            "yarn.lock",
            '__metadata:\n  version: 8\n\n"@babel/core@npm:^7.0.0":\n  version: 7.24.0\n  resolution: "x"\n\n'
            '"lodash@npm:^3.0.0":\n  version: 3.0.0\n\n"lodash@npm:^4.17.0, lodash@npm:^4.1.0":\n'
            '  version: 4.17.21\n\n"vite@npm:^5.0.0":\n  version: 5.2.1\n',
        ),
        (
            "pnpm-lock.yaml",
            "lockfileVersion: '9.0'\n\nimporters:\n\n  .:\n    dependencies:\n      '@babel/core':\n"
            "        specifier: ^7.0.0\n        version: 7.24.0\n      lodash:\n        specifier: ^4.17.0\n"
            "        version: 4.17.21\n    devDependencies:\n      vite:\n        specifier: ^5.0.0\n"
            "        version: 5.2.1(@types/node@20.1.0)\n\npackages:\n\n  lodash@3.0.0:\n    resolution: {}\n\n"
            "  lodash@4.17.21:\n    resolution: {}\n",
        ),
        (
            "pnpm-lock.yaml",
            "lockfileVersion: '6.0'\n\npackages:\n\n  /@babel/core@7.24.0:\n    dev: false\n\n"
            "  /lodash@4.17.21:\n    dev: false\n\n  /vite@5.2.1(@types/node@20.1.0):\n    dev: true\n",
        ),
        (
            "bun.lock",
            '{\n  "lockfileVersion": 1,\n  "packages": {\n'
            '    "@babel/core": ["@babel/core@7.24.0", "", {}, "sha"],\n\n'
            '    "lodash": ["lodash@4.17.21", "", {}, "sha"],\n\n    "vite": ["vite@5.2.1", "", {}, "sha"],\n\n'
            '    "vite/lodash": ["lodash@3.0.0", "", {}, "sha"],\n  }\n}\n',
        ),
    ],
    ids=["npm3", "npm1", "yarn1", "yarn4", "pnpm9", "pnpm6", "bun"],
)
def test_javascript_con_cada_gestor(tmp_path, nombre, contenido):
    raiz = _crear(tmp_path, {"package.json": MANIFIESTO, nombre: contenido})
    assert _versiones(raiz, directo=True) == INSTALADAS
    assert _versiones(raiz, directo=True, dev=True) == {"vite": "5.2.1"}
    assert tiene_lockfile(raiz) is True


PYPROJECT = '[project]\nname = "x"\ndependencies = ["Flask_Login>=0.6"]\n[dependency-groups]\ndev = ["pytest"]\n'
BLOQUEO = '[[package]]\nname = "flask-login"\nversion = "0.6.3"\n\n[[package]]\nname = "pytest"\nversion = "8.1.0"\n'


@pytest.mark.parametrize("nombre", ["poetry.lock", "uv.lock", "pdm.lock"])
def test_python_con_cada_gestor(tmp_path, nombre):
    raiz = _crear(tmp_path, {"pyproject.toml": PYPROJECT, nombre: BLOQUEO})
    assert _versiones(raiz) == {"Flask_Login": "0.6.3", "pytest": "8.1.0"}
    assert _versiones(raiz, dev=True) == {"pytest": "8.1.0"}


def test_pipenv(tmp_path):
    bloqueo = {"default": {"flask": {"version": "==3.0.3"}}, "develop": {"pytest": {"version": "==8.1.0"}}}
    raiz = _crear(tmp_path, {"Pipfile.lock": bloqueo})
    assert _versiones(raiz, dev=False) == {"flask": "3.0.3"}
    assert _versiones(raiz, dev=True) == {"pytest": "8.1.0"}


def test_sin_bloqueo_un_rango_no_tiene_version(tmp_path):
    raiz = _crear(tmp_path, {"package.json": {"dependencies": {"lodash": "^4.17.0", "ws": "8.1.0"}}})
    assert _versiones(raiz) == {"lodash": None, "ws": "8.1.0"}


def test_si_hay_varias_y_no_se_sabe_cual_no_se_adivina(tmp_path):
    yarn = 'lodash@^3.0.0:\n  version "3.0.0"\n\nlodash@^4.0.0:\n  version "4.0.1"\n'
    raiz = _crear(tmp_path, {"package.json": {"dependencies": {"lodash": "*"}}, "yarn.lock": yarn})
    assert _versiones(raiz) == {"lodash": None}


def test_un_alias_de_npm_es_el_paquete_de_verdad(tmp_path):
    raiz = _crear(tmp_path, {"package.json": {"dependencies": {"viejo": "npm:lodash@3.0.0", "mio": "workspace:*"}}})
    assert _versiones(raiz) == {"lodash": "3.0.0"}


@pytest.mark.parametrize("roto", ["{", "[]", '{"packages": 3, "dependencies": ["x"]}', '{"packages": {"node_modules/a": 1}}'])
def test_un_bloqueo_roto_no_tumba_el_analisis(tmp_path, roto):
    raiz = _crear(tmp_path, {"package.json": MANIFIESTO, "package-lock.json": roto})
    assert set(_versiones(raiz)) == set(INSTALADAS)


# -- Donde se mira ----------------------------------------------------------


def test_se_miran_las_subcarpetas(tmp_path):
    raiz = _crear(
        tmp_path,
        {
            "backend/requirements.txt": "flask==3.0.3\n",
            "frontend/package.json": {"dependencies": {"ws": "^8.0.0"}},
            "frontend/package-lock.json": {"packages": {"node_modules/ws": {"version": "8.1.0"}}},
        },
    )
    assert {(p.name, p.version, p.archivo) for p in recoger_paquetes(raiz)} == {
        ("flask", "3.0.3", "backend/requirements.txt"),
        ("ws", "8.1.0", "frontend/package.json"),
    }
    assert tiene_lockfile(raiz) is True


def test_en_un_monorepo_el_bloqueo_esta_en_la_raiz(tmp_path):
    bloqueo = {
        "packages": {
            "apps/web": {"version": "1.0.0"},
            "node_modules/web": {"resolved": "apps/web", "link": True},
            "node_modules/ws": {"version": "7.0.0"},
            "apps/web/node_modules/ws": {"version": "8.1.0"},
            "node_modules/lodash": {"version": "4.17.21"},
        }
    }
    raiz = _crear(
        tmp_path,
        {
            "package.json": {"workspaces": ["apps/*"]},
            "package-lock.json": bloqueo,
            "apps/web/package.json": {"dependencies": {"ws": "^8.0.0", "lodash": "^4.0.0"}},
        },
    )
    assert _versiones(raiz, directo=True) == {"ws": "8.1.0", "lodash": "4.17.21"}


def test_lo_ajeno_y_lo_accesorio_no_son_del_proyecto(tmp_path):
    viejo = {"dependencies": {"ws": "1.0.0"}}
    raiz = _crear(
        tmp_path,
        {f"{c}/package.json": viejo for c in ("node_modules/x", "examples/demo", "tests/fixtures/app", "docs")}
        | {"examples/demo/package-lock.json": "{}"},
    )
    assert recoger_paquetes(raiz) == []
    assert tiene_lockfile(raiz) is False


# -- requirements.txt -------------------------------------------------------


def test_requirements_de_pip_compile(tmp_path):
    """Las lineas de --hash van sangradas, y cada una contaba como un paquete."""
    texto = (
        "#\n# autogenerado\n-r otro.txt\nuvicorn[standard]==0.30.1 \\\n    --hash=sha256:aa \\\n    --hash=sha256:bb\n"
        "    # via -r requirements.in\nflask==3.0.3  # fijada\nclick ; python_version > '3.8'\n"
        "git+https://github.com/x/y.git\n./local\ndjango==4.*\n"
    )
    raiz = _crear(tmp_path, {"requirements.txt": texto})
    assert _versiones(raiz) == {"uvicorn": "0.30.1", "flask": "3.0.3", "click": None, "django": None}


def test_requirements_de_desarrollo(tmp_path):
    raiz = _crear(tmp_path, {"requirements-dev.txt": "pytest==8.1.0\n", "requirements/base.txt": "flask==3.0.3\n"})
    assert _versiones(raiz, dev=True) == {"pytest": "8.1.0"}
    assert _versiones(raiz, dev=False) == {"flask": "3.0.3"}


def test_requirements_escrito_desde_powershell(tmp_path):
    """`pip freeze > requirements.txt` en Windows sale en UTF-16."""
    (tmp_path / "requirements.txt").write_text("flask==3.0.3\r\n", encoding="utf-16")
    assert _versiones(tmp_path) == {"flask": "3.0.3"}


def test_un_json_con_marca_de_orden_de_bytes(tmp_path):
    (tmp_path / "package.json").write_text('{"dependencies": {"ws": "8.1.0"}}', encoding="utf-8-sig")
    assert _versiones(tmp_path) == {"ws": "8.1.0"}


# -- Como se avisa ----------------------------------------------------------


def _analizar(raiz, monkeypatch, vulnerables: dict[str, list[str]], fichas: dict[str, dict] | None = None):
    """Analiza con una OSV de mentira: que identificadores tiene cada paquete y que dice cada ficha."""

    def lote(url, json, timeout):  # noqa: A002 - es el nombre del argumento de httpx
        resultados = [
            {"vulns": [{"id": i} for i in vulnerables[q["package"]["name"]]]} if q["package"]["name"] in vulnerables else {}
            for q in json["queries"]
        ]
        return httpx.Response(200, json={"results": resultados}, request=httpx.Request("POST", url))

    monkeypatch.setattr(dependencies.httpx, "post", lote)
    monkeypatch.setattr(dependencies, "_leer_ficha", lambda cliente, i: (fichas or {}).get(i, {}))
    return DependenciesAnalyzer().analyze(raiz)


def _ficha(gravedad: str | None, nombre: str = "ws", *corregidas: str) -> dict:
    eventos = [{"introduced": "0"}, *({"fixed": v} for v in corregidas)]
    return {
        "database_specific": {"severity": gravedad} if gravedad else {},
        "affected": [{"package": {"name": nombre}, "ranges": [{"type": "SEMVER", "events": eventos}]}],
    }


@pytest.mark.parametrize(
    ("escrita", "esperada", "cuenta"),
    [("CRITICAL", "high", 1), ("HIGH", "high", 1), ("MODERATE", "medium", 1), ("LOW", "low", 0), (None, "high", 1)],
)
def test_la_gravedad_es_la_que_publica_la_base(tmp_path, monkeypatch, escrita, esperada, cuenta):
    raiz = _crear(tmp_path, {"package.json": {"dependencies": {"ws": "8.1.0"}}})
    r = _analizar(raiz, monkeypatch, {"ws": ["GHSA-1"]}, {"GHSA-1": _ficha(escrita, "ws", "8.2.0")})
    (hallazgo,) = r.findings
    assert hallazgo.severity == esperada
    assert hallazgo.title == "Dependencia vulnerable: ws 8.1.0"
    assert hallazgo.file_path == "package.json"
    assert "8.2.0" in hallazgo.recommendation
    assert r.metrics["vulnerable_dependency_count"] == cuenta


def test_si_no_se_puede_leer_la_ficha_se_trata_como_grave(tmp_path, monkeypatch):
    raiz = _crear(tmp_path, {"package.json": {"dependencies": {"ws": "8.1.0"}}})
    (hallazgo,) = _analizar(raiz, monkeypatch, {"ws": ["GHSA-1"]}).findings
    assert hallazgo.severity == "high"
    assert "de gravedad" not in hallazgo.description


def test_las_herramientas_de_desarrollo_van_en_un_solo_aviso_leve(tmp_path, monkeypatch):
    raiz = _crear(tmp_path, {"package.json": {"devDependencies": {"a": "1.0.0", "b": "1.0.0"}}})
    r = _analizar(raiz, monkeypatch, {"a": ["GHSA-1"], "b": ["GHSA-2"]})
    (hallazgo,) = r.findings
    assert hallazgo.severity == "low"
    assert hallazgo.title == "2 herramientas de desarrollo con vulnerabilidades conocidas"
    assert r.metrics["vulnerable_dependency_count"] == 0
    assert r.metrics["vulnerable_dev_dependency_count"] == 2
    assert regla_para(hallazgo.title, url=False).id == "vulnerabilidades-de-desarrollo"


def test_lo_que_trae_otra_dependencia_tambien_se_revisa(tmp_path, monkeypatch):
    bloqueo = {
        "packages": {
            "node_modules/express": {"version": "4.0.0"},
            "node_modules/qs": {"version": "6.0.0"},
        }
    }
    raiz = _crear(tmp_path, {"package.json": {"dependencies": {"express": "^4.0.0"}}, "package-lock.json": bloqueo})
    (hallazgo,) = _analizar(raiz, monkeypatch, {"qs": ["GHSA-1"]}).findings
    assert hallazgo.title == "Dependencia vulnerable: qs 6.0.0"
    assert hallazgo.file_path == "package-lock.json"
    assert "la trae otra de tus dependencias" in hallazgo.description


def test_revisar_solo_unas_pocas_no_vale_como_todo_bien(tmp_path, monkeypatch):
    declaradas = {"ws": "8.1.0", "a": "^1.0.0", "b": "^1.0.0"}
    r = _analizar(_crear(tmp_path, {"package.json": {"dependencies": declaradas}}), monkeypatch, {})
    assert r.metrics["vulnerability_scan_status"] == "solo se conoce la versión de 1 de 3"


def test_con_bloqueo_no_se_pide_fijar_versiones(tmp_path, monkeypatch):
    bloqueo = {"packages": {f"node_modules/{n}": {"version": v} for n, v in INSTALADAS.items()}}
    raiz = _crear(tmp_path, {"package.json": MANIFIESTO, "package-lock.json": bloqueo})
    r = _analizar(raiz, monkeypatch, {})
    assert r.findings == []
    assert r.metrics["vulnerability_scan_status"] == "ok"
    assert r.metrics["vulnerable_dependency_count"] == 0


@pytest.mark.parametrize(
    ("actual", "fichas", "esperada"),
    [
        # Un arreglo por rama: vale el primero por encima del instalado.
        ("5.0.9", [("5.0.10", "3.0.7", "1.1.19")], "5.0.10"),
        ("1.1.18", [("5.0.10", "3.0.7", "1.1.19")], "1.1.19"),
        # Hay que corregirlas todas.
        ("1.9.0", [("1.10.0",), ("1.9.5",)], "1.10.0"),
        ("1.0.0", [("1.1.0",), ()], None),
        ("1.0.0", [("2.0.0-rc.1",)], None),
    ],
)
def test_que_version_lo_corrige(actual, fichas, esperada):
    paquete = Paquete("npm", "ws", actual)
    assert _version_corregida(paquete, [_ficha("HIGH", "ws", *f) for f in fichas]) == esperada


@pytest.mark.parametrize(
    "archivos",
    [
        {"package.json": MANIFIESTO, "yarn.lock": " " * 2_000_000 + "a@^1:\n  x\n" * 100_000},
        {"package.json": MANIFIESTO, "pnpm-lock.yaml": "  '@a/b':\n    specifier: x\n" * 60_000},
        {"package.json": MANIFIESTO, "bun.lock": '  "a' + "a" * 1_000_000},
        {"requirements.txt": "a" + " " * 900_000 + "x"},
        {"app.js": "", "index.html": "<script src=" * 80_000},
    ],
    ids=["yarn", "pnpm", "bun", "requirements", "html"],
)
def test_un_archivo_hecho_a_proposito_no_bloquea_el_worker(tmp_path, monkeypatch, archivos):
    """Con expresiones de varias lineas, estos tardaban minutos. El margen es enorme a posta."""
    inicio = time.perf_counter()
    _analizar(_crear(tmp_path, archivos), monkeypatch, {})
    assert time.perf_counter() - inicio < 10


def test_una_respuesta_incompleta_no_da_por_limpio_lo_que_falta(tmp_path, monkeypatch):
    (tmp_path / "requirements.txt").write_text("flask==1.0\njinja2==2.0\n", encoding="utf-8")
    monkeypatch.setattr(
        dependencies.httpx, "post",
        lambda url, **_: httpx.Response(200, json={"results": [{}]}, request=httpx.Request("POST", url)),
    )

    metricas = DependenciesAnalyzer().analyze(tmp_path).metrics

    assert metricas["vulnerability_scan_status"] != "ok"
