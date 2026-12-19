// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// WebGL drawing for the 3D Second Brain graph. Plain WebGL 1 with point sprites and lines, no
// library, no shader text from outside this file (constant strings, nothing evaluated). The
// decoration shader is the owner's sphere + E-Core logo effect v2.0.0 (approved 27/11/2026),
// changed so the dust and the rings turn with the notes.
import type { Decoration } from './sphere';
import { columns, type Screen } from './sphere';
import { type GraphColors, toRgb } from './graphStyle';

const DECO_VS =
  'attribute vec3 p;attribute float k;attribute float s;' +
  'uniform float t;uniform mat3 uR;uniform mat3 lr;uniform float lift;uniform vec2 uS;uniform vec2 uO;uniform float uP;' +
  'uniform float af;uniform float uDust;uniform float uLogo;uniform vec3 c0;uniform vec3 c1;uniform vec3 c2;uniform vec3 c3;' +
  'varying float vA;varying vec3 vC;varying float vK;' +
  'mat3 ry(float a){float c=cos(a),s=sin(a);return mat3(c,0.,-s,0.,1.,0.,s,0.,c);}' +
  'void main(){vec3 q=p;float a;float sz;vK=k;' +
  'if(k>1.5){if(mod(k,2.)>.5)q.z-=lift;q=lr*q;vC=c2;' +
  'if(k<3.5){float h=t*.16;float u=clamp((1.-smoothstep(0.,.1,fract(h-s)))+(1.-smoothstep(0.,.1,fract(h+.5-s))),0.,1.);vC=mix(c2,c3,u);a=1.;sz=2.9+2.4*u;}' +
  'else if(k<5.5){a=1.;sz=2.4;}else{a=.9;sz=2.;}' +
  'a*=(1.-.45*smoothstep(-.06,.06,q.z))*uLogo;}' +
  'else{if(k<.5){q*=1.+.035*sin(t*1.4+s*12.);sz=2.6;vC=c0;}else{q=ry(t*.35*(s>.5?1.:-.7))*q;sz=3.;vC=c1;}' +
  'q=uR*q;a=(af+(1.-af)*(1.-smoothstep(2.6,4.6,q.z+3.4)))*(.85+.15*sin(t*2.6+s*40.));' +
  'if(k<.5)a*=.25+.75*smoothstep(.4,.75,length(q.xy));a*=uDust;}' +
  'float zc=q.z+3.4;gl_Position=vec4(q.x/zc*uS.x+uO.x,q.y/zc*uS.y+uO.y,0.,1.);gl_PointSize=sz*uP*(3.4/zc);vA=a;}';
// The logo's points (kinds above 1.5) get a hard edge so the logo reads sharp; dust and rings keep
// the soft one (v0.1.19).
const DECO_FS =
  'precision mediump float;varying float vA;varying vec3 vC;varying float vK;uniform float soft;' +
  'void main(){float d=length(gl_PointCoord-.5);float sf=vK>1.5?.43:soft;gl_FragColor=vec4(vC,(1.-smoothstep(sf,.5,d))*vA);}';

// Notes and the light running along the selected note's links. m: 0 note, 1 note not written
// yet (hollow), 2 ring round the selected note, 3 a dot of the running light (s = place on the
// link). Notes (0 and 1) twinkle, s being the note's own seed; s < 0 keeps a note steady (the
// open note).
const DOT_VS =
  'attribute vec3 p;attribute vec4 c;attribute float sz;attribute float m;attribute float s;' +
  'uniform mat3 uR;uniform vec2 uS;uniform vec2 uO;uniform float uP;uniform float grow;uniform float t;uniform float side;' +
  'varying vec4 vC;varying float vM;' +
  'void main(){vec3 q=uR*(p*grow);' +
  'if(side*q.z<0.){gl_Position=vec4(2.,2.,2.,1.);gl_PointSize=0.;vC=vec4(0.);vM=0.;return;}' +
  'float zc=q.z+3.4;float fog=1.-smoothstep(2.5,4.4,zc);float a=c.a*(.2+.8*fog);float size=sz;' +
  'if(m>2.5){float u=1.-smoothstep(0.,.18,fract(t*.45-s));a*=.3+.7*u;size*=.85+.6*u;}' +
  // Notes twinkle like stars: each at its own pace (s is the note's seed), never fully out.
  'else if(m<1.5&&s>=0.){float tw=.5+.5*sin(t*(.6+1.2*fract(s*7.31))+s*6.2832);a*=.38+.62*tw;size*=.9+.16*tw;}' +
  'else if(m>1.5){size*=1.+.08*sin(t*3.);}' +
  'gl_Position=vec4(q.x/zc*uS.x+uO.x,q.y/zc*uS.y+uO.y,0.,1.);gl_PointSize=size*uP*(3.4/zc);vC=vec4(c.rgb,a);vM=m;}';
const DOT_FS =
  'precision mediump float;varying vec4 vC;varying float vM;uniform float glow;' +
  'void main(){float d=length(gl_PointCoord-.5)*2.;float a;' +
  'if(vM<.5){a=max(1.-smoothstep(.33,.385,d),pow(1.-smoothstep(.3,1.,d),2.)*glow);}' +
  'else if(vM<1.5){a=smoothstep(.2,.25,d)*(1.-smoothstep(.33,.385,d));}' +
  'else if(vM<2.5){a=smoothstep(.78,.84,d)*(1.-smoothstep(.9,.97,d));}' +
  'else{a=max(1.-smoothstep(.2,.385,d),pow(1.-smoothstep(.3,1.,d),2.)*glow*.8);}' +
  'a*=vC.a;if(a<.004)discard;gl_FragColor=vec4(vC.rgb,a);}';

const LINE_VS =
  'attribute vec3 p;attribute float a;uniform mat3 uR;uniform vec2 uS;uniform vec2 uO;uniform float grow;varying float vA;varying float vZ;' +
  'void main(){vec3 q=uR*(p*grow);float zc=q.z+3.4;vA=a*(.12+.88*(1.-smoothstep(2.5,4.4,zc)));vZ=q.z;' +
  'gl_Position=vec4(q.x/zc*uS.x+uO.x,q.y/zc*uS.y+uO.y,0.,1.);}';
const LINE_FS =
  'precision mediump float;varying float vA;varying float vZ;uniform vec3 col;uniform float side;' +
  'void main(){if(side*vZ<0.)discard;gl_FragColor=vec4(col,vA);}';

/** The logo at the core. It was 20% fainter than in the hero effect (version B, 27/11/2026); v0.1.19
 * (Trung 19/12) brings it back to full strength so it reads sharp. */
const LOGO_ALPHA = 1;

/** Floats per record in the dot buffers: x, y, z, r, g, b, a, size, mode, s. */
export const DOT_STRIDE = 10;
/** Floats per vertex in the line buffers: x, y, z, alpha. */
export const LINE_STRIDE = 4;

/** Sprite size for a dot of this diameter: room for the glow round it. */
export const SPRITE = 2.6;

export interface Frame {
  t: number;
  /** Row-major rotation of the notes, dust and rings. */
  turn: number[];
  /** Row-major rotation (with scale) of the logo. */
  logo: number[];
  lift: number;
  grow: number;
  screen: Screen;
  width: number;
  height: number;
  dpr: number;
  /** Point size factor (CSS pixels). */
  points: number;
  /** Note size factor (CSS pixels). */
  notes: number;
  /** 0..1: the logo fades while a note is open. */
  logoAlpha: number;
}

type Attr = [location: number, size: number];

interface Buffer {
  buf: WebGLBuffer;
  count: number;
}

export interface SphereRenderer {
  /** Dust, rings and logo: set once. */
  setDecoration(d: Decoration): void;
  setColors(colors: GraphColors): void;
  setDots(which: 'notes' | 'focus', data: Float32Array): void;
  setLines(which: 'links' | 'focus', data: Float32Array): void;
  draw(frame: Frame): void;
  destroy(): void;
}

let available: boolean | null = null;

/** Whether this browser can draw the 3D graph (asked once per page load). */
export function webglAvailable(): boolean {
  if (available !== null) return available;
  try {
    const probe = document.createElement('canvas');
    const gl = probe.getContext('webgl');
    available = !!gl;
    // Give the test context back now instead of when the page is collected.
    gl?.getExtension('WEBGL_lose_context')?.loseContext();
  } catch {
    available = false;
  }
  return available;
}

/** For tests and for a context that was lost: the 3D view is off until the page reloads. */
export function markWebglUnavailable(): void {
  available = false;
}

export function createRenderer(canvas: HTMLCanvasElement): SphereRenderer | null {
  const gl = canvas.getContext('webgl', { antialias: true, alpha: true, premultipliedAlpha: false, depth: false });
  if (!gl) return null;

  const shader = (type: number, src: string) => {
    const s = gl.createShader(type);
    if (!s) throw new Error('shader');
    gl.shaderSource(s, src);
    gl.compileShader(s);
    if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s) ?? 'shader');
    return s;
  };
  const program = (vs: string, fs: string, attrs: string[]) => {
    const p = gl.createProgram();
    if (!p) throw new Error('program');
    const v = shader(gl.VERTEX_SHADER, vs);
    const f = shader(gl.FRAGMENT_SHADER, fs);
    gl.attachShader(p, v);
    gl.attachShader(p, f);
    attrs.forEach((name, i) => gl.bindAttribLocation(p, i, name));
    gl.linkProgram(p);
    gl.deleteShader(v);
    gl.deleteShader(f);
    if (!gl.getProgramParameter(p, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(p) ?? 'link');
    return p;
  };
  let deco: WebGLProgram;
  let dots: WebGLProgram;
  let lines: WebGLProgram;
  try {
    deco = program(DECO_VS, DECO_FS, ['p', 'k', 's']);
    dots = program(DOT_VS, DOT_FS, ['p', 'c', 'sz', 'm', 's']);
    lines = program(LINE_VS, LINE_FS, ['p', 'a']);
  } catch {
    return null;
  }
  const uniforms = (p: WebGLProgram, names: string[]) =>
    Object.fromEntries(names.map((n) => [n, gl.getUniformLocation(p, n)])) as Record<string, WebGLUniformLocation | null>;
  const U = {
    deco: uniforms(deco, ['t', 'uR', 'lr', 'lift', 'uS', 'uO', 'uP', 'af', 'uDust', 'uLogo', 'c0', 'c1', 'c2', 'c3', 'soft']),
    dots: uniforms(dots, ['uR', 'uS', 'uO', 'uP', 'grow', 't', 'side', 'glow']),
    lines: uniforms(lines, ['uR', 'uS', 'uO', 'grow', 'col', 'side']),
  };

  // After the context is lost (GPU reset, driver), buffers cannot be made: keep nothing and let
  // the page switch to the flat graph when the "context lost" event arrives.
  const replace = (old: Buffer | null, data: Float32Array, stride: number): Buffer | null => {
    if (old) gl.deleteBuffer(old.buf);
    if (gl.isContextLost()) return null;
    const buf = gl.createBuffer();
    if (!buf) return null;
    gl.bindBuffer(gl.ARRAY_BUFFER, buf);
    gl.bufferData(gl.ARRAY_BUFFER, data, gl.STATIC_DRAW);
    return { buf, count: data.length / stride };
  };
  let decoration: Buffer | null = null;
  let decoSphere = 0;
  let notes: Buffer | null = null;
  let focusDots: Buffer | null = null;
  let links: Buffer | null = null;
  let focusLines: Buffer | null = null;
  let colors: GraphColors | null = null;

  const bind = (b: Buffer, stride: number, attrs: Attr[]) => {
    gl.bindBuffer(gl.ARRAY_BUFFER, b.buf);
    let offset = 0;
    for (let i = 0; i < 5; i++) gl.disableVertexAttribArray(i);
    for (const [loc, size] of attrs) {
      gl.enableVertexAttribArray(loc);
      gl.vertexAttribPointer(loc, size, gl.FLOAT, false, stride * 4, offset * 4);
      offset += size;
    }
  };
  const DOT_ATTRS: Attr[] = [
    [0, 3],
    [1, 4],
    [2, 1],
    [3, 1],
    [4, 1],
  ];
  const LINE_ATTRS: Attr[] = [
    [0, 3],
    [1, 1],
  ];

  return {
    setDecoration(d) {
      decoration = replace(decoration, d.points, 5);
      decoSphere = d.sphere;
    },
    setColors(next) {
      colors = next;
    },
    setDots(which, data) {
      if (which === 'notes') notes = replace(notes, data, DOT_STRIDE);
      else focusDots = replace(focusDots, data, DOT_STRIDE);
    },
    setLines(which, data) {
      if (which === 'links') links = replace(links, data, LINE_STRIDE);
      else focusLines = replace(focusLines, data, LINE_STRIDE);
    },
    draw(f) {
      if (!colors || gl.isContextLost()) return;
      const w = Math.max(1, Math.round(f.width * f.dpr));
      const h = Math.max(1, Math.round(f.height * f.dpr));
      if (canvas.width !== w || canvas.height !== h) {
        canvas.width = w;
        canvas.height = h;
      }
      gl.viewport(0, 0, w, h);
      gl.clearColor(0, 0, 0, 0);
      gl.clear(gl.COLOR_BUFFER_BIT);
      gl.enable(gl.BLEND);
      const dark = colors.dark;
      const uS: [number, number] = [(2 * f.screen.scale) / f.width, (2 * f.screen.scale) / f.height];
      const uO: [number, number] = [(2 * f.screen.cx) / f.width - 1, 1 - (2 * f.screen.cy) / f.height];
      const turn = columns(f.turn);

      // Dust and rings (a soft glow in dark mode), as in the hero effect.
      if (decoration) {
        gl.useProgram(deco);
        const u = U.deco;
        gl.uniform1f(u.t ?? null, f.t);
        gl.uniformMatrix3fv(u.uR ?? null, false, turn);
        gl.uniformMatrix3fv(u.lr ?? null, false, columns(f.logo));
        gl.uniform1f(u.lift ?? null, f.lift);
        gl.uniform2f(u.uS ?? null, uS[0], uS[1]);
        gl.uniform2f(u.uO ?? null, uO[0], uO[1]);
        gl.uniform1f(u.uP ?? null, f.points * f.dpr);
        gl.uniform1f(u.af ?? null, dark ? 0.5 : 0.62);
        gl.uniform1f(u.soft ?? null, dark ? 0.18 : 0.34);
        gl.uniform1f(u.uDust ?? null, dark ? 0.75 : 0.7);
        gl.uniform1f(u.uLogo ?? null, (dark ? 0.95 : 0.92) * LOGO_ALPHA * f.logoAlpha);
        colors.fx.forEach((c, i) => gl.uniform3fv(u[`c${i}`] ?? null, toRgb(c)));
        bind(decoration, 5, [
          [0, 3],
          [1, 1],
          [2, 1],
        ]);
        if (dark) gl.blendFunc(gl.SRC_ALPHA, gl.ONE);
        else gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA);
        gl.drawArrays(gl.POINTS, 0, decoSphere);
      }
      gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA);

      const drawLines = (b: Buffer | null, color: string, side: number) => {
        if (!b || !b.count) return;
        gl.useProgram(lines);
        const u = U.lines;
        gl.uniformMatrix3fv(u.uR ?? null, false, turn);
        gl.uniform2f(u.uS ?? null, uS[0], uS[1]);
        gl.uniform2f(u.uO ?? null, uO[0], uO[1]);
        gl.uniform1f(u.grow ?? null, f.grow);
        gl.uniform3fv(u.col ?? null, toRgb(color));
        gl.uniform1f(u.side ?? null, side);
        bind(b, LINE_STRIDE, LINE_ATTRS);
        gl.drawArrays(gl.LINES, 0, b.count);
      };
      const drawDots = (b: Buffer | null, side: number) => {
        if (!b || !b.count) return;
        gl.useProgram(dots);
        const u = U.dots;
        gl.uniformMatrix3fv(u.uR ?? null, false, turn);
        gl.uniform2f(u.uS ?? null, uS[0], uS[1]);
        gl.uniform2f(u.uO ?? null, uO[0], uO[1]);
        gl.uniform1f(u.uP ?? null, f.notes * f.dpr);
        gl.uniform1f(u.grow ?? null, f.grow);
        gl.uniform1f(u.t ?? null, f.t);
        gl.uniform1f(u.side ?? null, side);
        gl.uniform1f(u.glow ?? null, dark ? 0.55 : 0.28);
        bind(b, DOT_STRIDE, DOT_ATTRS);
        gl.drawArrays(gl.POINTS, 0, b.count);
      };

      // Back half first, then the logo at the core, then the front half on top of it.
      drawLines(links, colors.fx[1], 1);
      drawDots(notes, 1);
      if (decoration && decoration.count > decoSphere) {
        gl.useProgram(deco);
        bind(decoration, 5, [
          [0, 3],
          [1, 1],
          [2, 1],
        ]);
        gl.drawArrays(gl.POINTS, decoSphere, decoration.count - decoSphere);
      }
      drawLines(links, colors.fx[1], -1);
      drawLines(focusLines, colors.fx[3], 0);
      drawDots(notes, -1);
      drawDots(focusDots, 0);
    },
    destroy() {
      for (const b of [decoration, notes, focusDots, links, focusLines]) if (b) gl.deleteBuffer(b.buf);
      decoration = notes = focusDots = links = focusLines = null;
      gl.deleteProgram(deco);
      gl.deleteProgram(dots);
      gl.deleteProgram(lines);
      // Free the drawing buffer now; give the context back once the canvas has left the page
      // (React's development double mount reuses the same canvas, so not before).
      canvas.width = 1;
      canvas.height = 1;
      queueMicrotask(() => {
        if (!canvas.isConnected) gl.getExtension('WEBGL_lose_context')?.loseContext();
      });
    },
  };
}
