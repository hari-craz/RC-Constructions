import { expect, test, type Page } from '@playwright/test';
import { brightness, lastStepOfPart, sitePicture, waitForStep } from './helpers/site.ts';

/*
 * Phase 14: the building and the text tell the same story.
 * Order: Hero, About (#foundation), Gallery, Process (#fitout), Work delivered (#completion),
 * Services (#structure), Projects (#envelope), Founder, Contact.
 */
const ORDER = [
  'hero',
  'foundation',
  'gallery',
  'fitout',
  'completion',
  'structure',
  'envelope',
  'founder',
  'contact',
];
const NAV_LABELS = [
  'Principles',
  'What we built',
  'Process',
  'Track record',
  'Services',
  'Projects',
  'Contact',
];
const NAV_IDS = [
  'foundation',
  'gallery',
  'fitout',
  'completion',
  'structure',
  'envelope',
  'contact',
];
// foundation 2 (About, then steps 1 to 3), structure 1 (step 4), envelope 1 (step 5),
// fit-out 1 (step 6), completion 2 (rooftop, plate and dimensions, then lit windows), external
// works 1 (Services), landscaping 1 (Projects)
const PARTS = 9;
// Build progress at which each step's part is complete; steps 1 and 2 only advance the
// foundation, which step 3 completes
const STEP_END = [null, null, 2 / PARTS, 3 / PARTS, 4 / PARTS, 5 / PARTS];
const PROCESS_STEPS = 6;

async function open(page: Page, id: string) {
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

const windowAttr = (page: Page, name: string) =>
  page.locator('.building-site-window').getAttribute(name);

/** Scroll in steps through the whole page, recording the published build state at each stop. */
async function sampleWholePage(page: Page, step: number) {
  return page.evaluate(async (stepPx) => {
    const lenis = (
      window as unknown as {
        __lenis?: { scrollTo: (y: number, o: { immediate: boolean }) => void };
      }
    ).__lenis;
    const go = (y: number) =>
      lenis ? lenis.scrollTo(y, { immediate: true }) : window.scrollTo(0, y);
    const wait = () => new Promise((r) => setTimeout(r, 24));
    const root = document.querySelector<HTMLElement>('.building-site-window');
    if (!root) return [];
    const stepsEls = [...document.querySelectorAll<HTMLElement>('#fitout .process-step-item')];
    const max = document.documentElement.scrollHeight - window.innerHeight;
    const out: {
      y: number;
      bp: number;
      parts: number[];
      offsets: number[];
      /** The gallery is over the site window, so nothing is expected to move. */
      covered: boolean;
    }[] = [];
    for (let y = 0; y <= max; y += stepPx) {
      go(y);
      await wait();
      const gallery = document.getElementById('gallery')?.getBoundingClientRect();
      out.push({
        y,
        covered: Boolean(gallery && gallery.bottom > 0 && gallery.top < window.innerHeight),
        bp: Number(root.dataset.buildProgress),
        parts: (root.dataset.partProgress ?? '').split(',').map(Number),
        offsets: stepsEls.map((el) => {
          const r = el.getBoundingClientRect();
          // Centre of the reading area: the viewport, or (below 1024 px) its upper part, with the
          // building below it
          const share = window.innerWidth < 1024 ? 0.34 : 0.5;
          return r.top + r.height / 2 - window.innerHeight * share;
        }),
      });
    }
    go(0);
    return out;
  }, step);
}

test.describe('Phase 14: section order', () => {
  test('sheets appear in the new story order with unchanged ids', async ({ page }) => {
    await page.goto('/');
    // The sheets are rendered by React: wait for them, not for a timeout
    await expect(page.locator('.sheet-stack > .sheet')).toHaveCount(ORDER.length);
    const ids = await page
      .locator('.sheet-stack > .sheet')
      .evaluateAll((els) => els.map((e) => e.id));
    expect(ids).toEqual(ORDER);
  });

  test('sitemap-style internal links resolve to existing sections', async ({ page }) => {
    await page.goto('/');
    const hrefs = await page
      .locator('a[href^="#"]')
      .evaluateAll((els) => els.map((e) => e.getAttribute('href') ?? ''));
    for (const href of hrefs) {
      const id = href.slice(1);
      if (!id || id === 'main' || id.startsWith('project-')) continue;
      expect(await page.locator(`[id="${id}"]`).count(), href).toBeGreaterThan(0);
    }
  });
});

test.describe('Phase 14: stage sync', () => {
  test('rules 1 to 3: text-centred completion, sequential parts, never idle', async ({
    page,
  }, testInfo) => {
    test.skip(
      testInfo.project.use?.contextOptions?.reducedMotion === 'reduce',
      'Scrubbing is replaced by state swaps under reduced motion',
    );
    test.setTimeout(180_000);
    await open(page, 'hero');
    const samples = await sampleWholePage(page, 40);
    expect(samples.length).toBeGreaterThan(50);

    // Rule 2: a part never starts before the previous one is complete
    for (const s of samples) {
      for (let k = 1; k < PARTS; k++) {
        if ((s.parts[k] ?? 0) > 0.002) {
          expect(s.parts[k - 1], `y=${s.y} part ${k}`).toBeGreaterThanOrEqual(0.998);
        }
      }
    }

    // Rule 1: step i finishes when its text is centred, never before
    let sawCentred = 0;
    for (let i = 0; i < PROCESS_STEPS; i++) {
      const end = STEP_END[i] ?? null;
      const closest = samples.reduce((a, b) =>
        Math.abs(b.offsets[i] ?? 1e9) < Math.abs(a.offsets[i] ?? 1e9) ? b : a,
      );
      if (Math.abs(closest.offsets[i] ?? 1e9) > 40) continue; // sheet ends before it can centre
      sawCentred++;
      if (end === null) {
        // Pre-construction steps: the foundation is under way but not yet complete
        expect(closest.bp, `step ${i + 1} advances the foundation`).toBeGreaterThan(1 / PARTS);
        expect(closest.bp, `step ${i + 1} leaves it unfinished`).toBeLessThan(2 / PARTS);
        continue;
      }
      for (const s of samples) {
        if ((s.offsets[i] ?? 0) > 60) {
          expect(s.bp, `step ${i + 1} at y=${s.y}`).toBeLessThan(end - 0.0005);
        }
      }
      expect(closest.bp, `step ${i + 1} complete when centred`).toBeGreaterThanOrEqual(end - 0.03);
    }
    expect(sawCentred, 'every step can reach the centre').toBe(PROCESS_STEPS);

    // Rule 3: while a mapped section scrolls, the build moves at least once per step-height
    const stepHeight = await page
      .locator('#fitout .process-step-item')
      .first()
      .evaluate((el) => el.getBoundingClientRect().height);
    const active = samples.filter((s) => s.bp > 0.001 && s.bp < 0.999);
    let lastMoveY = active[0]?.y ?? 0;
    let lastBp = active[0]?.bp ?? 0;
    let worstGap = 0;
    for (const s of active) {
      if (s.covered || Math.abs(s.bp - lastBp) > 0.0005) {
        lastBp = s.bp;
        lastMoveY = s.y;
      }
      worstGap = Math.max(worstGap, s.y - lastMoveY);
    }
    expect(worstGap, 'scroll distance with a static building').toBeLessThanOrEqual(stepHeight);
  });

  test('rule 4: reverse scrolling un-builds exactly and anchors land on the same state', async ({
    page,
  }, testInfo) => {
    test.skip(
      testInfo.project.use?.contextOptions?.reducedMotion === 'reduce',
      'Scrubbing is replaced by state swaps under reduced motion',
    );
    test.setTimeout(120_000);
    await open(page, 'hero');
    const down = await sampleWholePage(page, 200);
    // Walk the same positions upwards
    const up = await page.evaluate(
      async (ys) => {
        const lenis = (
          window as unknown as {
            __lenis?: { scrollTo: (y: number, o: { immediate: boolean }) => void };
          }
        ).__lenis;
        const root = document.querySelector<HTMLElement>('.building-site-window');
        const out: number[] = [];
        const max = document.documentElement.scrollHeight - window.innerHeight;
        lenis?.scrollTo(max, { immediate: true });
        await new Promise((r) => setTimeout(r, 60));
        for (const y of [...ys].reverse()) {
          lenis?.scrollTo(y, { immediate: true });
          await new Promise((r) => setTimeout(r, 30));
          out.push(Number(root?.dataset.buildProgress));
        }
        return out.reverse();
      },
      down.map((s) => s.y),
    );
    down.forEach((s, i) => {
      expect(up[i], `y=${s.y}`).toBeCloseTo(s.bp, 2);
    });
    expect(up[0]).toBe(0);

    // Anchor jump to the Process section lands where scrolling there does
    await open(page, 'fitout');
    const jumpY = await page.evaluate(() => window.scrollY);
    const jumpBp = Number(await windowAttr(page, 'data-build-progress'));
    await open(page, 'hero');
    const scrolledBp = await page.evaluate(async (y) => {
      const lenis = (
        window as unknown as {
          __lenis?: { scrollTo: (y: number, o: { immediate: boolean }) => void };
        }
      ).__lenis;
      for (let v = 0; v <= y; v += 150) {
        lenis?.scrollTo(v, { immediate: true });
        await new Promise((r) => setTimeout(r, 16));
      }
      lenis?.scrollTo(y, { immediate: true });
      await new Promise((r) => setTimeout(r, 80));
      return Number(
        document.querySelector<HTMLElement>('.building-site-window')?.dataset.buildProgress,
      );
    }, jumpY);
    expect(scrolledBp).toBeCloseTo(jumpBp, 1);
  });

  test('anchors after the process land on work that carries on to the end', async ({
    page,
  }, testInfo) => {
    test.skip(
      testInfo.project.use?.contextOptions?.reducedMotion === 'reduce',
      'See reduced motion',
    );
    // Work delivered, Services and Projects each add to what the one before had built
    const reached: number[] = [];
    for (const id of ['completion', 'structure', 'envelope', 'founder']) {
      await open(page, id);
      await settled(page);
      reached.push(Number(await windowAttr(page, 'data-build-progress')));
    }
    expect(reached[1]).toBeGreaterThan(reached[0] ?? 1);
    expect(reached[2]).toBeGreaterThan(reached[1] ?? 1);
    expect(reached[3]).toBeGreaterThanOrEqual(0.999);
    await open(page, 'foundation');
    // The morph is complete when About is at the top, and the foundation is only beginning
    expect(await page.evaluate(() => document.documentElement.dataset.morphProgress)).toBe('1.000');
    const bp = Number(await windowAttr(page, 'data-build-progress'));
    expect(bp).toBeGreaterThanOrEqual(0);
    expect(bp).toBeLessThanOrEqual(1 / PARTS + 0.001);
  });
  // The hero-to-window hand-off is now the Phase 14D morph (see phase-14d.spec.ts)
});

test.describe('Phase 14: reduced motion', () => {
  test('swaps state on entry with no scrub, and the finished building is the end state', async ({
    page,
  }, testInfo) => {
    test.skip(
      testInfo.project.use?.contextOptions?.reducedMotion !== 'reduce',
      'Reduced-motion project only',
    );
    await open(page, 'foundation');
    await expect(page.locator('.building-site-window')).toHaveAttribute('data-static', 'true');
    await expect(page.locator('.building-site-window')).toHaveAttribute('data-stage', 'foundation');
    await open(page, 'completion');
    await expect(page.locator('.building-site-window')).toHaveAttribute('data-stage', 'completion');
    await open(page, 'structure');
    await expect(page.locator('.building-site-window')).toHaveAttribute('data-stage', 'external');
    await open(page, 'envelope');
    await expect(page.locator('.building-site-window')).toHaveAttribute('data-stage', 'landscape');
    // The picture is the end of that stage, whole, and nothing over it is scrubbed
    await waitForStep(page, 'lamps');
    expect(await windowAttr(page, 'data-scene-share')).toBe('0.000');
    const scrubbed = await page.evaluate(
      () => document.querySelectorAll('.building-marks [style*="transform"]').length,
    );
    expect(scrubbed).toBe(0);
    // Entering the process swaps through its steps
    await open(page, 'fitout');
    const stage = await windowAttr(page, 'data-stage');
    expect(['foundation', 'structure', 'envelope', 'fitout']).toContain(stage);
    const part = { foundation: 'foundation:1', structure: 'structure:0' }[stage ?? ''];
    if (part) {
      await expect
        .poll(async () => (await sitePicture(page)).built, { timeout: 15_000 })
        .toBe(lastStepOfPart(part));
    }
  });
});

test.describe('Phase 14: projects live preview', () => {
  test('default is the finished building; hovering or focusing a row shows its cover photo', async ({
    page,
    isMobile,
  }, testInfo) => {
    const reduced = testInfo.project.use?.contextOptions?.reducedMotion === 'reduce';
    await open(page, 'envelope');
    const win = page.locator('.building-site-window');
    await expect(win).not.toHaveAttribute('data-preview', 'true');
    expect(await page.locator('.building-preview img').count()).toBe(0);

    const rows = page.locator('.projects-row-btn');
    expect(await rows.count()).toBe(7);
    const row = rows.nth(2);
    await row.scrollIntoViewIfNeeded();
    if (isMobile) await row.focus();
    else await row.hover();
    if (isMobile) {
      // Behind the text a photo would fight with it: the building stays
      await expect(win).not.toHaveAttribute('data-preview', 'true');
      expect(await page.locator('.building-preview img').count()).toBe(0);
    } else {
      await expect(win).toHaveAttribute('data-preview', 'true');
      await expect(
        page.locator('.building-preview img[data-project="brick-jali-pavilion"]'),
      ).toBeAttached();
    }

    // Active row: aria-current, 3px ink left rule, tint
    await expect(row).toHaveAttribute('aria-current', 'true');
    // The rule fades in: wait for it to arrive before reading it
    await expect(row).toHaveCSS(
      'border-left-color',
      isMobile ? 'rgb(233, 231, 223)' : 'rgb(35, 38, 34)',
    );
    const style = await row.evaluate((el) => {
      const cs = getComputedStyle(el);
      return {
        w: cs.borderLeftWidth,
        c: cs.borderLeftColor,
        bg: getComputedStyle(el.closest('li') as Element).backgroundColor,
        label: el.textContent,
      };
    });
    expect(style.w).toBe('3px');
    // Ink on the sheet: formwork on desktop, limewash over the dark background below 1024 px
    expect(style.c).toBe(isMobile ? 'rgb(233, 231, 223)' : 'rgb(35, 38, 34)');
    expect(await page.locator('.projects-row-btn[aria-current="true"]').count()).toBe(1);

    // Opacity-only cross-fade: no transform on the preview or the building
    const props = await page
      .locator('.building-preview')
      .evaluate((el) => getComputedStyle(el).transitionProperty);
    // Reduced motion swaps the drawing instantly: no transition at all
    expect(props).toBe(reduced ? 'none' : 'opacity');
  });

  test('every cover photo loads, in the list and in the window', async ({ page, isMobile }) => {
    await open(page, 'envelope');
    const thumbs = page.locator('.projects-row-thumb');
    expect(await thumbs.count()).toBe(7);
    for (let i = 0; i < 7; i++) {
      await thumbs.nth(i).scrollIntoViewIfNeeded();
      await expect
        .poll(() => thumbs.nth(i).evaluate((e: HTMLImageElement) => e.naturalWidth))
        .toBeGreaterThan(0);
      if (isMobile) continue;
      await page.locator('.projects-row-btn').nth(i).focus();
      await expect
        .poll(() =>
          page.locator('.building-preview img').evaluate((e: HTMLImageElement) => e.naturalWidth),
        )
        .toBeGreaterThan(0);
    }
  });

  test('leaving the register returns to the finished building', async ({ page, isMobile }) => {
    test.skip(isMobile, 'Hover only');
    await open(page, 'envelope');
    const row = page.locator('.projects-row-btn').nth(1);
    await row.scrollIntoViewIfNeeded();
    await row.hover();
    await expect(page.locator('.building-site-window')).toHaveAttribute('data-preview', 'true');
    await page.mouse.move(1000, 400);
    await page.locator('.projects-row-btn').nth(1).blur();
    await expect(page.locator('.building-site-window')).not.toHaveAttribute('data-preview', 'true');
  });
});

test.describe('Phase 14: project drawer', () => {
  test('desktop: covers the right window region only, list stays visible and inert', async ({
    page,
    isMobile,
  }) => {
    test.skip(isMobile, 'Desktop drawer');
    await open(page, 'project-white-house-car-porch');
    const dialog = page.getByRole('dialog');
    await expect(dialog).toBeVisible();
    const box = await page.locator('.project-overlay-sheet').boundingBox();
    const vw = page.viewportSize()?.width ?? 0;
    expect(box?.x ?? 0).toBeGreaterThanOrEqual((vw * 5) / 12 - 2);
    expect((box?.x ?? 0) + (box?.width ?? 0)).toBeGreaterThanOrEqual(vw - 2);
    await expect(page.locator('#main')).toHaveAttribute('inert', '');
    await expect(page.locator('.projects-register')).toBeVisible();
    expect(await page.evaluate(() => document.body.style.overflow)).toBe('hidden');
  });

  test('the wheel scrolls the drawer, and Next starts at the top', async ({ page, isMobile }) => {
    test.skip(isMobile, 'Wheel and trackpad');
    await open(page, 'project-white-house-car-porch');
    // The smooth scroller only exists after the first input; it must not swallow the wheel
    await page.mouse.move(900, 400);
    const scroller = page.locator('.project-overlay-scroll-container');
    const top = () => scroller.evaluate((e) => e.scrollTop);
    await expect
      .poll(async () => {
        await page.mouse.wheel(0, 400);
        await page.waitForTimeout(200);
        return top();
      })
      .toBeGreaterThan(600);
    await page.getByRole('button', { name: /^Next:/ }).click();
    await expect.poll(top).toBe(0);
  });

  test('desktop: the list still works beside the drawer, and Close stays in reach', async ({
    page,
    isMobile,
  }) => {
    test.skip(isMobile, 'Desktop drawer');
    await open(page, 'envelope');
    await page.locator('.projects-row-btn').first().click();
    const title = page.locator('#project-overlay-title');
    await expect(title).toHaveText('White house with car porch');

    // Scrolling over the list scrolls the open project; the Close button does not leave
    const second = await page.locator('.projects-row-item').nth(1).boundingBox();
    if (!second) throw new Error('no second row');
    await page.mouse.move(second.x + second.width / 2, second.y + second.height / 2);
    await page.mouse.wheel(0, 600);
    const scroller = page.locator('.project-overlay-scroll-container');
    await expect.poll(() => scroller.evaluate((e) => e.scrollTop)).toBeGreaterThan(300);
    await expect(page.locator('.project-overlay-close-btn')).toBeInViewport({ ratio: 1 });

    // A click on another row opens that project, from its top
    await page.mouse.down();
    await page.mouse.up();
    await expect(title).toHaveText('House with paved forecourt');
    await expect.poll(() => scroller.evaluate((e) => e.scrollTop)).toBe(0);
    expect(await page.evaluate(() => location.hash)).toBe('#project-house-paved-forecourt');

    // A click on the empty part of the list side closes
    await page.mouse.click(8, (page.viewportSize()?.height ?? 800) - 8);
    await expect(page.getByRole('dialog')).toHaveCount(0);
  });

  test('mobile: full-screen bottom sheet', async ({ page, isMobile }) => {
    test.skip(!isMobile, 'Phones only');
    await open(page, 'project-white-house-car-porch');
    const box = await page.locator('.project-overlay-sheet').boundingBox();
    const vp = page.viewportSize();
    expect(box?.x ?? 1).toBeLessThanOrEqual(1);
    expect(box?.width ?? 0).toBeGreaterThanOrEqual((vp?.width ?? 0) - 2);
    expect(box?.height ?? 0).toBeGreaterThanOrEqual((vp?.height ?? 0) - 2);
  });

  test('Next updates the left row and scrolls it into view; Escape returns focus', async ({
    page,
  }) => {
    await open(page, 'project-white-house-car-porch');
    await page.getByRole('button', { name: /^Next:/ }).click();
    await page.waitForTimeout(500);
    expect(await page.evaluate(() => location.hash)).toBe('#project-house-paved-forecourt');
    const row = page.locator('[data-project-id="project-house-paved-forecourt"] .projects-row-btn');
    await expect(row).toHaveAttribute('aria-current', 'true');
    const inView = await row.evaluate((el) => {
      const r = el.getBoundingClientRect();
      return r.bottom > 0 && r.top < window.innerHeight;
    });
    expect(inView).toBe(true);
    await page.getByRole('button', { name: /^Previous:/ }).click();
    await page.waitForTimeout(400);
    expect(await page.evaluate(() => location.hash)).toBe('#project-white-house-car-porch');
    await page.keyboard.press('Escape');
    await expect(page.getByRole('dialog')).toHaveCount(0);
  });
});

test.describe('Phase 14: header section indicator', () => {
  const clear = (a: DOMRect | null, b: DOMRect | null) =>
    !a || !b || a.right <= b.left || b.right <= a.left || a.bottom <= b.top || b.bottom <= a.top;

  for (const width of [1280, 1366, 1440, 1480, 1904]) {
    test(`links at ${width}: order, current marked, sizes, no collisions`, async ({
      page,
      isMobile,
    }) => {
      test.skip(isMobile, 'Desktop widths');
      await page.setViewportSize({ width, height: 900 });
      await open(page, 'fitout');
      const links = page.locator('.nav-sections-link');
      await expect(links).toHaveText(NAV_LABELS);
      await expect(page.locator('.nav-sections-link[aria-current="true"]')).toHaveText('Process');
      await expect(page.locator('.nav-sections-toggle')).toBeHidden();
      const metrics = await links.evaluateAll((els) =>
        els.map((e) => {
          const cs = getComputedStyle(e);
          const r = e.getBoundingClientRect();
          return {
            h: r.height,
            size: parseFloat(cs.fontSize),
            family: cs.fontFamily,
            caps: cs.textTransform,
          };
        }),
      );
      for (const m of metrics) {
        expect(m.h).toBeGreaterThanOrEqual(44);
        expect(m.size).toBeGreaterThanOrEqual(15);
        expect(m.family).toContain('Newsreader');
        expect(m.caps).toBe('none');
      }
      // The action stays on screen, with room for a scrollbar (the test browser hides its own).
      const action = await page.locator('.nav-zone-window .nav-link').boundingBox();
      expect((action?.x ?? width) + (action?.width ?? 0)).toBeLessThanOrEqual(width - 17);
      const underline = await page
        .locator('.nav-sections-link[aria-current="true"]')
        .evaluate((e) => getComputedStyle(e).textDecorationThickness);
      expect(underline).toBe('2px');
      const boxes = await page.evaluate(() => {
        const rect = (sel: string) => document.querySelector(sel)?.getBoundingClientRect() ?? null;
        return {
          logo: rect('.nav-zone-text .logo'),
          nav: rect('.nav-sections'),
          enquire: rect('.nav-list .nav-link'),
        };
      });
      expect(clear(boxes.logo, boxes.nav)).toBe(true);
      expect(clear(boxes.nav, boxes.enquire)).toBe(true);
    });
  }

  test('clicking a link scrolls to its section and the indicator follows', async ({
    page,
    isMobile,
  }) => {
    test.skip(isMobile, 'Desktop links');
    await page.setViewportSize({ width: 1440, height: 900 });
    await open(page, 'hero');
    await page.getByRole('link', { name: 'Services', exact: true }).click();
    await page.waitForTimeout(2500);
    const top = await page.locator('#structure').evaluate((e) => e.getBoundingClientRect().top);
    expect(Math.abs(top)).toBeLessThan(80);
    await expect(page.locator('.nav-sections-link[aria-current="true"]')).toHaveText('Services');
    expect(await page.evaluate(() => location.hash)).toBe('#structure');
    expect(await page.locator('.nav-sections-link[aria-current="true"]').count()).toBe(1);
    void NAV_IDS;
  });

  for (const width of [390, 768, 1024]) {
    test(`compact button and dialog at ${width}`, async ({ page, isMobile }) => {
      test.skip(isMobile && width !== 390, 'One phone width on the phone project');
      await page.setViewportSize({ width, height: width === 390 ? 844 : 800 });
      await open(page, 'envelope');
      const toggle = page.locator('.nav-sections-toggle');
      await expect(toggle).toBeVisible();
      await expect(toggle).toHaveText('Projects');
      await expect(page.locator('.nav-sections-link').first()).toBeHidden();
      const boxes = await page.evaluate(() => {
        const rect = (sel: string) => document.querySelector(sel)?.getBoundingClientRect() ?? null;
        return {
          logo: rect('.nav-zone-text .logo'),
          toggle: rect('.nav-sections-toggle'),
          enquire: rect('.nav-list .nav-link'),
        };
      });
      expect(clear(boxes.logo, boxes.toggle)).toBe(true);
      expect(clear(boxes.toggle, boxes.enquire)).toBe(true);
      expect(boxes.toggle?.height ?? 0).toBeGreaterThanOrEqual(44);

      await toggle.click();
      const dialog = page.getByRole('dialog', { name: 'Sections' });
      await expect(dialog).toBeVisible();
      const dbox = await dialog.boundingBox();
      expect(dbox?.width ?? 0).toBeGreaterThanOrEqual(width - 1);
      const items = dialog.locator('.nav-sections-dialog-link');
      await expect(items).toHaveText(NAV_LABELS);
      await expect(dialog.locator('[aria-current="true"]')).toHaveText('Projects');
      for (const h of await items.evaluateAll((els) =>
        els.map((e) => e.getBoundingClientRect().height),
      )) {
        expect(h).toBeGreaterThanOrEqual(44);
      }
      await page.keyboard.press('Escape');
      await expect(dialog).toBeHidden();
      await expect(toggle).toBeFocused();

      await toggle.click();
      await dialog.getByRole('link', { name: 'Services' }).click();
      await expect(dialog).toBeHidden();
      await page.waitForTimeout(2500);
      expect(await page.evaluate(() => location.hash)).toBe('#structure');
      await expect(toggle).toHaveText('Services');
    });
  }
});

test.describe('Phase 14: form focus', () => {
  test('inputs get a 2px ink outline with 2px offset and a thicker bottom border, no amber', async ({
    page,
  }) => {
    await open(page, 'contact');
    const field = page.locator('.contact-input').first();
    await field.focus();
    const s = await field.evaluate((el) => {
      const cs = getComputedStyle(el);
      return {
        ow: cs.outlineWidth,
        os: cs.outlineStyle,
        oo: cs.outlineOffset,
        oc: cs.outlineColor,
        bb: cs.borderBottomWidth,
        bt: cs.borderTopWidth,
        bc: cs.borderBottomColor,
        bg: cs.backgroundColor,
      };
    });
    expect(s.ow).toBe('2px');
    expect(s.os).toBe('solid');
    expect(s.oo).toBe('2px');
    expect(parseFloat(s.bb)).toBeGreaterThan(parseFloat(s.bt));
    const lum = (rgb: string) => {
      const [r, g, b] = (rgb.match(/[\d.]+/g) ?? []).slice(0, 3).map(Number) as number[];
      const f = (v: number) => {
        const c = v / 255;
        return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
      };
      return 0.2126 * f(r ?? 0) + 0.7152 * f(g ?? 0) + 0.0722 * f(b ?? 0);
    };
    const [hi, lo] = [lum(s.oc), lum(s.bg)].sort((x, y) => y - x) as [number, number];
    expect((hi + 0.05) / (lo + 0.05)).toBeGreaterThanOrEqual(3);
    expect(s.oc).not.toBe('rgb(227, 179, 65)');
    expect(s.bc).not.toBe('rgb(227, 179, 65)');
  });
});

test.describe('Phase 14: project photos', () => {
  test('the drawer shows six captioned photos that load', async ({ page }) => {
    await open(page, 'project-white-house-car-porch');
    const photos = page.locator('.project-overlay-photo');
    expect(await photos.count()).toBe(6);
    for (const photo of await photos.all()) {
      await photo.scrollIntoViewIfNeeded();
      await expect
        .poll(() => photo.evaluate((e: HTMLImageElement) => e.naturalWidth))
        .toBeGreaterThan(0);
    }
    const captions = await page.locator('.project-overlay-caption').allTextContents();
    expect(new Set(captions).size).toBe(6);
  });
});

test.describe('Site life: the car and people on the finished site', () => {
  const life = '.building-life';
  /** Seconds the car and the people have been moving; empty until they start. */
  const seconds = (page: Page) =>
    page
      .locator(life)
      .evaluate((el) => (el as HTMLCanvasElement).dataset.seconds ?? '', undefined, {
        timeout: 5000,
      });
  /** What is drawn on the strip of road and pavement, as a short fingerprint. */
  const drawing = (page: Page) =>
    page.locator(life).evaluate((el) => {
      const source = el as HTMLCanvasElement;
      const small = document.createElement('canvas');
      small.width = 175;
      small.height = 20;
      const ctx = small.getContext('2d', { willReadFrequently: true });
      ctx?.drawImage(source, 0, 0, small.width, small.height);
      const data = ctx?.getImageData(0, 0, small.width, small.height).data ?? [];
      let sum = 0;
      for (let i = 0; i < data.length; i++) sum = (sum * 31 + (data[i] ?? 0)) % 1_000_003;
      return sum;
    });

  test('they move while Projects is read, and can be paused', async ({ page }, testInfo) => {
    test.skip(
      testInfo.project.use?.contextOptions?.reducedMotion === 'reduce' ||
        (page.viewportSize()?.width ?? 0) < 1024,
      'Wide screens with motion only',
    );
    await open(page, 'envelope');
    // A row under the pointer shows its photo instead of the site
    await page.mouse.move(2, 2);
    await expect.poll(() => seconds(page), { timeout: 10_000 }).not.toBe('');
    const first = await drawing(page);
    await expect.poll(() => drawing(page), { timeout: 10_000 }).not.toBe(first);
    await page.getByRole('button', { name: 'Pause movement' }).click();
    await expect(page.getByRole('button', { name: 'Play movement' })).toBeVisible();
    await page.waitForTimeout(100);
    const stopped = [await seconds(page), await drawing(page)];
    await page.waitForTimeout(600);
    expect([await seconds(page), await drawing(page)]).toEqual(stopped);
  });

  test('nothing moves under reduced motion or on narrow screens', async ({ page }, testInfo) => {
    test.skip(
      testInfo.project.use?.contextOptions?.reducedMotion !== 'reduce' &&
        (page.viewportSize()?.width ?? 0) >= 1024,
      'Reduced motion or narrow screens',
    );
    await open(page, 'envelope');
    await page.waitForTimeout(2000);
    await expect(page.locator(life)).toHaveCount(0);
    await expect(page.getByRole('button', { name: /movement/ })).toHaveCount(0);
  });
});

test.describe('The site picture follows the scroll', () => {
  test('scrolling back up shows exactly the pictures of the way down', async ({
    page,
  }, testInfo) => {
    test.skip(testInfo.project.use?.contextOptions?.reducedMotion === 'reduce', 'Motion only');
    test.setTimeout(90_000);
    await open(page, 'foundation');
    const points = [100, 260, 430, 606, 780, 925, 1100].flatMap((x) =>
      [-100, 100, 300, 500, 610, 690].map((y) => [x, y] as const),
    );
    const go = async (y: number) => {
      await page.evaluate((v) => {
        const lenis = (
          window as unknown as { __lenis?: { scrollTo: (y: number, o: object) => void } }
        ).__lenis;
        if (lenis) lenis.scrollTo(v, { immediate: true });
        else window.scrollTo(0, v);
      }, y);
      // The picture waits for its images: settled once it has not changed for a while
      let last = -1;
      await expect
        .poll(
          async () => {
            const { built } = await sitePicture(page);
            const same = built === last;
            last = built;
            return same;
          },
          { intervals: [350], timeout: 15_000 },
        )
        .toBe(true);
      const colours = await brightness(page, points);
      return { built: last, colours: colours.map((v) => Math.round(v * 1000)) };
    };
    const { from, to } = await page.evaluate(() => ({
      from: document.getElementById('foundation')?.offsetTop ?? 0,
      to: (document.getElementById('founder')?.offsetTop ?? 0) - window.innerHeight,
    }));
    const stops = [0.05, 0.3, 0.42, 0.5, 0.58, 0.7, 0.9].map((k) =>
      Math.round(from + (to - from) * k),
    );
    const down = [];
    for (const y of stops) down.push(await go(y));
    expect(new Set(down.map((s) => s.built)).size, 'the building moves on').toBeGreaterThan(4);
    for (let i = 1; i < down.length; i++) {
      expect(down[i]?.built ?? 0).toBeGreaterThanOrEqual(down[i - 1]?.built ?? 0);
    }
    for (const [i, y] of [...stops.entries()].reverse()) expect(await go(y)).toEqual(down[i]);
  });
});
