import logging

from pathlib import Path
from mkdocs.structure.files import File

from scripts.parser import (
    parse_document,
    parse_design_exceptions
)

from scripts.traceability import (
    build_matrix,
    generate_markdown,
    build_provision_matrix,
    generate_provision_markdown
)

from scripts.validator import validate_documents

from scripts.quality_report import generate_quality_report


logger = logging.getLogger("mkdocs")


def on_pre_build(config):
    """Автоматическая проверка перед сборкой сайта."""

    docs_dir = Path(config["docs_dir"])

    print("\n--- Проверка документации ---\n")

    errors = validate_documents(docs_dir)

    if not errors:
        print("[OK] Формальных нарушений не обнаружено")

    else:
        for error in errors:

            location = error["file"]

            if error["line"] is not None:
                location += f":{error['line']}"

            print(
                f"[ERROR] {location} "
                f"[{error['code']}] "
                f"{error['message']}"
            )

        logger.warning(
            f"Обнаружено нарушений документации: {len(errors)}"
        )

    print(f"\nВсего ошибок: {len(errors)}")
    print("--- Проверка завершена ---\n")


def on_files(files, config):
    """Создает дополнительные страницы документации."""

    docs_dir = Path(config["docs_dir"])

    # Проверяем наличие исходных документов
    complete = all(
        (docs_dir / name).is_file()
        for name in ("tz.md", "pz.md", "pmi.md")
    )

    # Формирование матриц трассировки
    if complete:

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

        markdown = (
            generate_markdown(matrix)
            + "\n\n"
            + generate_provision_markdown(provision_matrix)
        )

        print("\n[OK] Матрицы трассировки сформированы")
        print(f"[INFO] Требований: {len(requirements)}")
        print(f"[INFO] Проектных решений: {len(components)}")
        print(f"[INFO] Обоснований: {len(exceptions)}")
        print(f"[INFO] Проверок ПМИ: {len(tests)}")
        print(f"[INFO] Положений ТЗ: {len(provision_matrix)}")

    else:
        markdown = (
            "# Матрица трассировки\n\n"
            "Формирование матрицы невозможно: "
            "комплект исходных документов неполный."
        )

    # Добавляем страницу матрицы
    traceability_file = File.generated(
        config,
        "traceability.md",
        content=markdown
    )

    files.append(traceability_file)

    # Формируем отчет о качестве
    report = generate_quality_report(docs_dir)

    quality_file = File.generated(
        config,
        "quality-report.md",
        content=report
    )

    files.append(quality_file)

    print("[OK] Отчёт о качестве документации сформирован")

    return files