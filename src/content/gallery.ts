import { getProjectBySlug } from './projects';

export interface GalleryShot {
  id: string;
  /** Position in the whole gallery, used by the large view. */
  index: number;
  projectName: string;
  src: string;
  small: string;
  width: number;
  height: number;
  smallWidth: number;
  caption: string;
}

/**
 * The rows of the gallery, as [project slug, photo number]. Every photo in a row gets the same
 * height and keeps its own shape, so a row is set by choosing which photos share it. Keep the
 * two tall photos of a row next to each other: on phones they sit side by side.
 */
const ROWS: [slug: string, photo: number][][] = [
  [
    ['white-house-car-porch', 1],
    ['house-paved-forecourt', 1],
  ],
  [
    ['white-house-car-porch', 4],
    ['kolam-wall-house', 1],
    ['kolam-wall-house', 2],
  ],
  [
    ['colonnaded-white-house', 2],
    ['colonnaded-white-house', 4],
    ['glass-staircase-house', 2],
  ],
  [
    ['kolam-wall-house', 5],
    ['glass-staircase-house', 3],
    ['timber-front-house', 5],
  ],
  [
    ['colonnaded-white-house', 1],
    ['white-house-car-porch', 6],
  ],
  [
    ['kolam-wall-house', 3],
    ['timber-front-house', 2],
    ['white-house-car-porch', 5],
  ],
];

let count = 0;
const rows: GalleryShot[][] = ROWS.map((row) =>
  row.flatMap(([slug, number]) => {
    const project = getProjectBySlug(slug);
    const photo = project?.photos[number - 1];
    if (!project || !photo) return [];
    return [{ ...photo, id: `${slug}-${number}`, index: count++, projectName: project.name }];
  }),
);

export const GALLERY_CONTENT = {
  title: 'What we built',
  intro: 'Fronts, halls, kitchens and staircases. Select a photo to see it large.',
  rows,
};
