/**
 * Where the hero house stands on screen and how far its pieces are apart. Everything here is a pure
 * function of its arguments: the same scroll position always gives the same picture, both ways.
 */
import { MOTION } from '../../lib/motion';
import type { SiteTarget } from '../../lib/siteTarget';
import { HERO, type HeroData } from './assets';

const M = MOTION.model3d;
const MO = MOTION.morph;

/** The house in the view: degrees, viewport pixels and metres. */
export interface HouseView {
  /** Turn about its upright axis, and how far the viewer looks down on it. */
  turn: number;
  tilt: number;
  /** Pixels per metre, and where the point it turns about lies on screen. */
  scale: number;
  cx: number;
  cy: number;
  /** 1 / distance of the eye; the eye's place beside that point; the depth at which `scale` holds. */
  inv: number;
  eyeX: number;
  eyeY: number;
  depth: number;
}

export interface Area {
  left: number;
  top: number;
  width: number;
  height: number;
}

export const clamp01 = (v: number) => Math.max(0, Math.min(1, v));
export const smooth = (v: number) => {
  const t = clamp01(v);
  return t * t * (3 - 2 * t);
};
const lerp = (a: number, b: number, t: number) => a + (b - a) * t;
const share = (v: number, from: number, to: number) => clamp01((v - from) / (to - from));

/** The same direction, as an angle from -180 up to 180. */
export const wrapAngle = (deg: number) => ((((deg + 180) % 360) + 360) % 360) - 180;

export const clampTilt = (deg: number) => Math.max(M.tiltMin, Math.min(M.tiltMax, deg));

/** The house resting in an area of the hero: the whole garden is always in the picture. */
export function restingView(area: Area, fill: number, turn: number, tilt: number): HouseView {
  const scale = Math.min(
    (area.width * fill) / (2 * HERO.radius * M.perspectiveRoom),
    area.height / M.heightRoom,
  );
  return {
    turn,
    tilt,
    scale,
    cx: area.left + area.width / 2,
    cy: area.top + area.height / 2,
    inv: M.restInvDistance,
    eyeX: 0,
    eyeY: 0,
    depth: 0,
  };
}

/**
 * The resting house as the visitor has turned it. Seen from higher up, the garden reaches further
 * down the screen than the back of it reaches up, so the house is moved to stay in the middle.
 */
export function turnedView(rest: HouseView, turn: number, tilt: number): HouseView {
  const a = (tilt * Math.PI) / 180;
  const raised = M.raiseSteep * Math.sin(a) - M.lowerLevel * Math.cos(a);
  return { ...rest, turn, tilt, cy: rest.cy - raised * rest.scale };
}

/** The house where the building will stand, seen from the camera of the site pictures. */
export function landedView(target: SiteTarget, data: HeroData = HERO): HouseView {
  const { footprint, centre } = data;
  const scale = ((target.x1 - target.x0) * MO.landWidth) / (footprint.x1 - footprint.x0);
  const middle = (footprint.x0 + footprint.x1) / 2 - centre[0];
  // The building is this much wider than the house, so its camera moves in by as much
  const camera = MOTION.building.siteCamera;
  const size = (camera.footprintMetres * MO.landWidth) / (footprint.x1 - footprint.x0);
  return {
    turn: 0,
    tilt: 0,
    scale,
    cx: (target.x0 + target.x1) / 2 - middle * scale,
    cy: target.groundY - centre[1] * scale,
    inv: size / camera.distance,
    eyeX: middle + camera.aside / size,
    eyeY: camera.height / size - centre[1],
    depth: footprint.front - centre[2],
  };
}

/** The view for a share of the morph: it turns to the front, then settles where the site is. */
export function viewAt(rest: HouseView, landed: HouseView, m: number): HouseView {
  const front = smooth(share(m, 0, MO.frontEnd));
  const land = smooth(share(m, MO.landStart, MO.landEnd));
  return {
    turn: wrapAngle(rest.turn) * (1 - front),
    tilt: lerp(rest.tilt, landed.tilt, front),
    scale: lerp(rest.scale, landed.scale, land),
    cx: lerp(rest.cx, landed.cx, land),
    cy: lerp(rest.cy, landed.cy, land),
    inv: lerp(rest.inv, landed.inv, land),
    eyeX: lerp(rest.eyeX, landed.eyeX, land),
    eyeY: lerp(rest.eyeY, landed.eyeY, land),
    depth: lerp(rest.depth, landed.depth, land),
  };
}

/** The left edge of what is drawn: the whole way from the hero, then only the site window. */
export const edgeAt = (m: number, way: number, site: number) =>
  lerp(way, site, share(m, MO.landEnd, MO.dissolveStart));

/** How far the house has come apart (0 whole, 1 gone) at a share of the morph. */
export const apartAt = (m: number) => share(m, MO.dissolveStart, MO.dissolveEnd);
export const gardenAt = (m: number) => 1 - smooth(share(m, MO.gardenFadeStart, MO.gardenFadeEnd));
/** Below 1024 px the house is dimmed as it comes apart, so text can be read over it. */
export const dimAt = (m: number) => smooth(share(m, MO.dissolveStart, MO.dimEnd));

export interface PieceState {
  /** Metres it has risen, and the share of its way outwards. */
  lift: number;
  spread: number;
  opacity: number;
}

const WHOLE: PieceState = { lift: 0, spread: 0, opacity: 1 };

/** One piece as the house comes apart: it lifts off, moves outwards and fades, each in its turn. */
export function pieceAt(order: number | null, apart: number): PieceState {
  if (order === null || apart <= 0) return WHOLE;
  const start = order * (1 - M.pieceShare);
  const t = share(apart, start, start + M.pieceShare);
  if (t === 0) return WHOLE;
  const away = t * t * (2 - t);
  return {
    lift: M.pieceLift * away,
    spread: M.pieceSpread * away,
    opacity: 1 - smooth(share(t, M.pieceFadeFrom, 1)),
  };
}

/** Where a point of the house (metres) is on screen: what the renderer's shader does, for one point. */
export function onScreen(view: HouseView, at: readonly number[], data: HeroData = HERO) {
  const r = rotation(view.turn, view.tilt);
  const d = [0, 1, 2].map((i) => (at[i] ?? 0) - (data.centre[i] ?? 0));
  const along = (row: number) =>
    [0, 1, 2].reduce((sum, i) => sum + (r[row * 3 + i] ?? 0) * (d[i] ?? 0), 0);
  const w = 1 - (along(2) - view.depth) * view.inv;
  return {
    x: view.cx + view.scale * (view.eyeX + (along(0) - view.eyeX) / w),
    y: view.cy - view.scale * (view.eyeY + (along(1) - view.eyeY) / w),
  };
}

/** Turns a point of the house into the view (x right, y up, z towards the viewer): a row-major 3x3. */
export function rotation(turn: number, tilt: number): readonly number[] {
  const a = (turn * Math.PI) / 180;
  const b = (tilt * Math.PI) / 180;
  const [ca, sa, cb, sb] = [Math.cos(a), Math.sin(a), Math.cos(b), Math.sin(b)];
  return [ca, 0, sa, sb * sa, cb, -sb * ca, -cb * sa, sb, cb * ca];
}
