"use strict";
// Draws the shared microphone artwork in themes/mic-themes.json. The Android app
// draws the same file in KaraokeMicView.kt, so keep the two readers in step.
const MicArt = (() => {
  const TAU = Math.PI * 2;
  const NIGHT = [9, 13, 24];
  const CLIP = [255, 86, 86];

  const parse = (hex) => {
    const n = (i) => parseInt(hex.slice(i, i + 2), 16);
    return [n(1), n(3), n(5), hex.length > 7 ? n(7) / 255 : 1];
  };
  const css = (c, a = 1) => `rgba(${c[0]},${c[1]},${c[2]},${a})`;
  const mix = (a, b, t) => [0, 1, 2].map((i) => Math.round(a[i] + (b[i] - a[i]) * t));

  // Muted artwork is greyed and darkened so the state reads across a dark room.
  function tone(hex, muted) {
    const c = parse(hex);
    if (!muted) return css(c, c[3]);
    const grey = (c[0] + c[1] + c[2]) / 3;
    return css(mix(mix(c, [grey, grey, grey], 0.45), NIGHT, 0.42), c[3]);
  }

  function ellipse(path, [x, y, rx, ry = rx]) {
    path.ellipse(x, y, rx, ry, 0, 0, TAU);
  }

  function shapeOf(spec) {
    if (typeof spec === "string") return new Path2D(spec);
    const path = new Path2D();
    ellipse(path, spec);
    return path;
  }

  function paint(ctx, spec, muted) {
    if (!spec) return null;
    if (typeof spec === "string") return tone(spec, muted);
    const linear = spec[0] === "l";
    const at = linear ? 5 : 4;
    const g = linear
      ? ctx.createLinearGradient(spec[1], spec[2], spec[3], spec[4])
      : ctx.createRadialGradient(spec[1], spec[2], 0, spec[1], spec[2], spec[3]);
    const stops = spec.slice(at);
    stops.forEach((hex, i) => g.addColorStop(i / (stops.length - 1), tone(hex, muted)));
    return g;
  }

  function compile(ctx, defs, spec) {
    if (spec.use) return compile(ctx, defs, defs[spec.use]);
    const outline = spec.d || spec.e || spec.c;
    const both = (v) => [paint(ctx, v, false), paint(ctx, v, true)];
    return {
      on: spec.on,
      mirror: spec.m,
      alpha: spec.o ?? 1,
      pivot: spec.p || [180, 300],
      anim: spec.a || [],
      clip: spec.clip && shapeOf(spec.clip),
      path: outline && shapeOf(outline),
      fill: both(spec.f),
      stroke: both(spec.s),
      width: spec.w || 0,
      kids: (spec.g || []).map((kid) => compile(ctx, defs, kid)),
    };
  }

  function drawPart(ctx, part, s, flip = false) {
    if (part.on && part.on !== (s.live ? "live" : "muted")) return;
    if (part.mirror && !flip) drawPart(ctx, part, s, true);
    let dx = 0, dy = 0, rot = 0, sx = 1, sy = 1, alpha = part.alpha;
    for (const [prop, a, b, c, d, e] of part.anim) {
      if (prop === "blink") {
        const left = (s.clock + b) % a;
        if (left < 0.16) sy *= Math.max(0.08, Math.abs(left - 0.08) / 0.08);
        continue;
      }
      // [property, swing, speed, phase, push per voice level, extra swing per voice level]
      const v = (a + e * s.level) * Math.sin(s.clock * b + c) + d * s.level;
      if (prop === "x") dx += v;
      else if (prop === "y") dy += v;
      else if (prop === "rot") rot += v;
      else if (prop === "sx") sx *= 1 + v;
      else if (prop === "sy") sy *= 1 + v;
      else if (prop === "o") alpha *= Math.max(0, 1 - Math.abs(a) + v);
    }
    ctx.save();
    if (flip) { ctx.translate(360, 0); ctx.scale(-1, 1); }
    if (part.anim.length) {
      const [px, py] = part.pivot;
      ctx.translate(px + dx, py + dy);
      ctx.rotate(rot * Math.PI / 180);
      ctx.scale(sx, sy);
      ctx.translate(-px, -py);
    }
    ctx.globalAlpha *= alpha;
    if (part.clip) ctx.clip(part.clip);
    const muted = s.live ? 0 : 1;
    if (part.path && part.fill[muted]) {
      ctx.fillStyle = part.fill[muted];
      ctx.fill(part.path);
    }
    if (part.path && part.stroke[muted]) {
      ctx.strokeStyle = part.stroke[muted];
      ctx.lineWidth = part.width;
      ctx.stroke(part.path);
    }
    for (const kid of part.kids) drawPart(ctx, kid, s);
    ctx.restore();
  }

  const noise = (n) => { const v = Math.sin(n * 127.1 + 11.7) * 43758.5453; return v - Math.floor(v); };
  const wrap = (v, size) => ((v % size) + size) % size;

  function drawAmbient(ctx, theme, s, w, h) {
    const a = theme.ambient;
    const muted = s.live ? 0 : 1;
    const pad = 20;
    for (let i = 0; i < a.n; i++) {
      const depth = noise(i + 0.5);
      const speed = 0.6 + depth * 0.8;
      const x = wrap(noise(i) * w + a.vx * speed * s.flow + Math.sin(s.flow * 0.8 + i) * 10, w + pad * 2) - pad;
      const y = wrap(noise(i + 50) * h + a.vy * speed * s.flow, h + pad * 2) - pad;
      const size = (a.size[0] + (a.size[1] - a.size[0]) * depth) / 10;
      ctx.save();
      ctx.translate(x, y);
      ctx.rotate(a.spin * s.flow * (i % 2 ? 1 : -1) + i);
      ctx.scale(size, size);
      ctx.globalAlpha = (0.35 + 0.5 * depth) * (0.75 + 0.25 * Math.sin(s.clock * 2 + i * 1.7)) * (muted ? 0.5 : 1);
      const color = theme.colors[i % theme.colors.length][muted];
      if (a.outline) {
        ctx.strokeStyle = color;
        ctx.lineWidth = 2;
        ctx.stroke(theme.particle);
      } else {
        ctx.fillStyle = color;
        ctx.fill(theme.particle);
      }
      ctx.restore();
    }
  }

  function drawVoice(ctx, theme, s, [cx, cy, r]) {
    const { level } = s;
    const hot = s.clip;
    const first = hot > 0.1 ? mix(theme.rgb1, CLIP, hot) : theme.rgb1;
    const second = theme.rgb2;
    const haloR = r * (1.5 + (s.live ? 0.08 * Math.sin(s.clock * 2.4) + level * 0.5 : 0));
    const haloA = s.live ? 0.34 + level * 0.45 : 0.12;
    const halo = ctx.createRadialGradient(cx, cy, r * 0.5, cx, cy, haloR);
    halo.addColorStop(0, css(first, haloA));
    halo.addColorStop(0.6, css(second, haloA * 0.35));
    halo.addColorStop(1, css(second, 0));
    ctx.fillStyle = halo;
    ctx.beginPath();
    ctx.arc(cx, cy, haloR, 0, TAU);
    ctx.fill();
    if (!s.live) return;
    for (let i = 0; i < 3; i++) {
      const phase = (s.clock * 0.72 + i / 3) % 1;
      ctx.strokeStyle = css(i % 2 ? second : first, (1 - phase) * (0.12 + level * 0.6));
      ctx.lineWidth = 3 + level * 5;
      ctx.beginPath();
      ctx.arc(cx, cy, r * (1.08 + phase * (0.4 + level * 0.6)), 0, TAU);
      ctx.stroke();
    }
    ctx.lineWidth = 6;
    for (let i = 0; i < 32; i++) {
      const angle = (-215 + 250 * i / 31) * Math.PI / 180;
      const wave = 0.55 + 0.45 * Math.sin(s.clock * 7.5 + i * 0.72) * Math.cos(s.clock * 3.1 - i * 0.31);
      const from = r * 1.13;
      const to = from + 5 + level * 66 * wave;
      ctx.strokeStyle = css(hot > 0.15 ? CLIP : mix(first, second, i / 31), 0.35 + level * 0.6);
      ctx.beginPath();
      ctx.moveTo(cx + Math.cos(angle) * from, cy + Math.sin(angle) * from);
      ctx.lineTo(cx + Math.cos(angle) * to, cy + Math.sin(angle) * to);
      ctx.stroke();
    }
  }

  function create(ctx, art) {
    const themes = art.themes.map((spec) => ({
      ...spec,
      rgb1: parse(spec.primary),
      rgb2: parse(spec.secondary),
      particle: new Path2D(art.shapes[spec.ambient.shape]),
      colors: spec.ambient.colors.map((hex) => [tone(hex, false), tone(hex, true)]),
      drawn: null,
    }));
    const [boxW, boxH] = art.box;
    // state: {live, level 0..1, clip 0..1, clock, flow} with clock and flow in seconds
    return function draw(index, s, width, height) {
      const theme = themes[index];
      theme.drawn ||= theme.parts.map((part) => compile(ctx, art.defs, part));
      const scale = Math.min(width / boxW, height / (boxH + 20)); // 10 units of headroom
      ctx.setTransform(1, 0, 0, 1, 0, 0);
      ctx.clearRect(0, 0, width, height);
      ctx.lineCap = "round";
      ctx.lineJoin = "round";
      ctx.scale(scale, scale);
      drawAmbient(ctx, theme, s, width / scale, height / scale);
      const shake = s.clip * 5 * Math.sin(s.clock * 70);
      ctx.translate((width / scale - boxW) / 2 + shake, (height / scale - boxH) / 2);
      drawVoice(ctx, theme, s, art.head);
      for (const part of theme.drawn) drawPart(ctx, part, s);
    };
  }

  return { create };
})();
