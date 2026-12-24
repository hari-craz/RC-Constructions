import AxeBuilder from '@axe-core/playwright';
import { expect, test } from '@playwright/test';

test.describe('Phase 4 — Pinned Hero & 3D house', () => {
  test.beforeEach(async ({ page }) => {
    await page.goto('/');
    await page.waitForLoadState('networkidle');
  });

  test('renders hero headline, tagline, and CTA button with zero axe violations', async ({
    page,
  }) => {
    // Check main headline
    const headline = page.locator('.hero-headline');
    await expect(headline).toBeVisible();
    await expect(headline).toContainText('RC');
    await expect(headline).toContainText('Constructions');

    // Check tagline and CTA button
    const tagline = page.locator('.hero-tagline');
    await expect(tagline).toBeVisible();
    await expect(tagline).toHaveText('We build homes, offices, factories and roads.');

    const cta = page.getByRole('link', { name: 'Request a quote' });
    await expect(cta).toBeVisible();
    await expect(cta).toHaveAttribute('href', '#contact');

    // Axe audit on Hero
    const scanResults = await new AxeBuilder({ page }).analyze();
    expect(scanResults.violations).toEqual([]);
  });

  test('a phone held sideways: the whole headline and the button are clear of the header', async ({
    page,
  }) => {
    for (const [width, height] of [
      [932, 430],
      [812, 375],
      [667, 375],
      [640, 360],
    ] as const) {
      await page.setViewportSize({ width, height });
      const at = () =>
        page.evaluate(() => {
          const box = (selector: string) =>
            (document.querySelector(selector) as Element).getBoundingClientRect();
          return {
            clear: box('.hero-headline').top - box('.nav-bar').bottom,
            left: window.innerHeight - box('.hero-cta-group').bottom,
          };
        });
      // The page may still be laying itself out for the new size
      await expect
        .poll(
          async () => {
            const { clear, left } = await at();
            return Math.min(clear, left);
          },
          { message: `${width}x${height}` },
        )
        .toBeGreaterThan(8);
    }
  });

  test('nav bar switches tone when scrolling from hero to about', async ({ page }, testInfo) => {
    // Only test live tone change on non-reduced-motion desktop Chrome
    if (testInfo.project.use?.contextOptions?.reducedMotion === 'reduce') {
      test.skip();
    }

    const nav = page.locator('.nav-bar');
    // Initially on hero (concrete sheet): dark ink
    await expect(nav).toHaveAttribute('data-tone', 'concrete');

    // Scroll down to #about section (formwork-dark sheet)
    const about = page.locator('#foundation');
    await about.scrollIntoViewIfNeeded();
    await page.waitForTimeout(600);

    // Nav should switch to light ink over dark sheet
    await expect(nav).toHaveAttribute('data-tone', 'light');
    await expect(nav).toHaveAttribute('data-window', 'on');
  });
});
