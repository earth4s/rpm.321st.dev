import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';

const source = readFileSync(new URL('../../assets/js/main.js', import.meta.url), 'utf8');
function setup(clipboard) {
  const elements = [];
  const copied = [];
  let selections = 0;
  const pre = { textContent: 'sudo dnf install kavita', before() {} };
  const navigator = clipboard === 'missing' ? {} : {
    clipboard: { async writeText(text) {
      if (clipboard === 'fail') throw new Error('clipboard unavailable');
      copied.push(text);
    } }
  };
  vm.runInNewContext(source, {
    navigator, setTimeout() {},
    window: { getSelection: () => ({ selectAllChildren() { selections++; } }) },
    document: {
      querySelectorAll: () => [pre],
      createElement(tag) {
        const element = { tag, listeners: {}, setAttribute() {}, append() {},
          addEventListener(event, fn) { this.listeners[event] = fn; } };
        elements.push(element);
        return element;
      }
    }
  });
  return { elements, copied, selections: () => selections };
}
test('copy preserves the visible command exactly', async () => {
  const state = setup('ok');
  const button = state.elements.find(e => e.tag === 'button');
  await button.listeners.click();
  assert.deepEqual(state.copied, ['sudo dnf install kavita']);
  assert.equal(button.textContent, 'Copied');
});
test('clipboard failure selects text for manual copying', async () => {
  const state = setup('fail');
  const button = state.elements.find(e => e.tag === 'button');
  await button.listeners.click();
  assert.equal(state.selections(), 1);
  assert.equal(button.textContent, 'Select text to copy');
});
test('unsupported clipboard leaves commands readable', () => {
  assert.equal(setup('missing').elements.length, 0);
});
