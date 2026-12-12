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

from scripts.validator import (
    validate_documents,
    load_rules
)


def calculate_percentage(covered, total):
    """Рассчитывает процент покрытия."""

    if total == 0:
        return None

    return round(covered / total * 100, 2)


def calculate_metrics(
    requirements,
    components,
    tests,
    exceptions,
    matrix,
    provision_matrix,
    errors
):
    """Рассчитывает показатели качества документации."""

    counts = Counter(
        req["type"] for req in requirements
    )

    # ФТ и НФТ
    functional_and_nonfunctional = [
        row for row in matrix
        if row["type"] in ("ФТ", "НФТ")
    ]

    # Все требования, кроме бизнес-требований
    direct_requirements = [
        row for row in matrix
        if row["type"] != "БТ"
    ]

    business_ids = {
        req["id"]
        for req in requirements
        if req["type"] == "БТ"
    }

    # Покрытие связями с бизнес-требованиями
    business_covered = sum(
        bool(row["business_requirements"])
        and all(
            parent in business_ids
            for parent in row["business_requirements"]
        )
        for row in functional_and_nonfunctional
    )

    # Покрытие проектными решениями
    design_covered = sum(
        bool(row["components"])
        or (
            row["type"] == "ОГР"
            and bool(row["justification"])
        )
        for row in direct_requirements
    )

    # Покрытие проверками ПМИ
    test_covered = sum(
        bool(row["tests"])
        for row in direct_requirements
    )

    # Полностью трассированные требования
    fully_covered = sum(
        row["status"] in (
            "Полное",
            "Полное (косвенно)"
        )
        for row in matrix
    )

    # Покрытие положений ТЗ
    provision_covered = sum(
        bool(row["tests"])
        for row in provision_matrix
    )

    return {
        "requirements_total": len(requirements),

        "business_requirements": counts["БТ"],
        "functional_requirements": counts["ФТ"],
        "nonfunctional_requirements": counts["НФТ"],
        "restrictions": counts["ОГР"],

        "components_total": len(components),
        "tests_total": len(tests),
        "exceptions_total": len(exceptions),

        "provisions_total": len(provision_matrix),

        "errors_total": len(errors),

        "business_covered": business_covered,
        "business_total": len(
            functional_and_nonfunctional
        ),

        "design_covered": design_covered,
        "design_total": len(direct_requirements),

        "test_covered": test_covered,
        "test_total": len(direct_requirements),

        "fully_covered": fully_covered,
        "matrix_total": len(matrix),

        "provision_covered": provision_covered
    }


def generate_quality_report(docs_dir="docs"):
    """Формирует отчёт о качестве документации."""

    docs_dir = Path(docs_dir)

    # Загружаем правила и запускаем валидатор
    rules = load_rules()
    errors = validate_documents(docs_dir)

    required_files = rules["required_files"]

    available_files = sum(
        (docs_dir / name).is_file()
        for name in required_files
    )

    lines = [
        "# Отчёт о качестве документации",
        "",
        "Отчёт сформирован автоматически "
        "на основе исходных документов.",
        "",
        "## Общий результат",
        ""
    ]

    if errors:
        lines.append(
            f"❌ Обнаружено нарушений: {len(errors)}"
        )
    else:
        lines.append(
            "✅ Формальных нарушений не обнаружено."
        )

    lines.extend([
        "",
        f"Обязательных документов: "
        f"{available_files} из {len(required_files)}"
    ])

    # Проверяем наличие исходных документов
    if all(
        (docs_dir / name).is_file()
        for name in ("tz.md", "pz.md", "pmi.md")
    ):

        requirements = parse_document(
            docs_dir / "tz.md"
        )

        components = parse_document(
            docs_dir / "pz.md"
        )

        tests = parse_document(
            docs_dir / "pmi.md"
        )

        exceptions = parse_design_exceptions(
            docs_dir / "pz.md"
        )

        matrix = build_matrix(
            requirements,
            components,
            tests,
            design_exceptions=exceptions
        )

        provision_matrix = build_provision_matrix(
            docs_dir / "tz.md",
            tests
        )

        metrics = calculate_metrics(
            requirements,
            components,
            tests,
            exceptions,
            matrix,
            provision_matrix,
            errors
        )

        lines.extend([
            "",
            "## Общая статистика",
            "",
            "| Показатель | Значение |",
            "|---|---:|",
            f"| Всего требований | "
            f"{metrics['requirements_total']} |",
            f"| Бизнес-требования | "
            f"{metrics['business_requirements']} |",
            f"| Функциональные требования | "
            f"{metrics['functional_requirements']} |",
            f"| Нефункциональные требования | "
            f"{metrics['nonfunctional_requirements']} |",
            f"| Ограничения | "
            f"{metrics['restrictions']} |",
            f"| Проектные решения | "
            f"{metrics['components_total']} |",
            f"| Обоснования неприменимости | "
            f"{metrics['exceptions_total']} |",
            f"| Проверки ПМИ | "
            f"{metrics['tests_total']} |",
            f"| Положения ТЗ | "
            f"{metrics['provisions_total']} |",
            f"| Ошибки валидации | "
            f"{metrics['errors_total']} |",
            "",
            "## Показатели полноты трассировки",
            "",
            "| Показатель | Покрыто | Всего | Процент |",
            "|---|---:|---:|---:|"
        ])

        coverage = [
            (
                "Связи ФТ и НФТ с БТ",
                metrics["business_covered"],
                metrics["business_total"]
            ),
            (
                "Покрытие требований в ПЗ",
                metrics["design_covered"],
                metrics["design_total"]
            ),
            (
                "Покрытие требований в ПМИ",
                metrics["test_covered"],
                metrics["test_total"]
            ),
            (
                "Трассировка положений ТЗ",
                metrics["provision_covered"],
                metrics["provisions_total"]
            ),
            (
                "Общая полнота трассировки",
                metrics["fully_covered"],
                metrics["matrix_total"]
            )
        ]

        for title, covered, total in coverage:

            percentage = calculate_percentage(
                covered,
                total
            )

            percentage_text = (
                f"{percentage:.2f}%"
                if percentage is not None
                else "Н/Д"
            )

            lines.append(
                f"| {title} | {covered} | "
                f"{total} | {percentage_text} |"
            )

    else:
        lines.extend([
            "",
            "Расчёт полноты трассировки невозможен: "
            "комплект документов неполный."
        ])

    # Формирование списка нарушений
    lines.extend([
        "",
        "## Обнаруженные нарушения",
        ""
    ])

    if not errors:
        lines.append(
            "✅ Нарушений не обнаружено."
        )

    else:
        lines.extend([
            "| Документ | Строка | Код | Описание |",
            "|---|---:|---|---|"
        ])

        for error in errors:

            line = (
                error["line"]
                if error["line"] is not None
                else "—"
            )

            message = (
                error["message"]
                .replace("|", r"\|")
                .replace("\n", " ")
            )

            lines.append(
                f"| {error['file']} "
                f"| {line} "
                f"| {error['code']} "
                f"| {message} |"
            )

    lines.extend([
        "",
        "## Ограничения автоматической проверки",
        "",
        "Отчёт отражает формальную полноту "
        "и согласованность документации.",
        "",
        "Смысловая корректность требований, "
        "проектных решений и методов испытаний "
        "подлежит экспертной оценке.",
        "",
        "Наличие предусмотренной проверки "
        "не означает фактического прохождения "
        "испытаний программного комплекса."
    ])

    return "\n".join(lines)


# Самостоятельный запуск модуля
if __name__ == "__main__":

    report = generate_quality_report("docs")

    print(report)