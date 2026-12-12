(() => {
  document.querySelectorAll(".content pre.codehilite").forEach(pre => {
    const code = pre.querySelector("code");
    if (!code) return;
    const button = document.createElement("button");
    button.type = "button";
    button.className = "copy-code";
    button.textContent = "复制";
    button.setAttribute("aria-label", "复制代码示例");
    button.addEventListener("click", async () => {
      const original = button.textContent;
      try {
        if (!navigator.clipboard?.writeText) throw new Error("Clipboard unavailable");
        await navigator.clipboard.writeText(code.innerText);
        button.textContent = "已复制";
      } catch (_) {
        const field = document.createElement("textarea");
        field.value = code.innerText;
        field.style.position = "fixed";
        field.style.opacity = "0";
        document.body.append(field);
        field.select();
        const copied = document.execCommand("copy");
        field.remove();
        button.textContent = copied ? "已复制" : "复制失败";
      }
      window.setTimeout(() => { button.textContent = original; }, 1600);
    });
    pre.append(button);
  });

  const input = document.querySelector("#handbook-search");
  if (!input) return;
  const index = JSON.parse(document.querySelector("#handbook-index").textContent);
  const results = document.querySelector("#search-results");
  const status = document.querySelector("#search-status");
  const query = new URLSearchParams(location.search).get("q") || "";
  input.value = query;

  function search() {
    const raw = input.value.trim().toLocaleLowerCase();
    const terms = raw.replace(/^['"]|['"]$/g, "").split(/\s+/).filter(Boolean);
    results.replaceChildren();
    if (!terms.length) { status.textContent = "请输入路径或摘要进行搜索。"; return; }
    const matches = index.filter(([, , text]) => {
      const content = text.toLocaleLowerCase();
      return content.includes(raw.replace(/^['"]|['"]$/g, "")) || terms.every(term => content.includes(term));
    }).slice(0, 30);
    status.textContent = `${matches.length}${matches.length === 30 ? "+" : ""} 条结果`;
    for (const [title, path, text] of matches) {
      const item = document.createElement("li");
      const link = document.createElement("a");
      link.href = `../${path}`;
      link.textContent = title;
      const snippet = document.createElement("p");
      const lower = text.toLocaleLowerCase();
      const at = lower.indexOf(terms[0]);
      const start = at < 0 ? 0 : Math.max(0, at - 90);
      snippet.textContent = `${start ? "…" : ""}${text.slice(start, start + 220)}${start + 220 < text.length ? "…" : ""}`;
      item.append(link, snippet);
      results.append(item);
    }
    if (!matches.length) status.textContent = "没有找到匹配接口，请更换搜索词。";
  }
  input.addEventListener("input", search);
  search();
})();
