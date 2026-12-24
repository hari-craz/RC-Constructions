import type { ConsoleMessage, Page, TestInfo } from '@playwright/test';

export const isReduced = (info: TestInfo) =>
  info.project.use?.contextOptions?.reducedMotion === 'reduce';

/** Opens the page and waits until the house is on screen (and, with `whole`, put together). */
export async function openHero(page: Page, whole = true) {
  await page.goto('/');
  await page.waitForFunction(
    () => document.querySelector('.hero-model-widget[data-hero-model="live"]') !== null,
    null,
    { timeout: 30_000 },
  );
  if (whole) {
    await page.waitForFunction(
      () => document.querySelector<HTMLElement>('.hero-model-widget')?.dataset.built === '1.000',
      null,
      { timeout: 30_000 },
    );
  }
}

/** What the house publishes about itself. */
export const house = (page: Page) =>
  page.locator('.hero-model-widget').evaluate((el) => {
    const d = (el as HTMLElement).dataset;
    const canvas = document.querySelector<HTMLElement>('.hero-model-canvas');
    return {
      turn: Number(d.turn),
      tilt: Number(d.tilt),
      auto: d.auto === 'true',
      paused: d.paused === 'true',
      built: Number(d.built),
      apart: Number(d.apart),
      plinth: Number(d.plinth),
      dim: Number(d.dim),
      host: d.host,
      inert: (el as HTMLElement).inert,
      shown: canvas !== null && getComputedStyle(canvas).display !== 'none',
    };
  });

export const wrap = (a: number) => ((((a + 180) % 360) + 360) % 360) - 180;

export const scrollTo = (page: Page, y: number) =>
  page.evaluate((v) => {
    const lenis = (
      window as unknown as {
        __lenis?: { scrollTo: (y: number, o: { immediate: boolean }) => void };
      }
    ).__lenis;
    if (lenis) lenis.scrollTo(v, { immediate: true });
    else window.scrollTo(0, v);
  }, y);

export const morphValue = (page: Page) =>
  page.evaluate(() => Number(document.documentElement.dataset.morphProgress));

/** Walk to a scroll position in small steps so every scrubbed part sees steady progress. */
export async function walkTo(page: Page, target: number) {
  const from = await page.evaluate(() => window.scrollY);
  const step = 80 * Math.sign(target - from || 1);
  for (let y = from; Math.abs(target - y) > 80; y += step) {
    await scrollTo(page, y);
    await page.waitForTimeout(12);
  }
  await scrollTo(page, target);
  // Wait on real signals, not a timeout: the published morph value has caught up with the scroll
  // position, and two frames have been drawn since (the house is redrawn from the morph)
  await page.waitForFunction((y) => {
    const hero = document.getElementById('hero')?.offsetHeight ?? 0;
    const vh = window.innerHeight;
    const m = Math.max(0, Math.min(1, (y - (hero - vh)) / vh));
    return Math.abs(Number(document.documentElement.dataset.morphProgress) - m) < 0.01;
  }, target);
  await page.evaluate(
    () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))),
  );
  await page.waitForTimeout(260);
}

/** Scroll position at which the morph has the given value (0 to 1 and beyond for scroll past it). */
export const atMorph = (page: Page, m: number) =>
  page.evaluate((v) => {
    const hero = document.getElementById('hero')?.offsetHeight ?? 0;
    return Math.round(hero - window.innerHeight + v * window.innerHeight);
  }, m);

/** Space pauses the house, for tests that compare it with itself. */
export async function pause(page: Page) {
  await page.locator('.hero-model-stage').focus();
  await page.keyboard.press(' ');
  await page.waitForFunction(
    () =>
      document.querySelector<HTMLElement>('.hero-model-widget')?.dataset.paused === 'true' &&
      document.querySelector<HTMLElement>('.hero-model-widget')?.dataset.auto === 'false',
  );
}

/** Messages of the test browsers themselves, not of the site. */
export function fromTheBrowser(m: ConsoleMessage, browserName: string) {
  const text = m.text();
  return (
    // Playwright's WebKit build on Windows reports the (used) font preloads as unused
    (browserName === 'webkit' && /preloaded using link preload but not used/.test(text)) ||
    // Firefox's advisory about scroll-linked effects is about the design (a scrubbed building)
    (browserName === 'firefox' && /scroll-linked positioning effect/.test(text)) ||
    // Headless Chromium has no graphics card: it copies the canvas back from a software driver
    (browserName === 'chromium' && /GL Driver Message .*GPU stall due to ReadPixels/.test(text))
  );
}
