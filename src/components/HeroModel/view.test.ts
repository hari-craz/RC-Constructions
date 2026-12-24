import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';
import { MOTION } from '../../lib/motion';
import { siteTarget } from '../../lib/siteTarget';
import { HERO, type Piece } from './assets';
import {
  apartAt,
  clampTilt,
  dimAt,
  edgeAt,
  gardenAt,
  landedView,
  onScreen,
  pieceAt,
  restingView,
  viewAt,
  wrapAngle,
  type Area,
  type HouseView,
} from './view';

const M = MOTION.model3d;
const MO = MOTION.morph;
const FOLDER = join(process.cwd(), 'src/assets/hero');
const house = readFileSync(join(FOLDER, 'house.bin'));

const corner = (i: number) =>
  [0, 1, 2].map((k) => house.readInt16LE(i * 12 + k * 2) * HERO.step) as [number, number, number];
const cornersOf = (piece: Piece) =>
  Array.from({ length: piece.count }, (_, k) =>
    house.readUInt16LE(HERO.corners * 12 + (piece.first + k) * 2),
  );

/** The ends of everything that can be seen: every corner of the mesh, and the edges of the plants. */
const points = Array.from({ length: HERO.corners }, (_, i) => corner(i));
const plantEdges = HERO.plants.map((plant) => {
  const card = HERO.cards[plant.card];
  if (!card) throw new Error(plant.card);
  return {
    at: plant.at,
    left: card.x * plant.scale,
    right: (card.x + card.width) * plant.scale,
    top: (card.y + card.height) * plant.scale,
  };
});

const reach = (view: HouseView) => {
  const seen = points.map((at) => onScreen(view, at));
  for (const plant of plantEdges) {
    const foot = onScreen(view, plant.at);
    const top = onScreen(view, [plant.at[0], plant.at[1] + plant.top, plant.at[2]]);
    seen.push({ x: foot.x + plant.left * view.scale, y: top.y });
    seen.push({ x: foot.x + plant.right * view.scale, y: foot.y });
  }
  const xs = seen.map((p) => p.x);
  const ys = seen.map((p) => p.y);
  const least = (v: number[]) => v.reduce((a, b) => Math.min(a, b), Infinity);
  const most = (v: number[]) => v.reduce((a, b) => Math.max(a, b), -Infinity);
  return { left: least(xs), right: most(xs), top: least(ys), bottom: most(ys) };
};

describe('the files of the hero house', () => {
  it('belong together: the mesh has the corners and triangles that hero.json describes', () => {
    expect(house.length).toBe(HERO.corners * 12 + HERO.indices * 2);
    expect(HERO.pieces.reduce((n, p) => n + p.count, 0)).toBe(HERO.indices);
    for (const piece of HERO.pieces) {
      expect(piece.count, piece.name).toBeGreaterThan(0);
      expect(Math.max(...cornersOf(piece)), piece.name).toBeLessThan(HERO.corners);
    }
  });

  it('have a picture for every plant, and one plinth and one garden', () => {
    expect(HERO.plants.length).toBeGreaterThan(5);
    for (const { card } of HERO.plants) expect(HERO.cards[card], card).toBeDefined();
    for (const kind of ['plinth', 'garden']) {
      expect(HERO.pieces.filter((p) => p.kind === kind)).toHaveLength(1);
    }
  });
});

describe('the house at rest', () => {
  // The areas the controller measures at these window sizes
  const AREAS: Record<string, [Area, number]> = {
    '1440x900': [{ left: 652, top: 76, width: 788, height: 776 }, M.heroFill],
    '1024x768': [{ left: 533, top: 76, width: 491, height: 644 }, M.heroFill],
    '390x844': [{ left: 0, top: 57, width: 390, height: 479 }, M.overlayFill],
    '375x667': [{ left: 0, top: 57, width: 375, height: 306 }, M.overlayFill],
    '768x1024': [{ left: 0, top: 57, width: 768, height: 600 }, M.overlayFill],
    '812x375': [{ left: 449, top: 57, width: 363, height: 318 }, M.overlayFill],
  };
  for (const [size, [area, fill]] of Object.entries(AREAS)) {
    it(`${size}: nothing is cut off at any turn or tilt`, () => {
      for (const tilt of [M.tiltMin, M.restTilt, M.tiltMax]) {
        for (let turn = -180; turn < 180; turn += 20) {
          const r = reach(restingView(area, fill, turn, tilt));
          const where = `turn ${turn}, tilt ${tilt}`;
          expect(r.left, where).toBeGreaterThanOrEqual(area.left - 2);
          expect(r.right, where).toBeLessThanOrEqual(area.left + area.width + 2);
          expect(r.top, where).toBeGreaterThanOrEqual(area.top - 2);
          expect(r.bottom, where).toBeLessThanOrEqual(area.top + area.height + 2);
        }
      }
    });
  }

  it('keeps its angles in range', () => {
    expect([190, -190, 540, 0].map(wrapAngle)).toEqual([-170, 170, -180, 0]);
    expect(clampTilt(-50)).toBe(M.tiltMin);
    expect(clampTilt(200)).toBe(M.tiltMax);
  });
});

describe('the way from the hero to the site', () => {
  const rest = restingView({ left: 652, top: 76, width: 788, height: 776 }, 1, 120, 30);
  for (const [vw, vh, narrow] of [
    [1440, 900, false],
    [1920, 1080, false],
    [390, 844, true],
    [768, 1024, true],
  ] as const) {
    it(`${vw}x${vh}: it stands on the building's ground line, in the middle of its footprint`, () => {
      const target = siteTarget(vw, vh, narrow);
      const view = viewAt(rest, landedView(target), 1);
      const { x0, x1, front } = HERO.footprint;
      const left = onScreen(view, [x0, 0, front]);
      const right = onScreen(view, [x1, 0, front]);
      const width = target.x1 - target.x0;
      expect(left.y).toBeCloseTo(target.groundY, 3);
      expect(right.y).toBeCloseTo(target.groundY, 3);
      expect((left.x + right.x) / 2).toBeCloseTo((target.x0 + target.x1) / 2, 3);
      expect((right.x - left.x) / width).toBeCloseTo(MO.landWidth, 3);
    });
  }

  it('starts from where the visitor left it, and has arrived before it comes apart', () => {
    const landed = landedView(siteTarget(1440, 900, false));
    expect(viewAt(rest, landed, 0)).toEqual(rest);
    expect(viewAt(rest, landed, MO.dissolveStart)).toEqual(viewAt(rest, landed, 1));
    expect(gardenAt(MO.landEnd)).toBe(0);
    expect(apartAt(MO.dissolveStart)).toBe(0);
    expect(edgeAt(MO.dissolveStart, 100, 600)).toBe(600);
    expect([dimAt(MO.dissolveStart), dimAt(MO.dimEnd)]).toEqual([0, 1]);
  });
});

describe('coming apart', () => {
  const loose = HERO.pieces.filter((p) => p.order !== null);
  const height = (piece: Piece) => Math.max(...cornersOf(piece).map((i) => corner(i)[1]));

  it('takes the house down piece by piece until only the plinth is left', () => {
    expect(loose.length).toBeGreaterThan(80);
    const left = (apart: number) => loose.filter((p) => pieceAt(p.order, apart).opacity > 0).length;
    const counts = Array.from({ length: 21 }, (_, i) => left(i / 20));
    expect(counts[0]).toBe(loose.length);
    expect(counts[20]).toBe(0);
    counts.slice(1).forEach((n, i) => expect(n).toBeLessThanOrEqual(counts[i] ?? 0));
    // Never most of the house at once
    counts.slice(1).forEach((n, i) => {
      expect((counts[i] ?? 0) - n).toBeLessThan(loose.length / 3);
    });
    expect(HERO.pieces.filter((p) => p.order === null).map((p) => p.kind)).toEqual(
      expect.arrayContaining(['plinth', 'garden']),
    );
  });

  it('goes top first: the main roof before the upper storey, and that before the garage', () => {
    const first = [...loose].sort((a, b) => (a.order ?? 0) - (b.order ?? 0));
    const mean = (pieces: Piece[]) => pieces.reduce((s, p) => s + height(p), 0) / pieces.length;
    const third = Math.floor(first.length / 3);
    const [top, middle, low] = [
      first.slice(0, third),
      first.slice(third, 2 * third),
      first.slice(2 * third),
    ].map(mean) as [number, number, number];
    expect(top).toBeGreaterThan(middle);
    expect(middle).toBeGreaterThan(low);
  });

  it('moves each piece up and out, one way only, and is the same going back', () => {
    for (const order of [0, 0.4, 1]) {
      const down = Array.from({ length: 101 }, (_, i) => pieceAt(order, i / 100));
      down.slice(1).forEach((now, i) => {
        expect(now.lift).toBeGreaterThanOrEqual(down[i]?.lift ?? 0);
        expect(now.opacity).toBeLessThanOrEqual(down[i]?.opacity ?? 1);
      });
      const up = Array.from({ length: 101 }, (_, i) => pieceAt(order, 1 - i / 100)).reverse();
      up.forEach((now, i) => expect(now.lift).toBeCloseTo(down[i]?.lift ?? -1, 9));
    }
    expect(pieceAt(null, 1)).toEqual({ lift: 0, spread: 0, opacity: 1 });
  });
});
