/**
 * Draws the hero house on a canvas with WebGL: a small mesh whose light was computed beforehand
 * (scripts/site-render/hero.py) and plants that are upright pictures facing the viewer. Glass is the
 * only thing lit here, because what it mirrors changes as the house turns. No 3D library.
 */
import { MOTION } from '../../lib/motion';
import { HERO, type HeroFiles, type Piece } from './assets';
import { pieceAt, rotation, type HouseView } from './view';

export interface Scene {
  view: HouseView;
  /** 0 whole, 1 gone; the plinth and the garden have an opacity of their own. */
  apart: number;
  plinth: number;
  garden: number;
  /** Nothing is drawn left of this (viewport pixels). */
  edge: number;
  /** 0 as rendered, 1 dark enough for light text over it. */
  dim: number;
}

const PLACE = `
uniform mat3 uTurn;
uniform vec3 uCentre;
uniform vec2 uPan;
uniform vec2 uScale;
uniform vec2 uEye;
uniform vec2 uDepth; // 1 / distance of the eye, and the depth at which the scale holds
vec3 inView(vec3 at) { return uTurn * (at - uCentre); }
vec4 onScreen(vec3 p) {
  float w = 1.0 - (p.z - uDepth.y) * uDepth.x;
  return vec4(uPan * w + uScale * (uEye * w + p.xy - uEye), -p.z / 60.0, w);
}`;

const DIM = `
uniform float uDim;
const vec3 LUMA = vec3(0.2126, 0.7152, 0.0722);
vec3 dimmed(vec3 c) {
  if (uDim <= 0.0) return c;
  vec3 light = pow(c, vec3(2.2));
  float bright = max(dot(light, LUMA), 1e-5);
  float wanted = 0.07 * pow(min(bright / 0.62, 1.0), 0.72);
  return mix(c, pow(light * wanted / bright, vec3(1.0 / 2.2)), uDim);
}`;

const HOUSE_VERTEX = `#version 300 es
precision highp float;
in vec3 aAt; in float aGlass; in vec2 aLight;
uniform float uStep;
uniform vec3 uShift;
${PLACE}
out vec2 vLight; out vec3 vView; flat out float vGlass;
void main() {
  vec3 p = inView(aAt * uStep + uShift);
  vLight = aLight; vView = p; vGlass = aGlass;
  gl_Position = onScreen(p);
}`;

const HOUSE_FRAGMENT = `#version 300 es
precision highp float;
in vec2 vLight; in vec3 vView; flat in float vGlass;
uniform sampler2D uPicture;
uniform float uOpacity;
uniform mat3 uTurn;
uniform vec2 uEye;
uniform vec2 uDepth;
${DIM}
out vec4 colour;
// The late sky over the horizon and the lawn below it
vec3 around(vec3 d) {
  float up = d.y;
  float cloud = 0.5 + 0.5 * sin(d.x * 9.0 + sin(d.z * 7.0) * 1.7) * sin(up * 17.0 + d.z * 5.0);
  vec3 sky = mix(vec3(0.90, 0.80, 0.66), vec3(0.42, 0.57, 0.71), smoothstep(0.0, 0.5, up));
  sky = mix(sky, vec3(0.95, 0.90, 0.82), 0.35 * cloud * smoothstep(0.05, 0.3, up));
  // Hedges and houses across the way, then the lawn in front
  float shape = 0.5 + 0.5 * sin(d.x * 11.0 + d.z * 6.0) * sin(d.x * 4.0 - d.z * 9.0);
  vec3 ground = mix(vec3(0.62, 0.59, 0.51), vec3(0.33, 0.37, 0.27), smoothstep(-0.02, -0.16 - 0.14 * shape, up));
  ground = mix(ground, vec3(0.20, 0.24, 0.14), smoothstep(-0.2, -0.6, up));
  return mix(ground, sky, smoothstep(-0.02, 0.04, up));
}
void main() {
  vec3 c = texture(uPicture, vLight).rgb;
  if (vGlass > 0.5) {
    vec3 n = normalize(cross(dFdx(vView), dFdy(vView)));
    if (n.z < 0.0) n = -n;
    vec3 look = normalize(vView - vec3(uEye, uDepth.y + 1.0 / max(uDepth.x, 1e-4)));
    float mirror = 0.22 + 0.78 * pow(1.0 - clamp(-dot(look, n), 0.0, 1.0), 4.0);
    vec3 seen = around(reflect(look, n) * uTurn);
    c = mix(vec3(0.105, 0.115, 0.12), seen, clamp(mirror + 0.16, 0.0, 0.88));
  }
  colour = vec4(dimmed(c), 1.0) * uOpacity;
}`;

const PLANT_VERTEX = `#version 300 es
precision highp float;
in vec2 aCorner; // from the foot of the plant, metres
in vec3 aFoot;
in vec2 aPicture;
${PLACE}
out vec2 vPicture;
void main() {
  // Upright, and always square to the viewer
  vec3 p = inView(aFoot) + vec3(aCorner.x, 0.0, 0.0) + uTurn * vec3(0.0, aCorner.y, 0.0);
  vPicture = aPicture;
  gl_Position = onScreen(p);
}`;

const PLANT_FRAGMENT = `#version 300 es
precision highp float;
in vec2 vPicture;
uniform sampler2D uPicture;
uniform float uOpacity;
${DIM}
out vec4 colour;
void main() {
  vec4 c = texture(uPicture, vPicture);
  if (c.a < 0.02) discard;
  colour = vec4(dimmed(c.rgb / c.a), 1.0) * c.a * uOpacity;
}`;

type Uniforms = Record<string, WebGLUniformLocation | null>;
interface Program {
  program: WebGLProgram;
  at: Uniforms;
}

const CORNER_BYTES = 12;
const PLANT_FLOATS = 7;

/** The names of the software renderers of Chrome, Linux and Windows. */
const SOFTWARE = /swiftshader|llvmpipe|softpipe|software|basic render/i;

function drawsOnProcessor(gl: WebGL2RenderingContext): boolean {
  let name = String(gl.getParameter(gl.RENDERER));
  // Chrome and Safari give the real name only here; Firefox gives it above, and warns if asked here
  if (/^WebKit/.test(name)) {
    const info = gl.getExtension('WEBGL_debug_renderer_info');
    if (info) name = String(gl.getParameter(info.UNMASKED_RENDERER_WEBGL));
  }
  return SOFTWARE.test(name);
}

export class HouseRenderer {
  private readonly gl: WebGL2RenderingContext;
  /** There is no graphics card: the browser draws every pixel on the processor. */
  readonly slow: boolean;
  private house: Program | null = null;
  private plants: Program | null = null;
  private houseArray: WebGLVertexArrayObject | null = null;
  private plantArray: WebGLVertexArrayObject | null = null;
  private plantIndices: WebGLBuffer | null = null;
  private light: WebGLTexture | null = null;
  private plantSheet: WebGLTexture | null = null;
  private readonly plantOrder = new Uint16Array(HERO.plants.length * 6);
  private readonly loose: { piece: Piece; depth: number }[] = [];
  /** The canvas in viewport pixels. */
  private box = { left: 0, top: 0, width: 1, height: 1 };

  /** Throws where WebGL 2 is not available. */
  constructor(private readonly canvas: HTMLCanvasElement) {
    const gl = canvas.getContext('webgl2', { alpha: true, antialias: true, stencil: false });
    if (!gl) throw new Error('WebGL 2 is not available');
    this.gl = gl;
    this.slow = drawsOnProcessor(gl);
  }

  /** The two halves of the setup, so neither blocks the page for long. */
  prepareHouse(files: HeroFiles) {
    const { gl } = this;
    this.house = this.program(HOUSE_VERTEX, HOUSE_FRAGMENT);
    this.houseArray = gl.createVertexArray();
    gl.bindVertexArray(this.houseArray);
    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
    const cornerBytes = HERO.corners * CORNER_BYTES;
    gl.bufferData(gl.ARRAY_BUFFER, new Uint8Array(files.mesh, 0, cornerBytes), gl.STATIC_DRAW);
    this.attribute(this.house, 'aAt', 3, gl.SHORT, false, CORNER_BYTES, 0);
    this.attribute(this.house, 'aGlass', 1, gl.UNSIGNED_SHORT, false, CORNER_BYTES, 6);
    this.attribute(this.house, 'aLight', 2, gl.UNSIGNED_SHORT, true, CORNER_BYTES, 8);
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, gl.createBuffer());
    gl.bufferData(
      gl.ELEMENT_ARRAY_BUFFER,
      new Uint16Array(files.mesh.slice(cornerBytes, cornerBytes + HERO.indices * 2)),
      gl.STATIC_DRAW,
    );
    gl.bindVertexArray(null);
    this.light = this.texture(files.light);
  }

  preparePlants(files: HeroFiles) {
    const { gl } = this;
    this.plants = this.program(PLANT_VERTEX, PLANT_FRAGMENT);
    const corners = new Float32Array(HERO.plants.length * 4 * PLANT_FLOATS);
    HERO.plants.forEach((plant, i) => {
      const card = HERO.cards[plant.card];
      if (!card) return;
      const [u0, v0, u1, v1] = card.uv;
      const s = plant.scale;
      [
        [card.x, card.y, u0, v1],
        [card.x + card.width, card.y, u1, v1],
        [card.x + card.width, card.y + card.height, u1, v0],
        [card.x, card.y + card.height, u0, v0],
      ].forEach(([x = 0, y = 0, u = 0, v = 0], k) => {
        corners.set([x * s, y * s, ...plant.at, u, v], (i * 4 + k) * PLANT_FLOATS);
      });
    });
    this.plantArray = gl.createVertexArray();
    gl.bindVertexArray(this.plantArray);
    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
    gl.bufferData(gl.ARRAY_BUFFER, corners, gl.STATIC_DRAW);
    this.attribute(this.plants, 'aCorner', 2, gl.FLOAT, false, PLANT_FLOATS * 4, 0);
    this.attribute(this.plants, 'aFoot', 3, gl.FLOAT, false, PLANT_FLOATS * 4, 8);
    this.attribute(this.plants, 'aPicture', 2, gl.FLOAT, false, PLANT_FLOATS * 4, 20);
    this.plantIndices = gl.createBuffer();
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, this.plantIndices);
    gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, this.plantOrder.byteLength, gl.DYNAMIC_DRAW);
    gl.bindVertexArray(null);
    this.plantSheet = this.texture(files.plants);
  }

  resize(box: { left: number; top: number; width: number; height: number }, density: number) {
    this.box = box;
    const width = Math.max(1, Math.round(box.width * density));
    const height = Math.max(1, Math.round(box.height * density));
    // Setting a size clears the canvas, so only a new one is set
    if (this.canvas.width !== width) this.canvas.width = width;
    if (this.canvas.height !== height) this.canvas.height = height;
  }

  draw(scene: Scene) {
    const { gl, house, plants } = this;
    if (!house || !plants) return;
    const turn = rotation(scene.view.turn, scene.view.tilt);
    gl.viewport(0, 0, this.canvas.width, this.canvas.height);
    gl.clearColor(0, 0, 0, 0);
    gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    const cut = Math.round(((scene.edge - this.box.left) / this.box.width) * this.canvas.width);
    if (cut > 0) gl.enable(gl.SCISSOR_TEST);
    gl.scissor(Math.max(0, cut), 0, this.canvas.width, this.canvas.height);
    gl.enable(gl.DEPTH_TEST);
    gl.enable(gl.CULL_FACE);
    gl.enable(gl.BLEND);
    gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);

    this.use(house, scene, turn, this.light);
    gl.uniform1f(house.at.uStep ?? null, HERO.step);
    gl.bindVertexArray(this.houseArray);
    this.drawPieces(house, scene, turn);

    if (scene.garden > 0) {
      gl.disable(gl.CULL_FACE);
      gl.depthMask(false);
      this.use(plants, scene, turn, this.plantSheet);
      gl.uniform1f(plants.at.uOpacity ?? null, scene.garden);
      gl.bindVertexArray(this.plantArray);
      this.sortPlants(turn);
      gl.drawElements(gl.TRIANGLES, this.plantOrder.length, gl.UNSIGNED_SHORT, 0);
      gl.depthMask(true);
    }
    gl.bindVertexArray(null);
    gl.disable(gl.SCISSOR_TEST);
  }

  /** The garden first, then what stands whole in long runs, then the pieces that are fading. */
  private drawPieces(program: Program, scene: Scene, turn: readonly number[]) {
    const { gl } = this;
    const { loose } = this;
    const run = (first: number, count: number) =>
      gl.drawElements(gl.TRIANGLES, count, gl.UNSIGNED_SHORT, first * 2);
    const put = (x: number, y: number, z: number, opacity: number) => {
      gl.uniform3f(program.at.uShift ?? null, x, y, z);
      gl.uniform1f(program.at.uOpacity ?? null, opacity);
    };
    const shifted = (piece: Piece) => {
      const state = pieceAt(piece.order, scene.apart);
      const [x, , z] = piece.out;
      put(x * state.spread, state.lift, z * state.spread, state.opacity);
      run(piece.first, piece.count);
    };

    const garden = HERO.pieces.find((p) => p.kind === 'garden');
    if (garden && scene.garden > 0) {
      put(0, 0, 0, scene.garden);
      run(garden.first, garden.count);
    }
    put(0, 0, 0, 1);
    loose.length = 0;
    const moving: Piece[] = [];
    let first = -1;
    let end = -1;
    const flush = () => {
      if (first >= 0) run(first, end - first);
      first = -1;
    };
    for (const piece of HERO.pieces) {
      if (piece.kind === 'garden') continue;
      const { opacity, lift } = pieceAt(piece.order, scene.apart);
      const shown = piece.kind === 'plinth' ? scene.plinth : opacity;
      if (shown <= 0) continue;
      if (shown < 1) {
        const [x, , z] = piece.out;
        loose.push({ piece, depth: (turn[6] ?? 0) * x + (turn[8] ?? 0) * z });
      } else if (lift > 0) moving.push(piece);
      else {
        if (piece.first !== end) flush();
        if (first < 0) first = piece.first;
        end = piece.first + piece.count;
      }
    }
    flush();
    moving.forEach(shifted);
    loose.sort((a, b) => a.depth - b.depth);
    for (const { piece } of loose) {
      if (piece.kind === 'plinth') {
        put(0, 0, 0, scene.plinth);
        run(piece.first, piece.count);
      } else shifted(piece);
    }
  }

  /** Plants are partly clear, so they are drawn from the back to the front. */
  private sortPlants(turn: readonly number[]) {
    const { gl, plantOrder } = this;
    const depth = (at: readonly [number, number, number]) =>
      (turn[6] ?? 0) * at[0] + (turn[8] ?? 0) * at[2];
    HERO.plants
      .map((plant, i) => ({ i, d: depth(plant.at) }))
      .sort((a, b) => a.d - b.d)
      .forEach(({ i }, k) => {
        const c = i * 4;
        plantOrder.set([c, c + 1, c + 2, c, c + 2, c + 3], k * 6);
      });
    gl.bufferSubData(gl.ELEMENT_ARRAY_BUFFER, 0, plantOrder);
  }

  private use(
    { program, at }: Program,
    { view, dim }: Scene,
    turn: readonly number[],
    texture: WebGLTexture | null,
  ) {
    const { gl, box } = this;
    gl.useProgram(program);
    gl.uniformMatrix3fv(at.uTurn ?? null, true, turn);
    gl.uniform3f(at.uCentre ?? null, ...HERO.centre);
    gl.uniform2f(
      at.uPan ?? null,
      ((view.cx - box.left) / box.width) * 2 - 1,
      1 - ((view.cy - box.top) / box.height) * 2,
    );
    gl.uniform2f(at.uScale ?? null, (2 * view.scale) / box.width, (2 * view.scale) / box.height);
    gl.uniform2f(at.uEye ?? null, view.eyeX, view.eyeY);
    gl.uniform2f(at.uDepth ?? null, view.inv, view.depth);
    gl.uniform1f(at.uDim ?? null, dim);
    gl.activeTexture(gl.TEXTURE0);
    gl.bindTexture(gl.TEXTURE_2D, texture);
    gl.uniform1i(at.uPicture ?? null, 0);
  }

  private program(vertex: string, fragment: string): Program {
    const { gl } = this;
    const program = gl.createProgram();
    for (const [type, source] of [
      [gl.VERTEX_SHADER, vertex],
      [gl.FRAGMENT_SHADER, fragment],
    ] as const) {
      const shader = gl.createShader(type);
      if (!shader) throw new Error('WebGL gave no shader');
      gl.shaderSource(shader, source);
      gl.compileShader(shader);
      gl.attachShader(program, shader);
    }
    gl.linkProgram(program);
    if (!gl.getProgramParameter(program, gl.LINK_STATUS) && !gl.isContextLost()) {
      throw new Error(`WebGL program: ${gl.getProgramInfoLog(program) ?? 'unknown'}`);
    }
    const at: Uniforms = {};
    const count = Number(gl.getProgramParameter(program, gl.ACTIVE_UNIFORMS) ?? 0);
    for (let i = 0; i < count; i++) {
      const name = gl.getActiveUniform(program, i)?.name;
      if (name) at[name] = gl.getUniformLocation(program, name);
    }
    return { program, at };
  }

  private attribute(
    { program }: Program,
    name: string,
    size: number,
    type: number,
    normalized: boolean,
    stride: number,
    offset: number,
  ) {
    const { gl } = this;
    const at = gl.getAttribLocation(program, name);
    gl.enableVertexAttribArray(at);
    gl.vertexAttribPointer(at, size, type, normalized, stride, offset);
  }

  private texture(image: ImageBitmap): WebGLTexture {
    const { gl } = this;
    const texture = gl.createTexture();
    gl.bindTexture(gl.TEXTURE_2D, texture);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, image);
    gl.generateMipmap(gl.TEXTURE_2D);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);
    // Neighbours on the sheet must not run into each other
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAX_LOD, MOTION.model3d.coarsestPicture);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
    const sharp = gl.getExtension('EXT_texture_filter_anisotropic');
    if (sharp) gl.texParameterf(gl.TEXTURE_2D, sharp.TEXTURE_MAX_ANISOTROPY_EXT, 4);
    return texture;
  }
}
