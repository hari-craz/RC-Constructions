/**
 * The life on the finished site: a car drives past and people walk along the pavement. Pure
 * functions of the time spent running, so pausing holds everything exactly where it is. The
 * sprites are rendered from the same scene as the building (scripts/site-render/life.py).
 */
import { MOTION } from '../../../lib/motion';

/** Equal cells in rows, in picture pixels. `x`, `y`: where the first cell stands (drawing units). */
interface SpriteSheet {
  file: string;
  columns: number;
  w: number;
  h: number;
  x: number;
  y: number;
}

/** The car seen from the site camera at evenly spaced places along the road. */
export interface CarSprites extends SpriteSheet {
  views: number;
  /** Drawing units from one place to the next. */
  step: number;
  /** The light of its headlamps on the road, which travels with it. */
  light: SpriteSheet;
}

/** One person: a row of moments of the stride walking right, then a row walking left. */
export interface WalkerSprites extends SpriteSheet {
  /** Moments of one full stride (both feet). */
  phases: number;
  /** Drawing units covered by one full stride. */
  stride: number;
  /** Drawing units walked before turning back. */
  range: number;
}

export interface SiteLife {
  /** Picture pixels per drawing unit. */
  scale: number;
  car: CarSprites;
  walkers: WalkerSprites[];
}

/** The part of the picture the car and people move in (drawing units). */
export const LIFE_STRIP = { x: -140, y: 560, width: 1400, height: 160 } as const;

/** How far along the road the car is, or null while it is out of sight between two drives. */
export function carAt(seconds: number, { step, views }: CarSprites): number | null {
  const { carSpeed, carAwaySeconds } = MOTION.siteLife;
  const drive = (step * (views - 1)) / carSpeed;
  const t = seconds % (drive + carAwaySeconds);
  return t < drive ? t * carSpeed : null;
}

/** A walker goes to the end of their stretch and back. The feet follow the ground covered. */
export function walkerAt(seconds: number, { range, stride, phases }: WalkerSprites) {
  const covered = seconds * MOTION.siteLife.walkSpeed;
  const lap = covered % (2 * range);
  const back = lap > range;
  return {
    distance: back ? 2 * range - lap : lap,
    back,
    phase: Math.floor((covered / stride) * phases) % phases,
  };
}

export function drawLife(
  ctx: CanvasRenderingContext2D,
  life: SiteLife,
  pictures: ReadonlyMap<string, HTMLImageElement>,
  seconds: number,
) {
  const { scale, car, walkers } = life;
  const cell = (sheet: SpriteSheet, index: number, moved: number) => {
    const picture = pictures.get(sheet.file);
    if (!picture) return;
    const { columns, w, h } = sheet;
    const left = (sheet.x + moved - LIFE_STRIP.x) * scale;
    const top = (sheet.y - LIFE_STRIP.y) * scale;
    const [column, row] = [index % columns, Math.floor(index / columns)];
    ctx.drawImage(picture, column * w, row * h, w, h, left, top, w, h);
  };
  ctx.clearRect(0, 0, ctx.canvas.width, ctx.canvas.height);
  // The pavement is behind the road, so the people come first
  for (const walker of walkers) {
    const { distance, back, phase } = walkerAt(seconds, walker);
    cell(walker, phase + (back ? walker.phases : 0), distance);
  }
  const along = carAt(seconds, car);
  if (along === null) return;
  cell(car.light, 0, along);
  cell(car, Math.round(along / car.step), along);
}
