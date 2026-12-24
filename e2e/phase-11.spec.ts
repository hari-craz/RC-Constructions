import { expect, test, type Page } from '@playwright/test';
import {
  FRAME,
  GROUND_Y,
  lastStepOfPart,
  litRooms,
  sitePicture,
  stepIndex,
  STEPS,
  waitForStep,
} from './helpers/site.ts';

const SURFACE = 'rgb(35, 38, 34)';
const AMBER = 'rgb(227, 179, 65)';
const STAGE_IDS = ['foundation', 'structure', 'envelope', 'fitout', 'completion'] as const;
const SECTION_IDS = ['hero', ...STAGE_IDS, 'founder', 'contact'] as const;

async function open(page: Page, id: string) {
  // A hash-only navigation would not reload; start from a blank page so each anchor is a fresh seek
  await page.goto('about:blank');
  await page.goto(`/#${id}`);
  await page.waitForTimeout(1600);
}

/** Wait until the scrubbed timelines are all set up: the published state stops changing. */
async function settled(page: Page) {
  let last = '';
  await expect
    .poll(
      async () => {
        const root = page.locator('.building-site-window');
        const now = (await root.getAttribute('data-part-progress')) ?? '';
        const same = now === last;
        last = now;
        return same;
      },
      { intervals: [700], timeout: 15_000 },
    )
    .toBe(true);
}

test.describe('Phase 11 — building as protagonist', () => {
  test('site window: constant surface, building fills at least 55% x 60% of the viewport', async ({
    page,
    isMobile,
  }) => {
    test.skip(isMobile, 'Desktop window geometry');
    // Three viewports x five anchors, each a fresh seek
    test.setTimeout(120_000);
    for (const viewport of [
      { width: 1440, height: 900 },
      { width: 1904, height: 1080 },
      { width: 2560, height: 1080 },
    ]) {
      await page.setViewportSize(viewport);
      for (const id of STAGE_IDS) {
        await open(page, id);
        const { window: win, unit, x0, y0 } = await sitePicture(page);
        expect(win.width).toBeGreaterThanOrEqual(viewport.width * 0.55);
        expect(win.height).toBeGreaterThanOrEqual(viewport.height * 0.6);
        const bg = await page
          .locator('.building-site-window')
          .evaluate((el) => getComputedStyle(el).backgroundColor);
        expect(bg).toBe(SURFACE);
        // The picture reaches every edge of the window (it runs 1400 by 1420 units from -140, -420)
        expect(x0 - 140 * unit).toBeLessThanOrEqual(win.left + 1);
        expect(x0 + 1260 * unit).toBeGreaterThanOrEqual(win.left + win.width - 1);
        expect(y0 - 420 * unit).toBeLessThanOrEqual(win.top + 1);
        expect(y0 + 1000 * unit).toBeGreaterThanOrEqual(win.top + win.height - 1);
        // The building spans at least 70% of the window width
        expect(
          ((FRAME.right - FRAME.left) * unit) / win.width,
          `${viewport.width}: building/window width`,
        ).toBeGreaterThanOrEqual(0.7);
      }
    }
  });

  test('mobile: a full-screen fixed layer, the building at least 80% of its width, low in it', async ({
    page,
    isMobile,
  }) => {
    test.skip(!isMobile, 'Mobile layer');
    await open(page, 'structure');
    const box = await page.locator('.building-site-window').boundingBox();
    const size = page.viewportSize() ?? { width: 0, height: 0 };
    expect(box?.x ?? -1).toBe(0);
    expect(box?.y ?? -1).toBe(0);
    expect(box?.width ?? 0).toBeGreaterThanOrEqual(size.width - 1);
    expect(box?.height ?? 0).toBeGreaterThanOrEqual(size.height * 0.9);
    // The building spans at least 80% of the screen width, with its ground line in the lower half
    const { window: win, unit, y0 } = await sitePicture(page);
    expect(((FRAME.right - FRAME.left) * unit) / win.width).toBeGreaterThanOrEqual(0.8);
    const ground = (y0 + GROUND_Y * unit - win.top) / win.height;
    expect(ground).toBeGreaterThan(0.4);
    expect(ground).toBeLessThan(0.75);
  });

  test('each stage is complete where its text ends, the windows are lit last, and scrolling up un-builds', async ({
    page,
  }, testInfo) => {
    test.skip(testInfo.project.use?.contextOptions?.reducedMotion === 'reduce', 'Motion only');
    test.setTimeout(120_000);
    // Scroll down from the top of About until build part k (see data-part-progress) is complete
    const untilPartComplete = (k: number, from = 0) =>
      page.evaluate(
        async ([part, start]) => {
          const lenis = (
            window as unknown as { __lenis?: { scrollTo: (y: number, o: object) => void } }
          ).__lenis;
          const root = document.querySelector<HTMLElement>('.building-site-window');
          const max = document.documentElement.scrollHeight - window.innerHeight;
          const read = async (y: number) => {
            lenis?.scrollTo(y, { immediate: true });
            await new Promise((r) => setTimeout(r, 40));
            return (root?.dataset.partProgress ?? '').split(',').map(Number);
          };
          for (let y = start ?? 0; y <= max; y += 20) {
            if (((await read(y))[part] ?? 0) < 0.98) continue;
            // Back off so the next part has not started (progress is published a frame late)
            let at = y;
            while (at > 0) {
              const parts = await read(at);
              if ((parts[part] ?? 0) >= 0.98 && (parts[part + 1] ?? 0) <= 0.02) return at;
              at -= 2;
            }
            return at;
          }
          return -1;
        },
        [k, from] as const,
      );

    // The picture has reached a step once its images are in, so wait for it, then allow the last
    // and the first 20 px of the neighbouring steps
    const expectBuilt = (last: number) =>
      expect
        .poll(async () => Math.abs((await sitePicture(page)).built - last), {
          message: `the picture is at "${STEPS[last]}"`,
          timeout: 15_000,
        })
        .toBeLessThan(0.3);

    // Everything is complete once Work delivered has run its course (Services is beside it)
    await open(page, 'structure');
    await settled(page);
    await expect
      .poll(async () => (await sitePicture(page)).built, { timeout: 15_000 })
      .toBeGreaterThanOrEqual(stepIndex('lit4'));
    const finished = await litRooms(page);
    expect(finished.lit, 'every room that is lit in the evening').toBe(finished.of);

    await open(page, 'hero');
    let at = 0;
    for (const [part, name] of [
      [1, 'foundation:1'], // foundation: About, then steps 1 to 3
      [2, 'structure:0'], // step 4
      [3, 'envelope:0'], // step 5
      [4, 'fitout:0'], // step 6
    ] as const) {
      at = await untilPartComplete(part, Math.max(0, at - 40));
      expect(at, name).toBeGreaterThan(0);
      await expectBuilt(lastStepOfPart(name));
    }

    expect((await litRooms(page)).lit, 'glazed, and no window is lit yet').toBe(0);

    // Reverse: from the finished building back to the top of the page
    await open(page, 'structure');
    await page.evaluate(() => {
      const lenis = (
        window as unknown as { __lenis?: { scrollTo: (y: number, o: object) => void } }
      ).__lenis;
      if (lenis) lenis.scrollTo(0, { immediate: true });
      else window.scrollTo(0, 0);
    });
    await waitForStep(page, 'plot');
    expect((await sitePicture(page)).built).toBe(0);
  });

  test('reduced motion shows the finished, lit building where Work delivered is the stage', async ({
    page,
  }, testInfo) => {
    test.skip(testInfo.project.use?.contextOptions?.reducedMotion !== 'reduce', 'Reduced only');
    await open(page, 'completion');
    await waitForStep(page, 'lit4');
    expect((await sitePicture(page)).built, 'a whole step').toBe(stepIndex('lit4'));
    const rooms = await litRooms(page);
    expect(rooms.lit).toBe(rooms.of);
  });

  test('dimension lines keep 3:1 and their measures 4.5:1, whatever part of the picture is under them', async ({
    page,
  }) => {
    // Below 1024 px the dimensions would sit behind the text and are not shown
    test.skip((page.viewportSize()?.width ?? 0) < 1024, 'No dimensions below 1024 px');
    await open(page, 'completion');
    const pairs = await page.evaluate(() => {
      const style = (selector: string) =>
        getComputedStyle(document.querySelector(selector) as Element);
      return {
        // An amber line lies on a wider dark one, and a measure on a dark plate
        line: [style('.b-dim-stroke').stroke, style('.b-dim-edge').stroke] as const,
        widths: [style('.b-dim-stroke').strokeWidth, style('.b-dim-edge').strokeWidth].map(
          parseFloat,
        ),
        label: [style('.b-dim-label text').fill, style('.b-dim-label rect').fill] as const,
      };
    });
    const luminance = (rgb: string) => {
      const [r = 0, g = 0, b = 0] = (rgb.match(/[\d.]+/g) ?? []).slice(0, 3).map(Number);
      const f = (v: number) => {
        const c = v / 255;
        return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
      };
      return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b);
    };
    const ratio = ([a, b]: readonly [string, string]) => {
      const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x) as [number, number];
      return (hi + 0.05) / (lo + 0.05);
    };
    expect(pairs.line[0]).toBe(AMBER);
    expect(ratio(pairs.line)).toBeGreaterThanOrEqual(3);
    expect(ratio(pairs.label)).toBeGreaterThanOrEqual(4.5);
    expect((pairs.widths[1] ?? 0) - (pairs.widths[0] ?? 0)).toBeGreaterThanOrEqual(3);
  });
});

test.describe('Phase 11 — page rules', () => {
  test('no section labels, codes or eyebrows exist; one headline opens each section', async ({
    page,
  }) => {
    await open(page, 'hero');
    const text = await page.evaluate(() => document.body.textContent ?? '');
    for (const banned of [
      /Section 0\d/,
      /DWG-/,
      /REG \/ /,
      /About RC Construction/,
      /Leadership \/ Field Direction/,
      /Direct Enquiry/,
      /SYSTEM RECORD/,
      /Site Survey & Excavation/,
    ]) {
      expect(text).not.toMatch(banned);
    }
    const result = await page.evaluate(() => {
      const out: string[] = [];
      document.querySelectorAll<HTMLElement>('section.sheet').forEach((sec) => {
        const heading = document.getElementById(sec.getAttribute('aria-labelledby') ?? '');
        const first = sec.querySelector('h1, h2, h3');
        if (!heading || !/^H[12]$/.test(heading.tagName) || heading !== first) {
          out.push(`${sec.id}: heading is not the first heading`);
          return;
        }
        const walker = document.createTreeWalker(
          sec.querySelector('.sheet-inner') as Node,
          NodeFilter.SHOW_TEXT,
        );
        let node = walker.nextNode();
        while (node && !(node.textContent ?? '').trim()) node = walker.nextNode();
        if (!node || !heading.contains(node)) {
          // hero plot svg text precedes the h1 in DOM but is aria-hidden art
          const inArt = node?.parentElement?.closest('svg');
          if (!inArt) out.push(`${sec.id}: text precedes the headline`);
        }
      });
      return out;
    });
    expect(result).toEqual([]);
  });

  test('no uppercase micro-labels and no text under 14px', async ({ page }) => {
    for (const id of SECTION_IDS) {
      await open(page, id);
      const bad = await page.evaluate(() => {
        const out: string[] = [];
        document.querySelectorAll<HTMLElement>('body *').forEach((el) => {
          if (el.closest('svg, .sr-only, [aria-hidden="true"]')) return;
          const own = [...el.childNodes].some(
            (n) => n.nodeType === 3 && (n.textContent ?? '').trim().length > 0,
          );
          if (!own) return;
          const r = el.getBoundingClientRect();
          if (r.width === 0 || r.height === 0) return;
          const cs = getComputedStyle(el);
          const size = parseFloat(cs.fontSize);
          if (size < 13.99) out.push(`${el.className} ${size}px`);
          if (cs.textTransform === 'uppercase' && size < 20 && !el.closest('a, button'))
            out.push(`${el.className} uppercase ${size}px`);
        });
        return out;
      });
      expect(bad, `${id}: ${bad.join('; ')}`).toEqual([]);
    }
  });

  test('sheets never crop their own content and keep generous bottom padding', async ({ page }) => {
    await page.goto('/');
    await page.waitForTimeout(1500);
    const result = await page.evaluate(() => {
      const vh = window.innerHeight;
      const out: string[] = [];
      document.querySelectorAll<HTMLElement>('section.sheet').forEach((sheet) => {
        if (sheet.id === 'hero') return;
        const sb = sheet.getBoundingClientRect().bottom;
        let max = 0;
        sheet.querySelectorAll<HTMLElement>('.sheet-inner *').forEach((el) => {
          if (el.closest('svg, .sr-only')) return;
          const r = el.getBoundingClientRect();
          if (r.height > 0 && getComputedStyle(el).position !== 'absolute')
            max = Math.max(max, r.bottom);
        });
        if (sheet.scrollHeight > sheet.clientHeight + 1) out.push(`${sheet.id}: overflow clipped`);
        if (max > sb - vh * 0.12 + 1) out.push(`${sheet.id}: content bottom ${max} vs sheet ${sb}`);
      });
      return out;
    });
    expect(result).toEqual([]);
  });

  test('amber appears only on dimension lines, lit windows, primary buttons and the loading line', async ({
    page,
  }) => {
    for (const id of SECTION_IDS) {
      await open(page, id);
      const bad = await page.evaluate((amber) => {
        const allowed =
          '.btn, .contact-submit-btn, .error-boundary-reload-btn, .b-dim-stroke, .b-dim-label text, .hm-dim, .hm-dim-label, .hm-dim-label *, .loading-dimension-line, .loading-dimension-line *';
        const out: string[] = [];
        document.querySelectorAll<HTMLElement | SVGElement>('body *').forEach((el) => {
          if (el.matches(allowed) || el.closest('.hm-dim-label, .loading-dimension-line')) return;
          const cs = getComputedStyle(el);
          const hit = [cs.color, cs.backgroundColor, cs.fill, cs.stroke].includes(amber);
          const edge = [cs.borderTopColor, cs.outlineColor].some(
            (c, i) =>
              c === amber &&
              (i === 0 ? parseFloat(cs.borderTopWidth) > 0 : cs.outlineStyle !== 'none'),
          );
          if (hit || edge) out.push(`${el.tagName}.${el.getAttribute('class')}`);
        });
        return out;
      }, AMBER);
      expect(bad, `${id}: ${bad.join('; ')}`).toEqual([]);
    }
  });

  test('projects: no grey slot above the register; the active row drives the window preview', async ({
    page,
    isMobile,
  }) => {
    await open(page, 'envelope');
    // The old grey preview slot is gone: the right-hand window is the preview
    expect(await page.locator('.projects-preview-slot').count()).toBe(0);
    const row = page.locator('.projects-row-btn').nth(2);
    await row.focus();
    await expect(page.locator('.projects-row-item').nth(2)).toHaveClass(/is-active/);
    // Below 1024 px there is no window preview: the list carries the photos
    await expect(page.locator('.building-site-window')).toHaveAttribute(
      'data-preview',
      isMobile ? 'false' : 'true',
    );
    // The register starts directly under the heading block
    const head = await page.locator('.projects-header').boundingBox();
    const r = await page.locator('.projects-register').boundingBox();
    expect(head && r && head.y + head.height <= r.y).toBe(true);
  });

  test('header and logo stay legible (4.5:1) on every surface', async ({ page }) => {
    for (const id of SECTION_IDS) {
      await open(page, id);
      const worst = await page.evaluate(() => {
        const lum = (rgb: string) => {
          const [r, g, b] = (rgb.match(/[\d.]+/g) ?? []).slice(0, 3).map(Number) as number[];
          const f = (v: number) => {
            const c = v / 255;
            return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
          };
          return 0.2126 * f(r ?? 0) + 0.7152 * f(g ?? 0) + 0.0722 * f(b ?? 0);
        };
        const ratio = (a: string, b: string) => {
          const [hi, lo] = [lum(a), lum(b)].sort((x, y) => y - x) as [number, number];
          return (hi + 0.05) / (lo + 0.05);
        };
        const pairs: [string, string][] = [
          ['.logo-wordmark', '.nav-zone-text'],
          ['.nav-link', '.nav-zone-window'],
        ];
        return Math.min(
          ...pairs.map(([fg, bg]) =>
            ratio(
              getComputedStyle(document.querySelector(fg) as Element).color,
              getComputedStyle(document.querySelector(bg) as Element).backgroundColor,
            ),
          ),
        );
      });
      expect(worst, id).toBeGreaterThanOrEqual(4.5);
    }
  });
});
