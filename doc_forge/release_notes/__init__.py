"""Draft editable release notes from a local Git revision range."""

from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import quote, urlsplit

_HISTORY_START = "<!-- doc-forge:release-history:start -->"
_HISTORY_END = "<!-- doc-forge:release-history:end -->"
_CONVENTIONAL = re.compile(r"^(?P<type>[a-zA-Z]+)(?:\([^\n)]*\))?(?P<bang>!)?:\s*(?P<subject>.*)$")
_HOUSEKEEPING = {"build", "chore", "ci", "style", "test"}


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
        raise ValueError("Git is required to create release notes") from error
    if check and result.returncode:
        detail = result.stderr.strip()
        raise ValueError(detail or "Git could not read the selected revision range")
    return result.stdout.strip()


def _repository_root(source: Path) -> Path:
    if not source.is_dir():
        raise ValueError(f"Handbook source directory does not exist: {source}")
    root = _git(source, "rev-parse", "--show-toplevel", check=False)
    if not root:
        raise ValueError(f"Handbook source is not inside a Git repository: {source}")
    return Path(root).resolve()


def _resolve_commit(root: Path, reference: str) -> str:
    if not reference.strip():
        raise ValueError("Git refs must not be empty")
    result = subprocess.run(
        ["git", "-C", str(root), "rev-parse", "--verify", "--quiet", "--end-of-options", f"{reference}^{{commit}}"],
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if result.returncode:
        raise ValueError(f"Git ref does not resolve to a local commit: {reference}")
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
    # With -z, Git NUL-terminates each formatted commit record. The format
    # uses two NULs between fields, so records stay unambiguous with newlines
    # in commit bodies.
    fields = output.split("\x00")
    commits = []
    for index in range(0, len(fields) - 2, 3):
        ident, subject, body = fields[index:index + 3]
        if ident:
            commits.append(_Commit(ident, subject.strip(), body.strip()))
    return commits


def _repository_url(root: Path) -> str | None:
    remote = _git(root, "config", "--get", "remote.origin.url", check=False)
    if not remote:
        return None

    # Git's common SSH shorthand is not a URL, so normalize it before parsing.
    if re.match(r"^(?:[^@/]+@)?[^/:]+:.+", remote) and "://" not in remote:
        host, path = remote.rsplit(":", 1)
        host = host.rsplit("@", 1)[-1]
        parsed = urlsplit(f"https://{host}/{path}")
    else:
        parsed = urlsplit(remote)
    host = (parsed.hostname or "").lower()
    repository_path = parsed.path.strip("/")
    if repository_path.endswith(".git"):
        repository_path = repository_path[:-4]
    if not host or not repository_path:
        return None

    if host == "github.com" or host == "codeberg.org":
        route = "commit"
    elif host == "gitlab.com" or "gitlab" in host:
        route = "-/commit"
    elif host == "bitbucket.org":
        route = "commits"
    else:
        return None
    base = f"https://{host}/{quote(repository_path, safe='/')}/{route}"
    return base


def _escape_inline(value: str) -> str:
    return re.sub(r"([\\`*_{}\[\]<>])", r"\\\1", value)


def _category(commit: _Commit) -> tuple[str, bool]:
    conventional = _CONVENTIONAL.match(commit.subject)
    breaking = bool(conventional and conventional.group("bang")) or bool(
        re.search(r"^BREAKING(?: CHANGE|-CHANGE):", commit.body, flags=re.MULTILINE | re.IGNORECASE)
    )
    if breaking:
        return "breaking", False
    if conventional:
        commit_type = conventional.group("type").lower()
        if commit_type == "feat":
            return "features", False
        if commit_type == "fix":
            return "fixes", False
        if commit_type in _HOUSEKEEPING:
            return "other", True
    return "other", False


def _render_draft(
    from_ref: str,
    to_ref: str,
    released_on: str,
    commits: list[_Commit],
    repository: str | None,
    highlights: list[str],
    hide_housekeeping: bool,
) -> str:
    categories: dict[str, list[_Commit]] = {"breaking": [], "features": [], "fixes": [], "other": []}
    for commit in commits:
        category, housekeeping = _category(commit)
        if hide_housekeeping and housekeeping:
            continue
        categories[category].append(commit)

    def entry(commit: _Commit) -> str:
        subject = _escape_inline(commit.subject)
        short = commit.ident[:7]
        if repository:
            url = f"{repository}/{commit.ident}"
            reference = f"[{short}](<{url}>)"
        else:
            reference = f"`{short}`"
        return f"- {subject} ({reference})"

    title_ref = to_ref.replace("`", "\\`")
    lines = [
        f"# Release notes for `{title_ref}`",
        "",
        f"Released {released_on} · Changes from `{_escape_inline(from_ref)}` to `{_escape_inline(to_ref)}`.",
        "",
        "## Highlights",
        "",
    ]
    if highlights:
        lines.extend(f"- {_escape_inline(highlight)}" for highlight in highlights)
    else:
        lines.append("<!-- Add the release's user-facing highlights here. -->")

    for key, heading in (
        ("breaking", "Breaking changes"),
        ("features", "Features"),
        ("fixes", "Fixes"),
        ("other", "Other changes"),
    ):
        lines.extend(["", f"## {heading}", ""])
        if categories[key]:
            lines.extend(entry(commit) for commit in categories[key])
        else:
            lines.append("<!-- Add or move entries here as needed. -->")
    lines.extend(["", "<!-- Edit these notes before publishing. -->", ""])
    return "\n".join(lines)


def _history_title(path: Path) -> str:
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("# "):
            return line[2:].strip()
    return path.stem


def _history_block(releases: list[Path]) -> str:
    rows = [_HISTORY_START]
    for release in sorted(releases, reverse=True, key=lambda path: path.name.casefold()):
        label = _escape_inline(_history_title(release))
        rows.append(f"- [{label}]({release.name})")
    rows.append(_HISTORY_END)
    return "\n".join(rows)


def _update_history(directory: Path) -> None:
    history = directory / "index.md"
    releases = [
        path for path in directory.glob("????-??-??-*.md")
        if path.is_file() and path != history
    ]
    block = _history_block(releases)
    if history.exists():
        content = history.read_text(encoding="utf-8")
        start = content.find(_HISTORY_START)
        end = content.find(_HISTORY_END)
        if start >= 0 and end >= start:
            end += len(_HISTORY_END)
            content = content[:start] + block + content[end:]
        else:
            content = content.rstrip() + "\n\n## Release history\n\n" + block + "\n"
    else:
        content = "# Release history\n\nPublished releases from this handbook. Edit each release page to refine its notes.\n\n" + block + "\n"
    history.write_text(content, encoding="utf-8")


def _filename_slug(reference: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", reference).strip("-").lower()
    return slug or "release"


def create_release_notes(
    source: Path,
    from_ref: str,
    to_ref: str,
    *,
    hide_housekeeping: bool = False,
    highlights: list[str] | None = None,
) -> Path:
    """Write an editable release page and update the handbook release index.

    The release date comes from the target commit's author-independent
    committer timestamp. Existing drafts are preserved so rerunning the
    command cannot silently discard edits.
    """
    source = Path(source).resolve()
    root = _repository_root(source)
    from_commit = _resolve_commit(root, from_ref)
    to_commit = _resolve_commit(root, to_ref)
    commits = _commits(root, from_commit, to_commit)
    try:
        timestamp = _git(root, "show", "-s", "--format=%cI", to_commit)
        released_on = datetime.fromisoformat(timestamp).astimezone(UTC).date().isoformat()
    except (ValueError, OverflowError):
        released_on = datetime.now(UTC).date().isoformat()

    release_directory = source / "releases"
    release_directory.mkdir(parents=True, exist_ok=True)
    destination = release_directory / f"{released_on}-{_filename_slug(to_ref)}.md"
    if not destination.exists():
        draft = _render_draft(
            from_ref,
            to_ref,
            released_on,
            commits,
            _repository_url(root),
            [item.strip() for item in highlights or [] if item.strip()],
            hide_housekeeping,
        )
        destination.write_text(draft, encoding="utf-8")
    _update_history(release_directory)
    return destination


__all__ = ["create_release_notes"]
