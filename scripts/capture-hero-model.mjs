/* global document, window */
import { chromium } from '@playwright/test';
import fs from 'node:fs';
import path from 'node:path';

// usage: node scripts/capture-hero-model.mjs <out-dir>
// The hero house at four sizes: being put together, at rest, from six angles (desktop and phone),
// and coming apart with the scroll.
const out = process.argv[2] ?? 'docs/review/hero-house';
const base = process.env.BASE_URL || 'http://localhost:4173';
fs.mkdirSync(out, { recursive: true });

const SIZES = [
  [1904, 1080],
  [1440, 900],
  [768, 1024],
  [390, 844],
];
// Arrow keys pressed from the rest angle, 15 degrees a press (7.5 for the tilt)
const ANGLES = {
  front: { ArrowRight: 2 },
  side: { ArrowLeft: 4 },
  back: { ArrowRight: 14 },
  above: { ArrowDown: 4 },
};
const MORPH = [0.2, 0.45, 0.6, 0.7, 0.85, 1];

const browser = await chromium.launch();
for (const [w, h] of SIZES) {
  const page = await browser.newPage({ viewport: { width: w, height: h } });
  const shot = (name) => page.screenshot({ path: path.join(out, `${w}x${h}-${name}.png`) });
  const built = (share) =>
    page.waitForFunction(
      (v) => Number(document.querySelector('.hero-model-widget')?.dataset.built) >= v,
      share,
    );
  await page.goto(`${base}/`);
  for (const share of [0.3, 0.6, 1]) {
    await built(share);
    await shot(`intro-${share}`);
  }
  const stage = page.locator('.hero-model-stage');
  await stage.focus();
  await page.keyboard.press(' ');
  if (w === 1440 || w === 390) {
    for (const [name, keys] of Object.entries(ANGLES)) {
      const back = { ArrowRight: 'ArrowLeft', ArrowLeft: 'ArrowRight', ArrowDown: 'ArrowUp' };
      for (const [key, times] of Object.entries(keys)) {
        for (let i = 0; i < times; i++) await page.keyboard.press(key);
        await page.waitForTimeout(1400);
        await shot(name);
        for (let i = 0; i < times; i++) await page.keyboard.press(back[key]);
      }
      await page.waitForTimeout(1400);
    }
  }
  for (const m of MORPH) {
    await page.evaluate((v) => {
      const hero = document.getElementById('hero')?.offsetHeight ?? 0;
      window.scrollTo(0, hero - window.innerHeight + v * window.innerHeight);
    }, m);
    await page.waitForTimeout(1400);
    await shot(`scroll-${m}`);
  }
  await page.close();
}
await browser.close();
console.log('captured', out);
