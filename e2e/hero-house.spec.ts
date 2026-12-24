import AxeBuilder from '@axe-core/playwright';
import { expect, test, type Page } from '@playwright/test';
import {
  atMorph,
  fromTheBrowser,
  house,
  isReduced,
  morphValue,
  openHero,
  pause,
  scrollTo,
  walkTo,
  wrap,
} from './helpers/hero.ts';

/*
 * The hero house: a realistic model that always turns, can be dragged, has no buttons, and comes
 * apart piece by piece as the page is scrolled. Its maths is tested in src/components/HeroModel.
 */
const REST = { turn: -35, tilt: 14 };
const STAGE_NAME =
  '3D model of a house. Drag it or use the arrow keys to turn it; press space to pause it.';

/** The middle of the part of the stage that can be taken hold of. */
async function grip(page: Page) {
  const box = await page.locator('.hero-model-stage').boundingBox();
  if (!box) throw new Error('no stage');
  return { x: box.x + box.width / 2, y: box.y + box.height * 0.4 };
}

test.describe('The hero house', () => {
  test('is live, named, and has no buttons', async ({ page }) => {
    await openHero(page);
    const stage = page.locator('.hero-model-stage');
    await expect(stage).toHaveAttribute('role', 'group');
    await expect(stage).toHaveAttribute('aria-label', STAGE_NAME);
    expect(await page.locator('.hero-model-widget :is(button, [role="switch"])').count()).toBe(0);
    // Nothing in it announces itself while it turns
    expect(await page.locator('.hero-model-widget :is([aria-live], [role="status"])').count()).toBe(
      0,
    );
    expect((await house(page)).shown).toBe(true);
    // Vertical swipes over it still scroll the page
    expect(await stage.evaluate((el) => getComputedStyle(el).touchAction)).toBe('pan-y');
  });

  test('is put together on first load, then turns by itself', async ({ page }, testInfo) => {
    test.skip(isReduced(testInfo), 'Reduced motion shows the finished house at once');
    // Every state it goes through, however slow the machine
    await page.addInitScript(() => {
      const seen: number[] = [];
      (window as unknown as { __built: number[] }).__built = seen;
      new MutationObserver((list) => {
        for (const { target } of list) seen.push(Number((target as HTMLElement).dataset.built));
      }).observe(document, { subtree: true, attributes: true, attributeFilter: ['data-built'] });
    });
    await openHero(page, false);
    await page.waitForFunction(
      () => document.querySelector<HTMLElement>('.hero-model-widget')?.dataset.built === '1.000',
    );
    const states = await page.evaluate(() => (window as unknown as { __built: number[] }).__built);
    expect(
      states.some((v) => v > 0 && v < 1),
      'it is seen half put together',
    ).toBe(true);
    expect(states, 'and never comes apart again').toEqual([...states].sort((x, y) => x - y));
    await page.waitForTimeout(1500);
    const a = await house(page);
    expect(a.auto).toBe(true);
    await page.waitForTimeout(1500);
    const b = await house(page);
    // 26 seconds a turn is about 14 degrees a second
    expect(wrap(b.turn - a.turn)).toBeGreaterThan(6);
    expect(wrap(b.turn - a.turn)).toBeLessThan(45);
    expect(b.tilt).toBe(REST.tilt);
  });

  test('a drag turns and tilts it, and it goes on turning from where it was left', async ({
    page,
    isMobile,
  }, testInfo) => {
    test.skip(isMobile || isReduced(testInfo), 'Mouse; touch has its own test');
    await openHero(page);
    const { x, y } = await grip(page);
    await page.mouse.move(x, y);
    await page.mouse.down();
    const before = await house(page);
    await page.mouse.move(x - 200, y + 30, { steps: 10 });
    await page.waitForTimeout(400);
    const held = await house(page);
    expect(wrap(held.turn - before.turn), 'dragging left turns it left').toBeLessThan(-60);
    expect(held.tilt - before.tilt, 'dragging down shows more of the roof').toBeCloseTo(12, 0);
    await page.waitForTimeout(500);
    expect((await house(page)).turn, 'it stays in the hand').toBe(held.turn);
    await page.mouse.up();
    // Read a few times a second, and later when there is no graphics card
    await expect
      .poll(async () => (await house(page)).auto, {
        message: 'no waiting before it turns again',
        intervals: [50],
        timeout: 1000,
      })
      .toBe(true);
    const soon = await house(page);
    expect(Math.abs(wrap(soon.turn - held.turn)), 'no jump when it is let go').toBeLessThan(15);
    // However slow the machine draws it
    await expect
      .poll(async () => wrap((await house(page)).turn - soon.turn), { timeout: 10_000 })
      .toBeGreaterThan(8);
    const later = await house(page);
    expect(later.tilt, 'the tilt it was given stays').toBeCloseTo(held.tilt, 0);
  });

  test('a fling runs over into the steady turn and never passes the fastest speed', async ({
    page,
    isMobile,
  }, testInfo) => {
    test.skip(isMobile || isReduced(testInfo), 'Mouse; motion only');
    await openHero(page);
    const { x, y } = await grip(page);
    await page.mouse.move(x, y);
    await page.mouse.down();
    for (let i = 0; i < 40; i++) await page.mouse.move(x + i * 6, y);
    await page.mouse.up();
    const a = await house(page);
    await page.waitForTimeout(250);
    const b = await house(page);
    expect(Math.abs(wrap(b.turn - a.turn))).toBeLessThan(360 * 0.25 + 40);
    await page.waitForTimeout(4000);
    const c = await house(page);
    await page.waitForTimeout(1000);
    const d = await house(page);
    expect(wrap(d.turn - c.turn), 'back to the steady turn').toBeGreaterThan(4);
    expect(wrap(d.turn - c.turn)).toBeLessThan(35);
  });

  test('the tilt stays between the lawn and the roof however far it is dragged', async ({
    page,
    isMobile,
  }) => {
    test.skip(isMobile, 'Mouse drag');
    await openHero(page);
    const { x, y } = await grip(page);
    await page.mouse.move(x, y);
    await page.mouse.down();
    await page.mouse.move(x, y + 400, { steps: 8 });
    await page.waitForTimeout(200);
    expect((await house(page)).tilt).toBe(28);
    await page.mouse.move(x, y - 250, { steps: 12 });
    await page.waitForTimeout(200);
    expect((await house(page)).tilt).toBe(4);
    await page.mouse.up();
  });

  test('keys: arrows turn and tilt it, space pauses it and starts it again', async ({ page }) => {
    await openHero(page);
    await pause(page);
    const at = await house(page);
    await page.waitForTimeout(700);
    expect((await house(page)).turn, 'paused').toBe(at.turn);
    const key = async (name: string) => {
      await page.keyboard.press(name);
      await page.waitForTimeout(1300);
      return house(page);
    };
    expect(wrap((await key('ArrowRight')).turn - at.turn)).toBeCloseTo(15, 0);
    expect(wrap((await key('ArrowLeft')).turn - at.turn)).toBeCloseTo(0, 0);
    expect((await key('ArrowDown')).tilt - at.tilt).toBeCloseTo(7.5, 0);
    expect((await key('ArrowUp')).tilt - at.tilt).toBeCloseTo(0, 0);
    expect((await key(' ')).paused).toBe(false);
  });

  test('the focus ring is a 2 px ink outline with a 2 px offset', async ({ page }) => {
    await openHero(page);
    // A key press first, so the browser treats focus as keyboard focus (:focus-visible)
    await page.keyboard.press('Shift');
    const stage = page.locator('.hero-model-stage');
    await stage.focus();
    await expect
      .poll(() =>
        stage.evaluate((el) => {
          const cs = getComputedStyle(el);
          return [cs.outlineWidth, cs.outlineOffset, cs.outlineColor, cs.outlineStyle];
        }),
      )
      .toEqual(['2px', '2px', 'rgb(35, 38, 34)', 'solid']);
  });

  test('the hint goes at the first interaction', async ({ page }) => {
    await openHero(page, false);
    await expect(page.locator('.hero-model-hint')).toHaveText('Drag to turn the house');
    await page.locator('.hero-model-stage').focus();
    await page.keyboard.press('ArrowRight');
    await expect(page.locator('.hero-model-hint')).toHaveCount(0);
  });

  test('the hint also goes by itself', async ({ page }) => {
    await openHero(page, false);
    await expect(page.locator('.hero-model-hint')).toHaveCount(1);
    await expect(page.locator('.hero-model-hint')).toHaveCount(0, { timeout: 12_000 });
  });

  test('on touch, a sideways drag turns it and a vertical swipe scrolls the page', async ({
    page,
    browserName,
    isMobile,
  }) => {
    test.skip(!isMobile || browserName !== 'chromium', 'Touch emulation (Chromium)');
    await openHero(page);
    await pause(page);
    const { x, y } = await grip(page);
    const cdp = await page.context().newCDPSession(page);
    const swipe = async (from: [number, number], to: [number, number]) => {
      const send = (type: 'touchStart' | 'touchMove' | 'touchEnd', at?: [number, number]) =>
        cdp.send('Input.dispatchTouchEvent', {
          type,
          touchPoints: at ? [{ x: Math.round(at[0]), y: Math.round(at[1]) }] : [],
        });
      await send('touchStart', from);
      for (let i = 1; i <= 12; i++) {
        const t = i / 12;
        await send('touchMove', [from[0] + (to[0] - from[0]) * t, from[1] + (to[1] - from[1]) * t]);
        await page.waitForTimeout(16);
      }
      await send('touchEnd');
      await page.waitForTimeout(700);
    };
    const before = await house(page);
    await swipe([x - 70, y], [x + 70, y]);
    expect(Math.abs(wrap((await house(page)).turn - before.turn))).toBeGreaterThan(10);
    expect(await page.evaluate(() => window.scrollY)).toBeLessThan(5);
    await swipe([x, y + 80], [x, y - 120]);
    expect(await page.evaluate(() => window.scrollY)).toBeGreaterThan(40);
  });

  test('the console is clean and axe finds nothing', async ({ page, browserName }) => {
    const errors: string[] = [];
    page.on('console', (m) => {
      if (fromTheBrowser(m, browserName)) return;
      if (m.type() === 'error' || m.type() === 'warning') errors.push(m.text());
    });
    await openHero(page);
    expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
    expect(errors).toEqual([]);
  });
});

test.describe('The hero house comes apart', () => {
  for (const vp of [
    { width: 1440, height: 900 },
    { width: 768, height: 1024 },
    { width: 390, height: 844 },
  ]) {
    test(`${vp.width}x${vp.height}: piece by piece with the scroll, and back exactly the same`, async ({
      page,
      browserName,
      isMobile,
    }, testInfo) => {
      test.skip(isReduced(testInfo), 'No morph under reduced motion');
      test.skip(isMobile, 'The sizes are the same in the desktop project');
      test.setTimeout(120_000);
      await page.setViewportSize(vp);
      await openHero(page);
      await pause(page);
      const narrow = vp.width < 1024;
      // Playwright's WebKit for Windows stops showing any WebGL canvas once it is given a new size
      // (a bare page with one red canvas does it too), so there only the state is compared
      const blank = browserName === 'webkit' && process.platform === 'win32';
      const built = page.locator('.building-site-window');
      // The site window without the header, whose buttons react to the pointer
      const clip = {
        x: narrow ? 0 : Math.ceil((vp.width * 5) / 12) + 2,
        y: 80,
        width: narrow ? vp.width : Math.floor((vp.width * 7) / 12) - 4,
        height: Math.round(vp.height * 0.45),
      };
      const look = async (m: number) => {
        await walkTo(page, await atMorph(page, m));
        return { ...(await house(page)), picture: await page.screenshot({ clip }) };
      };

      const steps = [0.2, 0.35, 0.55, 0.65, 0.75, 0.85, 1];
      const start = await house(page);
      expect(start.host).toBe(narrow ? 'layer' : 'hero');
      const down = new Map<number, Awaited<ReturnType<typeof look>>>();
      for (const m of steps) {
        const seen = await look(m);
        down.set(m, seen);
        expect(seen.host).toBe('layer');
        // The foundation has not started before the house is gone
        if (m < 1) expect(Number(await built.getAttribute('data-build-progress'))).toBe(0);
      }
      const apart = steps.map((m) => down.get(m)?.apart ?? -1);
      expect(apart[1], 'it has landed before it comes apart').toBe(0);
      expect(apart[6]).toBe(1);
      for (let i = 2; i < apart.length; i++) {
        expect(apart[i]).toBeGreaterThan(apart[i - 1] ?? 1);
        expect(
          !blank &&
            down.get(steps[i] ?? 0)?.picture.equals(down.get(steps[i - 1] ?? 0)?.picture as Buffer),
          `the picture changes by ${steps[i]}`,
        ).toBe(false);
      }

      for (const m of [...steps].reverse().slice(1)) {
        const again = await look(m);
        const before = down.get(m);
        expect(again.apart, `apart at ${m}`).toBe(before?.apart);
        expect(again.host).toBe(before?.host);
        if (browserName === 'chromium' && m >= 0.55) {
          expect(again.picture.equals(before?.picture as Buffer), `same picture at ${m}`).toBe(
            true,
          );
        }
      }
      // Back at the top it stands as the visitor left it
      await walkTo(page, 0);
      const back = await house(page);
      expect([back.turn, back.tilt, back.apart, back.host]).toEqual([
        start.turn,
        start.tilt,
        0,
        start.host,
      ]);
    });
  }

  test('it stops turning once the scroll takes over, and cannot be handled any more', async ({
    page,
  }, testInfo) => {
    test.skip(isReduced(testInfo), 'See reduced motion');
    await openHero(page);
    expect((await house(page)).inert).toBe(false);
    await walkTo(page, await atMorph(page, 0.5));
    // It eases to a stop, it does not freeze
    let last = NaN;
    await expect
      .poll(
        async () => {
          const { turn } = await house(page);
          const still = turn === last;
          last = turn;
          return still;
        },
        { intervals: [500], timeout: 15_000 },
      )
      .toBe(true);
    const a = await house(page);
    expect([a.inert, a.auto]).toEqual([true, false]);
    await page.waitForTimeout(700);
    expect((await house(page)).turn).toBe(a.turn);
    await walkTo(page, 0);
    await page.waitForTimeout(400);
    const b = await house(page);
    expect([b.inert, b.auto]).toEqual([false, true]);
  });

  test('a phone: it keeps its full tone until it comes apart, then turns dark for the text', async ({
    page,
  }, testInfo) => {
    test.skip(isReduced(testInfo), 'No morph under reduced motion');
    await page.setViewportSize({ width: 390, height: 844 });
    await openHero(page);
    const dim: number[] = [];
    for (const m of [0.3, 0.5, 0.55, 0.7, 0.45]) {
      await walkTo(page, await atMorph(page, m));
      dim.push((await house(page)).dim);
    }
    expect(dim.slice(0, 2)).toEqual([0, 0]);
    expect(dim[2]).toBeGreaterThan(0);
    expect(dim[2]).toBeLessThan(1);
    expect(dim.slice(3)).toEqual([1, 0]);
  });

  test('jumping to a section past the hero leaves nothing of the house behind', async ({
    page,
  }, testInfo) => {
    test.skip(isReduced(testInfo), 'See reduced motion');
    for (const id of ['envelope', 'completion', 'structure']) {
      await page.goto('about:blank');
      await page.goto(`/#${id}`);
      await page.waitForFunction(
        () =>
          document.querySelector('.hero-model-widget[data-hero-model="live"]') !== null &&
          document.documentElement.dataset.morphProgress === '1.000',
        null,
        { timeout: 20_000 },
      );
      await expect.poll(async () => (await house(page)).shown, id).toBe(false);
    }
  });
});

test.describe('The hero house: reduced motion', () => {
  test('scrolling does not draw it again: nothing about it has changed', async ({
    page,
  }, testInfo) => {
    test.skip(!isReduced(testInfo), 'Reduced-motion project only');
    await page.addInitScript(() => {
      const counted = window as unknown as { __draws: number };
      counted.__draws = 0;
      const gl = WebGL2RenderingContext.prototype;
      const draw = gl.drawElements;
      gl.drawElements = function (...args) {
        counted.__draws += 1;
        draw.apply(this, args);
      };
    });
    await openHero(page, false);
    const draws = () => page.evaluate(() => (window as unknown as { __draws: number }).__draws);
    await page.waitForTimeout(500);
    const before = await draws();
    expect(before).toBeGreaterThan(0);
    for (const share of [0.1, 0.2, 0.3]) {
      await page.evaluate((k) => {
        window.scrollTo(0, window.innerHeight * k);
      }, share);
      await page.waitForTimeout(250);
    }
    expect(await draws()).toBe(before);
  });

  test('stands still and whole, a drag still turns it, and it swaps for the building', async ({
    page,
    isMobile,
  }, testInfo) => {
    test.skip(!isReduced(testInfo) || isMobile, 'Reduced-motion project only');
    await openHero(page, false);
    const a = await house(page);
    expect([a.built, a.turn, a.tilt, a.auto]).toEqual([1, REST.turn, REST.tilt, false]);
    await page.waitForTimeout(1000);
    expect((await house(page)).turn).toBe(REST.turn);

    const { x, y } = await grip(page);
    await page.mouse.move(x, y);
    await page.mouse.down();
    await page.mouse.move(x + 100, y, { steps: 5 });
    await page.mouse.up();
    await page.waitForTimeout(200);
    const b = await house(page);
    expect(wrap(b.turn - a.turn)).toBeCloseTo(40, 0);
    await page.waitForTimeout(600);
    expect((await house(page)).turn, 'no fling and no turning').toBe(b.turn);
    await page.locator('.hero-model-stage').focus();
    await page.keyboard.press('ArrowRight');
    await page.waitForTimeout(100);
    expect(wrap((await house(page)).turn - b.turn), 'a key turns it at once').toBeCloseTo(15, 0);

    const heroH = await page.evaluate(() => document.getElementById('hero')?.offsetHeight ?? 0);
    await scrollTo(page, Math.round(heroH * 0.6));
    await page.waitForTimeout(300);
    expect(await morphValue(page)).toBe(0);
    expect(await house(page)).toMatchObject({ apart: 0, shown: true });
    await scrollTo(page, heroH + 10);
    await page.waitForTimeout(300);
    expect((await house(page)).shown).toBe(false);
  });
});

test.describe('The hero house: loading and cost', () => {
  test('its code and pictures come after the headline has been painted', async ({
    page,
    browserName,
  }) => {
    const chunks: string[] = [];
    page.on('request', (r) => {
      if (/HeroModel-[\w-]+\.js/.test(r.url())) chunks.push(r.url());
    });
    await page.goto('/');
    await expect(page.locator('.hero-headline')).toBeVisible();
    await expect(page.locator('html')).toHaveAttribute('data-hero-model', 'ready');
    expect(chunks).toHaveLength(1);
    if (browserName !== 'chromium') return;
    const t = await page.evaluate(() => ({
      fcp: performance.getEntriesByName('first-contentful-paint')[0]?.startTime ?? 0,
      ready: performance.getEntriesByName('hero-model-ready')[0]?.startTime ?? 0,
    }));
    expect(t.fcp).toBeGreaterThan(0);
    expect(t.ready).toBeGreaterThan(t.fcp);
  });

  test('without WebGL a still picture of the house stands in', async ({ page }) => {
    await page.addInitScript(() => {
      // Runs in the page: this browser has no WebGL 2
      const original = HTMLCanvasElement.prototype.getContext;
      HTMLCanvasElement.prototype.getContext = function (
        this: HTMLCanvasElement,
        kind: string,
        ...rest: unknown[]
      ) {
        if (kind === 'webgl2') return null;
        return (original as (...args: unknown[]) => unknown).call(this, kind, ...rest);
      } as typeof original;
    });
    await page.goto('/');
    await expect(page.locator('html')).toHaveAttribute('data-hero-model', 'ready');
    const still = page.locator('.hero-model-still');
    await expect(still).toBeVisible();
    await expect.poll(() => still.evaluate((el: HTMLImageElement) => el.naturalWidth)).toBe(1000);
    expect(await page.locator('.hero-model-canvas').count()).toBe(0);
  });

  test('a frame costs little, even on a processor four times slower', async ({
    page,
    browserName,
    isMobile,
  }, testInfo) => {
    test.skip(
      browserName !== 'chromium' || isReduced(testInfo) || isMobile,
      'Desktop Chromium CDP throttle, motion only',
    );
    test.setTimeout(60_000);
    const cdp = await page.context().newCDPSession(page);
    await cdp.send('Emulation.setCPUThrottlingRate', { rate: 4 });
    await openHero(page);
    await page.waitForTimeout(1500);
    const ms = Number(await page.locator('.hero-model-widget').getAttribute('data-frame-ms'));
    testInfo.annotations.push({ type: 'frame-ms-4x', description: String(ms) });
    expect(ms).toBeGreaterThan(0);
    // A loose guard: the figure moves with machine load (well under 4 ms when run alone)
    expect(ms).toBeLessThan(12);
  });
});
