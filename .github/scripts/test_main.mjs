import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import vm from "node:vm";

const source = readFileSync(new URL("../../assets/js/main.js", import.meta.url), "utf8");
function setup(hash = "", channels = ["stable", "nightly"]) {
  const listeners = {};
  const buttons = [];
  const builds = channels.map(id => ({ id, hidden: false,
    querySelector: () => ({ textContent: id }), before() {} }));
  const location = { hash };
  const document = {
    querySelectorAll: selector => selector === ".build" ? builds : [],
    documentElement: { classList: { add() {} } },
    createElement: tag => {
      const element = { attributes: {}, listeners: {},
        setAttribute(key, value) { this.attributes[key] = value; },
        addEventListener(event, fn) { this.listeners[event] = fn; }, append() {} };
      if (tag === "button") buttons.push(element);
      return element;
    }
  };
  vm.runInNewContext(source, { document, location, navigator: {},
    history: { replaceState(a, b, hash) { location.hash = hash; } },
    window: { addEventListener(event, fn) { listeners[event] = fn; } } });
  return { builds, buttons, location, listeners };
}
test("stable is the initial default", () => {
  const state = setup();
  assert.equal(state.builds[0].hidden, false);
  assert.equal(state.builds[1].hidden, true);
});
test("nightly deep link selects nightly", () => {
  const state = setup("#nightly");
  assert.equal(state.builds[1].hidden, false);
  assert.equal(state.buttons[1].attributes["aria-pressed"], "true");
});
test("skip link and unrelated fragments preserve selected nightly", () => {
  const state = setup();
  state.buttons[1].listeners.click();
  for (const hash of ["#main", "#installation", "", "#unknown"]) {
    state.location.hash = hash;
    state.listeners.hashchange();
    assert.equal(state.builds[1].hidden, false);
    assert.equal(state.builds[0].hidden, true);
    assert.equal(state.buttons[1].attributes["aria-pressed"], "true");
  }
});
test("known channel fragments still switch channels", () => {
  const state = setup("#nightly");
  state.location.hash = "#stable";
  state.listeners.hashchange();
  assert.equal(state.builds[0].hidden, false);
  state.buttons[1].listeners.click();
  assert.equal(state.location.hash, "#nightly");
  assert.equal(state.builds[1].hidden, false);
});
test("unknown initial fragment defaults to stable", () => {
  assert.equal(setup("#main").builds[0].hidden, false);
});
test("single-channel pages need no switch", () => {
  const state = setup("", ["nightly"]);
  assert.equal(state.buttons.length, 0);
  assert.equal(state.builds[0].hidden, false);
});
