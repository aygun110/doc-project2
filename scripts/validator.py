import re
import yaml

from pathlib import Path

from scripts.parser import (
    parse_document,
    parse_design_exceptions,
    ID_PATTERN
)

from scripts.traceability import (
    build_matrix,
    build_provision_matrix
)


# Путь к конфигурации
RULES_PATH = (
    Path(__file__).resolve().parent.parent
    / "validation_rules.yml"
)


def load_rules():
    """Загружает правила проверки из YAML."""

    with RULES_PATH.open(encoding="utf-8") as file:
        return yaml.safe_load(file)


def issue(code, file, message, line=None):
    """Формирует структурированное описание ошибки."""

    return {
        "code": code,
        "file": file,
        "line": line,
        "message": message
    }


def normalize(value):
    """Нормализует текст для сравнения."""

    return " ".join(
        value.lower().replace("ё", "е").split()
    )


def check_files(docs_dir, rules):
    """Проверяет наличие обязательных документов."""

    return [
        issue(
            "MISSING_FILE",
            name,
            "Обязательный файл отсутствует"
        )
        for name in rules["required_files"]
        if not (docs_dir / name).is_file()
    ]


def check_structure(path, document_rules):
    """Проверяет разделы и подразделы документа."""

    errors = []

    text = path.read_text(encoding="utf-8-sig")

    headings = re.findall(
        r"^(#{2,3})[ \t]+"
        r"(\d+(?:\.\d+)*)\.?[ \t]+(.+)$",
        text,
        re.MULTILINE
    )

    groups = [
        ("required_sections", "##", "MISSING_SECTION"),
        ("required_subsections", "###", "MISSING_SUBSECTION")
    ]

    for rule_name, level, code in groups:

        required = document_rules.get(rule_name, {})

        for number, title in required.items():

            found = any(
                heading_level == level
                and heading_number == str(number)
                and normalize(heading_title) == normalize(title)
                for heading_level, heading_number, heading_title
                in headings
            )

            if not found:
                errors.append(issue(
                    code,
                    path.name,
                    f"Отсутствует обязательный раздел {number}. {title}"
                ))

    return errors


def check_unique_ids(elements, file_name):
    """Проверяет уникальность объявлений идентификаторов."""

    errors = []
    seen = {}

    for element in elements:

        element_id = element["id"]
        line = element["line"]

        if element_id in seen:
            errors.append(issue(
                "DUPLICATE_ID",
                file_name,
                f"{element_id} уже объявлен в строке "
                f"{seen[element_id]}",
                line
            ))
        else:
            seen[element_id] = line

    return errors


def check_tz(path, requirements):
    """Проверяет объявления и связи требований ТЗ."""

    errors = []

    text = path.read_text(encoding="utf-8-sig")

    business_ids = {
        req["id"]
        for req in requirements
        if req["type"] == "БТ"
    }

    parsed_lines = {
        req["line"]
        for req in requirements
    }

    for number, line in enumerate(
        text.splitlines(), start=1
    ):

        match = re.match(
            r"^(3\.1\.\d+|4(?:\.\d+){2,})\.[ \t]+(.+)$",
            line
        )

        if not match:
            continue

        section, body = match.groups()

        declaration = re.match(
            r"^\*\*([^*]+)\*\*(.*)$",
            body
        )

        if not declaration:
            errors.append(issue(
                "INVALID_ID",
                path.name,
                f"В пункте {section} отсутствует идентификатор",
                number
            ))
            continue

        req_id, tail = declaration.groups()

        if not re.fullmatch(ID_PATTERN, req_id):
            errors.append(issue(
                "INVALID_ID",
                path.name,
                f"Некорректный идентификатор: {req_id}",
                number
            ))
            continue

        if number not in parsed_lines:
            errors.append(issue(
                "INVALID_DECLARATION",
                path.name,
                f"Не распознано объявление {req_id}",
                number
            ))

        # Проверяем связи ФТ и НФТ с БТ
        if req_id.startswith(("ФТ-", "НФТ-")):

            links = re.match(
                r"^\s*\(([^()]*)\)",
                tail
            )

            if not links or not links.group(1).strip():
                errors.append(issue(
                    "MISSING_BT",
                    path.name,
                    f"{req_id}: нет связи с БТ",
                    number
                ))
                continue

            for parent in links.group(1).split(","):

                parent = parent.strip()

                if not re.fullmatch(r"БТ-\d+", parent):
                    errors.append(issue(
                        "INVALID_BT",
                        path.name,
                        f"{req_id}: некорректная ссылка {parent!r}",
                        number
                    ))

                elif parent not in business_ids:
                    errors.append(issue(
                        "UNKNOWN_BT",
                        path.name,
                        f"{req_id}: несуществующее БТ {parent}",
                        number
                    ))

    return errors


def check_references(elements, requirement_ids):
    """Проверяет ссылки на требования в ПЗ и ПМИ."""

    errors = []

    for element in elements:

        for req_id in element["requirements"]:

            if req_id not in requirement_ids:
                errors.append(issue(
                    "UNKNOWN_REQUIREMENT",
                    element["file"],
                    f"{element['id']}: ссылка на "
                    f"несуществующее требование {req_id}",
                    element["line"]
                ))

        if (
            not element["requirements"]
            and not element.get("provisions", [])
        ):
            errors.append(issue(
                "MISSING_REFERENCE",
                element["file"],
                f"{element['id']}: отсутствуют связи с ТЗ",
                element["line"]
            ))

    return errors


def check_coverage(matrix):
    """Проверяет полноту трассировки требований."""

    errors = []

    for row in matrix:

        req_id = row["requirement"]
        kind = row["type"]

        # Бизнес-требования
        if kind == "БТ":

            if not row["derived"]:
                errors.append(issue(
                    "MISSING_DERIVED",
                    "tz.md",
                    f"{req_id}: нет связанных ФТ и НФТ"
                ))

            continue

        # Функциональные и нефункциональные требования
        if kind in ("ФТ", "НФТ"):

            if not row["components"]:
                errors.append(issue(
                    "MISSING_DESIGN",
                    "pz.md",
                    f"{req_id}: отсутствует проектное решение"
                ))

        # Ограничения
        elif kind == "ОГР":

            if not row["components"] and not row["justification"]:
                errors.append(issue(
                    "MISSING_DESIGN_OR_JUSTIFICATION",
                    "pz.md",
                    f"{req_id}: отсутствует проектное решение "
                    "или обоснование неприменимости"
                ))

        # Наличие проверки в ПМИ
        if not row["tests"]:
            errors.append(issue(
                "MISSING_TEST",
                "pmi.md",
                f"{req_id}: отсутствует предусмотренная проверка"
            ))

    return errors


def check_provisions(tz_path, tests):
    """Проверяет трассировку положений ТЗ."""

    errors = []

    rows = build_provision_matrix(tz_path, tests)

    # Проверяем существование пунктов ТЗ
    text = Path(tz_path).read_text(encoding="utf-8-sig")

    existing_numbers = set(re.findall(
        r"^(?:#{1,6}[ \t]+)?"
        r"(\d+(?:\.\d+)+)\.?[ \t]+",
        text,
        re.MULTILINE
    ))

    for test in tests:

        for number in test.get("provisions", []):

            if number not in existing_numbers:
                errors.append(issue(
                    "UNKNOWN_PROVISION",
                    "pmi.md",
                    f"{test['id']}: несуществующий пункт ТЗ {number}",
                    test["line"]
                ))

    for row in rows:

        if not row["tests"]:
            errors.append(issue(
                "MISSING_PROVISION_TEST",
                "pmi.md",
                f"Пункт ТЗ {row['section']}: отсутствует проверка"
            ))

    return errors

def check_identifier_list(
    value, pattern, file_name, line_number
):
    """Проверяет полный формат каждого идентификатора."""

    errors = []

    value = value.strip().removesuffix(".")

    if not value:
        return errors

    for token in value.split(","):

        token = token.strip()

        if not re.fullmatch(pattern, token):

            errors.append(issue(
                "INVALID_REFERENCE",
                file_name,
                f"Некорректный идентификатор: {token!r}",
                line_number
            ))

    return errors


def check_raw_markup(path, elements):
    """Выявляет объявления и ссылки, пропущенные парсером."""

    errors = []

    text = path.read_text(encoding="utf-8-sig")

    parsed_lines = {
        element["line"] for element in elements
    }

    labels = {
        "Связи с требованиями": ID_PATTERN,
        "Проверяемые требования": ID_PATTERN,
        "Проверяемые положения ТЗ": r"\d+(?:\.\d+)+"
    }

    for number, line in enumerate(
        text.splitlines(), start=1
    ):

        line = line.strip()

        # Проверяем объявления проектных решений
        if path.name == "pz.md":

            if re.match(
                r"^\*\*(?:ПР|PR|PР|ПR)",
                line
            ):

                if number not in parsed_lines:
                    errors.append(issue(
                        "INVALID_DECLARATION",
                        path.name,
                        f"Некорректное объявление ПР: {line}",
                        number
                    ))

        # Проверяем объявления испытаний
        if path.name == "pmi.md":

            if re.match(
                r"^\*\*(?:6\.\d+\.\d+\.?\s+|ИСП|ISP)",
                line
            ):

                if number not in parsed_lines:
                    errors.append(issue(
                        "INVALID_DECLARATION",
                        path.name,
                        f"Некорректное объявление ИСП: {line}",
                        number
                    ))

        # Проверяем исходные строки ссылок
        for label, pattern in labels.items():

            match = re.match(
                rf"^\*\*{re.escape(label)}:\*\*[ \t]*(.*)$",
                line
            )

            if match:

                errors.extend(
                    check_identifier_list(
                        match.group(1),
                        pattern,
                        path.name,
                        number
                    )
                )

    return errors

def check_design_exceptions(
    path, requirements, components
):
    """Проверяет перечень и таблицу обоснований."""

    errors = []

    text = path.read_text(encoding="utf-8-sig")

    restriction_ids = {
        req["id"]
        for req in requirements
        if req["type"] == "ОГР"
    }

    declared = set()
    justified = set()

    marker_count = 0
    in_table = False

    for number, line in enumerate(
        text.splitlines(), start=1
    ):

        line = line.strip()

        marker = re.match(
            r"^\*\*Связь с проектными решениями "
            r"неприменима:\*\*[ \t]*(.*)$",
            line
        )

        if marker:

            marker_count += 1

            errors.extend(
                check_identifier_list(
                    marker.group(1),
                    r"ОГР-\d+",
                    path.name,
                    number
                )
            )

            tokens = (
                marker.group(1)
                .strip()
                .removesuffix(".")
                .split(",")
            )

            for token in tokens:

                req_id = token.strip()

                if not re.fullmatch(r"ОГР-\d+", req_id):
                    continue

                if req_id in declared:
                    errors.append(issue(
                        "DUPLICATE_EXCEPTION",
                        path.name,
                        f"Повторное указание {req_id}",
                        number
                    ))

                declared.add(req_id)

        # Начало таблицы обоснований
        if (
            line.startswith("|")
            and "Обоснование неприменимости" in line
        ):
            in_table = True
            continue

        if in_table and not line.startswith("|"):
            in_table = False

        if not in_table:
            continue

        # Пропускаем строку-разделитель таблицы
        if re.fullmatch(r"[\s|:\-]+", line):
            continue

        cells = line.strip("|").split("|", 1)

        if len(cells) != 2:

            errors.append(issue(
                "INVALID_JUSTIFICATION",
                path.name,
                "Некорректная строка таблицы обоснований",
                number
            ))

            continue

        req_id, reason = [
            cell.strip() for cell in cells
        ]

        if not re.fullmatch(r"ОГР-\d+", req_id):

            errors.append(issue(
                "INVALID_REFERENCE",
                path.name,
                f"Некорректный идентификатор: {req_id}",
                number
            ))

            continue

        if req_id in justified:

            errors.append(issue(
                "DUPLICATE_EXCEPTION",
                path.name,
                f"Повторное обоснование для {req_id}",
                number
            ))

        if not reason or reason in ("—", "-", "–"):

            errors.append(issue(
                "EMPTY_JUSTIFICATION",
                path.name,
                f"{req_id}: отсутствует текст обоснования",
                number
            ))

        justified.add(req_id)

    if marker_count > 1:

        errors.append(issue(
            "DUPLICATE_EXCEPTION",
            path.name,
            "Перечень неприменимых связей объявлен повторно"
        ))

    # Проверяем существование ограничений в ТЗ
    for req_id in sorted(declared | justified):

        if req_id not in restriction_ids:

            errors.append(issue(
                "UNKNOWN_REQUIREMENT",
                path.name,
                f"Несуществующее ограничение {req_id}"
            ))

    # Ограничение указано, но обоснование отсутствует
    for req_id in sorted(declared - justified):

        errors.append(issue(
            "MISSING_JUSTIFICATION",
            path.name,
            f"{req_id}: отсутствует строка обоснования"
        ))

    # Обоснование есть, но ограничение не объявлено
    for req_id in sorted(justified - declared):

        errors.append(issue(
            "UNDECLARED_EXCEPTION",
            path.name,
            f"{req_id}: не указан в перечне "
            "неприменимых связей"
        ))

    # Проверяем противоречивые связи
    design_ids = {
        req_id
        for component in components
        for req_id in component["requirements"]
    }

    for req_id in sorted(declared & design_ids):

        errors.append(issue(
            "CONFLICTING_EXCEPTION",
            path.name,
            f"{req_id}: одновременно связано с ПР "
            "и объявлено неприменимым"
        ))

    return errors


def validate_documents(docs_dir="docs"):
    """Запускает комплексную проверку документации."""

    docs_dir = Path(docs_dir)
    rules = load_rules()

    errors = check_files(docs_dir, rules)

    # Проверка структуры всех доступных документов
    for name, document_rules in rules["documents"].items():

        path = docs_dir / name

        if path.is_file():
            errors.extend(
                check_structure(path, document_rules)
            )

    # Междокументная проверка требует наличия трёх файлов
    if not all(
        (docs_dir / name).is_file()
        for name in ("tz.md", "pz.md", "pmi.md")
    ):
        return errors

    # Извлечение данных
    requirements = parse_document(docs_dir / "tz.md")
    components = parse_document(docs_dir / "pz.md")
    tests = parse_document(docs_dir / "pmi.md")

    exceptions = parse_design_exceptions(
        docs_dir / "pz.md"
    )

    # Проверяем, что парсер нашёл элементы
    for elements, name in [
        (requirements, "tz.md"),
        (components, "pz.md"),
        (tests, "pmi.md")
    ]:

        if not elements:
            errors.append(issue(
                "NO_ELEMENTS",
                name,
                "Не найдено ни одного объявления"
            ))

        errors.extend(check_unique_ids(elements, name))

    # Проверка ТЗ
    errors.extend(
        check_tz(docs_dir / "tz.md", requirements)

    )

    # Дополнительная проверка исходной разметки
    errors.extend(
        check_raw_markup(
            docs_dir / "pz.md",
            components
        )
    )

    errors.extend(
        check_raw_markup(
            docs_dir / "pmi.md",
            tests
        )
    )

    errors.extend(
        check_design_exceptions(
            docs_dir / "pz.md",
            requirements,
            components
        )
    )

    requirement_ids = {
        req["id"] for req in requirements
    }

    # Проверка ссылок ПЗ и ПМИ
    errors.extend(
        check_references(components, requirement_ids)
    )

    errors.extend(
        check_references(tests, requirement_ids)
    )



    # Проверка покрытия требований
    matrix = build_matrix(
        requirements,
        components,
        tests,
        design_exceptions=exceptions
    )

    errors.extend(check_coverage(matrix))

    # Проверка положений ТЗ
    errors.extend(
        check_provisions(docs_dir / "tz.md", tests)
    )

    return errors


# Самостоятельный запуск модуля
if __name__ == "__main__":

    print("\n--- Проверка документации ---\n")

    errors = validate_documents()

    print("[INFO] Правила загружены из validation_rules.yml")
    print("[INFO] Проверены ТЗ, ПЗ и ПМИ")

    if not errors:
        print("[OK] Формальных нарушений не обнаружено")

    for error in errors:

        location = error["file"]

        if error["line"] is not None:
            location += f":{error['line']}"

        print(
            f"[ERROR] {location} "
            f"[{error['code']}] "
            f"{error['message']}"
        )

    print(f"\nВсего ошибок: {len(errors)}")

    raise SystemExit(1 if errors else 0)