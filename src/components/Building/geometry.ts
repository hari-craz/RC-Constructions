/**
 * Where things are in the site picture, in drawing units (one unit is 28 mm on the front of the
 * building). The Blender scene in scripts/site-render uses the same numbers, so the hero house
 * lands on the building's footprint and the dimension lines measure the right edges.
 */

/** The part of the picture that must be in view, wide screens and the layer behind the text. */
export const VIEWBOXES = {
  desktop: { x: 60, y: -20, width: 1020, height: 820 },
  /** Below 1024 px the picture is centred in a full-screen layer. */
  mobile: { x: 140, y: -20, width: 840, height: 820 },
} as const;

/** What the rendered pictures cover (COVER in scripts/site-render/stage.py). */
export const COVER = { x: -140, y: -420, width: 1400, height: 1420 } as const;

export const GROUND_Y = 620;
export const FRAME = { left: 160, right: 960 } as const;
export const BUILDING_TOP = 70;
export const PIT_BOTTOM = 734;

/**
 * Screen pixels per drawing unit in a site window of the given size: the view fits inside it, and
 * the picture always reaches both sides. Building.css does the same sum with container units.
 */
export function sceneScale(width: number, height: number, narrow: boolean): number {
  const view = narrow ? VIEWBOXES.mobile : VIEWBOXES.desktop;
  return Math.max(width / COVER.width, Math.min(width / view.width, height / view.height));
}
