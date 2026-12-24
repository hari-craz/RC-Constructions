/** The hero house: its mesh, its baked light and its plants (made by scripts/site-render/hero.py). */
import hero from '../../assets/hero/hero.json';
import houseUrl from '../../assets/hero/house.bin?url&no-inline';
import lightLargeUrl from '../../assets/hero/light-large.webp?url&no-inline';
import lightSmallUrl from '../../assets/hero/light-small.webp?url&no-inline';
import plantsUrl from '../../assets/hero/plants.webp?url&no-inline';

export interface Piece {
  name: string;
  kind: 'house' | 'plinth' | 'garden';
  /** Its triangles, as a run of indices. */
  first: number;
  count: number;
  /** From the axis the house turns about to the middle of the piece, along the ground (metres). */
  out: readonly [number, number, number];
  /** When it leaves as the house comes apart: 0 is first, 1 last, null stays on the ground. */
  order: number | null;
}

interface Card {
  /** Its picture on the sheet: left, top, right, bottom (0 to 1). */
  uv: readonly [number, number, number, number];
  /** Where the picture sits from the foot of the plant, in metres. */
  x: number;
  y: number;
  width: number;
  height: number;
}

export interface HeroData {
  /** The point the house turns about, in metres. */
  centre: readonly [number, number, number];
  /** Of the round garden. */
  radius: number;
  footprint: { x0: number; x1: number; front: number };
  corners: number;
  indices: number;
  /** Metres per unit of a stored corner. */
  step: number;
  pieces: readonly Piece[];
  cards: Record<string, Card>;
  plants: readonly { card: string; at: readonly [number, number, number]; scale: number }[];
}

export const HERO = hero as unknown as HeroData;

export interface HeroFiles {
  mesh: ArrayBuffer;
  light: ImageBitmap;
  plants: ImageBitmap;
}

async function get(url: string, signal: AbortSignal): Promise<Response> {
  const response = await fetch(url, { signal });
  if (!response.ok) throw new Error(`${url}: ${response.status}`);
  return response;
}

/** Pictures are decoded off the main thread, exactly as stored. */
async function picture(url: string, signal: AbortSignal, premultiply: boolean) {
  const blob = await (await get(url, signal)).blob();
  return createImageBitmap(blob, {
    colorSpaceConversion: 'none',
    premultiplyAlpha: premultiply ? 'premultiply' : 'none',
  });
}

export async function loadHero(large: boolean, signal: AbortSignal): Promise<HeroFiles> {
  const [mesh, light, plants] = await Promise.all([
    get(houseUrl, signal).then((r) => r.arrayBuffer()),
    picture(large ? lightLargeUrl : lightSmallUrl, signal, false),
    picture(plantsUrl, signal, true),
  ]);
  return { mesh, light, plants };
}
