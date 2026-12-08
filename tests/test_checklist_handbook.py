from __future__ import annotations

import hashlib
import json
from html.parser import HTMLParser
from pathlib import Path

from doc_forge.checklist_handbook import build_checklist_handbook


class HandbookParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.tasks: list[dict[str, str | None]] = []
        self.rows: list[dict[str, str | None]] = []
        self.images: list[dict[str, str | None]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = dict(attrs)
        if tag == "input" and values.get("class") == "task-checkbox":
            self.tasks.append(values)
        if tag == "li" and values.get("data-task-row"):
            self.rows.append(values)
        if tag == "img":
            self.images.append(values)


def test_nested_tasks_update_parent_chapter_and_code_is_not_a_task(tmp_path: Path) -> None:
    source = tmp_path / "guide.md"
    source.write_text(
        "# Guide\n\n## Setup\n\n- [ ] Parent task\n  - [x] Nested task\n\n"
        "### Details\n\n- [ ] Detail task\n\n## Finish\n\n- [x] Final task\n\n"
        "```markdown\n- [ ] Example inside code\n```\n",
        encoding="utf-8",
    )
    original = hashlib.sha256(source.read_bytes()).digest()

    page = build_checklist_handbook(source, tmp_path / "output").read_text(encoding="utf-8")
    parsed = HandbookParser()
    parsed.feed(page)

    assert len(parsed.tasks) == 4
    assert len(parsed.rows) == 4
    memberships = [json.loads(task["data-section-ids"] or "[]") for task in parsed.tasks]
    assert memberships[0] == ["guide", "setup"]
    assert memberships[2] == ["guide", "setup", "details"]
    assert 'data-section-progress="guide"' in page
    assert 'data-section-progress="setup"' in page
    assert "Example inside code" in page
    assert hashlib.sha256(source.read_bytes()).digest() == original


def test_relative_local_image_above_source_directory_is_copied(tmp_path: Path) -> None:
    (tmp_path / "images").mkdir()
    image = tmp_path / "images" / "map.svg"
    image.write_text('<svg xmlns="http://www.w3.org/2000/svg"/>', encoding="utf-8")
    docs = tmp_path / "docs"
    docs.mkdir()
    source = docs / "guide.md"
    source.write_text("# Guide\n\n- [ ] Review the map\n\n![Map](../images/map.svg)\n", encoding="utf-8")

    output = tmp_path / "output"
    page = build_checklist_handbook(source, output).read_text(encoding="utf-8")
    parsed = HandbookParser()
    parsed.feed(page)

    assert len(parsed.images) == 1
    asset_path = output / (parsed.images[0]["src"] or "")
    assert asset_path.is_file()
    assert asset_path.read_bytes() == image.read_bytes()
