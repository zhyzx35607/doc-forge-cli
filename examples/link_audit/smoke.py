"""在临时副本中验证链接审计和修复结果。"""

import json
import shutil
import subprocess
import tempfile
from pathlib import Path
from urllib.parse import unquote


def audit(documents: Path, expected_code: int, *args: str) -> str:
    result = subprocess.run(
        ["doc-forge", "link-audit", str(documents), *args],
        capture_output=True,
        encoding="utf-8",
    )
    assert result.returncode == expected_code, result.stdout + result.stderr
    return result.stdout.strip()


def main() -> None:
    with tempfile.TemporaryDirectory() as temp:
        documents = shutil.copytree(Path(__file__).with_name("documents"), Path(temp) / "documents")
        report = audit(documents, 1)
        links = [
            (f"{item['path']}:{item['line']}", unquote(item["url"]), item["reason"])
            for item in json.loads(audit(documents, 1, "--format", "json"))
        ]
        assert links == [
            ("index.md:5", "guides/maintenance.md", None),
            ("index.md:6", "guides/missing.md", "目标文件不存在"),
            ("index.md:7", "guides/maintenance.md#恢复流程", None),
            ("index.md:8", "guides/maintenance.md#不存在的小节", "标题锚点不存在"),
        ], links
        assert report.splitlines()[1:] == [
            f"{location}  {text} → {url}  {reason}"
            for (location, text, url, reason) in [
                (
                    f"{item['path']}:{item['line']}",
                    item["text"],
                    unquote(item["url"]),
                    item["reason"],
                )
                for item in json.loads(audit(documents, 1, "--format", "json"))
            ]
            if reason
        ], report
        print(f"有效链接：{links[0][0]}（文件）、{links[2][0]}（标题锚点）")
        print(report)

        index = documents / "index.md"
        text = index.read_text(encoding="utf-8").replace("guides/missing.md", "guides/maintenance.md")
        index.write_text(text.replace("#不存在的小节", "#恢复流程"), encoding="utf-8")
        print("修复后：" + audit(documents, 0))


if __name__ == "__main__":
    main()
