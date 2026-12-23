import { createElement, type ReactNode } from 'react';
import type { SiteItem } from './siteWorks';

type Shape = SiteItem['shapes'][number];

function draw(shape: Shape, key: number): ReactNode {
  if (shape.tag === 'g') {
    return createElement('g', { key, ...shape.attrs }, shape.shapes?.map(draw));
  }
  return createElement(shape.tag, { key, className: `b-w-${shape.role}`, ...shape.attrs });
}

/** Draws a list of site works; each item is one group so it can be built on its own. */
export function SiteItems({ items }: { items: readonly SiteItem[] }) {
  return items.map((item) => (
    <g key={item.id} className="b-site" data-item={item.id} data-rise={item.rise}>
      {item.shapes.map(draw)}
    </g>
  ));
}
