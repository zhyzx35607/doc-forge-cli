"""Generate editable Simplified Chinese release notes from a Git revision range."""

from __future__ import annotations

import re
import subprocess
import tomllib
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import quote, urlsplit, urlunsplit

_MARKDOWN_SUFFIXES = {".md", ".markdown", ".mdown"}
_ISSUE = re.compile(r"(?<![\w/])#(\d+)\b")
_DEFAULT_GROUPS: list[tuple[str, list[str]]] = [
    (
        "重大变更",
        [r"^[a-zA-Z]+(?:\([^)]*\))?!:", r"^重大变更[：:]", r"^BREAKING(?: CHANGE|-CHANGE):"],
    ),
    ("新增", [r"^feat(?:\([^)]*\))?:", r"^功能[：:]"]),
    ("修复", [r"^fix(?:\([^)]*\))?:", r"^修复[：:]"]),
]


@dataclass(frozen=True)
class _Commit:
    ident: str
    subject: str
    body: str


def _git(root: Path, *arguments: str, check: bool = True) -> str:
    try:
        result = subprocess.run(
            ["git", "-C", str(root), *arguments],
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
    except OSError as error:
        raise ValueError("生成发布说明需要安装 Git") from error
    if check and result.returncode:
        detail = result.stderr.strip()
        raise ValueError(detail or "Git 无法读取指定版本范围")
    return result.stdout.strip()


def _repository_root(source: Path) -> Path:
    if not source.is_dir():
        raise ValueError(f"手册目录不存在：{source}")
    root = _git(source, "rev-parse", "--show-toplevel", check=False)
    if not root:
        raise ValueError(f"手册目录不在 Git 仓库中：{source}")
    return Path(root).resolve()


def _resolve_commit(root: Path, reference: str) -> str:
    if not reference.strip():
        raise ValueError("Git 版本不能为空")
    result = subprocess.run(
        [
            "git", "-C", str(root), "rev-parse", "--verify", "--quiet",
            "--end-of-options", f"{reference}^{{commit}}",
        ],
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if result.returncode:
        raise ValueError(f"Git 版本无法解析为本地提交：{reference}")
    return result.stdout.strip()


def _commits(root: Path, from_commit: str, to_commit: str) -> list[_Commit]:
    output = _git(
        root,
        "log",
        "--reverse",
        "-z",
        "--format=%H%x00%s%x00%b",
        f"{from_commit}..{to_commit}",
    )
    fields = output.split("\x00")
    commits = []
    for index in range(0, len(fields) - 2, 3):
        ident, subject, body = fields[index:index + 3]
        if ident:
            commits.append(_Commit(ident, subject, body.strip()))
    return commits


def _normalize_repository_url(value: str) -> tuple[str, str]:
    value = value.strip()
    if re.match(r"^(?:[^@/]+@)?[^/:]+:.+", value) and "://" not in value:
        host, path = value.rsplit(":", 1)
        value = f"https://{host.rsplit('@', 1)[-1]}/{path}"
    parsed = urlsplit(value)
    if parsed.scheme in {"ssh", "git"} and parsed.hostname:
        value = urlunsplit(("https", parsed.hostname, parsed.path, "", ""))
        parsed = urlsplit(value)
    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.hostname
        or parsed.username
        or parsed.password
    ):
        raise ValueError("仓库链接必须是有效的 HTTP 或 HTTPS 地址")
    repository_path = parsed.path.strip("/")
    if repository_path.endswith(".git"):
        repository_path = repository_path[:-4]
    if not repository_path:
        raise ValueError("仓库链接必须包含仓库路径")
    base = urlunsplit(
        (parsed.scheme, parsed.netloc, "/" + quote(repository_path, safe="/@:+-._~"), "", "")
    )
    return base, (parsed.hostname or "").lower()


def _load_config(source: Path) -> dict:
    path = source / "doc-forge.toml"
    if not path.is_file():
        return {}
    with path.open("rb") as config_file:
        config = tomllib.load(config_file)
    settings = config.get("release_notes", {})
    if not isinstance(settings, dict):
        raise ValueError(f"{path}：release_notes 必须是 TOML 配置表")
    return settings


def _rules(settings: dict) -> list[tuple[str, list[re.Pattern[str]]]]:
    configured = settings.get("groups", [])
    if not isinstance(configured, list):
        raise ValueError(
            "doc-forge.toml 中的 release_notes.groups 必须使用重复的 [[release_notes.groups]] 配置"
        )

    custom: list[tuple[str, list[str]]] = []
    names: set[str] = set()
    for group in configured:
        if not isinstance(group, dict):
            raise ValueError("每个 release_notes.groups 配置都必须是表")
        title = group.get("title")
        patterns = group.get("patterns")
        if not isinstance(title, str) or not title.strip():
            raise ValueError("每个发布说明分组都必须填写非空 title")
        if title in names:
            raise ValueError(f"发布说明分组名称重复：{title}")
        if (
            not isinstance(patterns, list)
            or not patterns
            or any(not isinstance(item, str) for item in patterns)
        ):
            raise ValueError(f"发布说明分组 {title} 必须提供非空 patterns 字符串列表")
        names.add(title)
        custom.append((title, patterns))

    custom_by_name = dict(custom)
    definitions: list[tuple[str, list[str]]] = []
    for title, defaults in _DEFAULT_GROUPS:
        definitions.append((title, custom_by_name.pop(title, defaults)))
    definitions.extend((title, patterns) for title, patterns in custom if title in custom_by_name)
    try:
        return [
            (title, [re.compile(pattern) for pattern in patterns])
            for title, patterns in definitions
        ]
    except re.error as error:
        raise ValueError(f"发布说明分组中包含无效正则表达式：{error}") from error


def _repository_links(root: Path, settings: dict) -> tuple[str | None, str | None]:
    repository = settings.get("repository_url")
    if repository is None:
        repository = _git(root, "config", "--get", "remote.origin.url", check=False)
    commit_template = settings.get("commit_url")
    if commit_template is not None:
        if not isinstance(commit_template, str) or "{hash}" not in commit_template:
            raise ValueError("release_notes.commit_url 必须包含 {hash} 占位符")
    issue_template = settings.get("issue_url")
    if issue_template is not None:
        if not isinstance(issue_template, str) or "{number}" not in issue_template:
            raise ValueError("release_notes.issue_url 必须包含 {number} 占位符")

    if repository:
        if not isinstance(repository, str):
            raise ValueError("release_notes.repository_url 必须是字符串")
        base, host = _normalize_repository_url(repository)
        if commit_template is None:
            if "gitlab" in host:
                route = "-/commit"
            elif host == "bitbucket.org":
                route = "commits"
            else:
                route = "commit"
            commit_template = f"{base}/{route}/{{hash}}"
        if issue_template is None:
            route = "-/issues" if "gitlab" in host else "issues"
            issue_template = f"{base}/{route}/{{number}}"
    return commit_template, issue_template


def _escape_inline(value: str) -> str:
    return re.sub(r"([\\`*_{}\[\]<>])", r"\\\1", value)


def _render_draft(
    from_ref: str,
    to_ref: str,
    released_on: str,
    commits: list[_Commit],
    groups: list[tuple[str, list[re.Pattern[str]]]],
    commit_url: str | None,
    issue_url: str | None,
    highlights: list[str],
) -> str:
    categories: dict[str, list[_Commit]] = {title: [] for title, _ in groups}
    categories["其他变更"] = []
    for commit in commits:
        category = next(
            (
                title
                for title, patterns in groups
                if any(pattern.search(commit.subject) for pattern in patterns)
                or (
                    title == "重大变更"
                    and re.search(
                        r"^BREAKING(?: CHANGE|-CHANGE):", commit.body,
                        flags=re.MULTILINE | re.IGNORECASE,
                    )
                )
            ),
            "其他变更",
        )
        categories.setdefault(category, []).append(commit)

    def entry(commit: _Commit) -> list[str]:
        subject = _escape_inline(commit.subject)
        short = commit.ident[:7]
        if commit_url:
            link = commit_url.format(hash=commit.ident)
            reference = f"[提交 {short}](<{link}>)"
        else:
            reference = f"提交 `{short}`"
        issues = list(dict.fromkeys(_ISSUE.findall(f"{commit.subject}\n{commit.body}")))
        if issues:
            issue_references = []
            for number in issues:
                if issue_url:
                    issue_references.append(f"[议题 #{number}](<{issue_url.format(number=number)}>)")
                else:
                    issue_references.append(f"议题 `#{number}`")
            reference += "；" + "、".join(issue_references)
        return [f"- {subject}（{reference}）", "  - 面向用户的说明：<!-- 请补充用户可感知的变化 -->"]

    lines = [
        f"# `{_escape_inline(to_ref)}` 版本更新",
        "",
        f"发布日期：{released_on} · 变更范围：`{_escape_inline(from_ref)}` 至 `{_escape_inline(to_ref)}`。",
        "",
        "## 更新摘要",
        "",
    ]
    if highlights:
        lines.extend(f"- {_escape_inline(highlight)}" for highlight in highlights)
    else:
        lines.append("<!-- 在此补充本次更新的用户可见摘要。 -->")

    for title in [*categories.keys()]:
        lines.extend(["", f"## {title}", ""])
        if categories[title]:
            for commit in categories[title]:
                lines.extend(entry(commit))
        else:
            lines.append("- 暂无此类变更。")
    lines.extend(["", "<!-- 发布前请编辑草稿，补充或润色面向用户的说明。 -->", ""])
    return "\n".join(lines)


def create_release_notes(
    source: Path,
    from_ref: str,
    to_ref: str,
    output: Path,
    *,
    highlights: list[str] | None = None,
) -> Path:
    """Create an editable Markdown page from real commits in ``from_ref..to_ref``."""
    source = Path(source).resolve()
    root = _repository_root(source)
    destination = Path(output).resolve()
    try:
        destination.relative_to(source)
    except ValueError as error:
        raise ValueError("--output 必须位于手册目录内，才能由文档构建流程发布") from error
    if destination.suffix.lower() not in _MARKDOWN_SUFFIXES:
        raise ValueError("--output 必须指向 Markdown 文件")
    if destination.exists() and not destination.is_file():
        raise ValueError(f"--output 不是文件：{destination}")

    from_commit = _resolve_commit(root, from_ref)
    to_commit = _resolve_commit(root, to_ref)
    commits = _commits(root, from_commit, to_commit)
    settings = _load_config(source)
    groups = _rules(settings)
    commit_url, issue_url = _repository_links(root, settings)
    try:
        timestamp = _git(root, "show", "-s", "--format=%cI", to_commit)
        released_on = datetime.fromisoformat(timestamp).astimezone(UTC).date().isoformat()
    except (ValueError, OverflowError):
        released_on = datetime.now(UTC).date().isoformat()

    if not destination.exists():
        destination.parent.mkdir(parents=True, exist_ok=True)
        draft = _render_draft(
            from_ref,
            to_ref,
            released_on,
            commits,
            groups,
            commit_url,
            issue_url,
            [item.strip() for item in highlights or [] if item.strip()],
        )
        destination.write_text(draft, encoding="utf-8")
    return destination


__all__ = ["create_release_notes"]
