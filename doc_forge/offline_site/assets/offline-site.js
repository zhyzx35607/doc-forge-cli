/* 搜索索引通过普通脚本加载，直接打开 file:// 页面也能使用。 */
(function () {
  "use strict";

  function ready(callback) {
    if (document.readyState === "loading") {
      document.addEventListener("DOMContentLoaded", callback, { once: true });
    } else {
      callback();
    }
  }

  function initializeCodeCopyButtons() {
    document.querySelectorAll(".markdown-body pre.codehilite").forEach(function (pre) {
      var code = pre.querySelector("code");
      if (!code || pre.querySelector(".copy-code")) return;

      var button = document.createElement("button");
      button.type = "button";
      button.className = "copy-code";
      button.textContent = "复制";
      button.setAttribute("aria-label", "复制代码");
      var status = document.createElement("span");
      status.className = "copy-code-status";
      status.setAttribute("role", "status");
      status.setAttribute("aria-live", "polite");
      var selectionMarker = null;
      button.addEventListener("click", async function () {
        var text = code.textContent;
        try {
          var clipboard = navigator.clipboard;
          if (!clipboard || typeof clipboard.writeText !== "function") {
            throw new Error("剪贴板不可用");
          }
          await clipboard.writeText(text);
          status.textContent = "已复制";
        } catch (_error) {
          var selection = window.getSelection();
          if (selection) {
            if (!selectionMarker && code.textContent.endsWith("\n")) {
              selectionMarker = document.createElement("span");
              selectionMarker.className = "copy-code-selection-marker";
              selectionMarker.setAttribute("aria-hidden", "true");
              selectionMarker.textContent = "\n";
              pre.insertBefore(selectionMarker, status);
            }
            var range = document.createRange();
            range.setStart(code, 0);
            range.setEndAfter(selectionMarker || code);
            selection.removeAllRanges();
            selection.addRange(range);
          }
          status.textContent = "代码已选中，请手动复制";
        }
      });
      pre.appendChild(status);
      pre.appendChild(button);
    });
  }

  ready(function () {
    initializeCodeCopyButtons();

    var input = document.getElementById("site-search");
    var panel = document.getElementById("search-panel");
    var backdrop = document.getElementById("search-backdrop");
    var closeButton = document.getElementById("search-close");
    var results = document.getElementById("search-results");
    var empty = document.getElementById("search-empty");
    var status = document.getElementById("search-status");
    if (!input || !panel || !results || !empty || !status) return;

    var root = document.body.getAttribute("data-site-root") || "./";
    var source = window.DOC_FORGE_SEARCH || {};
    var pages = Array.isArray(source.pages) ? source.pages : [];
    var activeResult = -1;

    function clean(value) {
      return String(value == null ? "" : value)
        .replace(/[\u0000-\u001f\u007f]/g, " ")
        .replace(/\s+/g, " ")
        .trim();
    }

    function fold(value) {
      return clean(value).toLocaleLowerCase();
    }

    function readablePath(value) {
      var path = clean(value || "index.html");
      try {
        return decodeURIComponent(path);
      } catch (_error) {
        return path;
      }
    }

    function escapeHtml(value) {
      return String(value == null ? "" : value).replace(/[&<>"']/g, function (char) {
        return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[char];
      });
    }

    function mark(value, terms) {
      var text = clean(value);
      if (!text || !terms.length) return escapeHtml(text);
      var lowered = text.toLocaleLowerCase();
      var matches = [];
      terms.forEach(function (term) {
        var needle = fold(term);
        if (!needle) return;
        var from = 0;
        while (from < lowered.length) {
          var at = lowered.indexOf(needle, from);
          if (at < 0) break;
          matches.push([at, at + needle.length]);
          from = at + Math.max(needle.length, 1);
        }
      });
      if (!matches.length) return escapeHtml(text);
      matches.sort(function (a, b) { return a[0] - b[0] || b[1] - a[1]; });
      var merged = [];
      matches.forEach(function (range) {
        var previous = merged[merged.length - 1];
        if (previous && range[0] <= previous[1]) previous[1] = Math.max(previous[1], range[1]);
        else merged.push(range.slice());
      });
      var html = "";
      var cursor = 0;
      merged.forEach(function (range) {
        html += escapeHtml(text.slice(cursor, range[0]));
        html += "<mark>" + escapeHtml(text.slice(range[0], range[1])) + "</mark>";
        cursor = range[1];
      });
      return html + escapeHtml(text.slice(cursor));
    }

    function pageUrl(path, id) {
      var relative = clean(path || "index.html").replace(/^\.?\//, "");
      var href = root + relative;
      if (id) href += "#" + encodeURIComponent(String(id));
      return href;
    }

    function resultEntries(query) {
      var terms = query.split(/\s+/).map(clean).filter(Boolean);
      var foldedTerms = terms.map(fold);
      if (!foldedTerms.length) return [];
      var entries = [];
      pages.forEach(function (page) {
        if (!page || typeof page !== "object") return;
        var title = clean(page.title || page.path || "未命名文档");
        var path = clean(page.path || "index.html");
        var displayPath = readablePath(path);
        var pageText = fold(title + " " + displayPath);
        var sections = Array.isArray(page.sections) ? page.sections : [];
        if (!sections.length) sections = [{ id: "", title: title, text: "" }];
        sections.forEach(function (section) {
          if (!section || typeof section !== "object") return;
          var sectionTitle = clean(section.title || title);
          var text = clean(section.text || "");
          var haystack = fold(title + " " + displayPath + " " + sectionTitle + " " + text);
          if (!foldedTerms.every(function (term) { return haystack.indexOf(term) >= 0; })) return;
          var score = 0;
          foldedTerms.forEach(function (term) {
            if (fold(title).indexOf(term) >= 0) score += 5;
            if (fold(sectionTitle).indexOf(term) >= 0) score += 3;
            if (pageText.indexOf(term) >= 0) score += 1;
          });
          var excerpt = text || sectionTitle;
          var foldedExcerpt = fold(excerpt);
          var at = -1;
          foldedTerms.forEach(function (term) {
            var termAt = foldedExcerpt.indexOf(term);
            if (termAt >= 0 && (at < 0 || termAt < at)) at = termAt;
          });
          if (at > 80) excerpt = "…" + excerpt.slice(Math.max(0, at - 70));
          if (excerpt.length > 220) excerpt = excerpt.slice(0, 220) + "…";
          entries.push({
            title: sectionTitle || title,
            pageTitle: title,
            path: path,
            displayPath: displayPath,
            id: clean(section.id || ""),
            excerpt: excerpt,
            score: score,
            terms: terms
          });
        });
      });
      entries.sort(function (a, b) { return b.score - a.score || a.title.localeCompare(b.title, "zh-CN") || a.path.localeCompare(b.path, "zh-CN"); });
      return entries.slice(0, 60);
    }

    function setExpanded(open) {
      panel.hidden = !open;
      if (backdrop) backdrop.hidden = !open;
      input.setAttribute("aria-expanded", open ? "true" : "false");
      if (!open) {
        activeResult = -1;
      }
    }

    function render(query) {
      var entries = resultEntries(query);
      results.textContent = "";
      activeResult = -1;
      if (!clean(query)) {
        status.textContent = "输入关键词，搜索全部文档。";
        empty.textContent = "支持中英文关键词，结果可直接跳到对应段落。";
        empty.hidden = false;
        return;
      }
      if (!entries.length) {
        status.textContent = "没有找到匹配内容";
        empty.textContent = "换个中文或英文关键词试试，或检查文档目录。";
        empty.hidden = false;
        return;
      }
      status.textContent = "找到 " + entries.length + " 条结果";
      empty.hidden = true;
      entries.forEach(function (entry) {
        var item = document.createElement("li");
        var anchor = document.createElement("a");
        var resultTitle = entry.pageTitle === entry.title ? entry.title : entry.pageTitle + " · " + entry.title;
        anchor.className = "search-result";
        anchor.href = pageUrl(entry.path, entry.id);
        anchor.innerHTML = "<div class=\"search-result-title\">" + mark(resultTitle, entry.terms) + "</div>" +
          "<div class=\"search-result-path\">" + escapeHtml(entry.displayPath || readablePath(entry.path)) + "</div>" +
          "<p class=\"search-result-excerpt\">" + mark(entry.excerpt, entry.terms) + "</p>";
        anchor.addEventListener("click", function () {
          setExpanded(false);
          input.value = "";
        });
        item.appendChild(anchor);
        results.appendChild(item);
      });
    }

    function openSearch() {
      setExpanded(true);
      input.focus();
      render(input.value);
    }

    input.addEventListener("input", function () {
      setExpanded(true);
      render(input.value);
    });
    input.addEventListener("focus", function () {
      if (clean(input.value)) {
        setExpanded(true);
        render(input.value);
      }
    });
    input.addEventListener("keydown", function (event) {
      var anchors = results.querySelectorAll("a.search-result");
      if (event.key === "Escape") {
        event.preventDefault();
        setExpanded(false);
        input.blur();
      } else if (event.key === "ArrowDown" && anchors.length) {
        event.preventDefault();
        activeResult = Math.min(activeResult + 1, anchors.length - 1);
        anchors[activeResult].focus();
      } else if (event.key === "ArrowUp" && anchors.length) {
        event.preventDefault();
        activeResult = Math.max(activeResult - 1, -1);
        if (activeResult < 0) input.focus(); else anchors[activeResult].focus();
      }
    });
    results.addEventListener("keydown", function (event) {
      var anchors = Array.from(results.querySelectorAll("a.search-result"));
      var current = anchors.indexOf(document.activeElement);
      if (event.key === "ArrowDown" || event.key === "ArrowUp") {
        event.preventDefault();
        activeResult = event.key === "ArrowDown" ? Math.min(current + 1, anchors.length - 1) : current - 1;
        if (activeResult < 0) input.focus(); else anchors[activeResult].focus();
      }
    });
    if (closeButton) closeButton.addEventListener("click", function () {
      input.focus();
      setExpanded(false);
    });
    if (backdrop) backdrop.addEventListener("click", function () { setExpanded(false); });
    document.addEventListener("keydown", function (event) {
      var target = document.activeElement;
      var editing = target && (target.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(target.tagName));
      if (event.key === "/" && !editing && !event.ctrlKey && !event.metaKey && !event.altKey) {
        event.preventDefault();
        openSearch();
      } else if (event.key === "Escape" && !panel.hidden) {
        setExpanded(false);
        input.blur();
      }
    });

    // 在页内目录标记正在阅读的章节。
    var headings = document.querySelectorAll(".markdown-body h1[id],.markdown-body h2[id],.markdown-body h3[id],.markdown-body h4[id],.markdown-body h5[id],.markdown-body h6[id]");
    var links = document.querySelectorAll(".toc a[href]");
    if (headings.length && links.length && "IntersectionObserver" in window) {
      var headingMap = {};
      links.forEach(function (link) {
        var hash = link.getAttribute("href").split("#").pop();
        if (hash) headingMap[decodeURIComponent(hash)] = link;
      });
      var observer = new IntersectionObserver(function (items) {
        items.forEach(function (item) {
          if (!item.isIntersecting) return;
          links.forEach(function (link) { link.removeAttribute("aria-current"); });
          var link = headingMap[item.target.id];
          if (link) link.setAttribute("aria-current", "true");
        });
      }, { rootMargin: "-90px 0px -65% 0px", threshold: 0 });
      headings.forEach(function (heading) { observer.observe(heading); });
    }
  });
})();
