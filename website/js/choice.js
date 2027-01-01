/* Desktop app or Command line: one choice for the whole page, made in any section and remembered. It starts on the Desktop app. Parts written for one
   of them carry data-for="cli" or data-for="desktop"; the style sheet shows the chosen ones. Without JavaScript both show. */
window.SyamiChoice = (() => {
  const html = document.documentElement, heard = [];
  let now = 'desktop'; try { if (localStorage.syamiPick === 'cli') now = 'cli'; } catch {}
  function set(to, from) {
    const top = from && from.getBoundingClientRect().top, changed = to !== now;
    now = html.dataset.ui = to; if (changed) try { localStorage.syamiPick = to; } catch {}
    if (changed) for (const f of heard) f(to);
    if (from) scrollBy({ top: from.getBoundingClientRect().top - top, behavior: 'instant' });   // sections above may have grown
  }
  document.addEventListener('click', e => { const a = e.target.closest('[data-ui-go]'); if (!a) return; const line = a.closest('.other'); set(a.dataset.uiGo, line); if (line) line.querySelector(`[data-ui-go=${a.dataset.uiGo === 'cli' ? 'desktop' : 'cli'}]`).focus({ preventScroll: true }); });
  for (const p of document.querySelectorAll('.other')) p.hidden = false;
  set(now);
  return { get now() { return now; }, set, heard: f => heard.push(f) };
})();
