import { describe, expect, it } from 'vitest';
import { MOTION } from '../../../lib/motion';
import { COVER } from '../geometry';
import { LIFE, lifeUrl } from './assets';
import { LIFE_STRIP, carAt, walkerAt } from './life';

const { car, walkers, scale } = LIFE;
const drive = (car.step * (car.views - 1)) / MOTION.siteLife.carSpeed;

describe('the car', () => {
  it('drives from out of sight on the left to out of sight on the right', () => {
    const last = car.x + car.step * (car.views - 1);
    expect(car.x + car.w / scale).toBeLessThanOrEqual(COVER.x);
    expect(last).toBeGreaterThanOrEqual(COVER.x + COVER.width);
  });

  it('moves steadily, stays away for a while and comes back', () => {
    expect(carAt(0, car)).toBe(0);
    const [a, b] = [carAt(1, car) ?? 0, carAt(2, car) ?? 0];
    expect(b - a).toBeCloseTo(MOTION.siteLife.carSpeed, 6);
    expect(carAt(drive + MOTION.siteLife.carAwaySeconds / 2, car)).toBeNull();
    expect(carAt(drive + MOTION.siteLife.carAwaySeconds + 0.5, car)).toBeCloseTo(
      0.5 * MOTION.siteLife.carSpeed,
      6,
    );
  });
});

describe('the people', () => {
  it('walk to the end of their stretch and back to where they began', () => {
    for (const walker of walkers) {
      const lap = (2 * walker.range) / MOTION.siteLife.walkSpeed;
      expect(walkerAt(0, walker)).toEqual({ distance: 0, back: false, phase: 0 });
      expect(walkerAt(lap * 0.25, walker)).toMatchObject({ back: false });
      expect(walkerAt(lap * 0.5, walker).distance).toBeCloseTo(walker.range, 6);
      expect(walkerAt(lap * 0.75, walker)).toMatchObject({ back: true });
      expect(walkerAt(lap * 0.999, walker).distance).toBeLessThan(2);
    }
  });

  it('take one full stride for every stride of ground they cover', () => {
    for (const walker of walkers) {
      const stride = walker.stride / MOTION.siteLife.walkSpeed;
      const seen = new Set<number>();
      for (let i = 0; i < 200; i++) seen.add(walkerAt((i / 200) * stride, walker).phase);
      expect(seen.size).toBe(walker.phases);
    }
  });
});

it('every sprite sheet exists and its cells stay inside the strip that is redrawn', () => {
  for (const sheet of [car, car.light, ...walkers]) {
    expect(lifeUrl(sheet.file)).not.toBe('');
    expect(sheet.y).toBeGreaterThanOrEqual(LIFE_STRIP.y);
    expect(sheet.y + sheet.h / scale).toBeLessThanOrEqual(LIFE_STRIP.y + LIFE_STRIP.height);
  }
});
