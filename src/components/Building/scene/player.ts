/**
 * Draws the rendered site on a canvas for a given ScenePosition. The canvas holds the picture at
 * its own size; CSS scales it into the site window. Pictures load in the order they are needed, and
 * until one has arrived the building simply waits at the last step that can be shown.
 *
 * Every picture is kept as it was downloaded; only those round the current step are decoded, and
 * off the main thread, so drawing never waits for a decoder. A drawing touches only the area that
 * has changed since the last one.
 */
import { MOTION } from '../../../lib/motion';
import {
  chainFor,
  loadOrder,
  nearby,
  revealSlices,
  type SceneFrame,
  type ScenePosition,
} from './timeline';

export interface SceneSet {
  width: number;
  height: number;
  frames: readonly SceneFrame[];
}

interface PlayerOptions {
  set: SceneSet;
  urlOf: (file: string) => string;
  /** Called after each drawing with the step that is really on screen. */
  onDraw?: (shown: ScenePosition) => void;
}

type Area = Pick<SceneFrame, 'x' | 'y' | 'w' | 'h'>;

const samePosition = (a: ScenePosition | null, b: ScenePosition) =>
  a?.index === b.index && a.t === b.t;

export class ScenePlayer {
  private readonly files = new Map<number, Blob>();
  private readonly pictures = new Map<number, ImageBitmap>();
  private readonly requested = new Set<number>();
  private readonly decoding = new Set<number>();
  private readonly downloads = new AbortController();
  private readonly whole: Area;
  private readonly ctx: CanvasRenderingContext2D | null;
  /** The last complete step, kept so that a step in progress needs one picture on top of it. */
  private readonly settled: HTMLCanvasElement;
  private readonly settledCtx: CanvasRenderingContext2D | null;
  private settledIndex = -1;
  /** Where the canvas no longer shows what is settled. */
  private readonly stale = new Set<Area>();
  private wanted: ScenePosition = { index: 0, t: 0 };
  private drawn: ScenePosition | null = null;
  private frameRequest = 0;
  private stopped = false;

  constructor(
    canvas: HTMLCanvasElement,
    private readonly options: PlayerOptions,
  ) {
    const { width, height } = options.set;
    this.whole = { x: 0, y: 0, w: width, h: height };
    this.settled = document.createElement('canvas');
    for (const target of [canvas, this.settled]) {
      target.width = width;
      target.height = height;
    }
    this.ctx = canvas.getContext('2d');
    this.settledCtx = this.settled.getContext('2d');
    this.load();
  }

  show(position: ScenePosition) {
    if (samePosition(this.wanted, position)) return;
    const moved = this.wanted.index !== position.index;
    this.wanted = position;
    if (moved) {
      this.load();
      this.decode();
    }
    this.requestDraw();
  }

  stop() {
    this.stopped = true;
    this.downloads.abort();
    cancelAnimationFrame(this.frameRequest);
    for (const picture of this.pictures.values()) picture.close();
    this.pictures.clear();
  }

  private load() {
    const { set, urlOf } = this.options;
    const busy = this.requested.size - this.files.size;
    const queue = loadOrder(set.frames, this.wanted).filter((i) => !this.requested.has(i));
    for (const index of queue.slice(0, Math.max(0, MOTION.scene.parallelLoads - busy))) {
      const frame = set.frames[index];
      if (!frame) continue;
      this.requested.add(index);
      fetch(urlOf(frame.file), { signal: this.downloads.signal })
        .then((reply) => {
          if (!reply.ok) throw new Error(`${frame.file}: ${reply.status}`);
          return reply.blob();
        })
        .then((file) => {
          this.files.set(index, file);
          this.decode();
          this.load();
        })
        // A picture that fails is asked for again the next time the position moves
        .catch(() => this.requested.delete(index));
    }
  }

  /** Decodes the pictures round the wanted step and lets go of the others. */
  private decode() {
    const needed = new Set(nearby(this.options.set.frames, this.wanted));
    for (const [index, picture] of this.pictures) {
      if (needed.has(index)) continue;
      picture.close();
      this.pictures.delete(index);
    }
    for (const index of needed) {
      const file = this.files.get(index);
      if (!file || this.pictures.has(index) || this.decoding.has(index)) continue;
      this.decoding.add(index);
      createImageBitmap(file)
        .then((picture) => {
          if (this.stopped) {
            picture.close();
            return;
          }
          this.pictures.set(index, picture);
          if (!samePosition(this.drawn, this.wanted)) this.requestDraw();
        })
        .catch(() => {
          this.files.delete(index);
          this.requested.delete(index);
        })
        .finally(() => this.decoding.delete(index));
    }
  }

  private requestDraw() {
    if (this.frameRequest || this.stopped) return;
    this.frameRequest = requestAnimationFrame(() => {
      this.frameRequest = 0;
      this.draw();
    });
  }

  /** The nearest step at or before the wanted one whose pictures are all ready. */
  private available(): ScenePosition | null {
    const { frames } = this.options.set;
    for (let index = this.wanted.index; index >= 0; index--) {
      if (!chainFor(frames, index).every((i) => this.pictures.has(i))) continue;
      const next = index === this.wanted.index && this.pictures.has(index + 1);
      return { index, t: next ? this.wanted.t : 0 };
    }
    return null;
  }

  private settle(index: number) {
    const ctx = this.settledCtx;
    const from = this.settledIndex;
    if (!ctx || from === index) return;
    const { frames } = this.options.set;
    // One step on or back changes only the area of one picture
    const onward = index === from + 1;
    const changed = (onward ? frames[index] : index === from - 1 && frames[from]) || this.whole;
    ctx.save();
    ctx.beginPath();
    ctx.rect(changed.x, changed.y, changed.w, changed.h);
    ctx.clip();
    for (const i of onward ? [index] : chainFor(frames, index)) {
      const frame = frames[i];
      const picture = this.pictures.get(i);
      if (frame && picture) ctx.drawImage(picture, frame.x, frame.y);
    }
    ctx.restore();
    this.settledIndex = index;
    this.stale.add(changed);
  }

  private draw() {
    const position = this.available();
    if (!position || !this.ctx || samePosition(this.drawn, position)) return;
    this.settle(position.index);
    for (const { x, y, w, h } of this.stale) {
      this.ctx.drawImage(this.settled, x, y, w, h, x, y, w, h);
    }
    this.stale.clear();
    const next = this.options.set.frames[position.index + 1];
    const picture = this.pictures.get(position.index + 1);
    if (position.t > 0 && next && picture) {
      this.drawStep(next, picture, position.t);
      this.stale.add(next);
    }
    this.drawn = position;
    this.options.onDraw?.(position);
  }

  private drawStep(frame: SceneFrame, picture: ImageBitmap, t: number) {
    const ctx = this.ctx;
    if (!ctx) return;
    const { x, y, w, h, reveal } = frame;
    if (reveal === 'fade') {
      ctx.globalAlpha = t;
      ctx.drawImage(picture, x, y);
      ctx.globalAlpha = 1;
      return;
    }
    const upright = reveal === 'up' || reveal === 'down';
    const backwards = reveal === 'up' || reveal === 'left';
    const length = upright ? h : w;
    const { revealSoftness, revealStrips } = MOTION.scene;
    for (const { from, to, alpha } of revealSlices(t, revealSoftness, revealStrips)) {
      // Whole pixels, so neighbouring strips neither overlap nor leave a gap
      const a = Math.round((backwards ? 1 - to : from) * length);
      const b = Math.round((backwards ? 1 - from : to) * length);
      if (b <= a) continue;
      ctx.globalAlpha = alpha;
      if (upright) ctx.drawImage(picture, 0, a, w, b - a, x, y + a, w, b - a);
      else ctx.drawImage(picture, a, 0, b - a, h, x + a, y, b - a, h);
    }
    ctx.globalAlpha = 1;
  }
}
