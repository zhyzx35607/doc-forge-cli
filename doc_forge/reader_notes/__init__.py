"""Reader notes panel assets for generated Doc Forge handbooks."""

from __future__ import annotations

import html
from pathlib import Path

_ASSET_DIR = Path(__file__).parent


def panel_html(handbook_id: str, title: str, page_ref: str) -> str:
    """Return the compact reader-notes control and panel for one handbook page."""
    return f'''<aside class="reader-notes" data-handbook-id="{html.escape(handbook_id, quote=True)}"
    data-handbook-title="{html.escape(title, quote=True)}" data-page-ref="{html.escape(page_ref, quote=True)}">
  <button class="reader-notes-toggle" type="button" aria-expanded="false" aria-controls="reader-notes-panel">Bookmarks &amp; notes</button>
  <section class="reader-notes-panel" id="reader-notes-panel" aria-label="Personal bookmarks and notes" hidden>
    <header class="reader-notes-header"><div><p class="reader-notes-eyebrow">YOUR STUDY SPACE</p><h2>Bookmarks &amp; notes</h2></div>
      <button class="reader-notes-close" type="button" aria-label="Close reader notes">×</button></header>
    <p class="reader-notes-intro">Personal annotations are separate from the handbook’s authored content and stay in this browser.</p>
    <section class="reader-notes-editor" aria-label="Add a personal note">
      <p class="reader-notes-target" aria-live="polite">Choose a heading’s note button, or add a note to this page.</p>
      <label class="reader-notes-label" for="reader-notes-input">Your note</label>
      <textarea id="reader-notes-input" rows="3" placeholder="Write a thought, question, or reminder…"></textarea>
      <button class="reader-notes-save" type="button">Add note</button>
    </section>
    <div class="reader-notes-actions" aria-label="Transfer reader notes">
      <button type="button" data-reader-action="export-json">Export JSON</button>
      <button type="button" data-reader-action="export-markdown">Export Markdown</button>
      <button type="button" data-reader-action="import">Import JSON</button>
      <input class="reader-notes-file" type="file" accept="application/json,.json" hidden>
    </div>
    <p class="reader-notes-status" aria-live="polite"></p>
    <ol class="reader-notes-list" aria-label="Saved bookmarks and notes"></ol>
    <details class="reader-notes-storage"><summary>Where notes are stored</summary>
      <p>Notes stay in this browser’s local storage; they are not sent to a service. A local web server gives storage a dependable address. Browsers may limit storage on <code>file://</code> pages. Reopen it with the same browser profile and URL, including the server port, or export JSON to move notes to another browser.</p>
    </details>
  </section>
</aside>'''


def assets() -> dict[str, bytes]:
    """Return the static files to copy into the generated handbook asset folder."""
    return {
        "reader-notes.js": (_ASSET_DIR / "reader-notes.js").read_bytes(),
        "reader-notes.css": (_ASSET_DIR / "reader-notes.css").read_bytes(),
    }


__all__ = ["assets", "panel_html"]
