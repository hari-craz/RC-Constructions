import { describe, expect, it } from 'vitest';
import indexHtml from '../../../../index.html?raw';
import { STAGES } from '../../../data/stages';
import { COVER } from '../geometry';
import { LIFE, lifeUrl, SCENE, sceneSetFor, sceneUrl } from './assets';

const { wide, fine, narrow } = SCENE.sets;

describe('the packed pictures of the site', () => {
  it('cover the area the page places them in', () => {
    expect(SCENE.cover).toEqual(COVER);
    for (const { width, height } of [wide, fine, narrow]) {
      expect(width / height).toBeCloseTo(COVER.width / COVER.height, 2);
    }
  });

  it('are complete: every step has its picture in every set', () => {
    for (const name of ['wide', 'fine', 'narrow'] as const) {
      expect(SCENE.sets[name].frames.map((frame) => frame.name)).toEqual(
        wide.frames.map((frame) => frame.name),
      );
      for (const frame of SCENE.sets[name].frames) {
        expect(sceneUrl(name, frame.file), `${name}: ${frame.name}`).not.toBe('');
        expect(frame.x + frame.w).toBeLessThanOrEqual(SCENE.sets[name].width);
        expect(frame.y + frame.h).toBeLessThanOrEqual(SCENE.sets[name].height);
      }
    }
    for (const { file } of [LIFE.car, ...LIFE.walkers]) expect(lifeUrl(file)).not.toBe('');
  });

  it('are chosen by the size of the window in device pixels', () => {
    expect(sceneSetFor(false, 840)).toBe('wide'); // 1440 px wide
    expect(sceneSetFor(false, 1120)).toBe('wide'); // 1920 px wide
    expect(sceneSetFor(false, 1680)).toBe('fine'); // 1440 px wide at two device pixels each
    expect(sceneSetFor(true, 1170)).toBe('narrow'); // a phone
  });

  it('give every scroll part of the building something to draw, in page order', () => {
    const parts = STAGES.flatMap(({ id, parts: count }) =>
      Array.from({ length: count }, (_, i) => `${id}:${i}`),
    );
    const drawn = [...new Set(wide.frames.map((frame) => frame.part))].filter(Boolean);
    expect(drawn).toEqual(parts);
  });

  it('end with the picture shown without JavaScript', () => {
    const last = wide.frames[wide.frames.length - 1];
    expect(last?.key, 'a whole picture').toBe(true);
    expect(indexHtml).toContain(`src="/src/assets/site/wide/${last?.file}"`);
    expect(indexHtml).toContain(`width="${wide.width}"`);
    expect(indexHtml).toContain(`height="${wide.height}"`);
  });
});
