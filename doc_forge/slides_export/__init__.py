"""保留幻灯片导出入口，使用 slide_decks 的渲染器和播放器。"""

from __future__ import annotations

from pathlib import Path

from doc_forge.slide_decks import build_slides


def export_slides(source: Path, output: Path, title: str | None = None) -> Path:
    """沿用导出参数及 index.html 返回值，交由 build_slides 生成演示。"""
    source = Path(source).resolve()
    output = Path(output).resolve()
    if not source.is_file() or source.suffix.lower() not in {".md", ".markdown", ".mdown"}:
        raise ValueError(f"讲稿必须是存在的 Markdown 文件：{source}")
    if source == output or source in output.parents or output in source.parents:
        raise ValueError("导出目录必须位于讲稿文件及其父目录之外")
    deck_title = title.strip() if title is not None else source.stem.replace("-", " ").replace("_", " ")
    build_slides(source, output, deck_title)
    return output / "index.html"


__all__ = ["export_slides"]
