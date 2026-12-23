/**
 * The work that carries on after the windows are fitted: the rooftop (Work delivered), external
 * works (Services) and landscaping (Projects). Plain data in building viewBox units, so the
 * scrolled drawing and the no-JavaScript one draw exactly the same things.
 */
import { BUILDING_TOP, GROUND_Y } from './geometry';

/** How a shape is filled: a concrete mass, a limewash wall, a dark void, or a line only. */
type SiteRole = 'mass' | 'wall' | 'open' | 'line';

interface SiteShape {
  tag: 'rect' | 'path' | 'circle' | 'g';
  role: SiteRole;
  attrs: Record<string, number | string>;
  /** A group's shapes. Groups name the parts that move (`data-life`). */
  shapes?: SiteShape[];
}

/** One thing built in one go. `rise` grows it from its base; otherwise it fades in. */
export interface SiteItem {
  id: string;
  rise: boolean;
  shapes: SiteShape[];
}

const rect = (role: SiteRole, x: number, y: number, width: number, height: number): SiteShape => ({
  tag: 'rect',
  role,
  attrs: { x, y, width, height },
});
const path = (d: string, role: SiteRole = 'line'): SiteShape => ({
  tag: 'path',
  role,
  attrs: { d },
});
const circle = (role: SiteRole, cx: number, cy: number, r: number): SiteShape => ({
  tag: 'circle',
  role,
  attrs: { cx, cy, r },
});

const group = (attrs: Record<string, number | string>, shapes: SiteShape[]): SiteShape => ({
  tag: 'g',
  role: 'line',
  attrs,
  shapes,
});

const range = (from: number, to: number, step: number) =>
  Array.from({ length: Math.floor((to - from) / step) + 1 }, (_, i) => from + i * step);

/*
 * The rooftop stays low: the width dimension line runs just above it (y 36), and its label sits
 * between the line and the roof, in the middle. Nothing rises above y 44 or into x 515 to 615.
 */
const RAIL_Y = BUILDING_TOP - 14;
const rail = (from: number, to: number) =>
  `M${from} ${RAIL_Y}H${to}${range(from, to, 35)
    .map((x) => `M${x} ${RAIL_Y}V${BUILDING_TOP}`)
    .join('')}`;

export const ROOF_WORKS: readonly SiteItem[] = [
  {
    id: 'roof-access',
    rise: true,
    shapes: [
      rect('wall', 884, 48, 56, BUILDING_TOP - 48),
      rect('mass', 880, 44, 64, 4),
      rect('open', 902, 54, 20, BUILDING_TOP - 54),
    ],
  },
  { id: 'parapet-rail', rise: true, shapes: [path(rail(160, 515)), path(rail(615, 860))] },
  {
    id: 'water-tank',
    rise: true,
    shapes: [path(`M220 ${BUILDING_TOP}V62M264 ${BUILDING_TOP}V62`), rect('mass', 208, 46, 68, 18)],
  },
  {
    id: 'solar-panels',
    rise: true,
    shapes: [322, 406, 650, 734].flatMap((x) => [
      path(`M${x + 12} ${BUILDING_TOP}V63M${x + 54} ${BUILDING_TOP}V54`),
      path(`M${x} 62L${x + 66} 46L${x + 66} 52L${x} 68Z`, 'mass'),
    ]),
  },
];

export const EXTERNAL_WORKS: readonly SiteItem[] = [
  {
    id: 'downpipe',
    rise: false,
    shapes: [path(`M160 90H150V${GROUND_Y}`), path('M144 150H156M144 330H156M144 510H156')],
  },
  {
    id: 'water-sump',
    rise: false,
    shapes: [
      rect('open', 222, 692, 78, 44),
      path('M230 708H292'),
      path(`M262 692V646H190V${GROUND_Y}`),
    ],
  },
  {
    id: 'drains',
    rise: false,
    shapes: [
      path(`M900 ${GROUND_Y}V658H1008M1026 676V700`),
      rect('open', 1008, 640, 36, 36),
      rect('open', 1004, 700, 62, 50),
      path('M1012 716H1058'),
    ],
  },
  {
    id: 'compound-wall',
    rise: true,
    shapes: [
      rect('wall', 20, 590, 511, GROUND_Y - 590),
      rect('wall', 679, 590, 441, GROUND_Y - 590),
      rect('mass', 20, 586, 511, 5),
      rect('mass', 679, 586, 441, 5),
    ],
  },
  {
    id: 'gate',
    rise: true,
    shapes: [
      rect('mass', 531, 566, 12, GROUND_Y - 566),
      rect('mass', 667, 566, 12, GROUND_Y - 566),
      rect('open', 528, 558, 18, 8),
      rect('open', 664, 558, 18, 8),
      // The sliding gate, rolled back along the wall
      path(
        `M686 594H792${range(686, 792, 13.25)
          .map((x) => `M${x} 594V${GROUND_Y}`)
          .join('')}`,
      ),
    ],
  },
];

/** A tree in elevation: a trunk and three overlapping crowns. */
function tree(id: string, x: number, height: number, r: number): SiteItem {
  const top = GROUND_Y - height;
  return {
    id,
    rise: true,
    shapes: [
      path(`M${x} ${GROUND_Y}V${top + r}M${x} ${top + r * 2.2}L${x - r * 0.6} ${top + r * 1.4}`),
      circle('mass', x - r * 0.45, top + r * 1.25, r * 0.7),
      circle('mass', x + r * 0.45, top + r * 1.25, r * 0.7),
      circle('mass', x, top + r * 0.75, r * 0.75),
    ],
  };
}

/** A person, about 1.7 m at the drawing's scale. */
function person(x: number): SiteShape {
  const leg = (at: number) =>
    group({ 'data-life': 'leg', 'data-x': at, 'data-y': 600 }, [path(`M${at} 600V${GROUND_Y}`)]);
  return group({ 'data-life': 'walker' }, [
    circle('open', x, 566, 7),
    path(`M${x - 8} 600L${x - 5} 575H${x + 5}L${x + 8} 600Z`, 'open'),
    leg(x - 3),
    leg(x + 3),
  ]);
}

/** A wheel with spokes, so that its turning shows. */
function wheel(x: number): SiteShape {
  return group({ 'data-life': 'wheel', 'data-cx': x, 'data-cy': 608 }, [
    circle('open', x, 608, 12),
    path(`M${x - 12} 608H${x + 12}M${x} 596V${GROUND_Y}`),
  ]);
}

export const LANDSCAPE: readonly SiteItem[] = [
  tree('tree-left', 108, 170, 36),
  tree('tree-right', 1030, 140, 30),
  {
    id: 'planting',
    rise: true,
    shapes: [185, 330, 358, 500, 850, 880, 940].map((x) => circle('mass', x, 608, 12)),
  },
  { id: 'people', rise: false, shapes: [person(584), person(606)] },
  // Last, so the car passes in front of everything else
  {
    id: 'car',
    rise: false,
    shapes: [
      group({ 'data-life': 'car' }, [
        path('M204 608V592L232 588L254 572H306L330 589L350 593V608Z', 'mass'),
        path('M258 576H278V589H244ZM284 576H303L321 589H284Z', 'open'),
        wheel(236),
        wheel(318),
      ]),
    ],
  },
];
