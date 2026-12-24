import { expect, test, type Page, type TestInfo } from '@playwright/test';
import { STEPS } from './helpers/site.ts';

/*
 * Phase 15A: release candidate. Leftovers closed from the 14D list (see docs/DESIGN-REVIEW-phase-15a.md).
 */
const SIZES = [
  { width: 1440, height: 900 },
  { width: 390, height: 844 },
] as const;

const isReduced = (info: TestInfo) => info.project.use?.contextOptions?.reducedMotion === 'reduce';

const walkTo = async (page: Page, target: number) => {
  const from = await page.evaluate(() => window.scrollY);
  const step = 80 * Math.sign(target - from || 1);
  for (let y = from; Math.abs(target - y) > 80; y += step) {
    await page.evaluate((v) => window.scrollTo(0, v), y);
    await page.waitForTimeout(12);
  }
  await page.evaluate((v) => window.scrollTo(0, v), target);
  await page.waitForTimeout(400);
};

test.describe('Phase 15A: no JavaScript', () => {
  for (const size of SIZES) {
    test(`${size.width}x${size.height}: the static house shows, and the finished building shows after it`, async ({
      browser,
    }) => {
      const context = await browser.newContext({ javaScriptEnabled: false, viewport: size });
      const page = await context.newPage();
      await page.goto('/');
      const house = page.locator('.hero-model-static');
      const building = page.locator('.static-building-picture');
      await expect(house).toBeVisible();
      await expect(building).toBeVisible();
      expect(await house.evaluate((el: HTMLImageElement) => el.naturalWidth)).toBe(1000);
      // The building comes after the house, and neither runs past the screen width
      const [h, b] = await Promise.all([house.boundingBox(), building.boundingBox()]);
      expect(h && b && b.y >= h.y + h.height - 1, 'building is below the house').toBe(true);
      for (const box of [h, b]) {
        expect(box?.x ?? -1).toBeGreaterThanOrEqual(0);
        expect((box?.x ?? 0) + (box?.width ?? 0)).toBeLessThanOrEqual(size.width + 1);
      }
      // Finished: the picture is the last step of the build, it has loaded, and it is described
      const picture = await building.evaluate((el: HTMLImageElement) => ({
        src: el.currentSrc,
        width: el.naturalWidth,
        alt: el.alt,
      }));
      expect(picture.src).toContain(`-${STEPS[STEPS.length - 1]}`);
      expect(picture.width).toBeGreaterThan(1000);
      expect(picture.alt).toMatch(/finished building/i);
      // The contact line is still there under both
      await expect(page.getByRole('link', { name: /@/ }).first()).toBeVisible();
      await context.close();
    });
  }
});

test.describe('Phase 15A: text over the building', () => {
  test('390x844: no part of the building blinks while text scrolls over it', async ({
    page,
  }, testInfo) => {
    test.skip(isReduced(testInfo), 'Same drawing; the motion project covers it');
    test.setTimeout(90_000);
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto('/');
    await page.waitForTimeout(1500);
    await page.evaluate(() => window.scrollTo(0, 300));
    await page.waitForTimeout(1200);
    const structure = await page.evaluate(
      () => document.getElementById('structure')?.offsetTop ?? 0,
    );
    // Work goes on here, so parts may appear and move forward. A blink is a part that changes and
    // then changes back as more text scrolls over it
    await walkTo(page, structure + 300);
    const changed = await page.evaluate(async (start) => {
      const root = document.querySelector<HTMLElement>('.building-site-window');
      if (!root) return ['no site window'];
      const layers = [root, ...root.querySelectorAll('.building-scene, .building-picture')];
      const look = () =>
        layers.map((e) => {
          const c = getComputedStyle(e);
          return `${c.visibility} ${c.display} ${c.opacity} ${c.filter} ${c.transform}`;
        });
      const before = look();
      const built = () => `${root.dataset.scene}`;
      const steps = [built()];
      const seen = new Set<string>();
      for (let y = start; y < start + 600; y += 24) {
        window.scrollTo(0, y);
        await new Promise((resolve) => setTimeout(resolve, 60));
        look().forEach((value, i) => {
          if (value !== before[i]) seen.add(`${layers[i]?.className} changed to ${value}`);
        });
        const step = built();
        if (step === steps[steps.length - 1]) continue;
        // The build may move on here, never back
        if (steps.includes(step)) seen.add(`back to ${step}`);
        steps.push(step);
      }
      return [...seen];
    }, structure + 300);
    expect(changed).toEqual([]);
  });
});
