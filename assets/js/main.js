"use strict";

if (navigator.clipboard) {
  for (const pre of document.querySelectorAll("pre")) {
    const box = document.createElement("div");
    box.className = "terminal";
    const button = document.createElement("button");
    button.textContent = "Copy";
    button.setAttribute("aria-live", "polite");
    button.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(pre.textContent);
        button.textContent = "Copied";
      } catch {
        button.textContent = "Select text to copy";
        window.getSelection().selectAllChildren(pre);
      }
      setTimeout(() => { button.textContent = "Copy"; }, 2200);
    });
    pre.before(box);
    box.append(button, pre);
  }
}
