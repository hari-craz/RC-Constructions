import AxeBuilder from '@axe-core/playwright';
import { expect, test, type Page } from '@playwright/test';

async function open(page: Page) {
  await page.goto('/#gallery');
  await expect(page.locator('#gallery-heading')).toBeVisible();
  await page.waitForTimeout(1200);
}

test.describe('Gallery', () => {
  test('sits between About and the process, and every photo loads', async ({ page }) => {
    await open(page);
    const ids = await page
      .locator('.sheet-stack > .sheet')
      .evaluateAll((els) => els.map((e) => e.id));
    expect(ids.slice(1, 4)).toEqual(['foundation', 'gallery', 'fitout']);
    const photos = page.locator('.gallery-photo');
    expect(await photos.count()).toBe(16);
    for (const photo of await photos.all()) {
      await photo.scrollIntoViewIfNeeded();
      await expect
        .poll(() => photo.evaluate((e: HTMLImageElement) => e.naturalWidth))
        .toBeGreaterThan(0);
    }
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - window.innerWidth,
    );
    expect(overflow).toBeLessThanOrEqual(0);
  });

  test('neither the photos nor the building are fetched before the first input', async ({
    page,
  }) => {
    const fetched: string[] = [];
    page.on('request', (request) => {
      const { pathname } = new URL(request.url());
      // The hero house is above the fold: its own pictures may come before the first input
      if (/\/(light-(small|large)|plants|still)-[^/]*\.webp$/.test(pathname)) return;
      if (/^\/projects\/|\/Building-|\.webp$/.test(pathname)) fetched.push(pathname);
    });
    await page.goto('/');
    await page.waitForLoadState('networkidle');
    expect(fetched).toEqual([]);
    await page.keyboard.press('Shift');
    await expect(page.locator('.gallery-photo').first()).toHaveAttribute('src', /webp$/);
    await expect(page.locator('.building-site-window')).toBeAttached();
  });

  test('covers the building window: the photos are on top across the whole width', async ({
    page,
    isMobile,
  }) => {
    test.skip(isMobile, 'The window is a side column on wide screens only');
    await open(page);
    const first = page.locator('.gallery-row').first();
    await first.scrollIntoViewIfNeeded();
    const box = await first.boundingBox();
    const width = page.viewportSize()?.width ?? 0;
    expect((box?.x ?? 0) + (box?.width ?? 0)).toBeGreaterThan(width * 0.9);
    const onTop = await page.evaluate(
      (point) => Boolean(document.elementFromPoint(point.x, point.y)?.closest('#gallery')),
      { x: width * 0.8, y: (box?.y ?? 0) + (box?.height ?? 0) / 2 },
    );
    expect(onTop).toBe(true);
  });

  test('a photo opens large; arrows step through; Escape returns to the photo', async ({
    page,
  }) => {
    await open(page);
    const first = page.locator('.gallery-btn').first();
    await first.scrollIntoViewIfNeeded();
    await first.click();
    const dialog = page.getByRole('dialog', { name: 'Photo' });
    await expect(dialog).toBeVisible();
    const caption = dialog.locator('.gallery-lightbox-caption span').first();
    const shown = (await caption.textContent()) ?? '';
    await page.keyboard.press('ArrowRight');
    await expect(caption).not.toHaveText(shown);
    await dialog.getByRole('button', { name: 'Previous' }).click();
    await expect(caption).toHaveText(shown);
    expect(
      (await new AxeBuilder({ page }).include('.gallery-lightbox').analyze()).violations,
    ).toEqual([]);
    await page.keyboard.press('Escape');
    await expect(dialog).toBeHidden();
    await expect(first).toBeFocused();
  });

  test('passes the accessibility audit', async ({ page }) => {
    await open(page);
    const result = await new AxeBuilder({ page }).include('#gallery').analyze();
    expect(result.violations).toEqual([]);
  });
});
