import re
from pathlib import Path
from collections import Counter


# Форматы идентификаторов требований
ID_PATTERN = (
    r"(?:БТ-\d+|ФТ-\d+\.\d+|НФТ-\d{2}|ОГР-\d+)"
)

def parse_identifiers(value, pattern=ID_PATTERN):
    """Извлекает только идентификаторы корректного формата."""

    value = value.strip().removesuffix(".")

    return [
        token.strip()
        for token in value.split(",")
        if re.fullmatch(pattern, token.strip())
    ]


def parse_tz(text, file_name):
    """Извлекает требования технического задания."""

    pattern = (
        r"^(\d+(?:\.\d+)+)\.[ \t]+"
        rf"\*\*({ID_PATTERN})\*\*[ \t]*"
        r"(?:\(([^\n()]*)\))?[ \t]*"
        r"[.:][ \t]*(.+)$"
    )

    elements = []

    for match in re.finditer(pattern, text, re.MULTILINE):

        section, element_id, links, description = match.groups()

        business_requirements = parse_identifiers(links or "")

        elements.append({
            "id": element_id,
            "title": description.strip(),
            "type": element_id.split("-")[0],
            "section": section,
            "business_requirements": business_requirements,
            "requirements": [],
            "file": file_name,
            "line": text.count("\n", 0, match.start()) + 1
        })

    return elements


def parse_pz(text, file_name):
    """Извлекает проектные решения из ПЗ."""

    pattern = (
        r"^\*\*(ПР-\d{2})[ \t]+"
        r"[—–-][ \t]+(.+?)\*\*[ \t]*$"
    )

    matches = list(
        re.finditer(pattern, text, re.MULTILINE)
    )

    elements = []

    for index, match in enumerate(matches):

        start = match.end()

        end = (
            matches[index + 1].start()
            if index + 1 < len(matches)
            else len(text)
        )

        body = text[start:end]

        # Ограничиваем область текущего решения
        body = re.split(
            r"^#{1,6}[ \t]+",
            body,
            maxsplit=1,
            flags=re.MULTILINE
        )[0]

        # Извлекаем ссылки на требования
        references = re.findall(
            r"^\*\*Связи с требованиями:\*\*[ \t]*(.*)$",
            body,
            re.MULTILINE
        )

        requirements = [
    req_id
    for reference in references
    for req_id in parse_identifiers(reference)
]

        elements.append({
            "id": match.group(1),
            "title": match.group(2).strip(),
            "requirements": requirements,
            "file": file_name,
            "line": text.count("\n", 0, match.start()) + 1
        })

    return elements


def parse_design_exceptions(file_path):
    """Извлекает обоснования неприменимости для ОГР."""

    text = Path(file_path).read_text(
        encoding="utf-8-sig"
    )

    exceptions = {}

    marker = re.search(
        r"^\*\*Связь с проектными решениями "
        r"неприменима:\*\*[ \t]*(.*)$",
        text,
        re.MULTILINE
    )

    if not marker:
        return exceptions

    declared = set(
    parse_identifiers(marker.group(1), r"ОГР-\d+")
)

    # Область таблицы с обоснованиями
    block = re.split(
        r"^#{1,6}[ \t]+",
        text[marker.end():],
        maxsplit=1,
        flags=re.MULTILINE
    )[0]

    pattern = (
        r"^\|[ \t]*(ОГР-\d+)[ \t]*\|"
        r"[ \t]*([^|\n]+?)[ \t]*\|[ \t]*$"
    )

    for match in re.finditer(
        pattern, block, re.MULTILINE
    ):

        req_id, reason = match.groups()

        if req_id in declared and reason.strip():
            exceptions[req_id] = reason.strip()

    return exceptions


def parse_pmi(text, file_name):
    """Извлекает испытания и проверки из ПМИ."""

    pattern = (
        r"^\*\*(\d+(?:\.\d+)+)\.[ \t]+"
        r"(ИСП-\d{2})[ \t]+"
        r"[—–-][ \t]+(.+?)\*\*[ \t]*$"
    )

    matches = list(
        re.finditer(pattern, text, re.MULTILINE)
    )

    elements = []

    for index, match in enumerate(matches):

        start = match.end()

        end = (
            matches[index + 1].start()
            if index + 1 < len(matches)
            else len(text)
        )

        body = text[start:end]

        # Ограничиваем область текущего испытания
        body = re.split(
            r"^#{1,6}[ \t]+",
            body,
            maxsplit=1,
            flags=re.MULTILINE
        )[0]

        # Извлекаем ссылки на требования ТЗ
        references = re.findall(
            r"^\*\*Проверяемые требования:\*\*[ \t]*(.*)$",
            body,
            re.MULTILINE
        )

        requirements = re.findall(
            rf"\b{ID_PATTERN}\b",
            " ".join(references)
        )

        # Извлекаем номера проверяемых пунктов ТЗ
        provision_references = re.findall(
            r"^\*\*Проверяемые положения ТЗ:\*\*[ \t]*(.*)$",
            body,
            re.MULTILINE
        )

        provisions = [
    number
    for reference in provision_references
    for number in parse_identifiers(
        reference,
        r"\d+(?:\.\d+)+"
    )
]

        # Формируем структурированные данные
        elements.append({
            "id": match.group(2),
            "title": match.group(3).strip(),
            "section": match.group(1),
            "requirements": requirements,
            "provisions": provisions,
            "file": file_name,
            "line": text.count(
                "\n", 0, match.start()
            ) + 1
        })

    return elements

def parse_document(file_path):
    """Определяет способ обработки документа."""

    path = Path(file_path)

    text = path.read_text(encoding="utf-8-sig")

    if path.name == "tz.md":
        return parse_tz(text, path.name)

    elif path.name == "pz.md":
        return parse_pz(text, path.name)

    elif path.name == "pmi.md":
        return parse_pmi(text, path.name)

    raise ValueError(
        f"Неизвестный тип документа: {path.name}"
    )


if __name__ == "__main__":

    # Анализ ТЗ
    requirements = parse_document("docs/tz.md")

    counts = Counter(
        req["type"] for req in requirements
    )

    print("\n--- Требования технического задания ---")

    print(f"Бизнес-требования: {counts['БТ']}")
    print(f"Функциональные требования: {counts['ФТ']}")
    print(f"Нефункциональные требования: {counts['НФТ']}")
    print(f"Ограничения: {counts['ОГР']}")

    print(f"Всего требований: {len(requirements)}")

    # Анализ ПЗ
    components = parse_document("docs/pz.md")

    print("\n--- Проектные решения ПЗ ---\n")

    for component in components:
        print(f"ID: {component['id']}")
        print(f"Название: {component['title']}")
        print(
            "Требования: "
            + ", ".join(component["requirements"])
        )
        print("-" * 60)

    print(f"\nВсего проектных решений: {len(components)}")

    # Анализ ПМИ
    tests = parse_document("docs/pmi.md")

    print("\n--- Испытания и проверки ПМИ ---\n")

    for test in tests:

        print(f"ID: {test['id']}")
        print(f"Название: {test['title']}")

        print(
            "Требования: "
            + (", ".join(test["requirements"]) or "—")
        )

        print(
            "Положения ТЗ: "
            + (", ".join(test["provisions"]) or "—")
        )

        print("-" * 60)

    print(f"\nВсего проверок ПМИ: {len(tests)}")

    # Анализ обоснований
    exceptions = parse_design_exceptions("docs/pz.md")

    print("\n--- Обоснования неприменимости ---\n")

    for req_id, reason in exceptions.items():
        print(f"{req_id}: {reason}")
        print("-" * 60)

    print(f"\nВсего обоснований: {len(exceptions)}")