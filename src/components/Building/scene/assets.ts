/** The rendered pictures of the site (made by scripts/site-render, see docs/BUILDING.md). */
import life from '../../../assets/site/life.json';
import scene from '../../../assets/site/scene.json';
import { VIEWBOXES } from '../geometry';
import type { SiteLife } from './life';
import type { SceneSet } from './player';

type SceneSetName = 'wide' | 'fine' | 'narrow';

export const SCENE = scene as unknown as {
  cover: { x: number; y: number; width: number; height: number };
  sets: Record<SceneSetName, SceneSet>;
};

export const LIFE: SiteLife = life;

// Never inlined, however small: they are fetched, and the security policy allows no data: there
const URLS = import.meta.glob<string>('../../../assets/site/*/*.webp', {
  eager: true,
  import: 'default',
  query: '?url&no-inline',
});

const url = (path: string) => URLS[`../../../assets/site/${path}`] ?? '';

/** The `wide` pictures may be shown this much larger before the `fine` ones are used instead. */
const STRETCH = 1.2;

/** The pictures that suit a site window of this many device pixels across. */
export function sceneSetFor(narrow: boolean, devicePixels: number): SceneSetName {
  if (narrow) return 'narrow';
  const { cover, sets } = SCENE;
  const needed = devicePixels / VIEWBOXES.desktop.width;
  return needed > (sets.wide.width / cover.width) * STRETCH ? 'fine' : 'wide';
}

export const sceneUrl = (set: SceneSetName, file: string) => url(`${set}/${file}`);
export const lifeUrl = (file: string) => url(`life/${file}`);
