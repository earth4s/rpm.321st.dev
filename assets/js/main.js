"use strict";

const builds = [...document.querySelectorAll(".build")];
if (builds.length > 1) {
  const options = document.createElement("div");
  options.className = "channels";
  options.setAttribute("role", "group");
  options.setAttribute("aria-label", "Release channel");
  const buttons = builds.map((build) => {
    const button = document.createElement("button");
    button.textContent = build.querySelector("h3").textContent;
    button.setAttribute("aria-controls", build.id);
    button.addEventListener("click", () => {
      history.replaceState(null, "", "#" + build.id);
      selectChannel();
    });
    options.append(button);
    return button;
  });
  let selected = builds[0];
  function selectChannel() {
    const active = builds.find(b => "#" + b.id === location.hash) || selected;
    selected = active;
    builds.forEach((build, i) => {
      build.hidden = build !== active;
      buttons[i].setAttribute("aria-pressed", String(build === active));
    });
  }
  builds[0].before(options);
  document.documentElement.classList.add("has-switch");
  selectChannel();
  window.addEventListener("hashchange", selectChannel);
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
