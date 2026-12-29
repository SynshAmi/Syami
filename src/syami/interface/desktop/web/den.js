"use strict";
/* The round window on Syami's first page: a hoard of folders and pages under the sky, painted once into shade buffers. By
   night (dark mode) Syami's flame colours the hoard, gold on top and violet below; `lit` is its light (0: moonlight only).
   It flickers only while the window is seen and in use. By day (light mode) every folder is gold and nothing flickers. */
(() => {
  const hex = h => [1, 3, 5].map(i => parseInt(h.slice(i, i + 2), 16));
  const [NIGHT, DAY, GOLD, VIOLET, PAGE] = [
    ['#120C26', '#1D1440', '#2A1D5C', '#3A2A7C', '#4C3390', '#6B46C1', '#C9B5F5', '#F1EAFF'],
    ['#6B8BE6', '#7B9AEC', '#8EABF1', '#A4BDF6', '#BBCFFA', '#D3E0FD', '#FFFFFF', '#FFD567'],
    ['#120A14', '#2A1822', '#4F2F1F', '#7F4E1C', '#C07A1C', '#F0A038', '#FFB95A', '#FFE0A6'],
    ['#0D0A18', '#1A1434', '#2C2158', '#443383', '#6449B4', '#8D70DC', '#BBA4F5', '#EFE8FF'],
    ['#130D24', '#241A42', '#3B2D66', '#5D4A94', '#8E78C6', '#BBA8EC', '#DDD1F9', '#FBF8FF'],
  ].map(ramp => ramp.map(hex));
  const SKY = 0, FOLDER = 1, PAPER = 2, NONE = 255;
  const BAYER = [0, 8, 2, 10, 12, 4, 14, 6, 3, 11, 1, 9, 15, 7, 13, 5].map(v => v / 16 - .47);
  const CLOUDS = [[-.52, -.42, .27], [.62, .02, .2], [-.74, .1, .15]];  // where in the circle, and how wide
  const calm = matchMedia('(prefers-reduced-motion: reduce)');

  /* `seat()`: where the dragon sits, how big a pixel is, and whether it is day. */
  window.SyamiDen = function (back, front, seat) {
    let W, H, day, top, mat, sh, q, fmat, fsh, fq, bi, fi, lit = 0, flick = 0, raf = 0, seen = true, painted = '';
    const place = back.parentElement, bc = back.getContext('2d'), fc = front.getContext('2d');
    const random = s => () => { s = s + 0x6D2B79F5 | 0; let t = Math.imul(s ^ s >>> 15, 1 | s); t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; };

    function build() {
      if (!place.clientWidth) return;
      const at = seat(), px = at.scale, now = [place.clientWidth, at.x, at.y, px, at.day].join();
      if (now === painted) return;  // back from another page
      painted = now; day = at.day;
      W = back.width = front.width = Math.round(place.clientWidth / px); H = back.height = front.height = Math.round(place.clientHeight / px);
      for (const c of [back, front]) c.style.setProperty('--w', W * px + 'px'), c.style.setProperty('--h', H * px + 'px');
      const sx = at.x / px | 0, sy = at.y / px | 0, r = random(11), n = W * H, mx = W / 2, my = H / 2, R = W / 2 - 1;
      top = sy - 6;
      mat = new Uint8Array(n); sh = new Float32Array(n); q = new Float32Array(n);
      fmat = new Uint8Array(n).fill(NONE); fsh = new Float32Array(n); fq = new Float32Array(n);
      const reach = Math.min(Math.max(W * .62, 210), 430), glow = (x, y) => day ? .62 : Math.max(0, 1 - Math.hypot(x - sx - 16, (y - sy + 62) * 1.15) / reach);

      // the sky: moon and stars, or sun and clouds
      const orb = [mx + R * .56, my - R * .52, Math.max(11, R * .16)], stars = new Set();
      for (let i = 0; i < 46; i++) stars.add((mx - R + r() * 2 * R | 0) + ',' + (my - R + r() * 1.5 * R | 0));
      const cloudy = (x, y) => CLOUDS.some(([cx, cy, w]) => {
        const u = ((x - mx) / R - cx) / w, v = ((y - my) / R - cy) / w, puff = (a, b, size) => Math.hypot(u - a, v - b) < size;
        return v < .12 && (puff(-.5, 0, .34) || puff(-.05, -.16, .5) || puff(.48, -.02, .36) || Math.abs(u) < .82 && v > -.1);
      });
      for (let y = 0, p = 0; y < H; y++) for (let x = 0; x < W; x++, p++) {
        const far = Math.hypot(x - orb[0], y - orb[1]), low = (y - my + R) / R;
        if (day) sh[p] = far < orb[2] ? 7 : cloudy(x, y) ? 6 : Math.min(5, .8 + low * 1.9 + Math.max(0, 1 - far / (R * .8)) * 1.6);
        else if (far < orb[2]) sh[p] = Math.hypot(x - orb[0] + orb[2] * .35, y - orb[1] + 2) < orb[2] * .3 ? 6 : 7;
        else sh[p] = stars.has(x + ',' + y) && far > orb[2] * 1.7 ? 6 : Math.min(5, 1.1 + low * .9 + Math.max(0, 1 - far / (R * .95)) * 3.1);
      }

      // the hoard, back to front; what stands before the dragon's feet goes on the front canvas
      const pile = x => { const u = (x - sx) / W; return Math.min(H - 6, sy - 5 + Math.min(26, Math.abs(x - sx) * .09) + (H - sy + 5) * (1 - Math.exp(-u * u * (u < 0 ? 7 : 5))) * .84) + 3 * Math.sin(x / 13) + 2 * Math.sin(x / 5.3); };
      const put = (F, x, y, m, v, g) => { x |= 0; y |= 0; if (x < 0 || x >= W || y < 0 || y >= H) return; const p = y * W + x; if (F) { fmat[p] = m; fsh[p] = v; fq[p] = g; } else { mat[p] = m; sh[p] = v; q[p] = g; } };
      for (let x = 0; x < W; x++) for (let y = Math.max(0, pile(x) + 5 | 0); y < H; y++) put(false, x, y, FOLDER, .2, glow(x, y) * .3);
      const items = []; for (let x = -8; x < W + 8; x += 9) for (let y = pile(x) + 1; y < H + 16; y += 9) items.push([x + (r() - .5) * 13, y + (r() - .5) * 8, r(), r(), r()]);
      items.sort((a, b) => a[1] - b[1]);
      for (const [x, y, kind, lean, tone] of items) {
        const F = y > sy + 7 && y < sy + 30 && Math.abs(x - sx) < 112, g = Math.min(1, glow(x, y - 8) * (.86 + tone * .26)), sk = Math.round((lean - .5) * 5) / 6;
        if (F && kind < .3) continue;
        if (kind < .7) {                                  // a folder: tab, bright lip, face, dark right and bottom edge
          const w = 23 + tone * 8 | 0, h = 15 + lean * 4 | 0, tab = w * .42 | 0;
          for (let i = -1; i <= w; i++) { const yy = y - h + Math.round(sk * i); for (let j = -4; j <= h; j++) { if (j < 0 && i > tab) continue; const rim = i < 0 || i === w || j === h || j === -4; put(F, x + i - w / 2, yy + j, FOLDER, rim ? .55 : j < 0 ? 3.1 : j === 0 ? 5.5 : j === 1 ? 4.9 : i === w - 1 || j === h - 1 ? 2.4 : 3.9 - (j > h * .6 ? .45 : 0), g); } }
        } else {                                          // a page: folded corner, lines of text
          const w = 13 + tone * 5 | 0, h = 17 + lean * 4 | 0;
          for (let j = -1; j <= h; j++) for (let i = -1; i <= w; i++) { if (i - j > w - 5) continue; const rim = i < 0 || i === w || j < 0 || j === h || i - j === w - 5, line = j > 4 && j % 3 === 0 && i > 1 && i < w - 2 - (j * 5 % 4); put(F, x + i - w / 2 + Math.round(sk * j * .7), y + j - h, PAPER, rim ? .7 : line ? 2.2 : i === w - 1 ? 3.6 : 4.8, g); }
        }
      }
      // nothing outside the circle, and a fine rim around it
      for (let y = 0, p = 0; y < H; y++) for (let x = 0; x < W; x++, p++) {
        const d = Math.hypot(x + .5 - mx, y + .5 - my);
        if (d > R) mat[p] = fmat[p] = NONE;
        else if (d > R - 2) { fmat[p] = SKY; fsh[p] = day ? 2 : 5.2 + (y < my ? .9 : 0) - (y > my + R * .5 ? 1.2 : 0); }
      }
      bi = bc.createImageData(W, H); fi = fc.createImageData(W, H); draw();
    }
    function paint(ctx, img, M, S, Q) {
      const d = img.data, on = day ? 1 : lit, still = day ? 1.02 : .5 + .1 * lit, warm = on * (1.12 + (day ? 0 : flick)), nap = .3 * (1 - on), sky = day ? DAY : NIGHT;
      for (let y = 0, p = 0; y < H; y++) {
        const gold = day ? 1 : Math.pow(1 - Math.max(0, Math.min(1, (y - top) / (H * .97 - top))), 1.15) * .95;
        for (let x = 0; x < W; x++, p++) {
          const m = M[p], o = p * 4; if (m === NONE) continue;
          let v = m === SKY ? S[p] : S[p] * (still * .72 + Q[p] * (nap + warm * 1.15));
          v += BAYER[(y & 3) * 4 + (x & 3)] * (m === SKY ? .75 : .5) + .5; v = v < 0 ? 0 : v > 7 ? 7 : v | 0;
          const a = m === SKY ? sky[v] : m === PAPER ? PAGE[v] : VIOLET[v], b = m === FOLDER ? GOLD[v] : a;
          for (let i = 0; i < 3; i++) d[o + i] = a[i] + (b[i] - a[i]) * gold;
          d[o + 3] = 255;
        }
      }
      ctx.putImageData(img, 0, 0);
    }
    const draw = () => { if (bi) { paint(bc, bi, mat, sh, q); paint(fc, fi, fmat, fsh, fq); } };
    let wait = 0; new ResizeObserver(() => { clearTimeout(wait); wait = setTimeout(build, bi ? 120 : 0); }).observe(place);
    new IntersectionObserver(e => { seen = e[e.length - 1].isIntersecting; }).observe(back);
    setInterval(() => { if (seen && !day && lit > .9 && !calm.matches && document.hasFocus()) { flick = Math.random() * .07; draw(); } }, 170);
    return {
      build,
      light(to, ms = 1100) {
        cancelAnimationFrame(raf); if (calm.matches || !ms) { lit = to; return draw(); }
        const from = lit, t0 = performance.now();
        (function step(t) { const k = Math.min(1, Math.max(0, (t - t0) / ms)); lit = from + (to - from) * (1 - Math.pow(1 - k, 3)); draw(); if (k < 1) raf = requestAnimationFrame(step); })(t0);
      },
    };
  };
})();
