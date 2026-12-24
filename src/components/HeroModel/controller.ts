import { onMorph, type MorphState } from '../../lib/morph';
import { MOTION } from '../../lib/motion';
import { siteTarget } from '../../lib/siteTarget';
import type { HeroFiles } from './assets';
import { HouseRenderer } from './renderer';
import {
  apartAt,
  clamp01,
  clampTilt,
  dimAt,
  edgeAt,
  gardenAt,
  landedView,
  restingView,
  smooth,
  turnedView,
  viewAt,
  wrapAngle,
  type Area,
  type HouseView,
} from './view';

const M = MOTION.model3d;
const MO = MOTION.morph;
const NARROW_QUERY = '(width < 1024px)';
const AUTO_SPEED = 360 / M.autoSeconds;

export interface ControllerElements {
  /** The whole widget; receives data-* state. */
  root: HTMLElement;
  /** The interactive area (pointer drag, keyboard); on desktop also the area the house stands in. */
  stage: HTMLElement;
  /** The hero text the house keeps clear of. */
  text: HTMLElement | null;
  /** The fixed layer that carries the house once it leaves the hero. */
  layer: HTMLElement | null;
  canvas: HTMLCanvasElement;
}

export interface ControllerOptions {
  reducedMotion: boolean;
  onInteract: () => void;
}

/**
 * Drives the hero house. It always turns by itself; a drag takes over, and when it is let go the
 * speed of the hand runs over into the steady turn, from wherever the house was left. The scroll
 * morph turns it to the front, sets it down where the building will stand and takes it apart.
 * One requestAnimationFrame loop runs only while something moves.
 */
export class ModelController {
  private turn: number = M.restTurn;
  private tilt: number = M.restTilt;
  /** Degrees a second, and degrees still to go after a key press. */
  private speed = { turn: 0, tilt: 0 };
  private togo = { turn: 0, tilt: 0 };
  private paused = false;
  private dragging = false;
  private visible = true;
  private morph: MorphState = { m: 0, beyond: 0 };
  /** How much of the house has been put together on first load: 0 to 1. */
  private built: number;
  private rest: HouseView = restingView({ left: 0, top: 0, width: 1, height: 1 }, 1, 0, 0);
  private landed: HouseView = this.rest;
  /** The left edge of the site window. */
  private siteLeft = 0;
  /** On desktop the house leaves the hero this much higher than it stood (a hero taller than the screen). */
  private climbed = 0;
  private narrow = false;
  private host: 'hero' | 'layer' | null = null;
  private pointers = new Map<number, { x: number; y: number }>();
  private lastMove = 0;
  private raf = 0;
  private last = 0;
  private density = 1;
  private quality = 0;
  /** The machine cannot keep up even at the smallest drawing size. */
  private easy = false;
  private slowFrames = 0;
  private countedFrames = 0;
  private drawMs = 0;
  private drawn = 0;
  private statsAt = 0;
  private destroyed = false;
  private readonly still: boolean;
  private readonly cleanups: (() => void)[] = [];

  constructor(
    private readonly el: ControllerElements,
    private readonly renderer: HouseRenderer,
    private readonly opts: ControllerOptions,
  ) {
    this.still = opts.reducedMotion;
    this.built = this.still ? 1 : 0;
    // Without a graphics card a moving house starts light; one that stands still is drawn once, in full
    if (renderer.slow && !this.still) {
      this.quality = M.qualities.length - 1;
      this.easy = true;
    }
    this.bind();
  }

  /** Puts the files on the graphics card in two steps, then starts. */
  async start(files: HeroFiles, inOwnTask: <T>(run: () => T) => Promise<T>) {
    await inOwnTask(() => {
      if (!this.destroyed) this.renderer.prepareHouse(files);
    });
    await inOwnTask(() => {
      if (!this.destroyed) this.renderer.preparePlants(files);
    });
    if (this.destroyed) return;
    this.measure();
    this.request();
  }

  destroy() {
    this.destroyed = true;
    cancelAnimationFrame(this.raf);
    this.cleanups.forEach((fn) => fn());
    this.cleanups.length = 0;
  }

  // ----- movement ------------------------------------------------------------------------------

  /** Under reduced motion the house does not follow the scroll: it is there, or it is not. */
  private get m(): number {
    return this.still ? 0 : this.morph.m;
  }

  private get turning(): boolean {
    return (
      !this.still &&
      !this.paused &&
      !this.dragging &&
      this.visible &&
      !document.hidden &&
      this.built >= 1 &&
      this.morph.m < MO.autoStopShare
    );
  }

  private request() {
    if (this.destroyed || this.raf) return;
    this.raf = requestAnimationFrame((now) => this.tick(now));
  }

  private tick(now: number) {
    this.raf = 0;
    if (this.destroyed) return;
    // A hand on the house and the scroll are always followed at full speed
    const fps = this.easy && this.turning && this.m === 0 ? M.easyFps : M.maxFps;
    if (this.last && now - this.last < 1000 / fps - 3) {
      this.request();
      return;
    }
    const passed = this.last ? now - this.last : 1000 / M.maxFps;
    this.last = now;
    const dt = Math.min(0.1, passed / 1000);

    if (this.built < 1) this.built = Math.min(1, this.built + dt / M.introSeconds);

    const turning = this.turning;
    if (!this.dragging) {
      // The speed a drag left behind runs over into the steady turn (or to rest)
      const keep = Math.exp(-M.speedDecay * dt);
      const steady = turning ? AUTO_SPEED : 0;
      this.speed.turn = steady + (this.speed.turn - steady) * keep;
      this.speed.tilt *= keep;
      if (Math.abs(this.speed.tilt) < M.restSpeed) this.speed.tilt = 0;
      if (!turning && Math.abs(this.speed.turn) < M.restSpeed) this.speed.turn = 0;
      const part = 1 - Math.exp(-dt / M.stepSeconds);
      const step = { turn: this.togo.turn * part, tilt: this.togo.tilt * part };
      this.togo.turn = this.settle(this.togo.turn - step.turn);
      this.togo.tilt = this.settle(this.togo.tilt - step.tilt);
      this.turn = wrapAngle(this.turn + this.speed.turn * dt + step.turn);
      this.tilt = clampTilt(this.tilt + this.speed.tilt * dt + step.tilt);
    }
    this.render(now);
    this.adapt(passed);

    if (
      turning ||
      this.built < 1 ||
      this.speed.turn !== 0 ||
      this.speed.tilt !== 0 ||
      this.togo.turn !== 0 ||
      this.togo.tilt !== 0
    ) {
      this.request();
    } else {
      this.last = 0;
      this.publish();
    }
  }

  private settle = (degrees: number) => (Math.abs(degrees) < 0.05 ? 0 : degrees);

  /** On a machine that cannot keep up, fewer pixels are drawn, and in the end fewer frames. */
  private adapt(passed: number) {
    if (passed > 500 || this.easy) return;
    this.countedFrames += 1;
    if (passed > M.slowFrameMs) this.slowFrames += 1;
    if (this.countedFrames < M.framesJudged) return;
    if (this.slowFrames > M.framesJudged / 2) {
      if (this.quality < M.qualities.length - 1) {
        this.quality += 1;
        this.measure();
      } else this.easy = true;
    }
    this.countedFrames = 0;
    this.slowFrames = 0;
  }

  private step(turn: number, tilt: number) {
    this.opts.onInteract();
    if (this.still) {
      this.turn = wrapAngle(this.turn + turn);
      this.tilt = clampTilt(this.tilt + tilt);
    } else {
      this.togo.turn += turn;
      this.togo.tilt += tilt;
    }
    this.request();
  }

  // ----- drawing -------------------------------------------------------------------------------

  /**
   * Where the canvas is. Below 1024 px it is always in the fixed layer behind the text. On desktop it
   * stands in the hero, behind the headline, until the morph begins; then it moves to the layer above
   * the site window. Its size and place on screen stay the same.
   */
  private place(m: number) {
    const { layer, stage, canvas } = this.el;
    const want = layer && (this.narrow || m > 0) ? 'layer' : 'hero';
    if (want === this.host) return;
    this.host = want;
    (want === 'layer' && layer ? layer : stage).appendChild(canvas);
    this.position();
  }

  private box: Area = { left: 0, top: 0, width: 1, height: 1 };
  private stageAt = { left: 0, top: 0 };

  private position() {
    const { style } = this.el.canvas;
    const from = this.host === 'layer' ? { left: 0, top: 0 } : this.stageAt;
    style.left = `${this.box.left - from.left}px`;
    style.top = `${this.box.top - from.top}px`;
    style.width = `${this.box.width}px`;
    style.height = `${this.box.height}px`;
  }

  private render(now = performance.now()) {
    const m = this.m;
    this.place(m);
    // The plinth stays on the ground line and fades while the pit is dug where it stood
    const plinth =
      m >= 1 ? 1 - clamp01(this.morph.beyond / (window.innerHeight * MO.plinthFadeViewport)) : 1;
    const gone = this.still ? this.morph.m >= 1 : plinth <= 0;
    const { style } = this.el.canvas;
    const display = gone ? 'none' : '';
    if (style.display !== display) style.display = display;
    if (gone) {
      this.publish(plinth);
      return;
    }

    const began = performance.now();
    const rest = turnedView(this.rest, this.turn, this.tilt);
    if (this.host === 'layer') rest.cy -= this.climbed;
    this.renderer.draw({
      view: viewAt(rest, this.landed, m),
      apart: Math.max(apartAt(m), 1 - smooth(this.built)),
      plinth,
      garden: gardenAt(m),
      dim: this.narrow ? dimAt(m) : 0,
      edge: edgeAt(m, this.box.left, this.siteLeft),
    });
    this.drawMs += performance.now() - began;
    this.drawn += 1;
    if (now - this.statsAt > M.statsMs || !this.turning) this.publish(plinth, now);
  }

  /** What tests and styles can read. */
  private publish(plinth = 1, now = performance.now()) {
    const { dataset } = this.el.root;
    dataset.turn = this.turn.toFixed(2);
    dataset.tilt = this.tilt.toFixed(2);
    dataset.auto = this.turning ? 'true' : 'false';
    dataset.paused = this.paused ? 'true' : 'false';
    dataset.built = this.built.toFixed(3);
    dataset.apart = apartAt(this.m).toFixed(3);
    dataset.dim = (this.narrow ? dimAt(this.m) : 0).toFixed(3);
    dataset.host = this.host ?? '';
    dataset.plinth = plinth.toFixed(2);
    if (this.drawn > 0 && now - this.statsAt > M.statsMs) {
      dataset.frameMs = (this.drawMs / this.drawn).toFixed(2);
      this.drawMs = 0;
      this.drawn = 0;
      this.statsAt = now;
    }
  }

  private measure() {
    const { stage, text, canvas } = this.el;
    const vw = window.innerWidth;
    const vh = window.innerHeight;
    this.narrow = window.matchMedia(NARROW_QUERY).matches;
    const hero = document.getElementById('hero')?.getBoundingClientRect();
    // As they are with the hero at the top of the screen, wherever the page is scrolled to
    const down = hero?.top ?? 0;
    const r = stage.getBoundingClientRect();
    this.stageAt = { left: r.left, top: r.top - down };
    this.climbed = Math.max(0, (hero?.height ?? vh) - vh);

    let area: Area = { ...this.stageAt, width: r.width || 1, height: r.height || 1 };
    const headline = text?.querySelector('h1');
    if (!this.narrow && headline) {
      // The letters themselves, not their box: the house starts to the right of them
      const letters = document.createRange();
      letters.selectNodeContents(headline);
      const right = area.left + area.width;
      area.left = Math.max(area.left, letters.getBoundingClientRect().right + M.headlineGap);
      area.width = Math.max(1, right - area.left);
    }
    if (this.narrow) {
      const words = text?.getBoundingClientRect();
      const wordsTop = words ? words.top - down : vh;
      const room = wordsTop - this.stageAt.top;
      area =
        room >= vh * M.overlayRoom
          ? { left: 0, top: this.stageAt.top, width: vw, height: room }
          : {
              // A low, wide screen: beside the text
              left: words?.right ?? 0,
              top: this.stageAt.top,
              width: vw - (words?.right ?? 0),
              height: vh - this.stageAt.top,
            };
    }
    this.rest = restingView(area, this.narrow ? M.overlayFill : M.heroFill, M.restTurn, M.restTilt);
    this.landed = landedView(siteTarget(vw, vh, this.narrow));

    // Everything the house can cover on its way from the hero to the site
    const left = this.narrow ? 0 : Math.floor(vw * MO.wayLeft);
    this.siteLeft = this.narrow ? 0 : (vw * 5) / 12;
    this.box = { left, top: 0, width: vw - left, height: vh };
    this.density =
      Math.min(
        window.devicePixelRatio || 1,
        M.maxDensity,
        Math.sqrt(M.maxPixels / (this.box.width * this.box.height)),
      ) * (M.qualities[this.quality] ?? 1);
    canvas.dataset.quality = String(this.quality);
    this.renderer.resize(this.box, this.density);
    this.position();
    this.render();
  }

  // ----- input ---------------------------------------------------------------------------------

  private listen<K extends keyof HTMLElementEventMap>(
    target: HTMLElement,
    type: K,
    fn: (e: HTMLElementEventMap[K]) => void,
  ) {
    target.addEventListener(type, fn as EventListener);
    this.cleanups.push(() => target.removeEventListener(type, fn as EventListener));
  }

  private bind() {
    const { root, stage } = this.el;

    this.listen(stage, 'pointerdown', (e) => {
      if (e.pointerType === 'mouse' && e.button !== 0) return;
      stage.setPointerCapture(e.pointerId);
      this.pointers.set(e.pointerId, { x: e.clientX, y: e.clientY });
      this.dragging = true;
      this.speed = { turn: 0, tilt: 0 };
      this.togo = { turn: 0, tilt: 0 };
      this.lastMove = performance.now();
      this.opts.onInteract();
    });
    this.listen(stage, 'pointermove', (e) => {
      const from = this.pointers.get(e.pointerId);
      if (!from) return;
      const now = performance.now();
      const seconds = Math.max(0.001, (now - this.lastMove) / 1000);
      const share = M.dragDegPerPx / this.pointers.size;
      const turn = (e.clientX - from.x) * share;
      // A finger that moves up or down scrolls the page
      const tilt = e.pointerType === 'touch' ? 0 : (e.clientY - from.y) * share;
      this.turn = wrapAngle(this.turn + turn);
      this.tilt = clampTilt(this.tilt + tilt);
      const mixed = (old: number, moved: number) =>
        Math.max(-M.maxSpeed, Math.min(M.maxSpeed, (old + moved / seconds) / 2));
      this.speed = { turn: mixed(this.speed.turn, turn), tilt: mixed(this.speed.tilt, tilt) };
      this.pointers.set(e.pointerId, { x: e.clientX, y: e.clientY });
      this.lastMove = now;
      this.request();
    });
    const release = (e: PointerEvent) => {
      if (!this.pointers.delete(e.pointerId)) return;
      if (stage.hasPointerCapture(e.pointerId)) stage.releasePointerCapture(e.pointerId);
      if (this.pointers.size > 0) return;
      this.dragging = false;
      // Held still before it was let go: no fling
      if (performance.now() - this.lastMove > M.holdMs || this.still) {
        this.speed = { turn: 0, tilt: 0 };
      }
      this.request();
    };
    this.listen(stage, 'pointerup', release);
    this.listen(stage, 'pointercancel', release);

    this.listen(stage, 'keydown', (e) => {
      if (e.target !== stage || e.altKey || e.ctrlKey || e.metaKey) return;
      const keys: Record<string, () => void> = {
        ArrowLeft: () => this.step(-M.stepDeg, 0),
        ArrowRight: () => this.step(M.stepDeg, 0),
        ArrowUp: () => this.step(0, -M.stepDeg / 2),
        ArrowDown: () => this.step(0, M.stepDeg / 2),
        ' ': () => {
          this.paused = !this.paused;
          this.speed = { turn: 0, tilt: 0 };
          this.opts.onInteract();
          this.publish();
          this.request();
        },
      };
      const act = keys[e.key];
      if (!act) return;
      e.preventDefault();
      act();
    });

    const measure = () => {
      this.measure();
      this.request();
    };
    const resized = new ResizeObserver(measure);
    resized.observe(stage);
    if (this.el.text) resized.observe(this.el.text);
    this.cleanups.push(() => resized.disconnect());
    window.addEventListener('resize', measure, { passive: true });
    this.cleanups.push(() => window.removeEventListener('resize', measure));

    const seen = new IntersectionObserver((entries) => {
      this.visible = entries.some((entry) => entry.isIntersecting);
      if (this.visible) this.request();
    });
    seen.observe(root);
    this.cleanups.push(() => seen.disconnect());

    const shown = () => {
      if (!document.hidden) this.request();
    };
    document.addEventListener('visibilitychange', shown);
    this.cleanups.push(() => document.removeEventListener('visibilitychange', shown));

    // The morph follows the scroll (see lib/morph.ts)
    this.cleanups.push(
      onMorph((state) => {
        // Under reduced motion the scroll only takes the house away or brings it back
        const same = this.still && state.m >= 1 === this.morph.m >= 1;
        this.morph = state;
        // The hint goes first, and the house can no longer be handled
        const keep = this.still ? 1 : 1 - clamp01(state.m / MO.controlsFadeEnd);
        root.style.setProperty('--hm-hint-opacity', keep.toFixed(3));
        const away = state.m >= MO.controlsFadeEnd;
        if (root.inert !== away) root.inert = away;
        if (!same) this.request();
      }),
    );
  }
}
