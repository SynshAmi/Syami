/* Desktop app or Command line: one choice for the whole page, made in any section and remembered. It starts on the Desktop app. Parts written for one
   of them carry data-for="cli" or data-for="desktop"; the style sheet shows the chosen ones. Without JavaScript both show. */
window.SyamiChoice = (() => {
  const html = document.documentElement, heard = [], all = () => document.querySelectorAll('[data-ui-pick]');
  let now = 'desktop'; try { if (localStorage.syamiPick === 'cli') now = 'cli'; } catch {}
  function set(to, from) {
    const top = from && from.getBoundingClientRect().top, changed = to !== now;
    now = html.dataset.ui = to; if (changed) try { localStorage.syamiPick = to; } catch {}
    for (const b of all()) b.setAttribute('aria-pressed', String(b.dataset.uiPick === to));
    if (changed) for (const f of heard) f(to);
    if (from) scrollBy({ top: from.getBoundingClientRect().top - top, behavior: 'instant' });   // sections above may have grown
  }
  for (const s of document.querySelectorAll('.ui')) { s.hidden = false; s.onclick = e => { const b = e.target.closest('button'); if (b) set(b.dataset.uiPick, b); }; }
  document.addEventListener('click', e => { const a = e.target.closest('[data-ui-go]'); if (a) set(a.dataset.uiGo); });
  set(now);
  return { get now() { return now; }, set, heard: f => heard.push(f) };
})();
