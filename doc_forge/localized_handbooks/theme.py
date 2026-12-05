"""HTML and styles for the localized handbook language switcher."""

from __future__ import annotations

import html
from collections.abc import Mapping
from urllib.parse import quote, urlsplit, urlunsplit


LANGUAGE_SWITCHER_CSS = """\
.language-switcher{display:flex;align-items:baseline;gap:.7rem;flex-wrap:wrap;margin:.5rem 0 1rem;color:#536176;font-size:.92rem}
.language-switcher__label{font-weight:700;color:#293b55}
.language-switcher ul{display:flex;flex-wrap:wrap;gap:.4rem 1rem;list-style:none;margin:0;padding:0}
.language-switcher li{display:flex;align-items:baseline;gap:.35rem}
.language-switcher a{color:#315cb9;text-decoration:underline;text-underline-offset:.15em}
.language-switcher a:hover{text-decoration-thickness:2px}
.language-switcher a:focus-visible{outline:3px solid #6488db;outline-offset:3px;border-radius:2px}
.language-switcher [aria-current=page]{font-weight:700;color:#202b3c}
.language-switcher__status{color:#68778d}
"""


def _href(value: str) -> str:
    parsed = urlsplit(value)
    path = quote(parsed.path, safe="/@:+-._~%")
    return urlunsplit((parsed.scheme, parsed.netloc, path, parsed.query, parsed.fragment))


def language_switcher(
    current_locale: str,
    default_locale: str,
    locales: Mapping[str, Mapping[str, str]],
    equivalents: Mapping[str, str | None],
) -> str:
    """Render language links, using the original page when a translation is absent."""
    default_name = locales[default_locale]["name"]
    items: list[str] = []
    for locale_id, locale in locales.items():
        name = html.escape(locale["name"])
        language = html.escape(locale.get("lang", locale_id), quote=True)
        if locale_id == current_locale:
            items.append(f'<li><span lang="{language}" aria-current="page">{name}</span></li>')
            continue

        target = equivalents.get(locale_id)
        if target is not None:
            href = html.escape(_href(target), quote=True)
            items.append(f'<li><a href="{href}" hreflang="{language}" lang="{language}">{name}</a></li>')
            continue

        original = html.escape(_href(equivalents[default_locale]), quote=True)
        original_name = html.escape(default_name)
        items.append(
            f'<li><span lang="{language}">{name}</span>'
            '<span class="language-switcher__status">Translation unavailable.</span>'
            f'<a href="{original}" hreflang="{html.escape(locales[default_locale].get("lang", default_locale), quote=True)}">'
            f'View original in {original_name}</a></li>'
        )

    return (
        '<nav class="language-switcher" aria-label="Language">'
        '<span class="language-switcher__label">Language</span>'
        f'<ul>{"".join(items)}</ul></nav>'
    )
