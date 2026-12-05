"""Configuration for manually translated handbook pages."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

MARKDOWN_SUFFIXES = {".md", ".markdown", ".mdown"}
_LOCALE_CODE = re.compile(r"[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*\Z")
_PAGE_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*\Z")


@dataclass(frozen=True)
class Locale:
    """One configured language and its source folder."""

    code: str
    folder: Path
    name: str
    lang: str
    nav_labels: dict[str, str]


@dataclass(frozen=True)
class LocalizedHandbook:
    """Locale folders and stable IDs for equivalent pages."""

    source: Path
    default: str
    locales: dict[str, Locale]
    pages: dict[str, dict[str, Path]]

    def page_source(self, locale: str, page_id: str) -> Path | None:
        """Return the translated page path, or ``None`` when it is absent."""
        relative = self.pages[page_id].get(locale)
        if relative is None:
            return None
        return self.source / self.locales[locale].folder / relative

    def page_id_for_source(self, locale: str, relative: Path) -> str | None:
        """Find the stable page ID for a path inside a locale folder."""
        target = Path(relative)
        for page_id, translations in self.pages.items():
            if translations.get(locale) == target:
                return page_id
        return None


def _table(value: object, label: str, config_path: Path) -> Mapping[str, object]:
    if not isinstance(value, Mapping):
        raise ValueError(f"{config_path}: {label} must be a table")
    return value


def _text(value: object, label: str, config_path: Path) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{config_path}: {label} must be a non-empty string")
    return value.strip()


def _relative_path(value: object, label: str, config_path: Path) -> Path:
    text = _text(value, label, config_path)
    if "\\" in text or any(part in {"", ".", ".."} for part in text.split("/")):
        raise ValueError(f"{config_path}: {label} must be a relative path without '.', '..', or empty components")
    relative = PurePosixPath(text)
    if relative.is_absolute():
        raise ValueError(f"{config_path}: {label} must be a relative path")
    return Path(*relative.parts)


def parse_localization(config: Mapping[str, object], source: Path) -> LocalizedHandbook | None:
    """Parse and validate the optional ``[localization]`` config table."""
    raw_localization = config.get("localization")
    if raw_localization is None:
        return None

    source = Path(source).resolve()
    config_path = source / "doc-forge.toml"
    localization = _table(raw_localization, "localization", config_path)
    default = _text(localization.get("default"), "localization.default", config_path)
    raw_locales = _table(localization.get("locales"), "localization.locales", config_path)
    if default not in raw_locales:
        raise ValueError(f"{config_path}: localization.default must name a configured locale")

    locales: dict[str, Locale] = {}
    folders: set[Path] = set()
    for raw_code, raw_locale in raw_locales.items():
        if not isinstance(raw_code, str) or not _LOCALE_CODE.fullmatch(raw_code):
            raise ValueError(f"{config_path}: locale codes must be language tags such as 'en' or 'zh-Hans'")
        values = _table(raw_locale, f"localization.locales.{raw_code}", config_path)
        folder = _relative_path(values.get("folder"), f"localization.locales.{raw_code}.folder", config_path)
        folder_source = (source / folder).resolve()
        if source not in folder_source.parents or not folder_source.is_dir():
            raise ValueError(f"{config_path}: locale folder does not exist inside the handbook: {folder.as_posix()}")
        if folder in folders:
            raise ValueError(f"{config_path}: locale folders must be unique")
        folders.add(folder)
        name = _text(values.get("name", raw_code), f"localization.locales.{raw_code}.name", config_path)
        lang = _text(values.get("lang", raw_code), f"localization.locales.{raw_code}.lang", config_path)
        labels_table = _table(values.get("nav_labels", {}), f"localization.locales.{raw_code}.nav_labels", config_path)
        nav_labels = {
            _text(label_key, f"localization.locales.{raw_code}.nav_labels key", config_path):
            _text(label, f"localization.locales.{raw_code}.nav_labels.{label_key}", config_path)
            for label_key, label in labels_table.items()
        }
        locales[raw_code] = Locale(raw_code, folder, name, lang, nav_labels)

    raw_pages = _table(localization.get("pages"), "localization.pages", config_path)
    pages: dict[str, dict[str, Path]] = {}
    used_paths: set[tuple[str, Path]] = set()
    for page_id, raw_translations in raw_pages.items():
        if not isinstance(page_id, str) or not _PAGE_ID.fullmatch(page_id):
            raise ValueError(f"{config_path}: page IDs must use letters, numbers, dots, underscores, or hyphens")
        translations_table = _table(raw_translations, f"localization.pages.{page_id}", config_path)
        if default not in translations_table:
            raise ValueError(f"{config_path}: localization.pages.{page_id} needs a page in the default locale '{default}'")
        translations: dict[str, Path] = {}
        for locale_code, raw_path in translations_table.items():
            if locale_code not in locales:
                raise ValueError(f"{config_path}: localization.pages.{page_id} uses unknown locale '{locale_code}'")
            relative = _relative_path(raw_path, f"localization.pages.{page_id}.{locale_code}", config_path)
            if relative.suffix.lower() not in MARKDOWN_SUFFIXES:
                raise ValueError(f"{config_path}: localization.pages.{page_id}.{locale_code} must point to Markdown")
            locale_source = (source / locales[locale_code].folder).resolve()
            page_source = (locale_source / relative).resolve()
            if locale_source not in page_source.parents or not page_source.is_file():
                raise ValueError(f"{config_path}: localized page does not exist inside its locale folder: {locale_code}/{relative.as_posix()}")
            path_key = (locale_code, relative)
            if path_key in used_paths:
                raise ValueError(f"{config_path}: {locale_code}/{relative.as_posix()} is assigned to more than one page ID")
            used_paths.add(path_key)
            translations[locale_code] = relative
        pages[page_id] = translations

    if not pages:
        raise ValueError(f"{config_path}: localization.pages must contain at least one page")

    for locale_code, locale in locales.items():
        locale_source = source / locale.folder
        configured_paths = {relative for code, relative in used_paths if code == locale_code}
        markdown_paths = {
            path.relative_to(locale_source)
            for path in locale_source.rglob("*")
            if path.is_file() and path.suffix.lower() in MARKDOWN_SUFFIXES
        }
        unmapped = sorted(markdown_paths - configured_paths, key=lambda path: path.as_posix().casefold())
        if unmapped:
            paths = ", ".join(path.as_posix() for path in unmapped)
            raise ValueError(f"{config_path}: every Markdown page in locale '{locale_code}' needs a stable page ID. Unmapped: {paths}")
    return LocalizedHandbook(source, default, locales, pages)


__all__ = ["Locale", "LocalizedHandbook", "parse_localization"]
