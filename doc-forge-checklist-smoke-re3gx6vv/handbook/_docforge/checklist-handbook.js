(() => {
  "use strict";

  const handbook = document.querySelector("#checklist-handbook");
  if (!handbook) return;

  const boxes = Array.from(handbook.querySelectorAll("input.task-checkbox[data-task-id]"));
  const taskIds = new Set(boxes.map((box) => box.dataset.taskId));
  const summary = document.querySelector("#progress-summary");
  const progress = document.querySelector("#overall-progress");
  const status = document.querySelector("#progress-status");
  const filterButton = document.querySelector("#show-incomplete");
  const storageKey = `doc-forge.checklist.v1:${handbook.dataset.handbookId}`;
  const format = "doc-forge-checklist-progress";
  let onlyIncomplete = false;
  let storageAvailable = true;

  function announce(message, kind = "") {
    if (!status) return;
    status.textContent = message;
    status.dataset.kind = kind;
  }

  function checkedItems() {
    return Object.fromEntries(boxes.map((box) => [box.dataset.taskId, box.checked]));
  }

  function progressFile() {
    return {
      format,
      version: 1,
      handbook: handbook.dataset.handbookId,
      completed: checkedItems(),
    };
  }

  function validateProgress(data, allowMissingCompleted = false) {
    if (!data || typeof data !== "object" || Array.isArray(data)) {
      throw new Error("进度文件格式不正确。");
    }
    if (data.format !== format || data.version !== 1 || data.handbook !== handbook.dataset.handbookId) {
      throw new Error("这份进度文件不属于当前版本的手册。");
    }

    const completed = data.completed === undefined && allowMissingCompleted ? {} : data.completed;
    if (!completed || typeof completed !== "object" || Array.isArray(completed)) {
      throw new Error("进度文件格式不正确。");
    }
    for (const [taskId, value] of Object.entries(completed)) {
      if (!taskIds.has(taskId)) {
        throw new Error("进度文件包含当前手册中不存在的任务。");
      }
      if (typeof value !== "boolean") {
        throw new Error("进度文件中的任务状态必须是布尔值。");
      }
    }
    if (!allowMissingCompleted && Object.keys(completed).length !== taskIds.size) {
      throw new Error("进度文件不完整，请选择从这份手册导出的 JSON 文件。");
    }
    return completed;
  }

  function save() {
    try {
      window.localStorage.setItem(storageKey, JSON.stringify(progressFile()));
      storageAvailable = true;
    } catch (_error) {
      storageAvailable = false;
      announce("浏览器未允许本地存储；关闭页面后进度可能无法保留，请导出 JSON 备份。", "error");
    }
  }

  function updateView() {
    const done = boxes.filter((box) => box.checked).length;
    const total = boxes.length;
    const percent = total ? Math.round((done / total) * 100) : 0;
    if (summary) summary.textContent = `已完成 ${done} / ${total} 项（${percent}%）`;
    if (progress) progress.value = done;

    const counts = new Map();
    for (const box of boxes) {
      const ids = JSON.parse(box.dataset.sectionIds || '["unsectioned"]');
      for (const id of ids) {
        const current = counts.get(id) || { done: 0, total: 0 };
        current.total += 1;
        if (box.checked) current.done += 1;
        counts.set(id, current);
      }

      const item = box.closest("li[data-task-row]");
      const label = box.closest("[data-task-label]");
      const itemBoxes = item ? Array.from(item.querySelectorAll("input.task-checkbox")) : [box];
      const hasIncompleteTask = itemBoxes.some((child) => !child.checked);
      // Keep a completed parent task visible as context when one of its nested
      // tasks is still outstanding; otherwise the child appears detached.
      if (label) label.hidden = onlyIncomplete && box.checked && !hasIncompleteTask;
      if (item) item.hidden = onlyIncomplete && !hasIncompleteTask;
    }

    for (const badge of document.querySelectorAll("[data-section-progress]")) {
      const section = counts.get(badge.dataset.sectionProgress);
      if (!section) continue;
      const sectionPercent = Math.round((section.done / section.total) * 100);
      const isUnsectioned = badge.dataset.sectionProgress === "unsectioned";
      const label = isUnsectioned ? (badge.dataset.sectionLabel || "未分章清单") : "本章";
      badge.textContent = `${label} ${section.done} / ${section.total} 项（${sectionPercent}%）`;
      badge.setAttribute("aria-label", `${label}完成 ${section.done} / ${section.total} 项，${sectionPercent}%`);
    }

    if (filterButton) {
      filterButton.setAttribute("aria-pressed", String(onlyIncomplete));
      filterButton.textContent = onlyIncomplete ? "显示全部任务" : "只看未完成";
    }
  }

  function restore() {
    let saved;
    try {
      saved = window.localStorage.getItem(storageKey);
    } catch (_error) {
      storageAvailable = false;
      announce("浏览器未允许读取本地进度；当前勾选仍可使用，关闭页面后可能无法保留。", "error");
      return;
    }
    if (!saved) return;

    try {
      const completed = validateProgress(JSON.parse(saved), true);
      for (const box of boxes) box.checked = completed[box.dataset.taskId] === true;
    } catch (_error) {
      announce("本机保存的进度格式无效，已忽略。", "error");
    }
  }

  function saveAndRefresh(message, kind = "") {
    updateView();
    save();
    if (message && storageAvailable) announce(message, kind);
  }

  for (const box of boxes) {
    box.addEventListener("change", () => saveAndRefresh("进度已保存在本机此浏览器中。"));
  }

  document.querySelector("#clear-progress")?.addEventListener("click", () => {
    if (boxes.some((box) => box.checked) && !window.confirm("要清空这份手册在本机保存的全部勾选进度吗？此操作无法撤销。")) {
      return;
    }
    for (const box of boxes) box.checked = false;
    saveAndRefresh("已清空本份手册的勾选进度。", "success");
  });

  filterButton?.addEventListener("click", () => {
    onlyIncomplete = !onlyIncomplete;
    updateView();
  });

  document.querySelector("#export-progress")?.addEventListener("click", () => {
    const blob = new Blob([JSON.stringify(progressFile(), null, 2) + "\n"], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `checklist-progress-${handbook.dataset.handbookId.slice(0, 8)}.json`;
    document.body.append(link);
    link.click();
    link.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    announce("进度 JSON 已导出，可在另一份相同手册中导入。", "success");
  });

  document.querySelector("#import-progress")?.addEventListener("change", async (event) => {
    const input = event.currentTarget;
    const file = input.files?.[0];
    if (!file) return;
    try {
      let data;
      try {
        data = JSON.parse(await file.text());
      } catch (_error) {
        throw new Error("无法读取进度文件，请选择有效的 JSON 文件。");
      }
      const completed = validateProgress(data);
      for (const box of boxes) box.checked = completed[box.dataset.taskId] === true;
      saveAndRefresh("进度已导入并保存在本机。", "success");
    } catch (error) {
      announce(error.message || "无法读取进度文件。", "error");
    } finally {
      input.value = "";
    }
  });

  document.querySelector("#print-handbook")?.addEventListener("click", () => window.print());

  restore();
  updateView();
})();
