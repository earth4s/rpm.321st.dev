// Render the actual built site in Chromium at desktop and mobile sizes.
const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const os = require('node:os');

(async () => {
  const root = path.resolve('_site');
  const primary = fs.readFileSync(path.join(root, 'kavita/keys/FINGERPRINT'), 'utf8').trim();
  const signer = fs.readFileSync(path.join(root, 'kavita/keys/SIGNING-FINGERPRINT'), 'utf8').trim();
  const browser = await chromium.launch({ headless: true,
    ...(process.env.CHROMIUM_EXECUTABLE_PATH ? { executablePath: process.env.CHROMIUM_EXECUTABLE_PATH } : {}) });
  const screenshots = process.env.SCREENSHOT_DIR || fs.mkdtempSync(path.join(os.tmpdir(), 'gpg-layout-'));
  fs.mkdirSync(screenshots, { recursive: true });
  try {
    for (const colorScheme of ['light', 'dark']) {
      for (const width of [1440, 1024, 390, 320]) {
        const context = await browser.newContext({ viewport: { width, height: 1000 }, colorScheme });
        await context.grantPermissions(['clipboard-read', 'clipboard-write'], { origin: 'http://localhost' });
        const page = await context.newPage();
        const errors = [];
        page.on('pageerror', error => errors.push(error.message));
        await page.route('http://localhost/**', async route => {
          let pathname = new URL(route.request().url()).pathname;
          if (pathname.endsWith('/')) pathname += 'index.html';
          const filename = path.resolve(root, '.' + pathname);
          if (!filename.startsWith(root + path.sep) || !fs.existsSync(filename)) {
            await route.fulfill({ status: 404, body: 'Not found' });
          } else {
            await route.fulfill({ path: filename });
          }
        });
        for (const pathname of ['/', '/kavita/keys/']) {
          await page.goto('http://localhost' + pathname);
          const body = await page.locator('body').innerText();
          assert(!body.includes(signer));
          assert(!/signing subkey|SIGNING-FINGERPRINT|rotation|upcoming|archived/i.test(body));
          const value = page.locator('.gpg-key code');
          assert.equal(await value.count(), 1);
          assert.equal(await value.textContent(), primary);
          assert.equal(await page.getByText('GPG Key Fingerprint', { exact: true }).count(), 1);
          const geometry = await value.evaluate(element => {
            const range = document.createRange();
            range.selectNodeContents(element);
            return { lines: range.getClientRects().length,
              whiteSpace: getComputedStyle(element).whiteSpace,
              documentWidth: document.documentElement.scrollWidth,
              viewportWidth: innerWidth, clientWidth: element.clientWidth,
              scrollWidth: element.scrollWidth };
          });
          assert.equal(geometry.lines, 1);
          assert.equal(geometry.whiteSpace, 'nowrap');
          assert(geometry.documentWidth <= geometry.viewportWidth + 1, JSON.stringify(geometry));
          if (width >= 1024 && pathname === '/kavita/keys/') {
            assert(geometry.scrollWidth <= geometry.clientWidth + 1);
          }
          const button = page.getByRole('button', { name: 'Copy GPG key fingerprint', exact: true });
          const bounds = await button.boundingBox();
          assert(bounds.height >= 44 && bounds.width >= 44);
          await button.click();
          assert.equal(await page.evaluate(() => navigator.clipboard.readText()), primary);
          assert.equal(await page.getByRole('status').innerText(), 'Fingerprint copied.');
          if (pathname === '/kavita/keys/') {
            const download = page.locator('a[download]');
            assert.equal(await download.count(), 1);
            assert.equal(await download.getAttribute('href'), 'RPM-GPG-KEY-321st');
            if ([1440, 390].includes(width)) {
              await page.screenshot({ path: path.join(screenshots, `key-${width}-${colorScheme}.png`), fullPage: true });
            }
          }
          assert.deepEqual(errors, []);
          console.log(`${pathname} ${width}px ${colorScheme}: one primary fingerprint, contained layout, copy passed`);
        }
        await context.close();
      }
    }
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exit(1); });
