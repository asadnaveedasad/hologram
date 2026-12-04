// GLSL ES 3.00 shaders for the hologram dots (used with THREE.RawShaderMaterial + GLSL3)

export const VERT = /* glsl */ `
precision highp float;

uniform mat4 modelViewMatrix;
uniform mat4 projectionMatrix;

uniform float uTime;
uniform float uProgress;
uniform float uStagger;
uniform float uSweep;
uniform float uScatter;
uniform float uSize;
uniform float uHeight;
uniform float uFloatAmt;
uniform float uFloatSpeed;
uniform float uSpin;
uniform float uTurb;
uniform float uGlitch;
uniform float uGlitchChance;
uniform float uGlitchRate;
uniform float uDot;
uniform float uViewportH;
uniform float uGlowScale;
uniform vec3 uTintA;
uniform vec3 uTintB;
uniform float uOrig;
uniform float uDetail;
uniform float uContrast;
uniform float uShading;
uniform float uFlicker;
uniform float uGlow;
uniform float uWhite;
uniform float uScan;
uniform float uScanDensity;

in vec3 position;   // "from" shape
in vec3 aTo;        // "to" shape
in vec3 dFrom;      // (light shade, texture brightness, dot size)
in vec3 dTo;
in vec3 cFrom;      // texture colour
in vec3 cTo;
in float aRand;

out vec3 vColor;

float hash1(float n) { return fract(sin(n) * 43758.5453123); }
vec3 hash3(float n) {
  return fract(sin(vec3(n, n + 1.7, n + 3.1)) * vec3(43758.5453, 22578.145, 19642.349));
}

void main() {
  float r = aRand;

  // per-dot progress: random order mixed with a bottom-to-top sweep
  float delay = mix(r, clamp(aTo.y, 0.0, 1.0), uSweep) * uStagger;
  float p = smoothstep(delay, delay + 1.0, uProgress * (1.0 + uStagger));

  vec3 pos = mix(position, aTo, p);
  vec3 dat = mix(dFrom, dTo, p);
  vec3 hue = mix(cFrom, cTo, p);

  // dots fly apart in the middle of a morph
  float bump = sin(p * 3.14159265);
  vec3 rnd = hash3(r * 1000.0) - 0.5;
  vec3 wob = vec3(sin(uTime * 0.7 + r * 50.0), cos(uTime * 0.6 + r * 70.0), sin(uTime * 0.5 + r * 90.0));
  pos += (rnd * 2.0 + 0.5 * wob) * uScatter * bump;

  // constant shimmer: smooth waves, so neighbouring dots move together and the grid stays
  pos += vec3(sin(uTime * 1.7 + pos.y * 11.0 + pos.z * 5.0),
              sin(uTime * 1.3 + pos.x * 9.0 + pos.z * 3.0),
              sin(uTime * 1.1 + pos.y * 7.0 + pos.x * 4.0)) * uTurb;

  // hologram glitch: horizontal slices jump sideways
  float band = floor(pos.y * 30.0);
  float stepT = floor(uTime * uGlitchRate);
  if (hash1(band * 13.7 + stepT * 7.3) > 1.0 - uGlitchChance) {
    pos.x += (hash1(band * 3.1 + stepT * 1.9) - 0.5) * 2.0 * uGlitch;
  }

  float h = clamp(pos.y, 0.0, 1.0);
  vec3 world = pos * uSize;
  float a = uTime * uSpin;
  float ca = cos(a);
  float sa = sin(a);
  world.xz = mat2(ca, -sa, sa, ca) * world.xz;
  world.y += uHeight + sin(uTime * uFloatSpeed * 6.2831853) * uFloatAmt;

  vec4 mv = modelViewMatrix * vec4(world, 1.0);
  gl_Position = projectionMatrix * mv;

  // dot size in pixels (perspective-correct), sprite is bigger to fit the glow halo
  float px = uDot * uSize * dat.z * uViewportH * 0.5 * projectionMatrix[1][1] / max(-mv.z, 0.001);
  gl_PointSize = clamp(px * uGlowScale, 1.0, 96.0);

  // colour: hologram tint (bottom -> top) mixed with the real texture colour
  vec3 tint = mix(uTintA, uTintB, h);
  vec3 col = mix(tint, hue, uOrig);
  float lumC = pow(max(dat.y, 0.0001), uContrast);
  float bright = (1.0 + (dat.x - 1.0) * uShading) * (1.0 + (lumC - 1.0) * uDetail);
  float fl = 1.0 + (hash1(floor(uTime * 10.0) * 0.37 + r * 977.0) - 0.5) * 2.0 * uFlicker;
  float hot = clamp((dat.x * lumC - 0.55) * 2.2, 0.0, 1.0) * uWhite;
  col = mix(col, vec3(1.0), hot);
  float scan = 1.0 - uScan + uScan * (0.5 + 0.5 * sin(world.y * uScanDensity - uTime * 4.0));
  vColor = col * bright * max(fl, 0.0) * scan * uGlow;
}
`;

export const FRAG = /* glsl */ `
precision highp float;

uniform float uPixel;      // 1 = square pixels, 0 = round dots
uniform float uGlowScale;  // sprite size / dot size
uniform float uHalo;       // strength of the soft glow around each dot
uniform float uSRGB;       // 1 = convert to sRGB here (direct / AR rendering)
uniform float uAlpha;      // how much bright dots hide what is behind (AR)

in vec3 vColor;
out vec4 outColor;

vec3 toSRGB(vec3 c) {
  c = clamp(c, 0.0, 1.0);
  return mix(c * 12.92, 1.055 * pow(c, vec3(1.0 / 2.4)) - 0.055, step(0.0031308, c));
}

void main() {
  vec2 c = gl_PointCoord - 0.5;
  float d = uPixel > 0.5 ? max(abs(c.x), abs(c.y)) : length(c);
  float coreR = 0.5 / uGlowScale;
  float core = 1.0 - smoothstep(coreR * 0.7, coreR, d);
  float q = length(c) / coreR;
  float halo = uHalo * exp(-q * q * 0.9);
  float a = max(core, halo);
  if (a < 0.004) discard;
  vec3 col = vColor * a;
  if (uSRGB > 0.5) col = toSRGB(col);
  outColor = vec4(col, clamp(core * uAlpha, 0.0, 1.0));
}
`;
