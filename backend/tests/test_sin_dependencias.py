"""Proyectos que no usan codigo de terceros.

Perdian 26 puntos de seguridad y 25 de flexibilidad, y se les pedia un
lockfile que no tendria nada dentro. El riesgo del arreglo es el contrario:
regalar esos puntos a quien si usa dependencias y no se han sabido ver.
"""

import pytest

from app.analyzers.base import AnalyzerResult
from app.analyzers.repository.dependencies import DependenciesAnalyzer
from app.analyzers.repository.portability import PortabilityAnalyzer
from app.analyzers.repository.security_basics import SecurityBasicsAnalyzer
from app.analyzers.repository.sin_dependencias import no_usa_dependencias
from app.services.analysis_service import _merge_by_dimension
from app.services.scoring_service import score_dimension


def _crear(raiz, archivos: dict[str, str]):
    for nombre, contenido in archivos.items():
        destino = raiz / nombre
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text(contenido, encoding="utf-8")
    return raiz


@pytest.mark.parametrize(
    "archivos",
    [
        {"app.py": "import json\nfrom pathlib import Path\n"},
        {"app.py": "from util.fechas import hoy\nimport modelo\n", "util/fechas.py": "", "modelo.py": ""},
        {"paquete/a.py": "from . import b\nfrom .b import c\n", "paquete/b.py": "c = 1\n"},
        {"index.html": '<script src="app.js"></script>', "app.js": "import { a } from './a.js';", "a.js": ""},
        {"a.js": "const fs = require('fs');\nconst p = require('node:path');\nimport('fs/promises');"},
        {"a.ts": "import { b } from '@/lib/b';", "package.json": '{"name": "x", "scripts": {}}'},
        {"app.py": "", "requirements.txt": "# nada\n\n"},
        {"app.py": "", "pyproject.toml": '[project]\nname = "x"\n[tool.ruff]\nline-length = 100\n'},
        {"app.py": "", "node_modules/x/package.json": '{"dependencies": {"y": "1.0.0"}}'},
    ],
)
def test_se_reconoce_el_codigo_que_no_usa_nada_de_fuera(tmp_path, archivos):
    assert no_usa_dependencias(_crear(tmp_path, archivos)) is True


@pytest.mark.parametrize(
    "archivos",
    [
        # Sin declarar: es lo habitual en un proyecto de clase.
        {"app.py": "import flask\n"},
        {"app.py": "def f():\n    from numpy.linalg import norm\n"},
        {"a.js": "import React from 'react';"},
        {"a.js": "const x = require('@scope/paquete');"},
        {"a.mjs": "import x from 'https://cdn.ejemplo.com/x.js';"},
        {"a.js": "", "index.html": '<script src="https://cdn.ejemplo.com/jquery.js"></script>'},
        # Declaradas donde no se miraba.
        {"app.py": "", "backend/requirements.txt": "flask\n"},
        {"app.py": "", "web/package.json": '{"devDependencies": {"vite": "^5.0.0"}}'},
        {"app.py": "", "requirements-dev.txt": "pytest\n"},
        {"app.py": "", "pyproject.toml": '[dependency-groups]\ndev = ["pytest"]\n'},
        {"app.py": "", "pyproject.toml": '[project]\nname = "x"\ndynamic = ["dependencies"]\n'},
        # Lo que no se sabe leer no se da por bueno.
        {"app.py": "", "Pipfile": ""},
        {"main.go": "package main\n"},
        {"Main.java": "class Main {}\n"},
        {"app.py": "", "package.json": "{roto"},
        {"app.py": "print 'python 2'\n"},
        {"a.js": "", "App.vue": "<script>import x from 'y'</script>"},
        # Ni lo que no tiene codigo.
        {"README.md": "# Hola\n"},
        {"index.html": "<h1>Hola</h1>"},
    ],
)
def test_ante_la_duda_no_se_regala_nada(tmp_path, archivos):
    assert no_usa_dependencias(_crear(tmp_path, archivos)) is False


def _notas(raiz) -> dict[str, float]:
    gitleaks = AnalyzerResult(
        dimension="security", metrics={"secret_scan_available": True, "leaked_secret_count": 0}, findings=[]
    )
    resultados = [a().analyze(raiz) for a in (SecurityBasicsAnalyzer, DependenciesAnalyzer, PortabilityAnalyzer)]
    fusion = _merge_by_dimension([*resultados, gitleaks])
    return {d: score_dimension(d, m, h) for d, (m, h) in fusion.items()}


def _titulos(raiz) -> list[str]:
    return [f.title for f in PortabilityAnalyzer().analyze(raiz).findings]


LOCKFILE = "No hay fichero de bloqueo de dependencias"


def test_un_proyecto_limpio_sin_dependencias_llega_a_100_en_seguridad(tmp_path):
    _crear(tmp_path, {"app.py": "import json\n", ".gitignore": ".env\n"})
    assert _notas(tmp_path)["security"] == 100
    assert LOCKFILE not in _titulos(tmp_path)


def test_usar_un_paquete_sin_declararlo_no_da_esos_puntos(tmp_path):
    sin_nada = _crear(tmp_path / "a", {"app.py": "import json\n", ".gitignore": ".env\n"})
    con_flask = _crear(tmp_path / "b", {"app.py": "import flask\n", ".gitignore": ".env\n"})
    antes, despues = _notas(sin_nada), _notas(con_flask)
    assert antes["security"] - despues["security"] == 26
    assert antes["portability"] - despues["portability"] == 25
    assert LOCKFILE in _titulos(con_flask)
