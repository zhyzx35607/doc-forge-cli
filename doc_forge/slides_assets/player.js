(() => {
  "use strict";

  const deck = document.querySelector("#slides");
  if (!deck) return;

  const slides = Array.from(deck.querySelectorAll(":scope > .slide"));
  if (!slides.length) return;

  const indicator = document.querySelector("#page-indicator");
  const toc = document.querySelector("#toc");
  const tocButton = document.querySelector('[data-action="toc"]');
  let current = 0;

  const indexFromHash = () => {
    const match = window.location.hash.slice(1).match(/^slide-(\d+)$/);
    if (!match) return -1;
    return slides.findIndex(slide => slide.id === `slide-${match[1]}`);
  };

  const show = (index, updateHash = false) => {
    current = Math.max(0, Math.min(slides.length - 1, index));
    slides.forEach((slide, number) => {
      const active = number === current;
      slide.hidden = !active;
      slide.setAttribute("aria-hidden", String(!active));
    });
    if (indicator) {
      indicator.textContent = `第 ${current + 1} / ${slides.length} 页`;
      indicator.setAttribute("aria-label", `第 ${current + 1} 页，共 ${slides.length} 页`);
    }

    if (toc) {
      toc.querySelectorAll('a[href^="#slide-"]').forEach(link => {
        const active = link.hash === `#${slides[current].id}`;
        if (active) link.setAttribute("aria-current", "page");
        else link.removeAttribute("aria-current");
      });
    }

    deck.scrollTop = 0;
    if (updateHash && window.location.hash !== `#${slides[current].id}`) {
      window.location.hash = slides[current].id;
    }
  };

  const toggleToc = force => {
    if (!toc) return;
    const open = typeof force === "boolean" ? force : toc.hidden;
    toc.hidden = !open;
    if (tocButton) tocButton.setAttribute("aria-expanded", String(open));
    if (open) {
      const activeLink = toc.querySelector('[aria-current="page"]');
      if (activeLink) activeLink.scrollIntoView({ block: "nearest" });
    }
  };

  document.querySelectorAll("[data-action]").forEach(button => {
    button.addEventListener("click", () => {
      switch (button.dataset.action) {
        case "prev": show(current - 1, true); break;
        case "next": show(current + 1, true); break;
        case "toc": toggleToc(); break;
        case "print": window.print(); break;
      }
    });
  });

  if (toc) {
    toc.addEventListener("click", event => {
      const link = event.target.closest('a[href^="#slide-"]');
      if (link) toggleToc(false);
    });
  }

  window.addEventListener("hashchange", () => {
    const index = indexFromHash();
    if (index >= 0) show(index);
  });

  document.addEventListener("keydown", event => {
    if (event.altKey || event.ctrlKey || event.metaKey) return;
    if (event.key === "Escape" && toc && !toc.hidden) {
      toggleToc(false);
      tocButton?.focus();
      return;
    }

    const target = event.target;
    if (target instanceof HTMLElement && (
      target.isContentEditable ||
      target.matches("input, textarea, select, button, a, [role='button']")
    )) return;

    let next;
    if (["ArrowRight", "PageDown", " "].includes(event.key)) next = current + 1;
    else if (["ArrowLeft", "PageUp"].includes(event.key)) next = current - 1;
    else if (event.key === "Home") next = 0;
    else if (event.key === "End") next = slides.length - 1;
    else return;

    event.preventDefault();
    show(next, true);
  });

  const initial = indexFromHash();
  show(initial >= 0 ? initial : 0);
})();
