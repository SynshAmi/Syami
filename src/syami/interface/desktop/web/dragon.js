"use strict";
/* Syami the dragon: the website's own drawing (website/js/dragon.js, assets/dragon.png), quieter. It breathes, blinks,
   looks towards the pointer, keeps its small flame, and repeats what the words beside it say; a click makes it happy or
   wakes it. With `loose` it can be picked up and carried about; let go anywhere, it flies back to its seat. It draws only while the window is seen and in use, and holds still when Windows asks for less movement. */
function SyamiDragon(el, woken, loose) {
  const W = 268, H = 236, OX = 32, OY = 30, PARTS = ["tail", "lw", "rw", "body", "head", "flame", "sparks", "closed", "happy", "half"];
  const REST = { head: 0, hx: 0, hy: 0, wing: 0, wingScale: 1, squash: 0, flame: 1 };
  const POSES = { idle: {}, sleep: { head: 5, hy: 8, wing: -20, wingScale: .82, flame: 0, squash: 3, eyes: "closed" }, curious: { head: -8, hy: -2, wing: 6 },
    look: { head: 6, hx: -2, hy: 3 }, work: { head: -3, hy: -2, wing: 12, flame: 1.5 }, happy: { hy: -2, wing: 18, flame: 1.25, eyes: "happy", hop: 1, sparks: 1 },
    annoyed: { flame: .7, eyes: "half", shake: 1 }, away: {},
    held: { head: -6, hy: 2, wing: 14, flame: 1.1, flap: 9, air: 1 }, fly: { head: 4, hx: 2, wing: 20, wingScale: 1.08, flame: 1.4, flap: 22, air: 1, eyes: "happy" } };
  const canvas = document.createElement("canvas"), g = canvas.getContext("2d"), sheet = new Image(), calm = matchMedia("(prefers-reduced-motion: reduce)");
  let base = "idle", now = "idle", since = 0, blink = 2500, timer = 0, pokes = [], pointer = null, last = 0, pose = { ...REST };
  canvas.width = W; canvas.height = H;
  el.replaceChildren(canvas);
  sheet.onload = () => draw(performance.now());
  sheet.src = "assets/dragon.png";
  function part(name, px, py, turn = 0, sx = 1, sy = sx, dx = 0, dy = 0) {
    const i = PARTS.indexOf(name);
    g.save(); g.translate(px + dx, py + dy); g.rotate(turn * Math.PI / 180); g.scale(sx, sy); g.translate(-px, -py);
    g.drawImage(sheet, i % 5 * 203, Math.floor(i / 5) * 200, 203, 200, 0, 0, 203, 200);
    g.restore();
  }
  function draw(t) {
    if (!sheet.naturalWidth) return;
    const to = { ...REST, ...POSES[now] }, still = calm.matches, s = t / 1000, age = t - since, asleep = now === "sleep";
    for (const k in REST) pose[k] += (to[k] - pose[k]) * (still ? 1 : .3);
    const breath = still ? 0 : Math.sin(s * (asleep ? 1.3 : 2)), hop = to.hop && !still && age < 760 ? -Math.abs(Math.sin(age / 380 * Math.PI)) * 11 : 0;
    let gx = 0, gy = 0;
    if (pointer && !asleep && !still) {
      const r = canvas.getBoundingClientRect(), dx = pointer.x - r.left - r.width * .47, dy = pointer.y - r.top - r.height * .4, d = Math.hypot(dx, dy) || 1, reach = Math.min(1, d / 160);
      gx = dx / d * reach; gy = dy / d * reach;
    }
    g.setTransform(1, 0, 0, 1, 0, 0);
    g.clearRect(0, 0, W, H);
    g.imageSmoothingEnabled = false;
    if (!to.air && !loose) { g.fillStyle = "rgba(0,0,0,.28)"; g.beginPath(); g.ellipse(OX + 108, OY + 190, 78 + hop * 1.5, 7, 0, 0, 7); g.fill(); }
    g.translate(OX + (to.shake && !still && age < 520 ? Math.round(Math.sin(age / 26)) * 2 : 0), OY + Math.round(hop));
    if (pose.squash > .5) { g.translate(0, 193); g.scale(1, 1 - pose.squash / 100); g.translate(0, -193); }
    part("tail", 64, 170, still ? 0 : Math.sin(s * 1.4) * (asleep ? 1 : 3));
    const wing = pose.wing + (still ? 0 : to.flap ? Math.sin(t / 45) * to.flap : Math.sin(s * 1.6) * 2);
    part("lw", 78, 126, wing, pose.wingScale); part("rw", 150, 122, -wing, pose.wingScale);
    part("body", 104, 193, 0, 1, 1 + breath * .006);
    const hx = Math.round(pose.hx + gx * 2), hy = Math.round(pose.hy + gy * 1.6 - breath * .8);
    g.save();
    g.translate(108 + hx, 108 + hy); g.rotate((pose.head + gx * 1.5) * Math.PI / 180); g.translate(-108, -108);
    part("head", 0, 0);
    let eyes = to.eyes;
    if (!eyes && !still && age > blink) { eyes = "closed"; if (age > blink + 130) blink = age + 3000 + Math.random() * 4000; }
    if (eyes) part(eyes, 0, 0);
    else if (gx || gy) for (const [cx, cy, r] of [[102, 64, 4], [141, 64, 3]]) {  // the glint in each eye follows
      const x = cx + Math.round(gx * 5), y = cy + 2 + Math.round(gy * 6);
      g.fillStyle = "#09050C"; g.fillRect(cx - r, cy - r + (r === 3 ? 1 : 0), r * 2 + 1, r * 2);
      g.fillStyle = "#FEED79"; g.fillRect(x - r + 1, y - r + 2, r * 2 - 2, r * 2 - 4); g.fillRect(x - r + 2, y - r + 1, r * 2 - 4, r * 2 - 2);
    }
    g.restore();
    if (pose.flame > .06) part("flame", 132, 140, still ? 0 : Math.sin(s * 5) * 2, pose.flame, pose.flame * (still ? 1 : [1, 1.05, 1.1, 1.04][Math.floor(t / 170) % 4]), hx, hy);
    if (to.sparks && age < 900) part("sparks", 0, 0, 0, 1, 1, 0, -2);
    if (asleep) {  // z z z
      g.fillStyle = "#A78BE8";
      for (let i = 0; i < 3; i++) {
        const q = still ? .2 + i * .3 : (t / 4800 + i / 3) % 1, k = 2 + Math.floor(q * 2), x = Math.floor(164 + q * 26), y = Math.floor(34 - q * 46);
        if (q > .92) continue;
        g.globalAlpha = Math.min(1, 1.5 - q * 1.4);
        for (const [a, b, w] of [[0, 0, 5], [3, 1, 1], [2, 2, 1], [1, 3, 1], [0, 4, 5]]) g.fillRect(x + a * k, y + b * k, w * k, k);
      }
      g.globalAlpha = 1;
    }
  }
  function show(name) {
    if (name !== now) { since = performance.now(); blink = 2500 + Math.random() * 2500; }
    now = el.dataset.state = name;
    if (calm.matches || document.hidden || !document.hasFocus()) for (let i = 0; i < 20; i++) draw(performance.now());  // straight to the pose
  }
  function react(name, ms) { show(name); clearTimeout(timer); timer = setTimeout(() => show(base), ms); }
  // carried by the pointer: it only ever moves by a transform, so its seat stays where it is
  let carry = null, carried = false, flight = 0;
  const at = { x: 0, y: 0 };
  function place(x, y) { at.x = x; at.y = y; el.style.transform = x || y ? `translate(${Math.round(x)}px,${Math.round(y)}px)` : ""; }
  const lifted = up => {
    if (!el.popover || !el.isConnected || el.matches(":popover-open") === up) return;
    if (!up) return el.hidePopover();
    const seat = el.getBoundingClientRect();
    el.style.setProperty("--x", seat.left + "px"); el.style.setProperty("--y", seat.top + "px");
    el.showPopover();
  };
  function home() {
    if (!carry) return;
    const flew = carry.moved;
    carry = null;
    if (!flew) return;
    const x = at.x, y = at.y, far = Math.hypot(x, y), ms = Math.min(900, 320 + far * .7), start = performance.now();
    const seated = () => { cancelAnimationFrame(flight); flight = 0; place(0, 0); lifted(false); el.classList.remove("loose"); show(base); };
    if (calm.matches || !document.hasFocus()) return seated();
    show("fly");
    (function step(t) {
      const k = Math.min(1, Math.max(0, (t - start) / ms)), e = k < .5 ? 2 * k * k : 1 - (2 - 2 * k) ** 2 / 2;
      if (k === 1) { seated(); if (base === "idle") react("happy", 800); return; }
      place(x * (1 - e), y * (1 - e) - Math.sin(k * Math.PI) * Math.min(60, far * .2));
      if (t - last > 30) { last = t; draw(t); }
      flight = requestAnimationFrame(step);
    })(start);
  }
  if (loose) {
    el.classList.add("grab");
    el.addEventListener("pointerdown", e => {
      if (e.button || flight) return;
      e.preventDefault();  // the chat box keeps the keyboard, and no text is selected
      carried = false;
      carry = { x: e.clientX, y: e.clientY, moved: false };
      el.setPointerCapture(e.pointerId);  // heard outside the window too
    });
    el.addEventListener("pointermove", e => {
      if (!carry) return;
      const x = e.clientX - carry.x, y = e.clientY - carry.y;
      if (!carry.moved && Math.hypot(x, y) < 5) return;
      if (!carry.moved) { carry.moved = carried = true; clearTimeout(timer); lifted(true); el.classList.add("loose"); show("held"); }
      const now = el.getBoundingClientRect(), right = now.right - at.x, bottom = now.bottom - at.y;  // of its seat
      place(Math.min(innerWidth - right + 40, Math.max(150 - right, x)), Math.min(innerHeight - bottom, Math.max(110 - bottom, y)));
    });
    for (const end of ["pointerup", "pointercancel", "lostpointercapture"]) el.addEventListener(end, home);
    addEventListener("blur", home);
  }
  el.addEventListener("click", () => {
    if (carried) { carried = false; return; }  // the end of a flight, not a poke
    if (base === "sleep") { base = "idle"; woken(); return react("happy", 1000); }
    if (now !== base || base !== "idle") return;  // it is busy saying something
    const t = Date.now();
    pokes = pokes.filter(p => t - p < 6000).concat(t);
    if (pokes.length > 3) react("annoyed", 1500); else react("happy", 1000);
  });
  addEventListener("pointermove", e => { pointer = { x: e.clientX, y: e.clientY }; }, { passive: true });
  document.addEventListener("pointerleave", () => { pointer = null; });
  (function tick(t) {
    requestAnimationFrame(tick);
    if (calm.matches || t - last < (now === "sleep" ? 160 : 60) || !el.offsetWidth || !document.hasFocus()) return;
    last = t;
    draw(t);
  })(0);
  show(base);
  return { set(name) { clearTimeout(timer); base = name; if (!el.classList.contains("loose")) show(name); }, get state() { return now; } };
}
