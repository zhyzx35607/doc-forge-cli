"""Shared folder-aware ordering for handbook navigation and manual exports."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from pathlib import Path, PurePosixPath
from typing import TypeVar

NavigationItem = TypeVar("NavigationItem")


def navigation_tree(
    pages: Iterable[NavigationItem],
    relative_path: Callable[[NavigationItem], Path],
    nav_order: Sequence[str] | None = None,
) -> dict:
    """Group pages into folders and order each level like the website sidebar."""
    order = {
        PurePosixPath(item.replace("\\", "/")).as_posix().lstrip("./"): rank
        for rank, item in enumerate(nav_order or [])
    }
    root: dict = {"folders": {}, "pages": []}
    for page in pages:
        node = root
        for folder in relative_path(page).with_suffix("").parts[:-1]:
            node = node["folders"].setdefault(folder, {"folders": {}, "pages": []})
        node["pages"].append(page)

    def rank(page: NavigationItem) -> tuple[int, str]:
        relative = relative_path(page)
        key = relative.as_posix()
        explicit = order.get(key, order.get(relative.with_suffix("").as_posix(), 10**9))
        return explicit, key.casefold()

    def arrange(node: dict) -> tuple[int, str]:
        children = [(rank(page), "page", page) for page in node["pages"]]
        for name, folder in node["folders"].items():
            children.append((arrange(folder), "folder", (name, folder)))
        children.sort(key=lambda entry: entry[0])
        node["children"] = [(kind, item) for _, kind, item in children]
        return children[0][0] if children else (10**9, "")

    arrange(root)
    return root


def ordered_navigation_paths(
    paths: Iterable[Path], nav_order: Sequence[str] | None = None,
) -> list[Path]:
    """Return relative page paths in their flattened website navigation order."""
    root = navigation_tree(paths, lambda path: path, nav_order)

    def flatten(node: dict) -> list[Path]:
        result = []
        for kind, item in node["children"]:
            if kind == "page":
                result.append(item)
            else:
                _, folder = item
                result.extend(flatten(folder))
        return result

    return flatten(root)
