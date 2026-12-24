/**
 * Authoritative motion numbers and curves animated by GSAP / Lenis.
 * Static values live in tokens.css; all animated thresholds and values reside here.
 */
export const MOTION = {
  sheetStack: {
    radiusSheetPx: 32,
    radiusSquarePx: 0,
    dimOverlayOpacity: 0.1,
    ease: 'power2.out',
  },
  motionGate: {
    idleMs: 8000,
    mountDelayMs: 150,
  },
  scroll: {
    duration: 1.2,
    ease: 'power2.out',
    lagSmoothing: 0,
    resizeDebounceMs: 150,
  },
  /* hero.headline* timings are mirrored by the CSS in Hero.css (the headline rises via CSS) */
  hero: {
    headlineStart: 0.5,
    headlineDuration: 0.9,
    headlineStagger: 0.12,
    totalDuration: 2.6,
    ease: 'power2.out',
  },
  /* The hero house (src/components/HeroModel) */
  model3d: {
    /** It turns by itself: seconds per revolution. A drag's speed runs over into it by this decay (per second). */
    autoSeconds: 26,
    speedDecay: 2.2,
    /** Slower than this (deg/s) counts as standing still. */
    restSpeed: 0.5,
    maxFps: 60,
    /** The hint line stays this long unless the visitor interacts first. */
    hintMs: 6000,
    /** Each key press, and how quickly it is followed (seconds). */
    stepDeg: 15,
    stepSeconds: 0.12,
    /** Drag: degrees per pixel, the fastest fling (deg/s), and how long a hand rests before letting go means no fling. */
    dragDegPerPx: 0.4,
    maxSpeed: 360,
    holdMs: 80,
    /** How the house stands at first, and how far it can be tilted (the garden hides what is under it). */
    restTurn: -35,
    restTilt: 14,
    tiltMin: 4,
    tiltMax: 28,
    restInvDistance: 1 / 60,
    /** The front of the garden looks this much wider than it is; the metres of height kept free for the house. */
    perspectiveRoom: 1.04,
    heightRoom: 19,
    /** Metres the house is raised when seen from straight above, and lowered when seen level (measured on the model). */
    raiseSteep: 2.9,
    lowerLevel: 0.42,
    /** The share of the width the garden takes: beside the headline, and above it below 1024 px. */
    heroFill: 1,
    /** Pixels kept free between the headline and the garden on desktop. */
    headlineGap: 28,
    overlayFill: 1,
    /** Below 1024 px the house stands above the text if this share of the screen is free there, else beside it. */
    overlayRoom: 0.3,
    /** Seconds the house takes to be put together on first load. */
    introSeconds: 2.6,
    /** Coming apart, each piece takes this share of the whole time; metres it rises, its way outwards, and when it fades. */
    pieceShare: 0.3,
    pieceLift: 3.6,
    pieceSpread: 0.34,
    pieceFadeFrom: 0.35,
    /** Pixels: at most this many per CSS pixel and in all; the large light picture is for windows wider than this. */
    maxDensity: 2,
    maxPixels: 3_600_000,
    largeLightFrom: 1700,
    coarsestPicture: 2.5,
    /** If most of this many frames take longer than this, the next smaller drawing size is used. */
    qualities: [1, 0.72, 0.5],
    framesJudged: 40,
    slowFrameMs: 34,
    /** Still too slow at the smallest size: it turns by itself at this many frames a second, so the page stays quick. */
    easyFps: 12,
    statsMs: 250,
  },
  /*
   * The morph from the hero house to the building (src/lib/morph.ts). m runs 0 to 1 while the About
   * sheet arrives; every number below is a share of m. Scrubbed by scroll, so it reverses exactly.
   */
  morph: {
    /** The house has turned its front to the viewer by this share. */
    frontEnd: 0.25,
    /** It moves and scales until its ground line and width match the building's footprint. */
    landStart: 0.05,
    landEnd: 0.45,
    /** It is this much narrower than the building, so its side and its eaves stay inside the window. */
    landWidth: 0.92,
    /** On desktop the way to the site may start this far left (share of the width); by the time the house comes apart it stays inside the window. */
    wayLeft: 0.25,
    /** The site window slides in (desktop) or the drawing appears behind the text (phones). */
    windowStart: 0.3,
    windowEnd: 0.5,
    /** The house comes apart piece by piece: roof, upper storey, ground storey, porch. */
    dissolveStart: 0.5,
    dissolveEnd: 0.92,
    /** Below 1024 px the house is dimmed (to a ghost that text can be read over) across this stretch of the dissolve. */
    dimEnd: 0.6,
    /** Its garden fades out before it lands on the plot. */
    gardenFadeStart: 0.12,
    gardenFadeEnd: 0.36,
    /** The hint goes first. */
    controlsFadeEnd: 0.1,
    /** Below 1024 px: the hero text fades, then the stage backdrop turns from concrete to formwork. */
    heroTextFadeStart: 0.03,
    heroTextFadeEnd: 0.16,
    backdropStart: 0.18,
    backdropEnd: 0.3,
    /** The plinth that stays on the ground line fades over this much scroll (viewports) as the pit is dug. */
    plinthFadeViewport: 0.2,
    /** The house stops turning by itself once the morph has begun. */
    autoStopShare: 0.005,
  },
  /** Below 1024 px, building detail (hairlines, window frames, lit panes) under a block of text is hidden. */
  /** Below 1024 px the building is a fixed full-screen layer; text is read in the upper part of it. */
  stageLayer: {
    readingShare: 0.34,
  },
  building: {
    // While the foundation is dug the site picture is lifted, so the pit fills the window; it
    // settles to its resting frame as the structure rises (process step 4). Drawing units.
    siteCameraLiftDesktop: 165,
    siteCameraLiftPhone: 120,
    // The camera of the site pictures (scripts/site-render/kit.py): metres to the side of the
    // building, above the ground and in front of it, and the width of the building it looks at
    siteCamera: { aside: -25, height: 8.2, distance: 56, footprintMetres: 22.4 },
    strokeEase: 'power2.out',
    fillEase: 'power1.inOut',
    /** The first part of the foundation (excavation) is scrubbed over at least this much scroll (viewports). */
    foundationMinViewport: 0.25,
    /** The amber dimensions, as shares of the part of the build they belong to. */
    depthDimension: [0.7, 0.96],
    depthDimensionFade: 0.1,
    buildingDimensions: [0.55, 0.98],
    buildingDimensionsFade: 0.12,
  },
  /** The rendered pictures of the site (src/components/Building/scene). */
  scene: {
    /** Pictures requested at the same time. */
    parallelLoads: 4,
    /** A step arrives behind a soft edge: its depth, as a share of the step, and how many strips draw it. */
    revealSoftness: 0.28,
    revealStrips: 16,
  },
  /** The car and the people on the finished site (drawing units a second, and seconds). */
  siteLife: {
    carSpeed: 230,
    carAwaySeconds: 3.5,
    walkSpeed: 46,
    maxStepSeconds: 0.1,
    /** They fade in over this share of the landscaping, once the road and pavement are laid. */
    fadeIn: 0.06,
  },
  stats: {
    countDuration: 1.6,
    ease: 'power2.out',
  },
  founder: {
    revealDuration: 0.9,
    ease: 'power2.out',
  },
  cursor: {
    quickToDuration: 0.1,
    quickToEase: 'power2.out',
    frameSize: 28,
    dotSize: 3,
    crosshairLength: 12,
  },
  overlay: {
    sheetRiseDuration: 0.7,
    sheetFallDuration: 0.5,
    ease: 'power2.out',
    backdropDimOpacity: 0.4,
    scaleBackground: 0.94,
  },
} as const;
