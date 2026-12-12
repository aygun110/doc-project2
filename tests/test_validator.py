import re
import shutil
import pytest

from pathlib import Path
from scripts.validator import validate_documents


PROJECT_ROOT = Path(__file__).resolve().parent.parent

DOCS_DIR = PROJECT_ROOT / "docs"


@pytest.fixture
def docs_copy(tmp_path):
    """Создает отдельную временную копию документации."""

    destination = tmp_path / "docs"

    shutil.copytree(DOCS_DIR, destination)

    return destination


def modify_file(path, pattern, replacement):
    """Вносит одно контролируемое изменение в файл."""

    text = path.read_text(encoding="utf-8-sig")

    modified, count = re.subn(
        pattern,
        replacement,
        text,
        flags=re.MULTILINE
    )

    # Убеждаемся, что изменение действительно внесено
    assert count == 1, (
        f"Ожидалось одно изменение в {path.name}, "
        f"получено: {count}"
    )

    path.write_text(modified, encoding="utf-8")


def assert_error(errors, code, fragment):
    """Проверяет наличие ожидаемого нарушения."""

    assert any(
        error["code"] == code
        and fragment in error["message"]
        for error in errors
    ), f"Ожидалась ошибка {code}: {fragment}. Получено: {errors}"


# ИСП-42 — проверка корректного комплекта

def test_valid_documents(docs_copy):
    errors = validate_documents(docs_copy)

    assert errors == [], errors


# ИСП-43, вариант 1
# Удаление обязательного раздела ПЗ

def test_missing_pz_section(docs_copy):

    modify_file(
        docs_copy / "pz.md",
        r"^## 4\.[ \t]+(?s:.*?)(?=^## 5\.)",
        ""
    )

    errors = validate_documents(docs_copy)

    assert_error(
        errors,
        "MISSING_SECTION",
        "4."
    )


# ИСП-43, вариант 2
# Повторное объявление требования ФТ-1.1

def test_duplicate_requirement(docs_copy):

    modify_file(
        docs_copy / "tz.md",
        r"^(4\.1\.1\.1\.[ \t]+\*\*ФТ-1\.1\*\*.*)$",
        r"\1\n\n\1"
    )

    errors = validate_documents(docs_copy)

    assert_error(
        errors,
        "DUPLICATE_ID",
        "ФТ-1.1"
    )


# ИСП-43, вариант 3
# Ссылка на несуществующее требование

def test_unknown_requirement(docs_copy):

    modify_file(
        docs_copy / "pz.md",
        r"^(\*\*Связи с требованиями:\*\* "
        r"ФТ-2\.1, )ФТ-2\.2(, ФТ-2\.3\.)$",
        r"\g<1>ФТ-99.9\g<2>"
    )

    errors = validate_documents(docs_copy)

    assert_error(
        errors,
        "UNKNOWN_REQUIREMENT",
        "ФТ-99.9"
    )


# ИСП-43, вариант 4
# Отсутствие связи функционального требования с БТ

def test_missing_business_requirement(docs_copy):

    modify_file(
        docs_copy / "tz.md",
        r"(\*\*ФТ-1\.4\*\*) \(БТ-1\)",
        r"\1"
    )

    errors = validate_documents(docs_copy)

    assert_error(
        errors,
        "MISSING_BT",
        "ФТ-1.4"
    )


# ИСП-43, вариант 5
# Отсутствие проектного решения

def test_missing_design(docs_copy):

    modify_file(
        docs_copy / "pz.md",
        r"^\*\*Связи с требованиями:\*\* ФТ-3\.5\.$",
        "**Связи с требованиями:**"
    )

    errors = validate_documents(docs_copy)

    assert_error(
        errors,
        "MISSING_DESIGN",
        "ФТ-3.5"
    )


# ИСП-43, вариант 6
# Отсутствие обоснования неприменимости

def test_missing_justification(docs_copy):

    path = docs_copy / "pz.md"

    modify_file(
        path,
        r"^(\*\*Связь с проектными решениями "
        r"неприменима:\*\*) ОГР-1, ОГР-2\.$",
        r"\1 ОГР-2."
    )

    modify_file(
        path,
        r"^\|[ \t]*ОГР-1[ \t]*\|[^\n]*$",
        ""
    )

    errors = validate_documents(docs_copy)

    assert_error(
        errors,
        "MISSING_DESIGN_OR_JUSTIFICATION",
        "ОГР-1"
    )


# ИСП-43, вариант 7
# Отсутствие испытания для требования

def test_missing_test(docs_copy):

    modify_file(
        docs_copy / "pmi.md",
        r"^\*\*Проверяемые требования:\*\* ФТ-3\.6$",
        "**Проверяемые требования:**"
    )

    errors = validate_documents(docs_copy)

    assert_error(
        errors,
        "MISSING_TEST",
        "ФТ-3.6"
    )

# Проверка исправлений по результатам аудита Codex

@pytest.mark.parametrize(
    "file_name, pattern, replacement, code, fragment",
    [
        (
            "pz.md",
            r"ФТ-2\.1, ФТ-2\.2, ФТ-2\.3\.",
            "ФТ-2.1, ФТ-2.2.7, ФТ-2.3.",
            "INVALID_REFERENCE",
            "ФТ-2.2.7"
        ),
        (
            "pmi.md",
            r"^\*\*Проверяемые требования:\*\* ФТ-3\.2$",
            "**Проверяемые требования:** ФТ-3.2.7",
            "INVALID_REFERENCE",
            "ФТ-3.2.7"
        ),
        (
            "pz.md",
            r"^\*\*ПР-07 —",
            "**ПР-7 —",
            "INVALID_DECLARATION",
            "ПР-7"
        ),
        (
            "pmi.md",
            r"^\*\*6\.1\.13\. ИСП-13 —",
            "**6.1.13. ИСП-3 —",
            "INVALID_DECLARATION",
            "ИСП-3"
        ),
        (
            "pz.md",
            r"неприменима:\*\* ОГР-1, ОГР-2\.",
            "неприменима:** ОГР-1, ОГР-2, ОГР-99.",
            "UNKNOWN_REQUIREMENT",
            "ОГР-99"
        ),
        (
            "pz.md",
            r"неприменима:\*\* ОГР-1, ОГР-2\.",
            "неприменима:** ОГР-2.",
            "UNDECLARED_EXCEPTION",
            "ОГР-1"
        ),
        (
            "pz.md",
            r"^\|[ \t]*ОГР-1[ \t]*\|[^\n]*$",
            "",
            "MISSING_JUSTIFICATION",
            "ОГР-1"
        ),
        (
            "pz.md",
            r"^\|[ \t]*ОГР-1[ \t]*\|[^\n]*$",
            "| ОГР-1 | |",
            "EMPTY_JUSTIFICATION",
            "ОГР-1"
        ),
        (
            "pz.md",
            r"^(\|[ \t]*ОГР-1[ \t]*\|[^\n]*)$",
            r"\1\n\1",
            "DUPLICATE_EXCEPTION",
            "ОГР-1"
        ),
        (
            "pz.md",
            r"^\*\*Связи с требованиями:\*\* ФТ-3\.5\.$",
            "**Связи с требованиями:** ФТ-3.5, ОГР-1.",
            "CONFLICTING_EXCEPTION",
            "ОГР-1"
        )
    ]
)
def test_codex_regression(
    docs_copy,
    file_name,
    pattern,
    replacement,
    code,
    fragment
):

    modify_file(
        docs_copy / file_name,
        pattern,
        replacement
    )

    errors = validate_documents(docs_copy)

    assert_error(errors, code, fragment)