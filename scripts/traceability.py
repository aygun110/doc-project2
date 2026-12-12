import re
from pathlib import Path

from scripts.parser import (
    parse_document,
    parse_design_exceptions
)



def build_matrix(requirements, components, tests,
                 design_exceptions=None):
    """Формирует матрицу трассировки требований."""

    matrix = []

    design_exceptions = design_exceptions or {}

    # Идентификаторы существующих бизнес-требований
    business_ids = {
        req["id"]
        for req in requirements
        if req["type"] == "БТ"
    }

    for req in requirements:

        req_id = req["id"]
        kind = req["type"]
        parents = req["business_requirements"]

        # Поиск связанных проектных решений
        related_components = [
            component["id"]
            for component in components
            if req_id in component["requirements"]
        ]

        # Поиск связанных испытаний и проверок
        related_tests = [
            test["id"]
            for test in tests
            if req_id in test["requirements"]
        ]

        # Обоснование неприменимости для ОГР
        reason = (
            design_exceptions.get(req_id, "").strip()
            if kind == "ОГР"
            else ""
        )

        # Список обнаруженных проблем
        problems = []

        # Проверка функциональных и нефункциональных требований
        if kind in ("ФТ", "НФТ"):

            if not parents:
                problems.append("Нет связи с БТ")

            elif any(parent not in business_ids
                     for parent in parents):
                problems.append("Некорректная ссылка на БТ")

            if not related_components:
                problems.append("Нет проектного решения")

        # Проверка ограничений
        elif kind == "ОГР":

            if not related_components and not reason:
                problems.append("Нет решения или обоснования")

        # Проверка наличия испытаний
        if kind != "БТ" and not related_tests:
            problems.append("Нет проверки")

        # Формирование строки матрицы
        matrix.append({
            "requirement": req_id,
            "type": kind,
            "section": req["section"],
            "title": req["title"],
            "business_requirements": parents,
            "derived": [],
            "components": related_components,
            "tests": related_tests,
            "justification": reason,
            "status": "; ".join(problems) if problems else "Полное"
        })

    # Анализ косвенной трассировки бизнес-требований
    for row in matrix:

        if row["type"] != "БТ":
            continue

        linked = [
            item
            for item in matrix
            if item["type"] in ("ФТ", "НФТ")
            and row["requirement"] in item["business_requirements"]
        ]

        row["derived"] = [
            item["requirement"]
            for item in linked
        ]

        if not linked:
            row["status"] = "Нет связанных ФТ и НФТ"

        elif all(item["status"] == "Полное" for item in linked):
            row["status"] = "Полное (косвенно)"

        else:
            row["status"] = "Неполное (косвенно)"

    return matrix


def generate_markdown(matrix):
    """Преобразует матрицу трассировки в Markdown."""

    lines = [
        "# Матрица трассировки требований",
        "",
        "Матрица сформирована автоматически "
        "на основе ТЗ, ПЗ и ПМИ.",
        "",
        "| ID | Тип | Пункт ТЗ | Описание | Связанные требования | "
        "Проектные решения ПЗ | Проверки ПМИ | Статус |",
        "|---|---|---|---|---|---|---|---|"
    ]

    for row in matrix:

        # Связанные требования
        if row["type"] == "БТ":
            links = ", ".join(row["derived"]) or "—"
        else:
            links = ", ".join(
                row["business_requirements"]
            ) or "—"

        # Проектные решения
        components = ", ".join(row["components"]) or "—"

        if not row["components"] and row["justification"]:
            components = (
                "Неприменимо: " + row["justification"]
            )

        # Испытания и проверки
        tests = ", ".join(row["tests"]) or "—"

        # Экранирование специальных символов
        title = row["title"].replace("|", r"\|")
        components = components.replace("|", r"\|")

        # Визуальное обозначение статуса
        if row["status"] in ("Полное", "Полное (косвенно)"):
            status = f"✅ {row['status']}"
        else:
            status = f"❌ {row['status']}"

        lines.append(
            f"| {row['requirement']} "
            f"| {row['type']} "
            f"| {row['section']} "
            f"| {title} "
            f"| {links} "
            f"| {components} "
            f"| {tests} "
            f"| {status} |"
        )

    return "\n".join(lines)


def build_provision_matrix(tz_path, tests):
    """Формирует трассировку положений ТЗ."""

    text = Path(tz_path).read_text(
        encoding="utf-8-sig"
    )

    # Извлекаем пункты раздела 5 и пункты 8.5, 8.6
    numbers = re.findall(
        r"^(5\.\d+|8\.[56])\.[ \t]+",
        text,
        re.MULTILINE
    )

    rows = []

    for number in dict.fromkeys(numbers):

        related_tests = [
            test["id"]
            for test in tests
            if number in test.get("provisions", [])
        ]

        rows.append({
            "section": number,
            "tests": related_tests,
            "status": (
                "Полное"
                if related_tests
                else "Нет проверки"
            )
        })

    return rows


def generate_provision_markdown(rows):
    """Генерирует таблицу трассировки положений ТЗ."""

    lines = [
        "## Трассировка положений ТЗ",
        "",
        "| Пункт ТЗ | Проверки ПМИ | Статус |",
        "|---|---|---|"
    ]

    for row in rows:

        tests = ", ".join(row["tests"]) or "—"

        status = (
            "✅ Полное"
            if row["tests"]
            else "❌ Нет проверки"
        )

        lines.append(
            f"| {row['section']} "
            f"| {tests} "
            f"| {status} |"
        )

    return "\n".join(lines)


# Самостоятельный запуск модуля
if __name__ == "__main__":

    requirements = parse_document("docs/tz.md")
    components = parse_document("docs/pz.md")
    tests = parse_document("docs/pmi.md")

    # Извлечение обоснований неприменимости
    exceptions = parse_design_exceptions("docs/pz.md")

    # Основная матрица требований
    matrix = build_matrix(
        requirements,
        components,
        tests,
        design_exceptions=exceptions
    )

    # Матрица положений ТЗ
    provision_matrix = build_provision_matrix(
        "docs/tz.md",
        tests
    )

    print(generate_markdown(matrix))

    print()

    print(generate_provision_markdown(provision_matrix))

    print(f"\nВсего требований: {len(matrix)}")
    print(f"Всего положений ТЗ: {len(provision_matrix)}")
    print(f"Всего проверок ПМИ: {len(tests)}")