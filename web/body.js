// Plumbline hero: a lifter made of particles, doing Romanian deadlift reps against a plumb line.
// The cursor stirs the particles; they spring back onto the body. Live angle tags ride the joints.
(() => {
  const canvas = document.getElementById("bg");
  const ctx = canvas.getContext("2d");
  const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const readouts = document.getElementById("readouts");
  const tags = { hip: document.getElementById("ro-hip"), knee: document.getElementById("ro-knee"), torso: document.getElementById("ro-torso") };

  // Side-view poses, ankle at origin, y up, ~1 unit tall. Facing right.
  const STAND = { ankle: [0, 0], heel: [-0.05, 0], toe: [0.13, 0], knee: [0.015, 0.27], hip: [0, 0.53],
    shoulder: [0.02, 0.84], neck: [0.035, 0.9], head: [0.05, 0.97], wrist: [0.03, 0.5] };
  const HINGE = { ankle: [0, 0], heel: [-0.05, 0], toe: [0.13, 0], knee: [0.05, 0.26], hip: [-0.17, 0.47],
    shoulder: [0.17, 0.66], neck: [0.23, 0.69], head: [0.29, 0.715], wrist: [0.16, 0.3] };

  // Body parts: [from, to, thickness, share of particles, colour group]. Disks have to === null.
  const PARTS = [
    ["hip", "shoulder", 0.042, 0.29, 0], ["hip", "knee", 0.032, 0.19, 0], ["knee", "ankle", 0.022, 0.12, 0],
    ["shoulder", "wrist", 0.015, 0.09, 0], ["shoulder", "neck", 0.014, 0.03, 1], ["heel", "toe", 0.01, 0.035, 0],
    ["head", null, 0.05, 0.12, 0], ["wrist", null, 0.026, 0.035, 2],
  ];

  let W = 0, H = 0, DPR = 1, N = 0, S = 1, ox = 0, oy = 0, mobile = false, hidden = false;
  let px, py, vx, vy, part, tt, off, grp;           // particle buffers
  const buckets = [];                                 // particle indices by colour
  const mouse = { x: -1e4, y: -1e4, vx: 0, vy: 0, last: 0 };
  let paused = false;

  function gauss() { return (Math.random() + Math.random() + Math.random() - 1.5) / 1.5; }

  function layout() {
    DPR = Math.min(devicePixelRatio || 1, 2);
    W = innerWidth; H = innerHeight;
    canvas.width = W * DPR; canvas.height = H * DPR;
    mobile = W <= 760;
    S = mobile ? Math.min(H * 0.36, W * 0.7) : Math.min(H * 0.62, W * 0.42);
    hidden = false;
    if (mobile) {
      ox = W * 0.46; oy = H * 0.4;
      // Fill the space between the header and the analyze panel, which sits at the bottom.
      const about = document.getElementById("about");
      const top = 96, bottom = (about ? about.getBoundingClientRect().top : H) - 32;
      const room = bottom - top;
      if (room > 160) {
        S = Math.min(room / 1.05, W * 0.7);
        oy = top + (room + S * 1.02) / 2;   // figure is ~1.02 S tall, ankle at oy
      }
    } else {
      const left = 344, right = W - (W <= 1100 ? 344 : 470), gap = right - left;
      // The figure is ~0.55 S wide mid-hinge; keep it inside the gap between the two columns,
      // and leave it out when the gap is too narrow to hold it.
      S = Math.min(S, (gap - 40) / 0.55);
      hidden = gap < 260;
      ox = (left + right) / 2 - 0.04 * S; oy = H * 0.5 + S * 0.42;
    }
  }

  function seed() {
    N = mobile ? 3200 : 9000;
    px = new Float32Array(N); py = new Float32Array(N); vx = new Float32Array(N); vy = new Float32Array(N);
    part = new Int8Array(N); tt = new Float32Array(N); off = new Float32Array(N); grp = new Uint8Array(N);
    buckets.length = 0; for (let b = 0; b < 5; b++) buckets.push([]);
    const shares = PARTS.map((p) => p[3]); const total = shares.reduce((a, b) => a + b, 0);
    let i = 0;
    PARTS.forEach((p, k) => {
      const n = k === PARTS.length - 1 ? N - i : Math.round((p[3] / total) * N);
      for (let j = 0; j < n && i < N; j++, i++) {
        part[i] = k;
        if (p[1] === null) { tt[i] = Math.random() * Math.PI * 2; off[i] = Math.sqrt(Math.random()) * p[2]; }
        else { tt[i] = Math.random(); off[i] = gauss() * p[2]; }
        px[i] = Math.random() * W; py[i] = Math.random() * H;          // forms from scattered dust
        const r = Math.random();
        // colour bucket: 0 dark, 1 mid, 2 light, 3 chalk sparkle, 4 fault (neck)
        const b = p[4] === 1 ? 4 : r < 0.025 ? 3 : r < 0.4 ? 0 : r < 0.8 ? 1 : 2;
        grp[i] = b; buckets[b].push(i);
      }
    });
  }

  function pose(p) {
    const out = {};
    for (const k in STAND) out[k] = [STAND[k][0] + (HINGE[k][0] - STAND[k][0]) * p, STAND[k][1] + (HINGE[k][1] - STAND[k][1]) * p];
    return out;
  }
  const toScreen = (q) => [ox + q[0] * S, oy - q[1] * S];
  function angle(a, b, c) {
    const v1 = [a[0] - b[0], a[1] - b[1]], v2 = [c[0] - b[0], c[1] - b[1]];
    const d = (v1[0] * v2[0] + v1[1] * v2[1]) / (Math.hypot(...v1) * Math.hypot(...v2));
    return Math.acos(Math.max(-1, Math.min(1, d))) * 180 / Math.PI;
  }

  function addPointer(x, y) {
    const now = performance.now();
    if (now - mouse.last < 80) { mouse.vx = mouse.vx * 0.5 + (x - mouse.x) * 0.5; mouse.vy = mouse.vy * 0.5 + (y - mouse.y) * 0.5; }
    else { mouse.vx = 0; mouse.vy = 0; }
    mouse.x = x; mouse.y = y; mouse.last = now;
  }
  addEventListener("pointermove", (e) => addPointer(e.clientX, e.clientY), { passive: true });
  addEventListener("touchmove", (e) => { const t = e.touches[0]; if (t) addPointer(t.clientX, t.clientY); }, { passive: true });
  addEventListener("resize", () => { layout(); });
  const aboutEl = document.getElementById("about");
  if (aboutEl && window.ResizeObserver) new ResizeObserver(() => { if (mobile) layout(); }).observe(aboutEl);

  const COLORS = ["rgba(120,120,124,0.55)", "rgba(185,185,188,0.6)", "rgba(240,240,240,0.75)", "rgba(233,213,138,0.95)", ""];
  let t0 = performance.now();

  function frame(now) {
    requestAnimationFrame(frame);
    if (paused) return;
    readouts.style.display = hidden ? "none" : "";
    if (hidden) { ctx.setTransform(DPR, 0, 0, DPR, 0, 0); ctx.fillStyle = "#000"; ctx.fillRect(0, 0, W, H); return; }
    const t = (now - t0) / 1000;
    // one rep every 5 s: stand, lower, pause at the bottom, rise
    const c = reduce ? 1 : 0.5 - 0.5 * Math.cos((t / 5) * Math.PI * 2);
    const p = c * c * (3 - 2 * c);
    const Q = pose(p);
    const SQ = {}; for (const k in Q) SQ[k] = toScreen(Q[k]);

    // mouse decays when it stops
    if (now - mouse.last > 60) { mouse.vx *= 0.85; mouse.vy *= 0.85; }
    const R = mobile ? 70 : 110, R2 = R * R;

    for (let i = 0; i < N; i++) {
      const P = PARTS[part[i]];
      let hx, hy;
      const a = SQ[P[0]];
      if (P[1] === null) { hx = a[0] + Math.cos(tt[i]) * off[i] * S; hy = a[1] + Math.sin(tt[i]) * off[i] * S; }
      else {
        const b = SQ[P[1]], dx = b[0] - a[0], dy = b[1] - a[1], len = Math.hypot(dx, dy) || 1;
        hx = a[0] + dx * tt[i] - (dy / len) * off[i] * S; hy = a[1] + dy * tt[i] + (dx / len) * off[i] * S;
      }
      // a slow shimmer so the body breathes
      hx += Math.sin(t * 1.3 + i * 0.37) * 0.8; hy += Math.cos(t * 1.1 + i * 0.53) * 0.8;
      vx[i] += (hx - px[i]) * 0.045; vy[i] += (hy - py[i]) * 0.045;
      const mx = px[i] - mouse.x, my = py[i] - mouse.y, d2 = mx * mx + my * my;
      if (d2 < R2) {
        const d = Math.sqrt(d2) || 1, f = 1 - d / R;
        vx[i] += mouse.vx * f * 0.32 + (mx / d) * f * 1.2 - (my / d) * f * 0.8;   // drag, push and swirl
        vy[i] += mouse.vy * f * 0.32 + (my / d) * f * 1.2 + (mx / d) * f * 0.8;
      }
      vx[i] *= 0.8; vy[i] *= 0.8;
      px[i] += vx[i]; py[i] += vy[i];
    }

    ctx.setTransform(DPR, 0, 0, DPR, 0, 0);
    ctx.globalCompositeOperation = "source-over";
    ctx.fillStyle = "#000"; ctx.fillRect(0, 0, W, H);

    // the plumb line: true vertical through the ankle, with its bob
    const ax = SQ.ankle[0];
    ctx.strokeStyle = "rgba(233,213,138,0.16)"; ctx.lineWidth = 1; ctx.setLineDash([2, 5]);
    ctx.beginPath(); ctx.moveTo(ax + 0.5, 0); ctx.lineTo(ax + 0.5, SQ.ankle[1] - 6); ctx.stroke(); ctx.setLineDash([]);
    ctx.strokeStyle = "rgba(255,255,255,0.08)";
    ctx.beginPath(); ctx.moveTo(ax - S * 0.45, SQ.ankle[1] + 4); ctx.lineTo(ax + S * 0.55, SQ.ankle[1] + 4); ctx.stroke();

    ctx.globalCompositeOperation = "lighter";
    const sz = mobile ? 1.5 : 1.3;
    for (let b = 0; b < 5; b++) {
      ctx.fillStyle = b === 4 ? `rgba(229,72,77,${0.35 + 0.6 * p})` : COLORS[b];
      const list = buckets[b], s = b === 3 ? sz * 1.5 : sz;
      for (let j = 0; j < list.length; j++) { const i = list[j]; ctx.fillRect(px[i], py[i], s, s); }
    }

    // faint skeleton on top: the measured lines, like the real overlay
    ctx.globalCompositeOperation = "source-over";
    const BONES = [["hip", "shoulder", 0], ["hip", "knee", 0], ["knee", "ankle", 0], ["shoulder", "wrist", 2], ["shoulder", "neck", 1]];
    ctx.lineWidth = 1.5; ctx.lineCap = "round";
    for (const [a, b, kind] of BONES) {
      ctx.strokeStyle = kind === 1 ? `rgba(229,72,77,${0.3 + 0.6 * p})` : kind === 2 ? "rgba(255,255,255,0.18)" : "rgba(76,195,138,0.7)";
      ctx.beginPath(); ctx.moveTo(SQ[a][0], SQ[a][1]); ctx.lineTo(SQ[b][0], SQ[b][1]); ctx.stroke();
    }
    ctx.fillStyle = "#f2f2f2";
    for (const k of ["ankle", "knee", "hip", "shoulder", "neck"]) { ctx.beginPath(); ctx.arc(SQ[k][0], SQ[k][1], 2.5, 0, 7); ctx.fill(); }

    // live readouts
    const hip = angle(Q.shoulder, Q.hip, Q.knee), knee = angle(Q.hip, Q.knee, Q.ankle);
    const torso = Math.atan2(Q.shoulder[0] - Q.hip[0], Q.shoulder[1] - Q.hip[1]) * 180 / Math.PI;
    const T = window.I18N ? window.I18N.t : (k) => k;
    place(tags.hip, SQ.hip, -1, `${T("tag.hip")} ${Math.round(hip)}°`);
    place(tags.knee, SQ.knee, 1, `${T("tag.knee")} ${Math.round(knee)}°`);
    const tor = `${T("tag.torso")} ${Math.round(Math.abs(torso))}°`;
    place(tags.torso, [SQ.head[0] + 0.06 * S, SQ.head[1] - 0.06 * S], 1, mobile ? tor : `${tor} ${T("tag.from_plumb")}`);
  }

  function place(el, at, side, text) {
    if (el.textContent !== text) el.textContent = text;
    const w = el.offsetWidth;
    const about = document.getElementById("about");
    const limit = mobile || !about ? W - 8 : about.getBoundingClientRect().left - 12;
    let x = side > 0 ? at[0] + 22 : at[0] - 22 - w;
    if (x + w > limit) { x = at[0] - 22 - w; side = -1; }          // flip away from the right column
    const floor = mobile ? 8 : 352;                                 // stay right of the recent-sets column
    if (x < floor && side < 0) { x = at[0] + 22; side = 1; }        // flip back to the right if the left is taken
    x = Math.max(floor, Math.min(W - w - 8, x));
    el.style.transform = `translate(${Math.round(x)}px, ${Math.round(at[1] - 10)}px)`;
    el.classList.toggle("left", side < 0);
  }

  layout(); seed();
  requestAnimationFrame(frame);
  window.plumbBody = { pause(v) { paused = !!v; document.getElementById("readouts").style.opacity = v ? 0 : 1; } };
})();
