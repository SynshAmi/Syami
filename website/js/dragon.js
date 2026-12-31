/* Syami the dragon, on one pixel grid.
   The artwork is the app's own start-up dragon (src/syami/interface/mascot/art.txt), cut into parts. Every part is
   transformed inside a low-resolution canvas and only the finished frame is enlarged, so pixels stay square and even
   whatever the pose. Usage: const d = SyamiDragon(button, {state}); d.set('sleep'); d.react('happy'); d.prop('lens').
   It can be picked up and carried; let go anywhere, it flies back to its place, as in the app. */
(() => {
  const W = 268, H = 236, OX = 32, OY = 30;              // frame size and where the 203x200 artwork sits in it
  const PARTS = ['tail', 'lw', 'rw', 'body', 'head', 'flame', 'sparks', 'closed', 'happy', 'half'];
  const sheet = new Image();
  const ready = new Promise(done => { sheet.onload = done; sheet.onerror = done; });
  sheet.src = 'assets/dragon.png';
  const calm = matchMedia('(prefers-reduced-motion: reduce)');

  // Pose targets. Angles in degrees, offsets in artwork pixels. The frame eases towards them.
  const REST = { head: 0, hx: 0, hy: 0, wing: 0, wingScale: 1, tail: 0, y: 0, squash: 0, flame: 1, flap: 0, eyes: 'open', shadow: 1 };
  const POSES = {
    idle: {},
    sleep: { head: 5, hy: 8, wing: -20, wingScale: .82, flame: 0, eyes: 'closed', squash: 3 },
    curious: { head: -8, hy: -2, wing: 6 },
    look: { head: 6, hx: -2, hy: 3 },
    happy: { hy: -2, wing: 18, eyes: 'happy', hop: 1, sparks: 1, flame: 1.25 },
    proud: { head: -3, hy: -4, wing: 24, wingScale: 1.12, flame: 1.5, eyes: 'happy' },
    annoyed: { eyes: 'half', shake: 1, flame: .7 },
    held: { head: -6, hy: 2, wing: 14, flame: 1.1, flap: .3, shadow: 0 },
    fly: { wing: 0, wingScale: 1.42, flap: 1, shadow: 0, y: -8, flame: 1.15 },
  };
  const LABELS = { sleep: 'Syami the dragon, asleep. Wake it.', annoyed: 'Syami the dragon, mildly annoyed' };

  // Small hand-drawn props, one character per pixel.
  const INK = { k: '#1B0B2E', g: '#FFB143', y: '#FFE9BF', o: '#C97F1B', w: '#F4F0FD', l: '#C9B5F5', p: '#6B46C1', m: '#9673E0' };
  const PROPS = {
    lens: [104, 130, ['......kkkkkk......', '....kkyggggkk.....', '...kgg....ggok....', '..kgl.......gok...', '..kg.ww......ok...', '.kg.ww........gk..', '.kg.w.........gk..', '.kg...........gk..', '.kg...........gk..', '.kg...........gk..', '..kg.........gok..', '..kgo.......gok...', '...kgoo...ggook...', '....kkoggggokkmk..', '......kkkkkk.kmmk.', '..............kmpk', '...............kpk', '................k.']],
    folder: [112, 142, ['.kkkkkkkk...............', 'kyyyyyyyyk..............', 'kgggggggggkkkkkkkkkkkk..', 'kgwwwwwwwwwwwwwwwwwggk..', 'kgwllllllllwwwwwwwwggk..', 'kyyyyyyyyyyyyyyyyyyyyyk.', 'kggggggggggggggggggggok.', 'kggggggggggggggggggggok.', 'kggggggggggggggggggggok.', 'kggggggggggggggggggggok.', 'kggggggggggggggggggggok.', 'kggggggggggggggggggggok.', 'kooooooooooooooooooooook', '.kkkkkkkkkkkkkkkkkkkkkk.']],
    page: [118, 138, ['kkkkkkkkkkk....', 'kwwwwwwwwwlk...', 'kwwwwwwwwwllk..', 'kwwppppwwwlllk.', 'kwwwwwwwwwwwwk.', 'kwwpppppppppwk.', 'kwwwwwwwwwwwwk.', 'kwwppppppppwwk.', 'kwwwwwwwwwwwwk.', 'kwwpppppppppwk.', 'kwwwwwwwwwwwwk.', 'kwwpppppwwwwwk.', 'kwwwwwwwwwwwwk.', 'kllllllllllllk.', '.kkkkkkkkkkkk..']],
  };

  const instances = new Set();
  let pointer = null;
  addEventListener('pointermove', e => { if (e.pointerType !== 'touch') pointer = { x: e.clientX, y: e.clientY }; }, { passive: true });

  window.SyamiDragon = function (el, { state = 'idle', onclick, interactive = true, bubble, oncarry, edge } = {}) {
    const cv = document.createElement('canvas');
    cv.width = W; cv.height = H; cv.setAttribute('aria-hidden', 'true');
    el.classList.add('dragon'); el.replaceChildren(cv);
    const ctx = cv.getContext('2d');
    let base = state, now = state, timer = 0, pokes = [], since = 0, blinkAt = 2500, held = null, seen = true, tilt = 0, air = null, lean = 0;
    const p = { ...REST, ...POSES[state] };              // the pose as currently drawn
    const seed = Math.random() * 9;

    function fit() {                                      // whole device pixels per artwork pixel, so no pixel is wider than its neighbour
      const want = parseFloat(getComputedStyle(el).getPropertyValue('--s')) || 1, dpr = devicePixelRatio || 1;
      const n = Math.floor(want * dpr + .35), s = n < 1 ? want : n / dpr;
      cv.style.imageRendering = n < 1 ? 'auto' : '';      // too small for whole pixels: let the browser smooth it
      el.style.width = cv.style.width = W * s + 'px'; el.style.height = cv.style.height = H * s + 'px';
      api.scale = s;
    }
    function part(name, px, py, rot = 0, sx = 1, sy = sx, dx = 0, dy = 0) {
      const i = PARTS.indexOf(name);
      ctx.save(); ctx.translate(px + dx, py + dy); ctx.rotate(rot * Math.PI / 180); ctx.scale(sx, sy); ctx.translate(-px, -py);
      ctx.drawImage(sheet, i % 5 * 203, (i / 5 | 0) * 200, 203, 200, 0, 0, 203, 200); ctx.restore();
    }
    function drawProp(name, bob) {
      const [x, y, rows] = PROPS[name], k = 2;
      rows.forEach((row, j) => [...row].forEach((c, i) => { if (c !== '.') { ctx.fillStyle = INK[c]; ctx.fillRect(x + i * k, y + j * k + bob, k, k); } }));
    }
    function frame(t) {
      if (!sheet.naturalWidth) return;
      if (air) { tilt += (lean - tilt) * .25; lean *= .8; }
      const target = { ...REST, ...POSES[now] }, s = t / 1000 + seed, still = calm.matches, ease = still ? 1 : .2;
      for (const k of ['head', 'hx', 'hy', 'wing', 'wingScale', 'tail', 'y', 'squash', 'flame', 'flap', 'shadow']) p[k] += (target[k] - p[k]) * ease;
      const asleep = now === 'sleep', age = t - since;
      const breath = still ? 0 : Math.sin(s * (asleep ? 1.3 : 2)) * (asleep ? 1.6 : 1);
      const hop = target.hop && !still && age < 760 ? -Math.abs(Math.sin(age / 380 * Math.PI)) * 13 : 0;
      const shake = target.shake && !still && age < 520 ? Math.round(Math.sin(age / 26)) * 2 : 0;
      const beat = still ? 0 : Math.sin(t / 62), flap = p.flap * beat * 34;
      let gx = 0, gy = 0;                                 // where it looks: towards the pointer
      if (pointer && !asleep && now !== 'fly' && !still) {
        const r = cv.getBoundingClientRect(), dx = pointer.x - (r.left + r.width * .47), dy = pointer.y - (r.top + r.height * .4), d = Math.hypot(dx, dy) || 1;
        const reach = Math.min(1, d / 160); gx = dx / d * reach; gy = dy / d * reach;
      }
      ctx.setTransform(1, 0, 0, 1, 0, 0); ctx.clearRect(0, 0, W, H); ctx.imageSmoothingEnabled = false;
      if (p.shadow > .1 && edge) {                     // on the edge of a picture: a thin soft shadow right under its feet
        const rx = 74 * p.shadow + hop * 1.5; ctx.save(); ctx.translate(OX + 106, OY + 193); ctx.scale(1, .055);
        const dark = ctx.createRadialGradient(0, 0, 0, 0, 0, rx); dark.addColorStop(0, 'rgba(5,3,10,.85)'); dark.addColorStop(.55, 'rgba(5,3,10,.5)'); dark.addColorStop(1, 'rgba(5,3,10,0)');
        ctx.fillStyle = dark; ctx.fillRect(-rx, -rx, rx * 2, rx * 2); ctx.restore();
      } else if (p.shadow > .1) {                         // a soft-edged contact shadow, dithered on the same grid
        ctx.globalAlpha = .6; ctx.fillStyle = '#07040E'; const ry = 7, rx = 78 * p.shadow + hop * 1.5;
        for (let y = -ry; y <= ry; y++) for (let x = -rx | 0; x <= rx; x++) { const q = (x * x) / (rx * rx) + (y * y) / (ry * ry); if (q < .72 || (q < 1 && (x + y & 1))) ctx.fillRect(OX + 108 + x, OY + 190 + y, 1, 1); }
        ctx.globalAlpha = 1;
      }
      ctx.translate(OX + shake, OY + Math.round(p.y + hop + (p.flap > .4 ? -beat * 5 : 0)));
      if (tilt) { ctx.translate(101, 120); ctx.rotate(tilt); ctx.translate(-101, -120); }
      if (p.squash > .5) { ctx.translate(0, 193); ctx.scale(1, 1 - p.squash / 100); ctx.translate(0, -193); }
      part('tail', 64, 170, p.tail + (still ? 0 : Math.sin(s * 1.7) * (asleep ? 1.5 : 5)) + p.flap * 12);
      const wob = still ? 0 : Math.sin(s * 2) * 3, ws = p.wingScale, wy = ws * (1 - .28 * p.flap * Math.abs(beat));
      part('lw', 78, 126, p.wing + wob + flap, ws, wy); part('rw', 150, 122, -(p.wing + wob + flap), ws, wy);
      part('body', 104, 193, 0, 1, 1 + breath * .006);
      ctx.save();
      const hx = Math.round(p.hx + gx * 2), hy = Math.round(p.hy + gy * 1.6 - breath * .8);
      ctx.translate(108 + hx, 108 + hy); ctx.rotate((p.head + gx * 1.5) * Math.PI / 180); ctx.translate(-108, -108);
      part('head', 0, 0);
      let eyes = target.eyes;
      if (eyes === 'open' && !still) { if (age > blinkAt) { eyes = 'closed'; if (age > blinkAt + 130) blinkAt = age + 2400 + Math.random() * 3600; } }
      if (eyes !== 'open') part(eyes, 0, 0);
      else if (gx || gy) {                                // move the glint inside each pupil
        for (const [cx, cy, r] of [[102, 64, 4], [141, 64, 3]]) {
          ctx.fillStyle = '#09050C'; ctx.fillRect(cx - r, cy - r + (r === 3 ? 1 : 0), r * 2 + 1, r * 2);
          const x = cx + Math.round(gx * 5), y = cy + 2 + Math.round(gy * 6); ctx.fillStyle = '#FEED79';
          ctx.fillRect(x - r + 1, y - r + 2, r * 2 - 2, r * 2 - 4); ctx.fillRect(x - r + 2, y - r + 1, r * 2 - 4, r * 2 - 2);
        }
      }
      ctx.restore();
      if (p.flame > .06) { const f = still ? 1 : [1, 1.08, 1.16, 1.05][(t / 110 | 0) % 4]; part('flame', 132, 140, still ? 0 : Math.sin(s * 9) * 3, p.flame, p.flame * f, hx, hy); }
      if (target.sparks && age < 900) part('sparks', 0, 0, 0, 1, 1, 0, -2);
      if (held && !asleep) drawProp(held, still ? 0 : Math.round(Math.sin(s * 2.4) * 1.5));
      if (asleep) {                                       // drifting z's, on the grid
        ctx.fillStyle = '#C9B5F5';
        for (let i = 0; i < 3; i++) { const q = still ? .2 + i * .3 : ((t / 3200 + i / 3) % 1), k = 2 + (q * 2 | 0), x = 164 + q * 26 | 0, y = 34 - q * 46 | 0; if (q > .92) continue; ctx.globalAlpha = Math.min(1, 1.5 - q * 1.4); ctx.fillRect(x, y, 5 * k, k); ctx.fillRect(x + 3 * k, y + k, k, k); ctx.fillRect(x + 2 * k, y + 2 * k, k, k); ctx.fillRect(x + k, y + 3 * k, k, k); ctx.fillRect(x, y + 4 * k, 5 * k, k); }
        ctx.globalAlpha = 1;
      }
    }
    const show = name => {
      if (name !== now) since = performance.now();
      now = name; blinkAt = 2000 + Math.random() * 2500; el.dataset.state = name;
      if (interactive) el.setAttribute('aria-label', LABELS[name] || 'Syami the dragon');
      if (calm.matches) ready.then(() => frame(performance.now()));
    };
    const api = {
      el, frame, scale: 1,
      get state() { return base; }, get visible() { return seen || !!air; },
      set(name) { clearTimeout(timer); base = name; if (!air) show(name); },
      react(name, ms = 1100) { if (air) return; clearTimeout(timer); now = ''; show(name); timer = setTimeout(() => show(base), ms); },
      prop(name) { held = name in PROPS ? name : null; if (calm.matches) ready.then(() => frame(performance.now())); },
      tilt(rad) { tilt = rad; },
    };

    // Carried by the pointer. The drawing leaves the button for a layer above the page, so no section cuts it off and
    // nothing around it moves; the words beside it wait until it has landed.
    let grip = null, carried = false, at = null;
    const place = (x, y) => { at = { x, y }; air.style.transform = `translate(${Math.round(x)}px,${Math.round(y)}px)`; };
    const words = () => bubble || el.parentNode.querySelector('.bubble');
    function lift() {
      clearTimeout(timer); air = document.createElement('div'); air.className = 'dragon aloft'; air.append(cv); document.body.append(air);
      el.classList.add('loose'); show('held'); const w = words(); if (w) w.classList.add('hush'); if (oncarry) oncarry(true);
    }
    function land() {
      el.append(cv); air.remove(); air = null; tilt = lean = 0; el.classList.remove('loose'); show(base); if (base === 'idle') api.react('happy', 800);
      const w = words(); if (w) { w.classList.remove('hush', 'pop'); void w.offsetWidth; w.classList.add('pop'); } if (oncarry) oncarry(false);
    }
    function release() {
      const flew = grip && grip.moved; grip = null; if (!flew) return;
      carried = true; setTimeout(() => { carried = false; });                // the click that ends a flight is not a poke
      if (calm.matches) return land();
      const { x, y } = at, seat = el.getBoundingClientRect(), far = Math.hypot(seat.left - x, seat.top - y), ms = Math.min(900, 320 + far * .7), start = performance.now();
      show('fly');
      (function step(t) {
        const k = Math.min(1, Math.max(0, (t - start) / ms)), e = k < .5 ? 2 * k * k : 1 - (2 - 2 * k) ** 2 / 2, r = el.getBoundingClientRect();
        if (k === 1) return land();
        const nx = x + (r.left - x) * e; lean = Math.max(-.3, Math.min(.3, (nx - at.x) * .015));
        place(nx, y + (r.top - y) * e - Math.sin(k * Math.PI) * Math.min(60, far * .2)); requestAnimationFrame(step);
      })(start);
    }
    if (interactive) {
      el.addEventListener('pointerdown', e => {
        if (e.button || !e.isPrimary || air || document.documentElement.classList.contains('intro')) return;
        const r = el.getBoundingClientRect(); grip = { x: e.clientX, y: e.clientY, dx: e.clientX - r.left, dy: e.clientY - r.top, t: e.timeStamp, last: e.clientX };
        el.setPointerCapture(e.pointerId);                                   // heard outside the window too
      });
      el.addEventListener('pointermove', e => {
        if (!grip || !e.isPrimary) return; const x = e.clientX - grip.x, y = e.clientY - grip.y;
        if (!grip.moved) {
          if (Math.hypot(x, y) < 5) return;
          if (e.pointerType === 'touch' && e.timeStamp - grip.t < 150 && Math.abs(y) > Math.abs(x)) { grip = null; return; }   // a quick swipe up or down scrolls the page
          grip.moved = true; lift();
        }
        lean = Math.max(-.35, Math.min(.35, lean + (e.clientX - grip.last) * .012)); grip.last = e.clientX;
        place(Math.max(0, Math.min(innerWidth, e.clientX)) - grip.dx, Math.max(0, Math.min(innerHeight, e.clientY)) - grip.dy);
      });
      el.addEventListener('touchmove', e => { if (grip && grip.moved && e.cancelable) e.preventDefault(); }, { passive: false });   // the page stays put
      for (const end of ['pointerup', 'pointercancel', 'lostpointercapture']) el.addEventListener(end, release);
      addEventListener('blur', release);
    }
    if (interactive) el.addEventListener('click', () => {
      if (carried || air) return;
      if (onclick && onclick(api) === false) return;
      if (base === 'sleep') { api.set('idle'); api.react('happy', 1000); return; }
      const n = Date.now(); pokes = pokes.filter(q => n - q < 2500).concat(n);
      pokes.length > 3 ? api.react('annoyed', 1500) : api.react('happy', 1000);
    });
    fit(); show(base); addEventListener('resize', fit);
    new IntersectionObserver(e => { seen = e[e.length - 1].isIntersecting; }).observe(el);
    instances.add(api); ready.then(() => frame(performance.now()));
    return api;
  };

  // One clock for every dragon on the page, 30 frames a second, only while visible.
  let last = 0;
  (function tick(t) { requestAnimationFrame(tick); if (calm.matches || t - last < 32 || !sheet.width) return; last = t; for (const d of instances) if (d.visible) d.frame(t); })(0);
})();
