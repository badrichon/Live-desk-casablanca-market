// Fond : courbes de niveau d'un relief imaginaire de l'Atlas.
// Calme au repos (dessiné une fois), il ondule lentement quand le comité travaille. Respecte « réduire les animations »
// et s'arrête quand l'onglet est caché.
(() => {
  const cv = document.getElementById("topo"); if (!cv) return;
  const cx = cv.getContext("2d");
  const calm = matchMedia("(prefers-reduced-motion: reduce)");
  const T = { energy: 0, phase: 0, raf: 0, last: 0, w: 0, h: 0, dpr: 1 };
  // bruit de valeurs lissé (déterministe)
  const P = new Uint8Array(512); { const p = [...Array(256).keys()]; let s = 7; for (let i = 255; i > 0; i--) { s = (s * 16807) % 2147483647; const j = s % (i + 1); [p[i], p[j]] = [p[j], p[i]]; } for (let i = 0; i < 512; i++) P[i] = p[i & 255]; }
  const fade = t => t * t * (3 - 2 * t);
  const g = (x, y) => (P[P[x & 255] + (y & 255)] / 255);
  function noise(x, y) {
    const xi = Math.floor(x), yi = Math.floor(y), xf = x - xi, yf = y - yi, u = fade(xf), v = fade(yf);
    return (g(xi, yi) * (1 - u) + g(xi + 1, yi) * u) * (1 - v) + (g(xi, yi + 1) * (1 - u) + g(xi + 1, yi + 1) * u) * v;
  }
  const height = (x, y, ph) => noise(x * 1.1 + ph * .35, y * 1.1) * .62 + noise(x * 2.3 - ph * .2, y * 2.3 + 9) * .28 + noise(x * 5, y * 5 + ph * .1) * .1;

  function size() {
    T.dpr = Math.min(2, devicePixelRatio || 1);
    T.w = cv.width = innerWidth * T.dpr; T.h = cv.height = innerHeight * T.dpr;
    paint();
  }
  function paint() {
    const W = T.w, H = T.h, cols = 96, rows = Math.max(40, Math.round(cols * H / W)), sx = W / cols, sy = H / rows;
    const f = [];
    for (let j = 0; j <= rows; j++) { const r = []; for (let i = 0; i <= cols; i++) r.push(height(i / cols * 3.2, j / rows * 3.2 * H / W, T.phase)); f.push(r); }
    cx.clearRect(0, 0, W, H);
    cx.lineWidth = 1 * T.dpr;
    const levels = 13;
    for (let l = 1; l < levels; l++) {
      const iso = .18 + l * (.62 / levels);
      const a = .05 + (l / levels) * .06 + T.energy * .06;
      cx.strokeStyle = l % 4 === 0 ? `rgba(242,179,61,${a * .9})` : `rgba(150,140,255,${a})`;
      cx.beginPath();
      for (let j = 0; j < rows; j++) for (let i = 0; i < cols; i++) {
        const a0 = f[j][i], a1 = f[j][i + 1], a2 = f[j + 1][i + 1], a3 = f[j + 1][i];
        const c = (a0 > iso) | ((a1 > iso) << 1) | ((a2 > iso) << 2) | ((a3 > iso) << 3);
        if (c === 0 || c === 15) continue;
        const x = i * sx, y = j * sy, lerp = (p, q) => (iso - p) / (q - p);
        const e = [[x + sx * lerp(a0, a1), y], [x + sx, y + sy * lerp(a1, a2)], [x + sx * lerp(a3, a2), y + sy], [x, y + sy * lerp(a0, a3)]];
        const seg = { 1: [3, 0], 2: [0, 1], 3: [3, 1], 4: [1, 2], 5: [3, 2, 0, 1], 6: [0, 2], 7: [3, 2], 8: [2, 3], 9: [0, 2], 10: [0, 3, 1, 2], 11: [1, 2], 12: [1, 3], 13: [0, 1], 14: [0, 3] }[c];
        for (let k = 0; k < seg.length; k += 2) { cx.moveTo(...e[seg[k]]); cx.lineTo(...e[seg[k + 1]]); }
      }
      cx.stroke();
    }
  }
  function loop(now) {
    T.raf = 0;
    if (document.hidden || calm.matches || T.energy <= 0.01) return;
    if (now - T.last > 80) { T.phase += .012 * T.energy; T.last = now; paint(); }
    T.raf = requestAnimationFrame(loop);
  }
  window.TOPO = {
    set energy(v) { T.energy = Math.max(0, Math.min(1, v)); if (!T.raf && T.energy > 0.01) T.raf = requestAnimationFrame(loop); if (T.energy <= .01) paint(); },
    get energy() { return T.energy; },
  };
  addEventListener("resize", () => { clearTimeout(T.rz); T.rz = setTimeout(size, 200); });
  document.addEventListener("visibilitychange", () => { if (!document.hidden && T.energy > .01 && !T.raf) T.raf = requestAnimationFrame(loop); });
  size();
})();
