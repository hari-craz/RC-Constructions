/**
 * Reads the rendered site picture in the building window: which step of the build is on the
 * canvas, where the drawing's own units are on the screen, and what colours are really drawn.
 */
import { readFileSync } from 'node:fs';
import { expect, type Page } from '@playwright/test';

const scene = JSON.parse(
  readFileSync(new URL('../../src/assets/site/scene.json', import.meta.url), 'utf8'),
) as { sets: { wide: { frames: { name: string; part: string | null }[] } } };

/** Every step of the build in order, from the empty plot to the garden lamps. */
export const STEPS = scene.sets.wide.frames.map((frame) => frame.name);

export const stepIndex = (name: string) => STEPS.indexOf(name);

/** The last step that a scroll part ("structure:0") draws. */
export const lastStepOfPart = (part: string) =>
  scene.sets.wide.frames.reduce((last, frame, i) => (frame.part === part ? i : last), -1);

/** Drawing units (src/components/Building/geometry.ts). */
export const GROUND_Y = 620;
export const FRAME = { left: 160, right: 960 } as const;

/**
 * Middles of rooms that are lit in the evening, clear of railings and curtains, each with the x of
 * the column beside it.
 */
const LIT_ROOMS = [
  { x: 430, y: 556, column: 343 },
  { x: 255, y: 430, column: 343 },
  { x: 430, y: 292, column: 343 },
  { x: 255, y: 302, column: 343 },
  { x: 606, y: 302, column: 518 },
  { x: 430, y: 164, column: 343 },
] as const;

export interface SitePicture {
  /** Index of the complete step plus the share of the next one: 6.4 is step 6 and 40% of step 7. */
  built: number;
  step: string;
  /** Screen pixels per drawing unit, and the place of drawing unit 0, 0. */
  unit: number;
  x0: number;
  y0: number;
  window: { left: number; top: number; width: number; height: number };
}

export async function sitePicture(page: Page): Promise<SitePicture> {
  const raw = await page.evaluate(() => {
    const root = document.querySelector<HTMLElement>('.building-site-window');
    const scene = document.querySelector('.building-scene')?.getBoundingClientRect();
    const win = root?.getBoundingClientRect();
    if (!root || !scene || !win) return null;
    const unit = scene.width / 1400;
    return {
      step: root.dataset.scene ?? '',
      share: Number(root.dataset.sceneShare ?? 0),
      unit,
      x0: scene.left + 140 * unit,
      y0: scene.top + 420 * unit,
      window: { left: win.left, top: win.top, width: win.width, height: win.height },
    };
  });
  if (!raw) throw new Error('The site window is not on the page');
  const { share, ...rest } = raw;
  return { ...rest, built: stepIndex(raw.step) + share };
}

/** Waits until the canvas shows a step (its pictures load when they are first needed). */
export async function waitForStep(page: Page, name: string) {
  await expect(page.locator('.building-site-window')).toHaveAttribute('data-scene', name, {
    timeout: 15_000,
  });
}

/** Relative luminance (0 to 1) of a small patch of the canvas around each point (drawing units). */
export const brightness = (page: Page, points: readonly (readonly [number, number])[]) =>
  page.evaluate((list) => {
    const canvas = document.querySelector<HTMLCanvasElement>('.building-picture');
    const size = 12;
    const probe = document.createElement('canvas');
    probe.width = probe.height = size;
    const ctx = probe.getContext('2d', { willReadFrequently: true });
    if (!canvas || !ctx) return [];
    const scale = canvas.width / 1400;
    const linear = (v: number) => (v <= 10 ? v / 3294 : ((v / 255 + 0.055) / 1.055) ** 2.4);
    return list.map(([x, y]) => {
      ctx.clearRect(0, 0, size, size);
      const [left, top] = [(x + 140) * scale - size / 2, (y + 420) * scale - size / 2];
      ctx.drawImage(canvas, left, top, size, size, 0, 0, size, size);
      const { data } = ctx.getImageData(0, 0, size, size);
      let sum = 0;
      for (let i = 0; i < data.length; i += 4) {
        sum +=
          0.2126 * linear(data[i] ?? 0) +
          0.7152 * linear(data[i + 1] ?? 0) +
          0.0722 * linear(data[i + 2] ?? 0);
      }
      return sum / (size * size);
    });
  }, points);

/**
 * How many of the evening's lit rooms are lit on the canvas. By day the wall beside a window is
 * several times brighter than the room behind the glass; a lit room is the brighter of the two.
 */
export async function litRooms(page: Page): Promise<{ lit: number; of: number }> {
  const values = await brightness(
    page,
    LIT_ROOMS.flatMap(({ x, y, column }) => [[x, y] as const, [column, y] as const]),
  );
  const lit = LIT_ROOMS.filter((_, i) => (values[2 * i] ?? 0) > (values[2 * i + 1] ?? 1)).length;
  return { lit, of: LIT_ROOMS.length };
}
