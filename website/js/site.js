/* The page itself: arrival, hero, questions, setup helpers and navigation. */
(() => {
  const $ = id => document.getElementById(id), html = document.documentElement, all = (q, el = document) => [...el.querySelectorAll(q)];
  const calm = matchMedia('(prefers-reduced-motion: reduce)'), wait = ms => new Promise(r => setTimeout(r, ms));

  // --- hero ---------------------------------------------------------------------------------------------------
  const hero = $('top'), petEl = $('pet'), bubble = $('hero-bubble'), nap = $('nap');
  const pet = SyamiDragon(petEl, { bubble, oncarry: up => { clearTimeout(hush); if (!up && !bubble.hidden && !arriving) hush = setTimeout(() => { bubble.hidden = true; }, 4200); }, onclick: d => { poke(); if (d.state === 'sleep') { wake(); return false; } } });
  const den = SyamiDen($('den'), $('den-front'), () => { const s = document.querySelector('.seat'); return { x: s.offsetLeft, y: s.offsetTop, scale: pet.scale }; });
  let hush = 0, doze = 0, arriving = false;
  function speak(text, ms = 4200) {
    clearTimeout(hush); bubble.textContent = text; bubble.hidden = false; bubble.classList.remove('pop'); void bubble.offsetWidth; bubble.classList.add('pop');
    const s = pet.scale, seat = document.querySelector('.seat'), top = seat.offsetTop - 200 * s, head = seat.offsetLeft - 4 * s, w = bubble.offsetWidth, left = Math.max(14, Math.min(hero.clientWidth - w - 14, head - w * .62));
    bubble.style.left = left + 'px'; bubble.style.top = Math.max(76, top - bubble.offsetHeight - 24) + 'px'; bubble.style.setProperty('--tail', Math.max(16, Math.min(w - 46, head - left - 8)) + 'px');
    if (ms) hush = setTimeout(() => { bubble.hidden = true; }, ms);
  }
  const LINES = ['Careful, that’s a filing system.', 'Yes, I remember where you put it.', 'I don’t touch a thing until you say yes.', 'Four thousand files and you named them all “final”.', 'I live in a window, and in a terminal. Same dragon.'];
  let line = 0;
  function poke() { stir(); if (pet.state !== 'sleep' && !arriving) speak(LINES[line++ % LINES.length]); }
  function sleep(byHand) { bubble.hidden = true; pet.set('sleep'); den.light(0, 1500); nap.textContent = 'Wake Syami'; clearTimeout(doze); if (byHand) $('say').textContent = 'Syami is asleep.'; }
  function wake() { pet.set('idle'); pet.react('proud', 1200); den.light(1); nap.textContent = 'Let Syami nap'; speak('I’m up! What did you lose?'); stir(); }
  function stir() { clearTimeout(doze); if (!calm.matches && pet.state !== 'sleep') doze = setTimeout(() => { if (scrollY < 200 && !arriving && !document.hidden) sleep(); else stir(); }, 45000); }
  nap.onclick = () => pet.state === 'sleep' ? wake() : sleep(true);
  addEventListener('pointermove', () => { if (pet.state !== 'sleep') stir(); }, { passive: true });

  // embers and loose pages, on the den's pixel grid; the loop runs only while something is in the air
  const fx = $('fx'), fc = fx.getContext('2d'); let bits = [], flying = false;
  const TINT = ['#FFE0A6', '#FFB143', '#C97F1B', '#7F4E1C'];
  function puff(x, y, n, kind, force) { const s = pet.scale; for (let i = 0; i < n; i++) { const a = kind === 'page' ? -Math.PI * (.12 + Math.random() * .76) : Math.random() * 6.3, v = force * (.4 + Math.random()); bits.push({ x: x / s, y: y / s, vx: Math.cos(a) * v, vy: Math.sin(a) * v, kind, age: 0, life: kind === 'page' ? 60 + Math.random() * 40 : 18 + Math.random() * 26, w: 6 + Math.random() * 4 | 0 }); } if (!flying) { flying = true; requestAnimationFrame(drift); } }
  function drift() {
    const s = pet.scale, W = Math.ceil(hero.clientWidth / s), H = Math.ceil(hero.clientHeight / s);
    if (fx.width !== W || fx.height !== H) { fx.width = W; fx.height = H; fx.style.setProperty('--w', W * s + 'px'); fx.style.setProperty('--h', H * s + 'px'); }
    fc.clearRect(0, 0, W, H); bits = bits.filter(b => ++b.age < b.life);
    for (const b of bits) {
      b.x += b.vx; b.y += b.vy; const q = b.age / b.life, x = b.x | 0, y = b.y | 0;
      if (b.kind === 'page') { b.vy += .075; b.vx *= .985; if (b.vy > .9) b.vy = .9; const w = Math.max(2, Math.abs(Math.cos(b.age / 7)) * b.w | 0); if (q > .85 && b.age & 1) continue; fc.fillStyle = '#5D4A94'; fc.fillRect(x - 1, y - 1, w + 2, b.w + 4); fc.fillStyle = '#EEE8FB'; fc.fillRect(x, y, w, b.w + 2); }
      else { b.vy -= .03; fc.fillStyle = TINT[Math.min(3, q * 4 | 0)]; const k = q < .4 ? 2 : 1; fc.fillRect(x, y, k, k); }
    }
    flying = bits.length > 0; if (flying) requestAnimationFrame(drift);
  }

  // --- the arrival --------------------------------------------------------------------------------------------
  let skip = null;
  function settle() { html.classList.remove('intro', 'arriving'); petEl.style.transform = ''; pet.tilt(0); arriving = false; try { sessionStorage.syamiMet = '1'; } catch {} stir(); }
  async function arrive() {
    arriving = true; let stop = false; scrollTo({ top: 0, behavior: 'instant' });
    html.classList.add('intro'); den.light(0, 0); pet.set('fly'); bubble.hidden = true;
    const ended = new Promise(r => { skip = () => { stop = true; r(); }; }), quit = e => { if (e.type !== 'keydown' || ['Escape', 'Enter', ' ', 'ArrowDown', 'PageDown', 'Tab'].includes(e.key)) skip(); };
    addEventListener('wheel', quit, { passive: true }); addEventListener('touchmove', quit, { passive: true }); addEventListener('keydown', quit);
    const S = pet.scale, w = Math.min(hero.clientWidth, 1300), h = hero.clientHeight, narrow = hero.clientWidth < 860;
    // out of the moonlit mouth of the cave, a wide turn over the den, then down on to the hoard: [x, y, scale]
    const P = narrow ? [[50 * S, -120 * S, .1], [-24 * S, -140 * S, .22], [-w * .2, -h * .42, .55], [w * .12, -h * .4, .85], [0, -46, 1], [0, 0, 1]]
      : [[64 * S, -128 * S, .1], [-34 * S, -140 * S, .2], [-w * .42, -h * .26, .62], [-w * .26, -h * .4, .95], [-10, -70, 1], [0, 0, 1]];
    const cr = (a, b, c, d, t) => .5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t * t + (3 * b - a - 3 * c + d) * t * t * t);
    const at = t => { const n = P.length - 1, u = Math.min(n - 1e-6, t * n), i = u | 0, f = u - i, g = k => P[Math.max(0, Math.min(n, k))]; return [0, 1, 2].map(j => cr(g(i - 1)[j], g(i)[j], g(i + 1)[j], g(i + 2)[j], f)); };
    await Promise.race([ended, (async () => {
      await wait(350); html.classList.add('arriving');
      const seat = document.querySelector('.seat');
      await new Promise(done => { const t0 = performance.now(), D = 2700; let px = 0; (function fly(now) {
        if (stop) return done(); const k = Math.min(1, Math.max(0, (now - t0) / D)), t = k < .85 ? k * 1.03 : 1 - Math.pow((1 - k) / .15, 2) * .1245, [x, y, z] = at(t);
        petEl.style.transform = `translate(${x}px,${y}px) scale(${Math.max(.08, z)})`; pet.tilt(Math.max(-.3, Math.min(.3, (x - px) * .012)) * (1 - k * k * k)); px = x;
        if (z > .3 && Math.random() < .5) puff(seat.offsetLeft + x + 28 * S * z, seat.offsetTop + y - 62 * S * z, 1, 'ember', .35);
        k < 1 ? requestAnimationFrame(fly) : done(); })(t0); });
      if (stop) return;
      petEl.style.transform = ''; pet.tilt(0); pet.set('idle'); puff(seat.offsetLeft, seat.offsetTop - 4 * S, narrow ? 7 : 12, 'page', 2.1); await wait(320); if (stop) return;
      pet.react('proud', 1500); den.light(1, 1000); puff(seat.offsetLeft + 28 * S, seat.offsetTop - 66 * S, 26, 'ember', 1.2); await wait(420); if (stop) return;
      speak('Hi, I’m Syami. Welcome to my hoard.', 0); await wait(1900); if (stop) return;
    })()]);
    for (const e of ['wheel', 'touchmove', 'keydown']) removeEventListener(e, quit);
    const cut = stop; settle(); pet.set('idle');
    if (cut) { den.light(1, 500); bubble.hidden = true; } else speak('Lost a file? Tell me what you remember.', 5200);
  }
  $('skip-intro').onclick = () => skip && skip();
  $('replay').onclick = () => { if (calm.matches) { scrollTo(0, 0); wake(); } else arrive(); };
  if (html.classList.contains('intro')) arrive(); else { den.light(1, 0); stir(); }

  // --- questions: the page's own answers, spoken by the dragon ------------------------------------------------------
  const qa = $('qa'), items = all('article', qa).map(a => ({ q: a.querySelector('h3').textContent, a: a.querySelector('div').innerHTML, mood: a.dataset.mood, prop: a.dataset.prop }));
  qa.classList.add('live');
  qa.innerHTML = `<div class="qlist">${items.map((x, i) => `<button type="button" aria-controls="answer" aria-expanded="false" data-q="${i}">${x.q}</button>`).join('')}</div><div class="answer" id="answer"><div class="bubble" id="ask-bubble" aria-live="polite"></div><button class="pet" id="ask-pet" type="button" aria-label="Syami the dragon"></button></div>`;
  const list = qa.querySelector('.qlist'), answer = $('answer'), speech = $('ask-bubble'), oracle = SyamiDragon($('ask-pet')), narrow = matchMedia('(max-width: 860px)');
  let asked = 0;
  const seatAnswer = () => { narrow.matches ? list.children[0] && list.querySelector(`[data-q="${asked}"]`).after(answer) : qa.append(answer); };
  function reply(i, moved = true) {
    asked = i; const x = items[i]; all('[data-q]', list).forEach((b, j) => b.setAttribute('aria-expanded', String(i === j)));
    seatAnswer(); speech.innerHTML = x.a; speech.classList.remove('pop'); if (!moved) return;
    void speech.offsetWidth; speech.classList.add('pop'); oracle.prop(x.prop || null); oracle.react(x.mood || 'happy', x.mood === 'sleep' ? 2200 : 1100);
    const b = list.querySelector(`[data-q="${i}"]`), top = b.getBoundingClientRect().top; if (narrow.matches && top < 80) scrollBy({ top: top - 90 });
  }
  list.onclick = e => { const b = e.target.closest('[data-q]'); if (b) reply(+b.dataset.q); };
  narrow.addEventListener('change', seatAnswer); reply(0, false);

  // --- setup, screenshots, download -----------------------------------------------------------------------------
  const helper = SyamiDragon($('setup-pet')); SyamiDragon($('end-pet'));
  all('.cmd').forEach(pre => {
    const code = pre.querySelector('code'), b = document.createElement('button'); b.type = 'button'; b.textContent = 'Copy'; b.setAttribute('aria-label', 'Copy ' + code.textContent); pre.append(b);
    b.onclick = async () => {
      let ok = true; try { await navigator.clipboard.writeText(code.textContent); } catch { ok = false; getSelection().selectAllChildren(code); }
      b.textContent = ok ? 'Copied' : 'Selected'; $('say').textContent = ok ? 'Copied to the clipboard' : 'Selected. Press Ctrl+C to copy.'; helper.react('happy', 900); setTimeout(() => { b.textContent = 'Copy'; }, 1800);
    };
  });
  const viewer = $('viewer');
  all('.gallery a, .steps figure a, .card figure a').forEach(a => a.addEventListener('click', e => { if (!viewer.showModal || e.ctrlKey || e.metaKey) return; e.preventDefault(); const from = a.querySelector('img'), to = viewer.querySelector('img'); to.src = from.src; to.alt = from.alt; viewer.querySelector('p').textContent = from.alt; viewer.showModal(); }));
  viewer.addEventListener('click', e => { if (e.target === viewer) viewer.close(); });
  all('[data-download]').forEach(a => a.addEventListener('click', () => { $('say').textContent = 'The download is starting.'; }));

  // --- arrow keys: Back and Next of the guided part in the middle of the screen ------------------------------------
  const guided = [['stage', 'tour'], ['walk', 'step'], ['lesson', 'lesson']].map(([stage, name]) => ({ stage: $(stage), ArrowLeft: $(name + '-back'), ArrowRight: $(name + '-next') }));
  for (const g of guided) { g.ArrowLeft.setAttribute('aria-keyshortcuts', 'ArrowLeft'); g.ArrowRight.setAttribute('aria-keyshortcuts', 'ArrowRight'); }
  const ownArrows = el => el.closest('input,textarea,select,[contenteditable],dialog') || (el !== document.body && el !== html && el.scrollWidth > el.clientWidth + 1 && /auto|scroll/.test(getComputedStyle(el).overflowX));
  addEventListener('keydown', e => {
    if (!/^Arrow(Left|Right)$/.test(e.key) || e.defaultPrevented || e.repeat || e.ctrlKey || e.altKey || e.metaKey || e.shiftKey || arriving || viewer.open || ownArrows(e.target)) return;
    const seen = g => { const r = g.stage.getBoundingClientRect(); return Math.min(r.bottom, innerHeight * .75) - Math.max(r.top, innerHeight * .25); };
    const here = guided.reduce((a, b) => seen(b) > seen(a) ? b : a), button = here[e.key];
    if (here.stage.hidden || seen(here) <= 0 || button.disabled || !/^(Next|Back)$/.test(button.textContent)) return;   // the last step's button leads elsewhere
    e.preventDefault(); button.click();
  });

  // --- navigation -------------------------------------------------------------------------------------------------
  const nav = document.querySelector('.nav'), menu = nav.querySelector('.menu'), links = $('links');
  const open = on => { links.classList.toggle('open', on); menu.setAttribute('aria-expanded', String(on)); nav.classList.toggle('solid', on || scrollY > 30); };
  menu.onclick = () => open(!links.classList.contains('open')); links.onclick = e => { if (e.target.closest('a')) open(false); };
  addEventListener('keydown', e => { if (e.key === 'Escape' && links.classList.contains('open')) { open(false); menu.focus(); } });
  const mark = (anchors, line) => { let now = null; for (const a of anchors) { const s = document.querySelector(a.getAttribute('href')); if (s && s.getBoundingClientRect().top < line) now = a; } for (const a of anchors) a === now ? a.setAttribute('aria-current', 'true') : a.removeAttribute('aria-current'); };
  const main = all('a[href^="#"]', links), rail = all('#rail a'); let due = false;
  const onscroll = () => { due = false; nav.classList.toggle('solid', scrollY > 30 || links.classList.contains('open')); mark(main, innerHeight * .4); mark(rail, 170); };
  addEventListener('scroll', () => { if (!due) { due = true; requestAnimationFrame(onscroll); } }, { passive: true }); onscroll();
})();
