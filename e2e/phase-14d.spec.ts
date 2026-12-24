import AxeBuilder from '@axe-core/playwright';
import { expect, test } from '@playwright/test';
import { atMorph, fromTheBrowser, house, isReduced, openHero, walkTo } from './helpers/hero.ts';

/*
 * Phase 14D: the full-bleed background below 1024 px. (The house itself and the way it comes apart
 * are in hero-house.spec.ts.)
 */

test.describe('Phase 14D, part C: the full-bleed background below 1024 px', () => {
  for (const vp of [
    { width: 390, height: 844 },
    { width: 360, height: 640 },
    { width: 768, height: 1024 },
  ]) {
    test(`${vp.width}x${vp.height}: the house stands in the layer behind the text, the building fills the screen`, async ({
      page,
    }) => {
      await page.setViewportSize(vp);
      await openHero(page);
      const m = await page.evaluate(() => {
        const rect = (sel: string) => document.querySelector(sel)?.getBoundingClientRect();
        const head = rect('.hero-headline');
        const canvas = rect('.stage-house .hero-model-canvas');
        const building = rect('.building-site-window');
        const top = document.elementFromPoint(
          (head?.left ?? 0) + (head?.width ?? 0) * 0.3,
          (head?.top ?? 0) + (head?.height ?? 0) / 2,
        );
        return {
          canvas: canvas && [canvas.left, canvas.top, canvas.width, canvas.height],
          overHeadline: top?.closest('.hero-headline') !== null,
          scrollW: document.documentElement.scrollWidth,
          decorative: ['.stage-house', '.stage-backdrop'].map((s) => {
            const el = document.querySelector(s);
            return (
              el !== null &&
              getComputedStyle(el).pointerEvents === 'none' &&
              el.getAttribute('aria-hidden') === 'true'
            );
          }),
          building: building && [building.width, building.height],
        };
      });
      expect((await house(page)).host).toBe('layer');
      expect(m.canvas).toEqual([0, 0, vp.width, vp.height]);
      expect(m.overHeadline).toBe(true);
      expect(m.scrollW).toBeLessThanOrEqual(vp.width);
      expect(m.decorative).toEqual([true, true]);
      if (m.building) {
        expect(m.building[0]).toBeGreaterThanOrEqual(vp.width - 1);
        expect(m.building[1]).toBeGreaterThanOrEqual(vp.height * 0.95);
      }
    });
  }

  test('the switch at 1024 is clean: stacked sheets and a side window from 1024, flowing sheets and a full-screen layer below', async ({
    page,
  }, testInfo) => {
    test.skip(isReduced(testInfo), 'Layout switch is the same; motion project covers it');
    for (const [width, narrow] of [
      [1024, false],
      [1023, true],
      [1280, false],
      [820, true],
    ] as const) {
      await page.setViewportSize({ width, height: 768 });
      await openHero(page);
      await page.waitForTimeout(1200);
      const m = await page.evaluate(() => {
        const about = document.getElementById('foundation');
        const win = document.querySelector('.building-site-window')?.getBoundingClientRect();
        return {
          position: about ? getComputedStyle(about).position : '',
          scrollW: document.documentElement.scrollWidth,
          innerW: window.innerWidth,
          host: document.querySelector('.hero-model-widget')?.getAttribute('data-host'),
          backdrop: getComputedStyle(document.querySelector('.stage-backdrop') as Element).display,
          winLeft: win ? win.left : -1,
        };
      });
      expect(m.scrollW, `${width}: no sideways scroll`).toBeLessThanOrEqual(m.innerW);
      expect(m.position, `${width}: sheet position`).toBe(narrow ? 'relative' : 'sticky');
      expect(m.host, `${width}: house host`).toBe(narrow ? 'layer' : 'hero');
      expect(m.backdrop, `${width}: backdrop`).toBe(narrow ? 'block' : 'none');
    }
    // Rotating a tablet from portrait to landscape does not jump the page
    await page.setViewportSize({ width: 768, height: 1024 });
    await openHero(page);
    await page.waitForTimeout(800);
    await page.setViewportSize({ width: 1024, height: 768 });
    await page.waitForTimeout(800);
    expect(await page.evaluate(() => window.scrollY)).toBe(0);
  });

  for (const vp of [
    { width: 390, height: 844 },
    { width: 768, height: 1024 },
  ]) {
    test(`${vp.width}x${vp.height}: text keeps its contrast over the background at every scroll position`, async ({
      page,
    }, testInfo) => {
      test.skip(isReduced(testInfo), 'Same layout; the motion project samples it');
      test.setTimeout(240_000);
      await page.setViewportSize(vp);
      await page.goto('/');
      await page.waitForTimeout(1500);
      const end = await page.evaluate(
        () => (document.getElementById('founder')?.offsetTop ?? 0) - window.innerHeight,
      );
      const heroH = await page.evaluate(() => document.getElementById('hero')?.offsetHeight ?? 0);
      // From the page top to the end of Projects. The hero is read over the house and checked on its
      // own; the short stretch where the backdrop turns from concrete to formwork carries no text
      // (the hero text has faded and About has not arrived) and is stepped over.
      const positions: number[] = [0];
      // While the house comes apart behind the arriving About text
      for (const m of [0.7, 0.85]) positions.push(await atMorph(page, m));
      for (let y = heroH; y < end; y += Math.round(vp.height * 0.45)) positions.push(y);
      positions.push(end);

      const failures: string[] = [];
      let sampled = 0;
      for (const y of positions) {
        await walkTo(page, y);
        // Text colour of every visible text block, measured before the text is hidden
        const blocks = await page.evaluate(() => {
          const nav = document.querySelector('.nav-bar')?.getBoundingClientRect().bottom ?? 0;
          const out: {
            text: string;
            x: number;
            y: number;
            w: number;
            h: number;
            color: number[];
            large: boolean;
          }[] = [];
          // Resolve a computed colour (possibly a colour mix) to RGB through a canvas
          const ctx = document.createElement('canvas').getContext('2d');
          const resolve = (value: string) => {
            if (!ctx) return [0, 0, 0];
            ctx.fillStyle = '#000';
            ctx.fillStyle = value;
            ctx.fillRect(0, 0, 1, 1);
            return [...ctx.getImageData(0, 0, 1, 1).data].slice(0, 3);
          };
          const scope = [
            ...document.querySelectorAll(
              '#hero .hero-headline, #hero .hero-tagline, .sheet-stage :is(h1,h2,h3,p,li,span,td,div)',
            ),
          ];
          for (const el of scope) {
            const own = [...el.childNodes].some(
              (n) => n.nodeType === 3 && (n.textContent ?? '').trim().length > 0,
            );
            if (!own) continue;
            const cs = getComputedStyle(el);
            // Faded out itself, or as part of a block that has faded out (the hero text)
            if (!el.checkVisibility({ opacityProperty: true, visibilityProperty: true })) continue;
            const range = document.createRange();
            range.selectNodeContents(el);
            for (const r of range.getClientRects()) {
              const top = Math.max(r.top, nav + 1);
              const bottom = Math.min(r.bottom, window.innerHeight);
              if (bottom - top < 4 || r.width < 4) continue;
              const px = parseFloat(cs.fontSize);
              const weight = Number(cs.fontWeight);
              out.push({
                text: (el.textContent ?? '').trim().slice(0, 28),
                x: r.left,
                y: top,
                w: r.width,
                h: bottom - top,
                color: resolve(cs.color),
                large: px >= 24 || (px >= 18.66 && weight >= 700),
              });
            }
          }
          return out;
        });
        // Hide all text, then read the pixels that were behind it
        // (a constructed sheet: the container's security policy blocks added style elements)
        await page.evaluate(() => {
          const sheet = new CSSStyleSheet();
          sheet.replaceSync(
            '*{color:transparent !important;text-shadow:none !important;caret-color:transparent !important}',
          );
          document.adoptedStyleSheets = [sheet];
        });
        await page.waitForTimeout(120);
        const png = await page.screenshot();
        await page.evaluate(() => {
          document.adoptedStyleSheets = [];
        });
        const worst = await page.evaluate(
          async ([b64, list]) => {
            // Not fetched: the container's security policy blocks data addresses
            const blob = new Blob([Uint8Array.from(atob(b64), (c) => c.charCodeAt(0))]);
            const bmp = await createImageBitmap(blob);
            const c = document.createElement('canvas');
            c.width = bmp.width;
            c.height = bmp.height;
            const ctx = c.getContext('2d');
            if (!ctx) return [];
            ctx.drawImage(bmp, 0, 0);
            const scale = bmp.width / window.innerWidth;
            const lumOf = (rgb: number[]) => {
              const f = (v: number) => {
                const k = v / 255;
                return k <= 0.03928 ? k / 12.92 : ((k + 0.055) / 1.055) ** 2.4;
              };
              return 0.2126 * f(rgb[0] ?? 0) + 0.7152 * f(rgb[1] ?? 0) + 0.0722 * f(rgb[2] ?? 0);
            };
            const results: { text: string; ratio: number; large: boolean }[] = [];
            for (const b of list as {
              text: string;
              x: number;
              y: number;
              w: number;
              h: number;
              color: number[];
              large: boolean;
            }[]) {
              const fg = lumOf(b.color);
              let min = Infinity;
              for (let yy = b.y + 1; yy < b.y + b.h; yy += 3) {
                for (let xx = b.x + 1; xx < b.x + b.w; xx += 3) {
                  const d = ctx.getImageData(
                    Math.round(xx * scale),
                    Math.round(yy * scale),
                    1,
                    1,
                  ).data;
                  const bg = lumOf([d[0] ?? 0, d[1] ?? 0, d[2] ?? 0]);
                  const ratio = (Math.max(fg, bg) + 0.05) / (Math.min(fg, bg) + 0.05);
                  if (ratio < min) min = ratio;
                }
              }
              results.push({ text: b.text, ratio: min, large: b.large });
            }
            return results;
          },
          [png.toString('base64'), blocks] as const,
        );
        for (const r of worst) {
          sampled += 1;
          const need = r.large ? 3 : 4.5;
          if (r.ratio < need) failures.push(`y=${y} "${r.text}" ${r.ratio.toFixed(2)} < ${need}`);
        }
      }
      expect(sampled, 'text blocks were sampled').toBeGreaterThan(40);
      expect(failures).toEqual([]);
    });
  }

  test('no console errors, and axe finds nothing, with the house and then the building behind the text', async ({
    page,
    browserName,
  }) => {
    const errors: string[] = [];
    page.on('console', (m) => {
      if (fromTheBrowser(m, browserName)) return;
      if (m.type() === 'error' || m.type() === 'warning') errors.push(m.text());
    });
    for (const vp of [
      { width: 390, height: 844 },
      { width: 1440, height: 900 },
    ]) {
      await page.setViewportSize(vp);
      await openHero(page);
      await page.waitForTimeout(1800);
      expect((await new AxeBuilder({ page }).analyze()).violations, `${vp.width} hero`).toEqual([]);
      await page.goto('about:blank');
      await page.goto('/#fitout');
      await page.waitForTimeout(2000);
      expect((await new AxeBuilder({ page }).analyze()).violations, `${vp.width} process`).toEqual(
        [],
      );
    }
    expect(errors).toEqual([]);
  });
});
