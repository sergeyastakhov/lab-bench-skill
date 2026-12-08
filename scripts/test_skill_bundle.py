"""Раскладка навыка: корень репозитория должен быть корнем навыка.

Проверяется то, что ломается при переносе и клонировании: `SKILL.md` в корне, годный frontmatter
(в том числе разбираемый как YAML — двоеточие с пробелом в описании ломает показ на GitHub),
существование справочников, на которые ссылается навык, установочная команда в README и отсутствие
упоминаний посторонних платформ.
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

try:  # PyYAML есть не всегда: в CI он ставится отдельно, локально приходит с Home Assistant
    import yaml
except ImportError:  # pragma: no cover - зависит от окружения, а не от кода навыка
    yaml = None  # type: ignore[assignment]

BUNDLE = Path(__file__).resolve().parents[1]
SKILL = BUNDLE / "SKILL.md"
README = BUNDLE / "README.md"
NAME_PATTERN = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
REFERENCE_PATTERN = re.compile(r"`((?:references|docs|config|scripts)/[\w./-]+)`")
IMAGE_PATTERN = re.compile(r"!\[[^\]]*\]\(([^)]+)\)")
REPO_URL = "https://github.com/sergeyastakhov/lab-bench-skill.git"
UNRELATED_PLATFORM = re.compile(r"(?i)home\s*assistant|homeassistant|\bhass\b")


def frontmatter_lines(text: str) -> list[str]:
    """Строки между первым и вторым `---`; пустой список, если заголовка нет."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return []
    end = next(
        (
            index
            for index, line in enumerate(lines[1:], start=1)
            if line.strip() == "---"
        ),
        None,
    )
    return [] if end is None else lines[1:end]


def frontmatter_problems(text: str) -> list[str]:
    """Чем заголовок плох как YAML; пустой список — годен.

    Отдельная функция, чтобы правило проверялось на заведомо битом образце: наивный разбор по
    первому `:` пропускает двоеточие с пробелом в значении, а на нём падает показ на GitHub.
    """
    lines = frontmatter_lines(text)
    if not lines:
        return ["нет заголовка между ---"]
    problems: list[str] = []
    for line in lines:
        key, separator, value = line.partition(":")
        if not separator or not key.strip():
            problems.append(f"не поле заголовка: {line!r}")
            continue
        value = value.strip()
        quoted = len(value) >= 2 and value[0] in {"'", '"'} and value[-1] == value[0]
        if quoted:
            continue
        if ": " in value:
            problems.append(f"двоеточие с пробелом в значении: {line!r}")
        if " #" in value:
            problems.append(f"решётка с пробелом начинает комментарий: {line!r}")
    if yaml is not None:
        try:
            parsed = yaml.safe_load("\n".join(lines))
        except yaml.YAMLError as error:
            problems.append(f"YAML не разбирается: {error}")
        else:
            if not isinstance(parsed, dict):
                problems.append("заголовок не отображение ключ-значение")
    return problems


def frontmatter(text: str) -> dict[str, str]:
    """Поля frontmatter. Настоящий YAML, если он есть, иначе построчный разбор полей."""
    block = "\n".join(frontmatter_lines(text))
    if not block:
        return {}
    if yaml is not None:
        parsed = yaml.safe_load(block)
        if not isinstance(parsed, dict):
            return {}
        return {
            str(key): value for key, value in parsed.items() if isinstance(value, str)
        }
    fields: dict[str, str] = {}
    for line in block.splitlines():
        key, separator, value = line.partition(":")
        if separator:
            fields[key.strip()] = value.strip()
    return fields


class BundleTests(unittest.TestCase):
    def test_the_skill_file_is_at_the_repository_root(self) -> None:
        """Иначе `git clone` в `.agents/skills/<имя>` не даёт навыка."""
        self.assertTrue(SKILL.is_file(), f"нет {SKILL}")

    def test_the_frontmatter_is_valid_yaml(self) -> None:
        """Двоеточие с пробелом в значении ломает разбор заголовка на GitHub и в каталоге."""
        self.assertEqual(frontmatter_problems(SKILL.read_text(encoding="utf-8")), [])

    def test_the_frontmatter_check_catches_a_broken_line(self) -> None:
        """Сама проверка должна ловить тот случай, из-за которого её и добавили."""
        broken = "---\nname: lab-bench\ndescription: стенд: управление\n---\n\n# Тело\n"
        quoted = (
            '---\nname: lab-bench\ndescription: "стенд: управление"\n---\n\n# Тело\n'
        )

        self.assertTrue(frontmatter_problems(broken))
        self.assertEqual(frontmatter_problems(quoted), [])

    def test_the_frontmatter_names_a_catalog_skill(self) -> None:
        """Имя адресует навык, описание показывается в каталоге без загрузки тела."""
        fields = frontmatter(SKILL.read_text(encoding="utf-8"))

        self.assertRegex(fields.get("name", ""), NAME_PATTERN)
        self.assertTrue(fields.get("description", ""))
        self.assertLessEqual(
            len(fields["description"]), 500, "описание обрежется в каталоге"
        )

    def test_the_skill_file_is_plain_utf8(self) -> None:
        """BOM ломает разбор frontmatter; окончания строк задаёт checkout, их не проверяем."""
        raw = SKILL.read_bytes()

        self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), "BOM в SKILL.md")
        raw.decode("utf-8")

    def test_the_repository_files_are_present(self) -> None:
        """Без них клон выглядит рабочим, но навык неполон."""
        for relative in (
            "README.md",
            "LICENSE",
            "requirements.txt",
            "config/instruments.json",
            "config/README.md",
            "docs/README.md",
        ):
            self.assertTrue((BUNDLE / relative).is_file(), f"нет {relative}")

    def test_every_referenced_resource_exists(self) -> None:
        """Ссылка на несуществующий справочник обнаруживается только в работе."""
        text = SKILL.read_text(encoding="utf-8")
        mentioned = sorted(set(REFERENCE_PATTERN.findall(text)))

        self.assertTrue(mentioned, "в SKILL.md нет ссылок на справочники")
        missing = [path for path in mentioned if not (BUNDLE / path).exists()]
        self.assertEqual(
            missing, [], f"SKILL.md ссылается на отсутствующие файлы: {missing}"
        )

    def test_the_texts_are_plain_utf8_without_control_characters(self) -> None:
        """Обратная кавычка в PowerShell превращает `b` в backspace: байт не виден, текст ломается."""
        suffixes = {".md", ".json", ".py", ".yml", ".yaml", ".txt"}
        for path in BUNDLE.rglob("*"):
            if (
                ".git" in path.parts
                or not path.is_file()
                or path.suffix not in suffixes
            ):
                continue
            with self.subTest(path=str(path.relative_to(BUNDLE))):
                data = path.read_bytes()
                self.assertFalse(data.startswith(b"\xef\xbb\xbf"), "BOM")
                data.decode("utf-8")
                stray = [
                    byte
                    for byte in data
                    if byte < 0x20 and byte not in (0x09, 0x0A, 0x0D)
                ]
                self.assertEqual(stray, [], f"управляющие байты: {stray}")

    def test_the_readme_shows_the_link_install(self) -> None:
        """Подключение по ссылке — единственный способ установки, он должен быть в README."""
        text = README.read_text(encoding="utf-8")

        self.assertIn(REPO_URL, text)
        self.assertIn(".agents/skills/lab-bench", text)

    def test_the_texts_name_no_unrelated_platform(self) -> None:
        """Навык универсален: чужие экосистемы в его текстах не упоминаются."""
        offenders = [
            str(path.relative_to(BUNDLE))
            for path in sorted(BUNDLE.rglob("*.md"))
            if UNRELATED_PLATFORM.search(path.read_text(encoding="utf-8"))
        ]

        self.assertEqual(
            offenders, [], f"упоминания посторонней платформы: {offenders}"
        )

    def test_every_documented_image_exists(self) -> None:
        """Битую картинку в любом документе видит каждый читатель."""
        documents = [
            path
            for path in BUNDLE.rglob("*.md")
            if ".git" not in path.parts and path.is_file()
        ]
        missing = [
            f"{document.relative_to(BUNDLE)} -> {target}"
            for document in documents
            for target in IMAGE_PATTERN.findall(document.read_text(encoding="utf-8"))
            # Shields и прочие внешние картинки живут в интернете, не в репозитории.
            if not target.startswith(("http://", "https://"))
            and not (document.parent / target).resolve().is_file()
        ]

        self.assertEqual(missing, [], f"битые ссылки на картинки: {missing}")

    def test_the_standards_reference_has_the_resistor_photo(self) -> None:
        """Семейство RJ711 описано вместе с иллюстрацией, иначе её не найти."""
        standards = BUNDLE / "references" / "standards.md"
        text = standards.read_text(encoding="utf-8")

        self.assertIn("RJ711", text)
        self.assertIn("docs/instruments/rj711.png", text)
        self.assertIn("0,25 Вт", text)


if __name__ == "__main__":
    unittest.main()
