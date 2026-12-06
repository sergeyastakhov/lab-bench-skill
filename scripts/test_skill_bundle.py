"""Раскладка навыка: корень репозитория должен быть корнем навыка.

Проверяется то, что ломается при переносе и клонировании: `SKILL.md` в корне, разбираемый
frontmatter с годным именем, существование справочников, на которые ссылается навык, установочная
команда в README и отсутствие упоминаний посторонних платформ.
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

BUNDLE = Path(__file__).resolve().parents[1]
SKILL = BUNDLE / "SKILL.md"
README = BUNDLE / "README.md"
NAME_PATTERN = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
REFERENCE_PATTERN = re.compile(r"`((?:references|docs|config|scripts)/[\w./-]+)`")
IMAGE_PATTERN = re.compile(r"!\[[^\]]*\]\(([^)]+)\)")
REPO_URL = "https://github.com/sergeyastakhov/lab-bench-skill.git"
UNRELATED_PLATFORM = re.compile(r"(?i)home\s*assistant|homeassistant|\bhass\b")


def frontmatter(text: str) -> dict[str, str]:
    """Поля frontmatter между первыми двумя строками `---`."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}
    fields: dict[str, str] = {}
    for line in lines[1:]:
        if line.strip() == "---":
            return fields
        key, separator, value = line.partition(":")
        if separator:
            fields[key.strip()] = value.strip()
    return {}


class BundleTests(unittest.TestCase):
    def test_the_skill_file_is_at_the_repository_root(self) -> None:
        """Иначе `git clone` в `.agents/skills/<имя>` не даёт навыка."""
        self.assertTrue(SKILL.is_file(), f"нет {SKILL}")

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
        """Битую картинку в README или docs/README видит каждый читатель."""
        missing = [
            f"{document.relative_to(BUNDLE)} -> {target}"
            for document in (README, BUNDLE / "docs" / "README.md")
            for target in IMAGE_PATTERN.findall(document.read_text(encoding="utf-8"))
            # Shields и прочие внешние картинки живут в интернете, не в репозитории.
            if not target.startswith(("http://", "https://"))
            and not (document.parent / target).resolve().is_file()
        ]

        self.assertEqual(missing, [], f"битые ссылки на картинки: {missing}")


if __name__ == "__main__":
    unittest.main()
