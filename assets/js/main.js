"use strict";

for (const button of document.querySelectorAll("[data-copy-fingerprint]")) {
  const fingerprint = document.getElementById(button.dataset.copyFingerprint);
  const status = document.getElementById(button.dataset.copyStatus);
  if (!fingerprint || !status) continue;
  button.addEventListener("click", async () => {
    try {
      if (!navigator.clipboard?.writeText) throw new Error("Clipboard unavailable");
      await navigator.clipboard.writeText(fingerprint.textContent);
      button.textContent = "Copied";
      status.textContent = "Fingerprint copied.";
    } catch {
      window.getSelection()?.selectAllChildren(fingerprint);
      status.textContent = "Select the fingerprint and copy it.";
    }
    setTimeout(() => { button.textContent = "Copy"; }, 2200);
  });
}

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
