"""Comprueba la presencia y calidad basica de la documentacion del proyecto."""

from pathlib import Path

from app.analyzers.base import AnalyzerResult, FindingData, es_archivo_del_repositorio, leer_texto

README_NAMES = ("README.md", "README.rst", "README.txt", "README", "readme.md", "Readme.md", "README.markdown")
LICENSE_STEMS = {"license", "licence", "copying", "unlicense", "license-mit", "license-apache"}
# Sin extension y en minuscula: CHANGES.rst, History.md, docs/changelog.md...
CONTRIBUTING_STEMS = {"contributing", "contribute"}
CHANGELOG_STEMS = {"changelog", "changes", "history", "news", "releases", "release-notes", "release_notes"}
DONDE_BUSCAR = (".", ".github", "docs", "doc")
ARCHITECTURE_NAMES = ("ARCHITECTURE.md", "DESIGN.md", "docs/ARCHITECTURE.md")

# Por debajo de esto un README no explica ni que hace el proyecto ni como usarlo.
MINIMUM_USEFUL_README_CHARS = 300
MINIMO_DE_UN_MANUAL = 1500

# Senales de que el README explica como usar el proyecto, no solo que es.
INSTALL_MARKERS = ("instal", "getting started", "setup", "requisitos", "requirements", "quick start", "quickstart", "pip install", "npm i", "go get", "composer require")
USAGE_MARKERS = ("uso", "usage", "ejemplo", "example", "how to", "how do i", "tutorial", "running", "run the")
CODE_MARKERS = ("```", "~~~", "code-block::", "\n::\n", ">>> ", "\n    $ ", "<pre")


def _hay_archivo(repo_dir: Path, nombres: set[str], carpetas: tuple[str, ...]) -> bool:
    return any(
        p.name.lower() in nombres or p.stem.lower() in nombres
        for carpeta in carpetas
        if (repo_dir / carpeta).is_dir()
        for p in (repo_dir / carpeta).iterdir()
        if es_archivo_del_repositorio(p, repo_dir)
    )


def _hay_manual(repo_dir: Path, carpeta: Path) -> bool:
    """Con contenido: un `docs/` con un archivo vacio no es un manual."""
    paginas = (p for ext in ("*.md", "*.rst", "*.mdx", "*.adoc") for p in carpeta.rglob(ext))
    total = 0
    for p in paginas:
        if es_archivo_del_repositorio(p, repo_dir):
            total += p.stat().st_size
            if total >= MINIMO_DE_UN_MANUAL:
                return True
    return False


class DocumentationAnalyzer:
    name = "documentation"

    def analyze(self, repo_dir: Path) -> AnalyzerResult:
        readme_path = self._first_existing(repo_dir, README_NAMES)
        readme_length = len(leer_texto(readme_path)) if readme_path else 0

        has_docs_folder = any(
            (repo_dir / d).is_dir() and _hay_manual(repo_dir, repo_dir / d)
            for d in ("docs", "doc", "documentation")
        )
        has_architecture = any((repo_dir / name).exists() for name in ARCHITECTURE_NAMES) or has_docs_folder

        readme_text = (
            leer_texto(readme_path).lower() if readme_path else ""
        )
        metrics = {
            "has_readme": readme_path is not None,
            "readme_length": readme_length,
            "readme_has_install_instructions": any(m in readme_text for m in INSTALL_MARKERS),
            "readme_has_usage_section": any(m in readme_text for m in USAGE_MARKERS),
            "readme_has_code_examples": any(m in readme_text for m in CODE_MARKERS),
            "has_license": _hay_archivo(repo_dir, LICENSE_STEMS, (".",)),
            "has_contributing": _hay_archivo(repo_dir, CONTRIBUTING_STEMS, DONDE_BUSCAR),
            "has_changelog": _hay_archivo(repo_dir, CHANGELOG_STEMS, DONDE_BUSCAR),
            "has_architecture_docs": has_architecture,
            "has_docs_folder": has_docs_folder,
        }

        findings: list[FindingData] = []
        if readme_path is None:
            findings.append(
                FindingData(
                    type="documentation",
                    severity="high",
                    title="Falta el README",
                    description="El repositorio no tiene un archivo README, así que nadie puede saber qué hace el proyecto ni cómo usarlo.",
                    recommendation="Agrega un README.md que explique el propósito, la instalación y un ejemplo de uso.",
                )
            )
        elif readme_length < MINIMUM_USEFUL_README_CHARS:
            findings.append(
                FindingData(
                    type="documentation",
                    severity="medium",
                    title="El README es demasiado breve",
                    description=f"El README tiene {readme_length} caracteres, insuficiente para explicar el proyecto.",
                    file_path=readme_path.relative_to(repo_dir).as_posix(),
                    recommendation="Amplía el README con propósito, instalación, uso y ejemplos.",
                )
            )

        if not metrics["has_license"]:
            findings.append(
                FindingData(
                    type="documentation",
                    severity="medium",
                    title="Falta la licencia",
                    description="Sin un archivo LICENSE, legalmente nadie puede reutilizar el código.",
                    recommendation="Agrega un archivo LICENSE con la licencia que elijas.",
                )
            )

        return AnalyzerResult(dimension="functional_suitability", metrics=metrics, findings=findings)

    def _first_existing(self, repo_dir: Path, names: tuple[str, ...]) -> Path | None:
        # GitHub tambien lo ensena desde `.github` y desde `docs`.
        for carpeta in (".", ".github", "docs"):
            for name in names:
                candidate = repo_dir / carpeta / name
                if es_archivo_del_repositorio(candidate, repo_dir):
                    return candidate
        return None
