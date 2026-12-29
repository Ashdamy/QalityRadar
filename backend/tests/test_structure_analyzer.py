import pytest

from app.analyzers.repository.portability import PortabilityAnalyzer
from app.analyzers.repository.structure import StructureAnalyzer


def test_detects_languages_and_counts_files(tmp_path):
    (tmp_path / "app.py").write_text("print('hola')")
    (tmp_path / "util.py").write_text("x = 1")
    (tmp_path / "index.ts").write_text("export const a = 1")

    result = StructureAnalyzer().analyze(tmp_path)

    assert result.dimension == "maintainability"
    assert result.metrics["languages"]["Python"] == 2
    assert result.metrics["languages"]["TypeScript"] == 1
    assert result.metrics["total_files"] == 3


def test_ignores_dependency_and_vcs_directories(tmp_path):
    (tmp_path / "app.py").write_text("x = 1")
    noise = tmp_path / "node_modules" / "paquete"
    noise.mkdir(parents=True)
    (noise / "index.js").write_text("module.exports = {}")
    git_dir = tmp_path / ".git"
    git_dir.mkdir()
    (git_dir / "config").write_text("[core]")

    result = StructureAnalyzer().analyze(tmp_path)

    assert result.metrics["total_files"] == 1
    assert "JavaScript" not in result.metrics["languages"]


def test_flags_an_empty_repository(tmp_path):
    result = StructureAnalyzer().analyze(tmp_path)
    assert any(f.severity == "high" for f in result.findings)


def test_identifies_project_shape(tmp_path):
    (tmp_path / "frontend").mkdir()
    (tmp_path / "frontend" / "App.tsx").write_text("export default () => null")
    (tmp_path / "backend").mkdir()
    (tmp_path / "backend" / "main.py").write_text("x = 1")

    result = StructureAnalyzer().analyze(tmp_path)

    assert result.metrics["project_shape"] == "fullstack"


# --- Proyectos con cada parte en su carpeta -----------------------------------


def _escribir(repo, **archivos):
    for ruta, texto in archivos.items():
        destino = repo / ruta
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text(texto, encoding="utf-8")


def _parte(carpeta: str, extension: str, cuantos: int) -> dict[str, str]:
    return {f"{carpeta}/src/m{i}{extension}": "x = 1" for i in range(cuantos)}


def test_el_linter_y_el_manifiesto_valen_dentro_de_cada_parte(tmp_path):
    _escribir(
        tmp_path,
        **_parte("backend", ".py", 6), **_parte("frontend", ".ts", 4),
        **{"backend/ruff.toml": "", "backend/requirements.txt": "flask==3.0.0",
           "frontend/package.json": '{"devDependencies": {"eslint": "9.0.0"}}'},
    )

    resultado = StructureAnalyzer().analyze(tmp_path)

    assert resultado.metrics["has_linter_config"] is True
    assert resultado.metrics["has_dependency_manifest"] is True
    assert not any("linter" in f.title for f in resultado.findings)


def test_que_lo_tenga_la_parte_pequena_no_acredita_al_resto(tmp_path):
    _escribir(
        tmp_path,
        **_parte("backend", ".py", 6), **_parte("frontend", ".ts", 4),
        **{"frontend/eslint.config.mjs": "", "frontend/package.json": "{}"},
    )

    resultado = StructureAnalyzer().analyze(tmp_path)

    assert resultado.metrics["has_linter_config"] is False
    assert resultado.metrics["has_dependency_manifest"] is False
    assert any("linter" in f.title for f in resultado.findings)


def test_el_de_un_ejemplo_o_el_de_un_paquete_instalado_no_cuenta(tmp_path):
    _escribir(
        tmp_path,
        **_parte("backend", ".py", 6),
        **{"examples/demo/.eslintrc.json": "{}", "examples/demo/package.json": "{}",
           "node_modules/x/.eslintrc.json": "{}", "node_modules/x/package.json": "{}"},
    )

    metricas = StructureAnalyzer().analyze(tmp_path).metrics

    assert metricas["has_linter_config"] is False
    assert metricas["has_dependency_manifest"] is False


def test_en_la_raiz_alcanza_a_todo(tmp_path):
    _escribir(tmp_path, **_parte("app", ".py", 6), **{"pyproject.toml": "[tool.ruff]\nline-length = 100\n"})

    metricas = StructureAnalyzer().analyze(tmp_path).metrics

    assert metricas["has_linter_config"] is True
    assert metricas["has_dependency_manifest"] is True


@pytest.mark.parametrize(
    ("ruta", "cuenta"),
    [
        (".env.example", True),
        ("backend/.env.example", True),
        ("examples/demo/.env.example", False),
        ("node_modules/x/.env.example", False),
    ],
)
def test_la_plantilla_del_entorno_vale_dentro_de_cada_parte(tmp_path, ruta, cuenta):
    _escribir(tmp_path, **{"backend/app.py": "import os\nos.getenv('X')", ruta: "X="})

    assert PortabilityAnalyzer().analyze(tmp_path).metrics["has_env_example"] is cuenta
