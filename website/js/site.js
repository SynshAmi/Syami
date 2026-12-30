/* Both pages: the menu, the dragon, what happens after Download. The guide: copy buttons, larger pictures and arrow keys. */
(() => {
  const $ = id => document.getElementById(id), all = (q, el = document) => [...el.querySelectorAll(q)], tell = text => { $('note').textContent = text; };

  const menu = document.querySelector('.menu'), links = $('links');
  const open = on => { links.classList.toggle('open', on); menu.setAttribute('aria-expanded', String(on)); };
  menu.hidden = false; menu.onclick = () => open(!links.classList.contains('open')); links.onclick = e => { if (e.target.closest('a')) open(false); };
  addEventListener('keydown', e => { if (e.key === 'Escape' && links.classList.contains('open')) { open(false); menu.focus(); } });
  document.addEventListener('click', e => { if (!e.target.closest('.nav')) open(false); });

  if ($('pet')) SyamiDragon($('pet'));

  // the download starts, and the page shows what to do with it
  const steps = document.querySelector('.get');
  all('[data-download]').forEach(a => a.addEventListener('click', () => { tell('The download is starting.'); if (steps && !steps.contains(a)) setTimeout(() => steps.scrollIntoView(), 300); }));

  all('.cmd').forEach(pre => {
    const code = pre.querySelector('code'), b = document.createElement('button'); b.type = 'button'; b.textContent = 'Copy'; b.setAttribute('aria-label', 'Copy ' + code.textContent); pre.append(b);
    b.onclick = async () => {
      let ok = true; try { await navigator.clipboard.writeText(code.textContent); } catch { ok = false; getSelection().selectAllChildren(code); }
      b.textContent = ok ? 'Copied' : 'Selected'; tell(ok ? 'Copied' : 'Selected. Press Ctrl+C to copy.'); setTimeout(() => { b.textContent = 'Copy'; }, 1800);
    };
  });

  const viewer = $('viewer'); if (!viewer) return;
  all('figure a').forEach(a => a.addEventListener('click', e => { if (e.ctrlKey || e.metaKey) return; e.preventDefault(); const from = a.querySelector('img'), to = viewer.querySelector('img'); to.src = from.src; to.alt = from.alt; viewer.querySelector('p').textContent = from.alt; viewer.showModal(); }));
  viewer.addEventListener('click', e => { if (e.target === viewer) viewer.close(); });

  // arrow keys: Back and Next of the guided part in the middle of the screen
  const guided = [['walk', 'step'], ['lesson', 'lesson']].map(([stage, name]) => ({ stage: $(stage), ArrowLeft: $(name + '-back'), ArrowRight: $(name + '-next') }));
  const ownArrows = el => el.closest('input,textarea,select,[contenteditable],dialog') || (el !== document.body && el !== document.documentElement && el.scrollWidth > el.clientWidth + 1 && /auto|scroll/.test(getComputedStyle(el).overflowX));
  addEventListener('keydown', e => {
    if (!/^Arrow(Left|Right)$/.test(e.key) || e.defaultPrevented || e.repeat || e.ctrlKey || e.altKey || e.metaKey || e.shiftKey || viewer.open || ownArrows(e.target)) return;
    const seen = g => { const r = g.stage.getBoundingClientRect(); return Math.min(r.bottom, innerHeight * .75) - Math.max(r.top, innerHeight * .25); };
    const here = guided.reduce((a, b) => seen(b) > seen(a) ? b : a), button = here[e.key];
    if (here.stage.hidden || seen(here) <= 0 || button.disabled || !/^(Next|Back)$/.test(button.textContent)) return;   // the last step's button leads elsewhere
    e.preventDefault(); button.click();
  });

  // the written steps: which one is on screen
  const rail = all('#rail a'); let due = false;
  const mark = () => { due = false; let now = rail[0]; for (const a of rail) if (document.querySelector(a.getAttribute('href')).getBoundingClientRect().top < 170) now = a; for (const a of rail) a === now ? a.setAttribute('aria-current', 'true') : a.removeAttribute('aria-current'); };
  addEventListener('scroll', () => { if (!due) { due = true; requestAnimationFrame(mark); } }, { passive: true }); mark();
})();
