import shutil
import subprocess
import sys

from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent.parent


def copy_project(tmp_path):
    """Создает временную копию проекта."""

    destination = tmp_path / "doc-project"

    shutil.copytree(
        PROJECT_ROOT,
        destination,
        ignore=shutil.ignore_patterns(
            ".venv",
            ".git",
            ".pytest_cache",
            "__pycache__",
            "site",
            ".DS_Store"
        )
    )

    return destination


def run_build(project_dir, strict=True):
    """Запускает сборку MkDocs."""

    command = [
        sys.executable,
        "-m",
        "mkdocs",
        "build"
    ]

    if strict:
        command.append("--strict")

    return subprocess.run(
        command,
        cwd=project_dir,
        capture_output=True,
        text=True,
        encoding="utf-8"
    )


def test_valid_strict_build(tmp_path):
    """Корректный комплект успешно собирается."""

    project = copy_project(tmp_path)

    result = run_build(project)

    assert result.returncode == 0, (
        result.stdout + result.stderr
    )

    assert (
        project / "site" / "traceability" / "index.html"
    ).is_file()

    assert (
        project / "site" / "quality-report" / "index.html"
    ).is_file()


def test_invalid_strict_build(tmp_path):
    """Строгая сборка блокируется при нарушении."""

    project = copy_project(tmp_path)

    path = project / "docs" / "pz.md"

    text = path.read_text(encoding="utf-8-sig")

    original = "**Связи с требованиями:** ФТ-3.5."

    assert text.count(original) == 1

    modified = text.replace(
        original,
        "**Связи с требованиями:**",
        1
    )

    path.write_text(modified, encoding="utf-8")

    result = run_build(project)

    output = result.stdout + result.stderr

    assert result.returncode != 0

    assert "MISSING_DESIGN" in output

    assert "ФТ-3.5" in output