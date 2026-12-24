import { describe, expect, it } from 'vitest';
import { STAGES } from '../../../data/stages';
import { COVER } from '../geometry';
import { SCENE, sceneUrl } from './assets';
import {
  chainFor,
  lastStepOf,
  loadOrder,
  nearby,
  revealSlices,
  scenePosition,
  type SceneFrame,
} from './timeline';

const { wide, narrow } = SCENE.sets;
const PARTS = STAGES.flatMap((stage) =>
  Array.from({ length: stage.parts }, (_, i) => `${stage.id}:${i}`),
);

/** Progress of every part when `done` parts are complete and the next one is at `share`. */
const progress = (done: number, share: number) => (part: string) => {
  const i = PARTS.indexOf(part);
  return i < done ? 1 : i === done ? share : 0;
};

describe('the rendered steps of the build', () => {
  it('cover every scroll part, in the order the parts are scrolled', () => {
    const played = wide.frames.slice(1).map((frame) => frame.part);
    expect(wide.frames[0]?.part).toBeNull();
    expect(played.filter((part, i) => part !== played[i - 1])).toEqual(PARTS);
  });

  it('are the same steps for wide and narrow screens, and every picture exists', () => {
    const steps = (set: typeof wide) => set.frames.map(({ name, part, key }) => [name, part, key]);
    expect(steps(narrow)).toEqual(steps(wide));
    for (const frame of wide.frames) expect(sceneUrl('wide', frame.file)).not.toBe('');
    for (const frame of narrow.frames) expect(sceneUrl('narrow', frame.file)).not.toBe('');
  });

  it('stay inside the picture, which covers what the window is laid out for', () => {
    expect(SCENE.cover).toEqual(COVER);
    for (const set of [wide, narrow]) {
      expect(set.width / set.height).toBeCloseTo(COVER.width / COVER.height, 2);
      for (const { x, y, w, h, key } of set.frames) {
        expect(x + w).toBeLessThanOrEqual(set.width);
        expect(y + h).toBeLessThanOrEqual(set.height);
        if (key) expect([x, y, w, h]).toEqual([0, 0, set.width, set.height]);
      }
    }
  });

  it('begin and end with a whole picture', () => {
    expect(wide.frames[0]?.key).toBe(true);
    expect(wide.frames.at(-1)?.key).toBe(true);
  });
});

describe('scenePosition', () => {
  it('shows the empty plot before the build and the finished house after it', () => {
    expect(scenePosition(wide.frames, () => 0)).toEqual({ index: 0, t: 0 });
    expect(scenePosition(wide.frames, () => 1)).toEqual({ index: wide.frames.length - 1, t: 0 });
  });

  it('moves forward with every bit of scroll and never skips a step', () => {
    let last = 0;
    PARTS.forEach((_, done) => {
      for (let share = 0; share <= 1; share += 0.01) {
        const { index, t } = scenePosition(wide.frames, progress(done, share));
        const at = index + t;
        expect(at).toBeGreaterThanOrEqual(last - 1e-6);
        expect(at - last).toBeLessThan(0.2);
        last = at;
      }
    });
  });

  it('completes a part exactly when its scroll is complete', () => {
    PARTS.forEach((part, done) => {
      const { index, t } = scenePosition(wide.frames, progress(done + 1, 0));
      expect(wide.frames[index]?.part).toBe(part);
      expect(wide.frames[index + 1]?.part).not.toBe(part);
      expect(t).toBe(0);
    });
  });
});

describe('what has to be loaded and drawn', () => {
  const frames = [true, false, false, true, false].map(
    (key, i) => ({ key, name: `${i}`, part: i < 3 ? 'a:0' : 'b:0' }) as SceneFrame,
  );

  it('starts from the nearest whole picture', () => {
    expect(chainFor(frames, 2)).toEqual([0, 1, 2]);
    expect(chainFor(frames, 3)).toEqual([3]);
    expect(chainFor(frames, 4)).toEqual([3, 4]);
  });

  it('asks for the current picture first, then the next ones, then the rest, each once', () => {
    expect(loadOrder(frames, { index: 3, t: 0 })).toEqual([3, 4, 0, 1, 2]);
    expect(loadOrder(frames, { index: 0, t: 0 })).toEqual([0, 1, 2, 3, 4]);
  });

  it('keeps decoded what this step and its neighbours need, and nothing else', () => {
    const { frames } = wide;
    frames.forEach((_, index) => {
      const held = nearby(frames, { index, t: 0 });
      const needed = [index - 1, index, index + 1]
        .filter((i) => i >= 0 && i < frames.length)
        .flatMap((i) => (i > index ? [i] : chainFor(frames, i)));
      expect(held).toEqual(expect.arrayContaining(needed));
      expect(new Set(held).size).toBe(held.length);
      expect(Math.max(...held)).toBeLessThanOrEqual(Math.min(index + 2, frames.length - 1));
    });
  });

  it('finds the last step of a stage', () => {
    expect(lastStepOf(frames, 'a')).toBe(2);
    expect(lastStepOf(frames, 'b')).toBe(4);
    expect(lastStepOf(frames, 'survey')).toBe(0);
  });
});

describe('revealSlices', () => {
  it('shows nothing at the start and everything at the end', () => {
    expect(revealSlices(0, 0.3, 8)).toEqual([]);
    expect(revealSlices(1, 0.3, 8)).toEqual([{ from: 0, to: 1, alpha: 1 }]);
  });

  it('covers one unbroken stretch, solid behind the edge and fading in front of it', () => {
    for (const t of [0.05, 0.3, 0.62, 0.97]) {
      const slices = revealSlices(t, 0.3, 8);
      expect(slices[0]?.from).toBe(0);
      slices.forEach((slice, i) => {
        const before = slices[i - 1];
        if (!before) return;
        expect(slice.from).toBeCloseTo(before.to, 9);
        expect(slice.alpha).toBeLessThan(before.alpha);
      });
      expect(slices.at(-1)?.to).toBeLessThanOrEqual(1);
    }
  });
});
