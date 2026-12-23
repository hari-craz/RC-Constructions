interface ProjectPhoto {
  src: string;
  small: string;
  width: number;
  height: number;
  smallWidth: number;
  caption: string;
}

export interface ProjectItem {
  id: string;
  slug: string;
  number: string;
  /** A plain description of the building until the company gives the project's own name. */
  name: string;
  /** One factual line about what the photos show. */
  summary: string;
  type: string | null;
  /** Area and city. */
  location: string | null;
  year: string | null;
  builtArea: string | null;
  duration: string | null;
  clientType: string | null;
  /** The one specific problem the site presented. */
  challenge: string | null;
  /** What the company did about it. */
  response: string | null;
  /** What came out of it, in plain terms. */
  outcome: string | null;
  /** The first photo is the cover. Files are in public/projects/<slug>/. */
  photos: ProjectPhoto[];
}

export interface ProjectsContent {
  sectionId: string;
  title: string;
  projects: ProjectItem[];
}

type Shot = [caption: string, width: number, height: number];

/** Facts the company has not supplied yet: null hides the element, never fill one in by guess. */
const UNSUPPLIED = {
  location: null,
  year: null,
  builtArea: null,
  duration: null,
  clientType: null,
  challenge: null,
  response: null,
  outcome: null,
} as const;

function project(
  number: string,
  slug: string,
  name: string,
  type: string | null,
  summary: string,
  shots: Shot[],
): ProjectItem {
  return {
    ...UNSUPPLIED,
    id: `project-${slug}`,
    slug,
    number,
    name,
    type,
    summary,
    photos: shots.map(([caption, width, height], i) => ({
      src: `/projects/${slug}/${i + 1}.webp`,
      small: `/projects/${slug}/${i + 1}-small.webp`,
      width,
      height,
      // The small file has a long edge of 640 px
      smallWidth: Math.round((width * 640) / Math.max(width, height)),
      caption,
    })),
  };
}

export const PROJECTS_CONTENT: ProjectsContent = {
  sectionId: 'projects',
  title: 'Selected projects',
  projects: [
    project(
      '01',
      'white-house-car-porch',
      'White house with car porch',
      'Residential',
      'Street front, car porch, living room, kitchen and staircase.',
      [
        ['Street front with boundary wall and timber gate', 1192, 960],
        ['Covered car porch and paved entry', 1280, 960],
        ['Corner elevation with an upper balcony', 960, 1280],
        ['Living room with a timber ceiling panel', 1280, 960],
        ['Open kitchen and dining area', 1280, 960],
        ['Staircase with timber treads and a glass rail', 1280, 960],
      ],
    ),
    project(
      '02',
      'house-paved-forecourt',
      'House with paved forecourt',
      'Residential',
      'Paved forecourt, front elevation by day and night, entrance and hall.',
      [
        ['Paver forecourt and front elevation', 1280, 960],
        ['Front elevation from the road', 1280, 960],
        ['Timber panel with a carved Ganesha figure', 1280, 960],
        ['Porch and entrance lit at night', 1280, 720],
        ['Timber entrance door and window', 1280, 960],
        ['Hall with a recessed lit ceiling', 960, 1280],
      ],
    ),
    project(
      '03',
      'brick-jali-pavilion',
      'Brick jali pavilion',
      null,
      'Open brick screen walls under a clay tile roof.',
      [
        ['Open front under a clay tile roof', 1280, 960],
        ['Brick screen walls and posts, with work in progress', 1280, 960],
        ['Side view with brick screen walls', 960, 1280],
        ['The pavilion seen across the yard', 960, 1280],
        ['Roof edge and brick screen from below', 960, 1280],
        ['Tiled eaves and posts', 960, 1280],
      ],
    ),
    project(
      '04',
      'colonnaded-white-house',
      'Colonnaded white house',
      'Residential',
      'White elevations, tiled roofs, a carved entrance door, gate and staircase.',
      [
        ['White elevations with arches and balustrades', 1280, 960],
        ['Carved timber door under a bracketed canopy', 960, 1280],
        ['Terrace floor with a clay tile roof', 1280, 960],
        ['Covered walkway with a panelled ceiling', 960, 1280],
        ['Stone-clad gate pillars', 960, 1280],
        ['Staircase with dark stone treads', 960, 1280],
      ],
    ),
    project(
      '05',
      'glass-staircase-house',
      'Glass staircase house',
      'Residential',
      'White exterior, cove lighting, fitted wardrobes, stone stair and bathroom.',
      [
        ['White exterior with window hoods', 1280, 960],
        ['Upper hall with a chandelier and glass rail', 1280, 960],
        ['Bedroom with fitted blue wardrobes', 960, 1280],
        ['Recessed ceiling with cove lighting', 960, 1280],
        ['Stone staircase with a glass rail', 960, 1280],
        ['Bathroom with a wall-hung basin', 960, 1280],
      ],
    ),
    project(
      '06',
      'kolam-wall-house',
      'Kolam wall house',
      'Residential',
      'Double-height stair hall, entrance, green kitchen and pooja unit.',
      [
        ['Stair hall with a double-height wall', 960, 1280],
        ['Kolam panels and pendant lights seen from the stair', 960, 1280],
        ['Entrance with a double door and chandelier', 960, 1280],
        ['Timber partition towards the entrance', 960, 1280],
        ['Green kitchen with a patterned backsplash', 1280, 960],
        ['Pooja unit with cabinets and shelves', 1280, 960],
      ],
    ),
    project(
      '07',
      'timber-front-house',
      'Timber-front corner house',
      'Residential',
      'Corner elevation, mint green kitchen and glass-rail staircase.',
      [
        ['Corner elevation from the road', 1280, 960],
        ['Front elevation with timber cladding', 960, 1280],
        ['Side elevation behind the compound wall', 1280, 960],
        ['Kitchen seen through a timber frame', 960, 1280],
        ['Mint green kitchen cabinets', 960, 1280],
        ['Staircase with a glass rail', 960, 1280],
      ],
    ),
  ],
};

export function getProjectBySlug(slug: string): ProjectItem | undefined {
  return PROJECTS_CONTENT.projects.find((p) => p.slug === slug || p.id === slug);
}

export function getProjectById(id: string): ProjectItem | undefined {
  return PROJECTS_CONTENT.projects.find((p) => p.id === id || p.slug === id);
}
