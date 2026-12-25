"use strict";
/* The den behind the dragon on Syami's home: the website's own painting (website/js/den.js). A cave with a moonlit mouth
   and a hoard of folders and pages, painted once into shade buffers; light is one number (0: moonlight only, 1: Syami's
   flame). It flickers only while the window is seen and in use. */
(() => {
  const hex = h => [1, 3, 5].map(i => parseInt(h.slice(i, i + 2), 16));
  const RAMP = [
    ['#08050F', '#0E0A1B', '#171029', '#20153D', '#2B1C52', '#3B2870', '#4C3390', '#6B46C1'],   // rock
    ['#120A14', '#2A1822', '#4F2F1F', '#7F4E1C', '#C07A1C', '#F0A038', '#FFB95A', '#FFE0A6'],   // folders
    ['#130D24', '#241A42', '#3B2D66', '#5D4A94', '#8E78C6', '#BBA8EC', '#DDD1F9', '#FBF8FF'],   // pages
    ['#120C26', '#1D1440', '#2A1D5C', '#3A2A7C', '#4C3390', '#6B46C1', '#C9B5F5', '#F1EAFF'],   // sky (never relit)
  ].map(r => r.map(hex));
  const BAYER = [0, 8, 2, 10, 12, 4, 14, 6, 3, 11, 1, 9, 15, 7, 13, 5].map(v => v / 16 - .47);
  const calm = matchMedia('(prefers-reduced-motion: reduce)');

  window.SyamiDen = function (back, front, seat) {
    let W, H, px, mat, sh, q, fmat, fsh, fq, bi, fi, lit = 0, flick = 0, raf = 0, seen = true, size = '';
    const hero = back.parentElement, bc = back.getContext('2d'), fc = front.getContext('2d');
    const random = s => () => { s = s + 0x6D2B79F5 | 0; let t = Math.imul(s ^ s >>> 15, 1 | s); t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; };

    function build() {
      const at = seat(); px = at.scale;                   // the same pixel size as the dragon
      const cw = hero.clientWidth, ch = hero.clientHeight; if (!cw || !ch) return;
      const now = [cw, ch, at.x, at.y, px].join(); if (now === size) return; size = now;  // back from a tab: already painted
      W = back.width = front.width = Math.ceil(cw / px); H = back.height = front.height = Math.ceil(ch / px);
      for (const c of [back, front]) c.style.setProperty('--w', W * px + 'px'), c.style.setProperty('--h', H * px + 'px');
      const sx = at.x / px | 0, sy = at.y / px | 0, r = random(11), n = W * H;
      mat = new Uint8Array(n); sh = new Float32Array(n); q = new Float32Array(n);
      fmat = new Uint8Array(n).fill(255); fsh = new Float32Array(n); fq = new Float32Array(n);
      const reach = Math.min(Math.max(W * .62, 210), 430), glow = (x, y) => Math.max(0, 1 - Math.hypot(x - sx - 16, (y - sy + 62) * 1.15) / reach);

      // value noise, stretched sideways into strata
      const G = 64, lat = Array.from({ length: G * G }, r), sm = t => t * t * (3 - 2 * t);
      const noise = (x, y) => { const xi = Math.floor(x), yi = Math.floor(y), a = sm(x - xi), b = sm(y - yi), v = (i, j) => lat[((yi + j) & 63) * G + ((xi + i) & 63)]; return (v(0, 0) * (1 - a) + v(1, 0) * a) * (1 - b) + (v(0, 1) * (1 - a) + v(1, 1) * a) * b; };

      // the cave mouth behind the dragon
      const mx = sx + 6, my = Math.max(sy - 118, H * .3), R = Math.min(W * .3, 138, H * .42), moon = [mx + R * .56, my - R * .52, Math.max(11, R * .16)];
      const stars = new Set(); for (let i = 0; i < 46; i++) stars.add((mx - R + r() * 2 * R | 0) + ',' + (my - R + r() * 1.5 * R | 0));
      for (let y = 0, p = 0; y < H; y++) for (let x = 0; x < W; x++, p++) {
        const dx = x - mx, dy = (y - my) * (y > my ? .8 : 1.06), a = Math.atan2(dy, dx), ca = Math.cos(a), sa = Math.sin(a), edge = R * (.88 + .22 * noise(ca * 1.7 + 9, sa * 1.7 + 9) + .07 * noise(ca * 7 + 30, sa * 7 + 30)), d = Math.hypot(dx, dy);
        if (d < edge) {                                   // night sky
          mat[p] = 3; const md = Math.hypot(x - moon[0], y - moon[1]);
          sh[p] = md < moon[2] ? (Math.hypot(x - moon[0] + moon[2] * .35, y - moon[1] + 2) < moon[2] * .3 ? 6 : 7) : Math.min(5, 1.1 + (y - my + R) / R * .9 + Math.max(0, 1 - md / (R * .95)) * 3.1);
          if (stars.has(x + ',' + y) && md > moon[2] * 1.7) sh[p] = 6;
          continue;
        }
        const band = noise(x / 30, y / 9) * .6 + noise(x / 11 + 20, y / 6 + 8) * .3 + noise(x / 70, y / 40) * .4;
        sh[p] = 1.15 + Math.floor(band * 6) * .27 + Math.max(0, 1 - (d - edge) / 9) * 1.5;    // moonlit rim
        q[p] = glow(x, y) * .92;
      }
      // hanging rock: two layers, the nearer one darker
      for (const [size, depth, tone] of [[30, .19, 1.0], [46, .12, .35]]) for (let x = -10; x < W + 10; x += size * (.55 + r() * .5)) {
        const w = size * (.5 + r() * .7), h = H * depth * (.35 + r());
        for (let i = 0; i < w; i++) { const u = Math.abs(i / w * 2 - 1), t = h * (1 - Math.pow(u, .8)) + 5; for (let y = 0; y < t; y++) { const X = x + i | 0; if (X >= 0 && X < W) { const p = y * W + X; mat[p] = 0; sh[p] = tone + (i < w * .32 ? .5 : 0); q[p] = glow(X, y) * .7; } } }
      }

      // the hoard, back to front; what stands before the dragon's feet goes on the front canvas
      const pile = x => { const u = (x - sx) / W, k = u < 0 ? (W > 460 ? 15 : 7) : 5; return Math.min(H - 6, sy - 5 + (H - sy + 5) * (1 - Math.exp(-u * u * k)) * .84) + 3 * Math.sin(x / 13) + 2 * Math.sin(x / 5.3); };
      const put = (F, x, y, m, v, g) => { x |= 0; y |= 0; if (x < 0 || x >= W || y < 0 || y >= H) return; const p = y * W + x; if (F) { fmat[p] = m; fsh[p] = v; fq[p] = g; } else { mat[p] = m; sh[p] = v; q[p] = g; } };
      for (let x = 0; x < W; x++) for (let y = Math.max(0, pile(x) + 5 | 0); y < H; y++) put(false, x, y, 1, .2, glow(x, y) * .3);
      const items = []; for (let x = -8; x < W + 8; x += 9) { const top = pile(x); for (let y = top + 1; y < H + 16; y += 9) items.push([x + (r() - .5) * 13, y + (r() - .5) * 8, r(), r(), r()]); }
      items.sort((a, b) => a[1] - b[1]);
      for (const [x, y, kind, lean, tone] of items) {
        const F = y > sy + 7 && y < sy + 30 && Math.abs(x - sx) < 112, g = Math.min(1, glow(x, y - 8) * (.86 + tone * .26)), sk = Math.round((lean - .5) * 5) / 6;
        if (F && kind < .3) continue;
        if (kind < .7) {                                  // a folder: tab, bright lip, face, dark right and bottom edge
          const w = 23 + tone * 8 | 0, h = 15 + lean * 4 | 0, tab = w * .42 | 0;
          for (let i = -1; i <= w; i++) { const yy = y - h + Math.round(sk * i); for (let j = -4; j <= h; j++) { if (j < 0 && i > tab) continue; const rim = i < 0 || i === w || j === h || j === -4; put(F, x + i - w / 2, yy + j, 1, rim ? .55 : j < 0 ? 3.1 : j === 0 ? 5.5 : j === 1 ? 4.9 : i === w - 1 || j === h - 1 ? 2.4 : 3.9 - (j > h * .6 ? .45 : 0), g); } }
        } else {                                          // a page: folded corner, lines of text
          const w = 13 + tone * 5 | 0, h = 17 + lean * 4 | 0;
          for (let j = -1; j <= h; j++) for (let i = -1; i <= w; i++) { if (i - j > w - 5) continue; const rim = i < 0 || i === w || j < 0 || j === h || i - j === w - 5, line = j > 4 && j % 3 === 0 && i > 1 && i < w - 2 - (j * 5 % 4); put(F, x + i - w / 2 + Math.round(sk * j * .7), y + j - h, 2, rim ? .7 : line ? 2.2 : i === w - 1 ? 3.6 : 4.8, g); }
        }
      }
      bi = bc.createImageData(W, H); fi = fc.createImageData(W, H); draw();
    }
    function paint(ctx, img, M, S, Q) {
      const d = img.data, moon = .5 + .1 * lit, warm = lit * (1.12 + flick), nap = .3 * (1 - lit);
      for (let y = 0, p = 0; y < H; y++) for (let x = 0; x < W; x++, p++) {
        const m = M[p], o = p * 4; if (m === 255) continue;
        const g = Q[p]; let v = m === 3 ? S[p] : S[p] * (moon * (m ? .72 : 1) + g * (nap + warm * (m ? 1.15 : 1.5)));
        v += BAYER[(y & 3) * 4 + (x & 3)] * (m ? .5 : .75) + .5; v = v < 0 ? 0 : v > 7 ? 7 : v | 0;
        const c = RAMP[m][v]; d[o] = c[0]; d[o + 1] = c[1]; d[o + 2] = c[2]; d[o + 3] = 255;
      }
      ctx.putImageData(img, 0, 0);
    }
    const draw = () => { if (bi) { paint(bc, bi, mat, sh, q); paint(fc, fi, fmat, fsh, fq); } };
    let wait = 0; new ResizeObserver(() => { clearTimeout(wait); wait = setTimeout(build, bi ? 120 : 0); }).observe(hero);   // the canvas has a fixed size once painted
    new IntersectionObserver(e => { seen = e[e.length - 1].isIntersecting; }).observe(back);
    setInterval(() => { if (seen && lit > .9 && !calm.matches && document.hasFocus()) { flick = Math.random() * .07; draw(); } }, 170);
    return {
      light(to, ms = 1100) {
        cancelAnimationFrame(raf); if (calm.matches || !ms) { lit = to; return draw(); }
        const from = lit, t0 = performance.now();
        (function step(t) { const k = Math.min(1, Math.max(0, (t - t0) / ms)); lit = from + (to - from) * (1 - Math.pow(1 - k, 3)); draw(); if (k < 1) raf = requestAnimationFrame(step); })(t0);
      },
    };
  };
})();
