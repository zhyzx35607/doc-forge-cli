(() => {
  "use strict";

  const slides = [...document.querySelectorAll(".slide")];
  const previous = document.getElementById("prev-slide");
  const next = document.getElementById("next-slide");
  const jump = document.getElementById("slide-jump");
  const counter = document.getElementById("slide-counter");
  const contents = document.getElementById("slide-toc");
  const contentsButton = document.getElementById("toc-toggle");
  const notesButton = document.getElementById("notes-toggle");
  const themeButton = document.getElementById("theme-toggle");
  const contentsLinks = [...contents.querySelectorAll("a")];
  const imageViewer = document.getElementById("image-lightbox");
  const viewerImage = imageViewer.querySelector("img");
  const deckTitle = document.title;
  let current = 0;
  let showNotes = false;
  let darkTheme = document.body.dataset.theme === "dark";
  themeButton.setAttribute("aria-pressed", String(darkTheme));
  themeButton.textContent = darkTheme ? "浅色主题" : "深色主题";
  slides.forEach((slide, index) => {
    slide.querySelector(".speaker-notes").id = `slide-${index + 1}-notes`;
  });

  function setContents(open) {
    contents.hidden = !open;
    contentsButton.setAttribute("aria-expanded", String(open));
    if (open) contentsLinks[current].focus();
    else if (contents.contains(document.activeElement)) contentsButton.focus();
  }

  function show(index) {
    current = Math.max(0, Math.min(slides.length - 1, index));
    slides.forEach((slide, position) => {
      slide.hidden = position !== current;
      slide.querySelector(".speaker-notes").hidden = !showNotes || position !== current;
    });
    previous.disabled = current === 0;
    next.disabled = current === slides.length - 1;
    jump.value = String(current + 1);
    counter.textContent = `${current + 1} / ${slides.length}`;
    contentsLinks.forEach((link, position) => {
      if (position === current) link.setAttribute("aria-current", "page");
      else link.removeAttribute("aria-current");
    });
    notesButton.setAttribute("aria-controls", `slide-${current + 1}-notes`);
    const pageTitle = slides[current].dataset.title;
    document.title = pageTitle === deckTitle ? deckTitle : `${pageTitle} · ${deckTitle}`;
  }

  function readAddress() {
    const match = /^#slide-(\d+)$/.exec(window.location.hash);
    show(match ? Number(match[1]) - 1 : 0);
    const hash = `#slide-${current + 1}`;
    if (window.location.hash !== hash) history.replaceState(history.state, "", hash);
  }

  function go(index) {
    const position = Math.max(0, Math.min(slides.length - 1, index));
    show(position);
    if (window.location.hash !== `#slide-${position + 1}`) {
      window.location.hash = `slide-${position + 1}`;
    }
  }

  function toggleNotes() {
    showNotes = !showNotes;
    notesButton.setAttribute("aria-pressed", String(showNotes));
    show(current);
  }

  function jumpToPage() {
    const requested = jump.valueAsNumber;
    if (Number.isInteger(requested)) go(requested - 1);
    else jump.value = String(current + 1);
  }

  previous.addEventListener("click", () => go(current - 1));
  next.addEventListener("click", () => go(current + 1));
  jump.addEventListener("change", jumpToPage);
  jump.addEventListener("keydown", (event) => {
    if (event.key !== "Enter") return;
    event.preventDefault();
    jumpToPage();
    document.getElementById("slides").focus({ preventScroll: true });
  });
  contentsButton.addEventListener("click", () => setContents(contents.hidden));
  notesButton.addEventListener("click", toggleNotes);
  themeButton.addEventListener("click", () => {
    darkTheme = !darkTheme;
    document.body.dataset.theme = darkTheme ? "dark" : "light";
    themeButton.setAttribute("aria-pressed", String(darkTheme));
    themeButton.textContent = darkTheme ? "浅色主题" : "深色主题";
  });
  function openImage(image) {
    viewerImage.src = image.currentSrc || image.src;
    viewerImage.alt = image.alt;
    imageViewer.showModal();
  }
  slides.forEach((slide) => {
    slide.querySelectorAll(".slide-content img").forEach((image) => {
      image.tabIndex = 0;
      image.setAttribute("role", "button");
      image.setAttribute("aria-label", image.alt ? `放大图片：${image.alt}` : "放大图片");
      image.addEventListener("click", (event) => {
        event.preventDefault();
        openImage(image);
      });
      image.addEventListener("keydown", (event) => {
        if (event.key !== "Enter" && event.key !== " ") return;
        event.preventDefault();
        event.stopPropagation();
        openImage(image);
      });
    });
  });
  document.getElementById("close-image-lightbox").addEventListener("click", () => imageViewer.close());
  imageViewer.addEventListener("click", (event) => {
    if (event.target === imageViewer) imageViewer.close();
  });
  document.getElementById("print-slides").addEventListener("click", () => window.print());
  contents.addEventListener("click", (event) => {
    if (event.target.closest("a")) {
      setContents(false);
      contentsButton.focus();
    }
  });
  document.addEventListener("keydown", (event) => {
    if (imageViewer.open && event.key !== "Escape") return;
    const target = event.target instanceof Element ? event.target : null;
    if (event.altKey || event.ctrlKey || event.metaKey || target?.closest(
      "input, textarea, select, [contenteditable]"
    )) return;
    if ((event.key === " " || event.key === "Enter") && target?.closest("button, a")) return;

    switch (event.key) {
      case "ArrowRight":
      case "ArrowDown":
      case "PageDown":
      case " ": go(current + 1); break;
      case "ArrowLeft":
      case "ArrowUp":
      case "PageUp": go(current - 1); break;
      case "Home": go(0); break;
      case "End": go(slides.length - 1); break;
      case "n":
      case "N": toggleNotes(); break;
      case "t":
      case "T": setContents(contents.hidden); break;
      case "Escape":
        if (imageViewer.open) {
          imageViewer.close();
        } else if (!contents.hidden) {
          setContents(false);
          contentsButton.focus();
        } else if (showNotes) {
          toggleNotes();
          notesButton.focus();
        } else return;
        break;
      default: return;
    }
    event.preventDefault();
  });

  // Keep each page intact when a code block or image makes a slide taller.
  function fitForPrint() {
    slides.forEach((slide) => {
      const content = slide.querySelector(".slide-content");
      const scale = Math.min(1, content.clientHeight / content.scrollHeight,
        content.clientWidth / content.scrollWidth);
      content.style.setProperty("--print-scale", String(scale));
    });
  }

  const printMedia = window.matchMedia("print");
  printMedia.addEventListener("change", (event) => {
    if (event.matches) fitForPrint();
  });
  window.addEventListener("beforeprint", fitForPrint);
  window.addEventListener("hashchange", readAddress);
  readAddress();
})();
