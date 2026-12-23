import { createElement } from 'react';
import type { SiteItem } from './siteWorks';

/** Draws a list of site works; each item is one group so it can be built on its own. */
export function SiteItems({ items }: { items: readonly SiteItem[] }) {
  return items.map((item) => (
    <g key={item.id} className="b-site" data-item={item.id} data-rise={item.rise}>
      {item.shapes.map((shape, i) =>
        createElement(shape.tag, { key: i, className: `b-w-${shape.role}`, ...shape.attrs }),
      )}
    </g>
  ));
}
