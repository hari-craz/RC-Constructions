import { MOTION } from './motion';

/**
 * The morph: how far the hero has handed over to the building. It is a pure function of the scroll
 * position, so it reverses exactly and an anchor jump lands in the right state.
 *
 *   m = 0   the hero house stands in the hero (the About sheet has not begun to arrive)
 *   m = 1   the About sheet has reached the top; the house is gone and the foundation begins
 *
 * `beyond` is how many pixels the page has scrolled past that point.
 */
export interface MorphState {
  m: number;
  beyond: number;
}

type Listener = (state: MorphState) => void;

const listeners = new Set<Listener>();
let current: MorphState = { m: 0, beyond: 0 };
let reduced = false;
let frame = 0;
let started = 0;

const clamp01 = (v: number) => Math.max(0, Math.min(1, v));
const ramp = (v: number, from: number, to: number) => clamp01((v - from) / (to - from));

export function readMorph(): MorphState {
  const hero = document.getElementById('hero');
  const vh = window.innerHeight || 1;
  const heroHeight = hero ? hero.offsetHeight : vh;
  const y = window.scrollY;
  if (reduced) return { m: y >= heroHeight ? 1 : 0, beyond: Math.max(0, y - heroHeight) };
  return { m: clamp01((y - (heroHeight - vh)) / vh), beyond: Math.max(0, y - heroHeight) };
}

/** How far the stage backdrop has turned from the hero's concrete to the site's formwork. */
export function backdropMix(m: number): number {
  return ramp(m, MOTION.morph.backdropStart, MOTION.morph.backdropEnd);
}

/** The hero text fades before the backdrop turns, so it never sits on a mid-grey. */
export function heroTextOpacity(m: number): number {
  return 1 - ramp(m, MOTION.morph.heroTextFadeStart, MOTION.morph.heroTextFadeEnd);
}

/**
 * Keeps a custom property of one element in step with the morph. Never set such a value on the root:
 * every element inherits it, so the whole page is restyled on each frame.
 */
export function followMorph(
  element: HTMLElement | null,
  property: string,
  valueAt: (m: number) => number,
): () => void {
  let last = '';
  return onMorph(({ m }) => {
    const value = valueAt(m).toFixed(3);
    if (value === last) return;
    last = value;
    element?.style.setProperty(property, value);
  });
}

function publish() {
  frame = 0;
  current = readMorph();
  const root = document.documentElement;
  root.dataset.morphProgress = current.m.toFixed(3);
  root.dataset.stageDark = backdropMix(current.m) === 1 ? 'true' : 'false';
  listeners.forEach((fn) => fn(current));
}

function schedule() {
  if (!frame) frame = requestAnimationFrame(publish);
}

export function onMorph(fn: Listener): () => void {
  listeners.add(fn);
  fn(current);
  return () => listeners.delete(fn);
}

/** Start following the scroll (once; a repeat call only updates the reduced-motion setting). */
export function startMorph(reducedMotion: boolean): () => void {
  reduced = reducedMotion;
  if (started++ === 0) {
    window.addEventListener('scroll', schedule, { passive: true });
    window.addEventListener('resize', schedule, { passive: true });
  }
  publish();
  return () => {
    if (--started === 0) {
      window.removeEventListener('scroll', schedule);
      window.removeEventListener('resize', schedule);
      cancelAnimationFrame(frame);
      frame = 0;
    }
  };
}

/** Shares of the morph (0 to 1) at which a window of it begins and ends, eased in and out. */
export function morphRamp(m: number, from: number, to: number): number {
  const t = ramp(m, from, to);
  return t * t * (3 - 2 * t);
}
