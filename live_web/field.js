// Fond organique : un champ de particules porté par un flux continu. Son énergie suit l'activité des agents
// (window.FIELD.energy : 0 au repos, 1 en pleine analyse) et il « pulse » lors des événements (FIELD.pulse(couleur)).
(() => {
  const cv = document.getElementById("field"), cx = cv.getContext("2d");
  let W, H, P = [];
  const palette = ["45,226,197", "155,123,255", "51,209,255", "224,92,255"];
  const state = { energy: 0.15, target: 0.15, pulses: [] };
  function resize() {
    W = cv.width = innerWidth * devicePixelRatio; H = cv.height = innerHeight * devicePixelRatio;
    const n = Math.min(1400, Math.floor((innerWidth * innerHeight) / 1500));
    P = Array.from({ length: n }, () => spawn());
  }
  function spawn() {
    return { x: Math.random() * W, y: Math.random() * H, life: Math.random() * 400, c: palette[(Math.random() * palette.length) | 0] };
  }
  // champ de direction lisse (somme de sinus : pas de dépendance externe)
  function angle(x, y, t) {
    const s = 0.0011 / devicePixelRatio;
    return Math.sin(x * s + t * 0.00021) * 1.7 + Math.cos(y * s * 1.3 - t * 0.00017) * 1.4 + Math.sin((x + y) * s * 0.6 + t * 0.00011);
  }
  function frame(t) {
    state.energy += (state.target - state.energy) * 0.02;
    cx.fillStyle = `rgba(4,6,12,${0.08 + 0.06 * (1 - state.energy)})`;
    cx.fillRect(0, 0, W, H);
    const speed = (0.6 + state.energy * 2.6) * devicePixelRatio;
    for (const p of P) {
      const a = angle(p.x, p.y, t);
      p.x += Math.cos(a) * speed; p.y += Math.sin(a) * speed; p.life -= 1;
      if (p.x < 0 || p.x > W || p.y < 0 || p.y > H || p.life < 0) Object.assign(p, spawn(), { life: 300 + Math.random() * 300 });
      cx.fillStyle = `rgba(${p.c},${0.18 + state.energy * 0.35})`;
      cx.fillRect(p.x, p.y, 1.4 * devicePixelRatio, 1.4 * devicePixelRatio);
    }
    state.pulses = state.pulses.filter(q => q.r < q.max);
    for (const q of state.pulses) {
      q.r += 9 * devicePixelRatio;
      cx.strokeStyle = `rgba(${q.c},${Math.max(0, 0.45 * (1 - q.r / q.max))})`;
      cx.lineWidth = 2 * devicePixelRatio;
      cx.beginPath(); cx.arc(q.x, q.y, q.r, 0, Math.PI * 2); cx.stroke();
    }
    requestAnimationFrame(frame);
  }
  window.FIELD = {
    set energy(v) { state.target = Math.max(0.08, Math.min(1, v)); },
    pulse(rgb = "45,226,197", x, y) {
      state.pulses.push({ x: (x ?? innerWidth / 2) * devicePixelRatio, y: (y ?? innerHeight / 2) * devicePixelRatio, r: 0,
        max: Math.max(W, H) * 0.7, c: rgb });
    },
  };
  addEventListener("resize", resize); resize(); requestAnimationFrame(frame);
})();
