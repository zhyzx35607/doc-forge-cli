(() => {
  const root = document.querySelector(".reader-notes[data-handbook-id][data-page-ref]");
  if (!root) return;

  const handbookId = root.dataset.handbookId;
  const handbookTitle = root.dataset.handbookTitle || "Handbook";
  const pageRef = root.dataset.pageRef;
  const key = `doc-forge-reader-notes:${handbookId}`;
  const panel = root.querySelector("#reader-notes-panel");
  const toggle = root.querySelector(".reader-notes-toggle");
  const close = root.querySelector(".reader-notes-close");
  const editor = root.querySelector("#reader-notes-input");
  const targetLabel = root.querySelector(".reader-notes-target");
  const list = root.querySelector(".reader-notes-list");
  const status = root.querySelector(".reader-notes-status");
  const fileInput = root.querySelector(".reader-notes-file");
  let activeHeading = null;
  let entries = [];

  const readEntries = () => {
    try {
      const stored = JSON.parse(localStorage.getItem(key) || "[]");
      return Array.isArray(stored) ? stored.filter(validEntry) : [];
    } catch (_) {
      return [];
    }
  };
  const validEntry = entry => entry &&
    (entry.type === "note" || entry.type === "bookmark") &&
    typeof entry.id === "string" && entry.id.length < 512 &&
    typeof entry.pageRef === "string" && entry.pageRef.length < 2048 &&
    knownPageRefs.has(entry.pageRef) &&
    entry.pageRef.toLowerCase().endsWith(".html") && !entry.pageRef.startsWith("/") &&
    !entry.pageRef.includes("\\") && !entry.pageRef.split("/").some(part => !part || part === "." || part === "..") &&
    (entry.headingRef === null || (typeof entry.headingRef === "string" && /^[a-z0-9-]+$/.test(entry.headingRef))) &&
    typeof entry.pageTitle === "string" && typeof entry.headingTitle === "string" &&
    typeof entry.text === "string" && entry.text.length < 100000 &&
    typeof entry.updatedAt === "string" && Number.isFinite(Date.parse(entry.updatedAt));
  const persist = () => {
    try {
      localStorage.setItem(key, JSON.stringify(entries));
      status.textContent = "Saved in this browser.";
      return true;
    } catch (_) {
      status.textContent = "This browser could not save local storage. Try opening the handbook from a local web server.";
      return false;
    }
  };
  const id = () => globalThis.crypto?.randomUUID?.() || `${Date.now()}-${Math.random().toString(36).slice(2)}`;
  const currentTarget = () => ({
    pageRef,
    headingRef: activeHeading?.id || null,
    pageTitle: (document.querySelector("main h1") && headingTitle(document.querySelector("main h1"))) || handbookTitle,
    headingTitle: activeHeading ? headingTitle(activeHeading) : "This page",
  });
  const openPanel = () => {
    panel.hidden = false;
    toggle.setAttribute("aria-expanded", "true");
  };
  const closePanel = () => {
    panel.hidden = true;
    toggle.setAttribute("aria-expanded", "false");
  };
  const refFor = entry => `${entry.pageRef}${entry.headingRef ? `#${encodeURIComponent(entry.headingRef)}` : ""}`;
  const handbookRoot = () => {
    const depth = Math.max(0, pageRef.split("/").length - 1);
    return new URL("../".repeat(depth), location.href);
  };
  const rootPath = handbookRoot().pathname;
  const knownPageRefs = new Set([pageRef]);
  document.querySelectorAll(".sidebar nav a[href]").forEach(link => {
    const path = new URL(link.href).pathname;
    if (path.startsWith(rootPath)) knownPageRefs.add(decodeURIComponent(path.slice(rootPath.length)));
  });
  const render = () => {
    list.replaceChildren();
    const ordered = [...entries].sort((a, b) =>
      a.pageRef.localeCompare(b.pageRef) ||
      String(a.headingTitle).localeCompare(String(b.headingTitle)) ||
      a.type.localeCompare(b.type) || String(a.updatedAt || "").localeCompare(String(b.updatedAt || "")));
    for (const entry of ordered) {
      const item = document.createElement("li");
      item.className = `reader-notes-entry reader-notes-entry-${entry.type}`;
      const title = document.createElement("a");
      title.className = "reader-notes-entry-link";
      title.href = new URL(refFor(entry), handbookRoot()).href;
      title.textContent = `${entry.headingTitle} · ${entry.pageTitle}`;
      const kind = document.createElement("span");
      kind.className = "reader-notes-entry-kind";
      kind.textContent = entry.type === "note" ? "Personal note" : "Bookmark";
      item.append(title, kind);
      if (entry.type === "note") {
        const text = document.createElement("p");
        text.className = "reader-notes-entry-text";
        text.textContent = entry.text;
        item.append(text);
      }
      const remove = document.createElement("button");
      remove.type = "button";
      remove.className = "reader-notes-remove";
      remove.textContent = entry.type === "note" ? "Delete note" : "Remove bookmark";
      remove.setAttribute("aria-label", `${remove.textContent}: ${entry.headingTitle}`);
      remove.addEventListener("click", () => {
        entries = entries.filter(candidate => candidate.id !== entry.id);
        persist();
        render();
      });
      item.append(remove);
      list.append(item);
    }
    if (!ordered.length) {
      const empty = document.createElement("li");
      empty.className = "reader-notes-empty";
      empty.textContent = "No bookmarks or notes yet.";
      list.append(empty);
    }
    root.querySelectorAll('[data-reader-action="bookmark"]').forEach(button => {
      const heading = button.closest("[data-reader-heading]");
      const bookmarked = entries.some(entry => entry.type === "bookmark" && entry.pageRef === pageRef && entry.headingRef === heading?.id);
      button.setAttribute("aria-pressed", String(bookmarked));
      button.textContent = bookmarked ? "★" : "☆";
    });
  };
  const targetHeading = (heading, action) => {
    activeHeading = heading;
    const title = heading ? headingTitle(heading) : "This page";
    targetLabel.textContent = `Personal note for “${title}”`;
    openPanel();
    if (action === "annotate") editor.focus();
  };
  const headingTitle = heading => {
    const copy = heading.cloneNode(true);
    copy.querySelectorAll(".heading-anchor,.reader-notes-heading-action").forEach(control => control.remove());
    return copy.textContent.trim();
  };
  const bookmarkHeading = heading => {
    const target = {
      pageRef,
      headingRef: heading.id || null,
      pageTitle: (document.querySelector("main h1") && headingTitle(document.querySelector("main h1"))) || handbookTitle,
      headingTitle: headingTitle(heading),
    };
    const bookmarkId = `bookmark:${target.pageRef}#${target.headingRef || "page"}`;
    const exists = entries.some(entry => entry.id === bookmarkId);
    entries = exists
      ? entries.filter(entry => entry.id !== bookmarkId)
      : [...entries, { ...target, id: bookmarkId, type: "bookmark", text: "", updatedAt: new Date().toISOString() }];
    persist();
    render();
    status.textContent = exists ? "Bookmark removed." : "Heading bookmarked.";
  };
  const download = (name, content, type) => {
    const url = URL.createObjectURL(new Blob([content], { type }));
    const link = document.createElement("a");
    link.href = url;
    link.download = name;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  };
  const markdownText = text => text.replace(/\\/g, "\\\\").replace(/\r?\n/g, "\n\n");
  const markdownLabel = text => text.replace(/[\\[\]()]/g, "\\$&").replace(/[\r\n]+/g, " ");
  const exportMarkdown = () => {
    const lines = [`# Notes for ${handbookTitle}`, "", "Personal annotations and bookmarks exported from this browser.", ""];
    const ordered = [...entries].sort((a, b) => a.pageRef.localeCompare(b.pageRef) || a.headingTitle.localeCompare(b.headingTitle));
    for (const entry of ordered) {
      const parsedRef = new URL(refFor(entry), "https://doc-forge.invalid/");
      const destination = `./${parsedRef.pathname.slice(1)}${parsedRef.hash}`;
      const label = entry.headingTitle || entry.pageTitle;
      lines.push(`## [${markdownLabel(label)}](${destination})`);
      lines.push("");
      lines.push(entry.type === "note" ? `**Personal note:** ${markdownText(entry.text)}` : "**Bookmark**");
      lines.push("");
    }
    download(`${handbookId}-notes.md`, lines.join("\n"), "text/markdown;charset=utf-8");
    status.textContent = "Markdown notes exported with handbook links.";
  };
  const exportJson = () => {
    const payload = { format: "doc-forge-reader-notes", version: 1, handbookId, handbookTitle, exportedAt: new Date().toISOString(), entries };
    download(`${handbookId}-notes.json`, `${JSON.stringify(payload, null, 2)}\n`, "application/json;charset=utf-8");
    status.textContent = "JSON notes exported. Import this file in another browser to transfer them.";
  };

  document.addEventListener("click", event => {
    const button = event.target.closest("[data-reader-action]");
    if (!button) return;
    const action = button.dataset.readerAction;
    if (action === "export-json") exportJson();
    if (action === "export-markdown") exportMarkdown();
    if (action === "import") fileInput.click();
    if (action === "annotate") targetHeading(button.closest("[data-reader-heading]"), "annotate");
    if (action === "bookmark") bookmarkHeading(button.closest("[data-reader-heading]"));
  });

  toggle.addEventListener("click", () => panel.hidden ? openPanel() : closePanel());
  close.addEventListener("click", closePanel);
  root.querySelector(".reader-notes-save").addEventListener("click", () => {
    const text = editor.value.trim();
    if (!text) {
      status.textContent = "Write a note before saving.";
      editor.focus();
      return;
    }
    const target = currentTarget();
    entries.push({ ...target, id: id(), type: "note", text, updatedAt: new Date().toISOString() });
    editor.value = "";
    persist();
    render();
  });
  fileInput.addEventListener("change", async () => {
    const file = fileInput.files?.[0];
    fileInput.value = "";
    if (!file) return;
    try {
      const payload = JSON.parse(await file.text());
      if (payload.format !== "doc-forge-reader-notes" || payload.version !== 1 || payload.handbookId !== handbookId || !Array.isArray(payload.entries)) {
        throw new Error("This file is not a notes export for this handbook.");
      }
      const imported = payload.entries.filter(validEntry).map(entry => ({
        id: entry.id, type: entry.type, pageRef: entry.pageRef, headingRef: entry.headingRef,
        pageTitle: entry.pageTitle, headingTitle: entry.headingTitle, text: entry.text, updatedAt: entry.updatedAt,
      }));
      const merged = new Map(entries.map(entry => [entry.id, entry]));
      for (const entry of imported) merged.set(entry.id, entry);
      entries = [...merged.values()];
      persist();
      render();
      status.textContent = `Imported ${imported.length} entries.`;
    } catch (error) {
      status.textContent = error instanceof Error ? error.message : "Could not import this notes file.";
    }
  });

  document.querySelectorAll("main h1[id], main h2[id], main h3[id], main h4[id], main h5[id], main h6[id]").forEach(heading => {
    heading.dataset.readerHeading = "true";
    const label = headingTitle(heading);
    for (const [action, glyph] of [["bookmark", "☆"], ["annotate", "✎"]]) {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "reader-notes-heading-action";
      button.dataset.readerAction = action;
      button.dataset.headingRef = `${pageRef}#${heading.id}`;
      button.setAttribute("aria-label", `${action === "bookmark" ? "Bookmark" : "Add a personal note to"} ${label}`);
      button.title = action === "bookmark" ? "Bookmark this heading" : "Add a personal note";
      button.textContent = glyph;
      heading.append(button);
    }
  });

  entries = readEntries();
  render();
})();
