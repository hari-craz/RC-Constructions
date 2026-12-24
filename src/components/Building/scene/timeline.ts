/**
 * Which rendered picture of the site belongs to a scroll position. Pure functions: the picture is
 * a function of the scroll parts' progress only, so scrolling back takes the building apart again
 * exactly as it went up.
 */
type Reveal = 'up' | 'down' | 'left' | 'right' | 'fade';

/** One step of the build (scripts/site-render/states.py), as packed by scripts/site-render/pack.py. */
export interface SceneFrame {
  name: string;
  /** The scroll part that plays this step ("structure:0"); the empty plot has none. */
  part: string | null;
  reveal: Reveal;
  /** Share of the part's scroll, relative to the part's other steps. */
  weight: number;
  /** A whole picture; the others hold only what changed since the step before. */
  key: boolean;
  x: number;
  y: number;
  w: number;
  h: number;
  file: string;
}

/** Step `index` is complete and the next one is shown by the share `t` (0 to 1). */
export interface ScenePosition {
  index: number;
  t: number;
}

export function scenePosition(
  frames: readonly SceneFrame[],
  progressOf: (part: string) => number,
): ScenePosition {
  let index = 0;
  while (index + 1 < frames.length) {
    const part = frames[index + 1]?.part ?? '';
    const steps = frames.slice(index + 1).filter((frame) => frame.part === part);
    const progress = progressOf(part);
    if (progress < 1) {
      let left = progress * steps.reduce((sum, step) => sum + step.weight, 0);
      for (const step of steps) {
        if (left < step.weight) return { index, t: Math.max(0, left / step.weight) };
        left -= step.weight;
        index += 1;
      }
      return { index, t: 0 };
    }
    index += steps.length;
  }
  return { index, t: 0 };
}

/** The last step of a stage ("structure"), for the still pictures under reduced motion. */
export function lastStepOf(frames: readonly SceneFrame[], stage: string): number {
  return frames.reduce((last, frame, i) => (frame.part?.startsWith(`${stage}:`) ? i : last), 0);
}

/** The pictures that must be laid over each other to show step `index`: a whole one, then patches. */
export function chainFor(frames: readonly SceneFrame[], index: number): number[] {
  const chain: number[] = [];
  for (let i = index; i >= 0; i--) {
    chain.unshift(i);
    if (frames[i]?.key) break;
  }
  return chain;
}

/**
 * The pictures to hold decoded at step `index`: those that make up this step and the one before it
 * (scrolling back needs them at once) and the next two. The others stay compressed.
 */
export function nearby(frames: readonly SceneFrame[], { index }: ScenePosition): number[] {
  const steps = [index - 1, index, index + 1, index + 2].filter((i) => i >= 0 && i < frames.length);
  return [...new Set([...steps, ...steps.slice(0, 2).flatMap((i) => chainFor(frames, i))])];
}

/** Loading order: what the current position needs, what comes next, then everything else. */
export function loadOrder(frames: readonly SceneFrame[], { index }: ScenePosition): number[] {
  const next = [index + 1, index + 2].filter((i) => i < frames.length);
  return [...new Set([...chainFor(frames, index), ...next, ...frames.keys()])];
}

export interface Slice {
  /** The strip from `from` to `to` (0 to 1 along the reveal direction). */
  from: number;
  to: number;
  alpha: number;
}

/**
 * A step arrives behind a soft edge: everything the edge has passed is solid, the edge itself is a
 * ladder of thin strips. At t = 0 nothing is shown and at t = 1 all of it is.
 */
export function revealSlices(t: number, soft: number, strips: number): Slice[] {
  if (t <= 0) return [];
  if (t >= 1) return [{ from: 0, to: 1, alpha: 1 }];
  const solid = t * (1 + soft) - soft;
  const slices: Slice[] = solid > 0 ? [{ from: 0, to: solid, alpha: 1 }] : [];
  for (let i = 0; i < strips; i++) {
    const from = Math.max(0, solid + (i * soft) / strips);
    const to = Math.min(1, solid + ((i + 1) * soft) / strips);
    if (to > from) slices.push({ from, to, alpha: 1 - (i + 0.5) / strips });
  }
  return slices;
}
