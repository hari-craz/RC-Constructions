import { chromium } from '@playwright/test';

// usage: node scripts/measure-model-frame.mjs [base-url] [cpu-slowdown=4]
// Cost of one drawn frame of the hero house on the main thread, at a CPU slowdown, while it turns by
// itself and while it is dragged. The widget publishes the mean of the last quarter of a second
// (data-frame-ms); this prints the median and the largest of the samples.
const base = process.argv[2] ?? 'http://localhost:4173';
const rate = Number(process.argv[3] ?? 4);
const median = (a) => [...a].sort((x, y) => x - y)[Math.floor(a.length / 2)];
const browser = await chromium.launch();
for (const [w, h] of [
  [1440, 900],
  [390, 844],
  [768, 1024],
]) {
  for (const mode of ['auto-rotate', 'drag']) {
    const page = await browser.newPage({ viewport: { width: w, height: h } });
    const cdp = await page.context().newCDPSession(page);
    await page.goto(`${base}/`);
    await page.locator('.hero-model-widget').waitFor();
    await page.waitForTimeout(5400);
    await cdp.send('Emulation.setCPUThrottlingRate', { rate });
    const widget = page.locator('.hero-model-widget');
    let box = null;
    if (mode === 'drag') {
      box = await page.locator('.hero-model-stage').boundingBox();
      await page.mouse.move(
        (box?.x ?? 0) + (box?.width ?? 0) / 2,
        (box?.y ?? 0) + (box?.height ?? 0) / 2,
      );
      await page.mouse.down();
    }
    const means = [];
    for (let i = 0; i < 8; i++) {
      if (mode === 'drag') {
        const cx = (box?.x ?? 0) + (box?.width ?? 0) / 2;
        const cy = (box?.y ?? 0) + (box?.height ?? 0) / 2;
        for (let k = 0; k < 40; k++) {
          const t = (i * 40 + k) / 9;
          await page.mouse.move(cx + Math.cos(t) * 90, cy + Math.sin(t) * 60);
          await page.waitForTimeout(25);
        }
      } else await page.waitForTimeout(1100);
      const d = await widget.evaluate((e) => [e.dataset.frameMs]);
      if (d[0] !== undefined && Number(d[0]) > 0) {
        means.push(Number(d[0]));
      }
    }
    if (mode === 'drag') await page.mouse.up();
    console.log(
      `${w}x${h} x${rate} ${mode}: median ${median(means)} ms, largest ${Math.max(...means)} ms (${means.length} samples)`,
    );
    await page.close();
  }
}
await browser.close();
