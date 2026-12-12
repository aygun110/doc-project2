import shutil
import pytest

from pathlib import Path
from collections import Counter

from scripts.parser import (
    parse_document,
    parse_design_exceptions
)

from scripts.traceability import (
    build_matrix,
    build_provision_matrix
)

from scripts.quality_report import (
    calculate_percentage,
    generate_quality_report
)


PROJECT_ROOT = Path(__file__).resolve().parent.parent

DOCS_DIR = PROJECT_ROOT / "docs"


@pytest.fixture
def parsed_data():
    """Подготавливает данные исходных документов."""

    return {
        "requirements": parse_document(
            DOCS_DIR / "tz.md"
        ),

        "components": parse_document(
            DOCS_DIR / "pz.md"
        ),

        "tests": parse_document(
            DOCS_DIR / "pmi.md"
        ),

        "exceptions": parse_design_exceptions(
            DOCS_DIR / "pz.md"
        )
    }


# Проверка извлечения требований ТЗ

def test_parse_requirements(parsed_data):

    requirements = parsed_data["requirements"]

    counts = Counter(
        req["type"] for req in requirements
    )

    assert len(requirements) == 40

    assert counts["БТ"] == 3
    assert counts["ФТ"] == 17
    assert counts["НФТ"] == 12
    assert counts["ОГР"] == 8

    ids = {req["id"] for req in requirements}

    assert len(ids) == 40


# Проверка извлечения проектных решений

def test_parse_design_components(parsed_data):

    components = parsed_data["components"]

    assert len(components) == 13

    component = next(
        item for item in components
        if item["id"] == "ПР-07"
    )

    assert component["requirements"] == ["ФТ-3.5"]


# Проверка извлечения испытаний ПМИ

def test_parse_test_cases(parsed_data):

    tests = parsed_data["tests"]

    assert len(tests) == 44

    test_case = next(
        item for item in tests
        if item["id"] == "ИСП-17"
    )

    assert test_case["requirements"] == ["ФТ-3.6"]


# Проверка извлечения обоснований

def test_parse_design_exceptions(parsed_data):

    exceptions = parsed_data["exceptions"]

    assert set(exceptions) == {
        "ОГР-1",
        "ОГР-2"
    }

    assert all(
        reason.strip()
        for reason in exceptions.values()
    )


# Проверка полной матрицы трассировки

def test_traceability_matrix(parsed_data):

    matrix = build_matrix(
        parsed_data["requirements"],
        parsed_data["components"],
        parsed_data["tests"],
        design_exceptions=parsed_data["exceptions"]
    )

    assert len(matrix) == 40

    statuses = Counter(
        row["status"] for row in matrix
    )

    assert statuses["Полное"] == 37
    assert statuses["Полное (косвенно)"] == 3


# Проверка конкретной цепочки трассировки

def test_requirement_chain(parsed_data):

    matrix = build_matrix(
        parsed_data["requirements"],
        parsed_data["components"],
        parsed_data["tests"],
        design_exceptions=parsed_data["exceptions"]
    )

    row = next(
        item for item in matrix
        if item["requirement"] == "ФТ-3.5"
    )

    assert row["business_requirements"] == ["БТ-3"]
    assert row["components"] == ["ПР-07"]
    assert row["tests"] == ["ИСП-16"]
    assert row["status"] == "Полное"


# Проверка трассировки положений ТЗ

def test_provision_matrix(parsed_data):

    matrix = build_provision_matrix(
        DOCS_DIR / "tz.md",
        parsed_data["tests"]
    )

    assert len(matrix) == 8

    assert all(
        row["status"] == "Полное"
        for row in matrix
    )

    row = next(
        item for item in matrix
        if item["section"] == "5.5"
    )

    assert set(row["tests"]) == {
        "ИСП-42",
        "ИСП-43"
    }


# Проверка расчета процентов

def test_percentage_calculation():

    assert calculate_percentage(40, 40) == 100.0

    assert calculate_percentage(36, 37) == 97.3

    assert calculate_percentage(0, 40) == 0.0

    assert calculate_percentage(0, 0) is None


# Проверка отчета для корректного комплекта

def test_quality_report_valid():

    report = generate_quality_report(DOCS_DIR)

    assert "Формальных нарушений не обнаружено" in report

    assert "| Всего требований | 40 |" in report

    assert "| Ошибки валидации | 0 |" in report

    assert (
        "| Общая полнота трассировки "
        "| 40 | 40 | 100.00% |"
    ) in report


# Проверка отчета при нарушении связей

def test_quality_report_invalid(tmp_path):

    destination = tmp_path / "docs"

    shutil.copytree(DOCS_DIR, destination)

    path = destination / "pz.md"

    text = path.read_text(encoding="utf-8-sig")

    original = "**Связи с требованиями:** ФТ-3.5."

    assert text.count(original) == 1

    modified = text.replace(
        original,
        "**Связи с требованиями:**",
        1
    )

    path.write_text(modified, encoding="utf-8")

    report = generate_quality_report(destination)

    assert "MISSING_DESIGN" in report

    assert "ФТ-3.5" in report

    assert (
        "| Покрытие требований в ПЗ "
        "| 36 | 37 | 97.30% |"
    ) in report


# Проверка отчета при отсутствии документа

def test_quality_report_missing_document(tmp_path):

    destination = tmp_path / "docs"

    shutil.copytree(DOCS_DIR, destination)

    (destination / "pmi.md").unlink()

    report = generate_quality_report(destination)

    assert "MISSING_FILE" in report

    assert "pmi.md" in report

    assert "Обязательных документов: 2 из 3" in report

    assert "Расчёт полноты трассировки невозможен" in report