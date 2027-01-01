/* One guided walk, used by both parts of the guide: what you see on the left, what to read on the right with Syami, Back and Next, and the
   steps below. Every step is in the page from the start, so the Copy buttons and larger pictures of site.js reach them too.
   A step: [its name, title, words, mood, prop, picture]. A step without a picture is an error, never an empty panel. */
window.SyamiWalk = (stage, steps) => {
  const q = s => stage.querySelector(s), pane = q('.pane'), bubble = q('.bubble'), back = q('.steer .quiet'), next = q('.steer .btn:not(.quiet)'), strip = q('.stops'), pet = SyamiDragon(q('.pet'));
  const all = Object.entries(steps).flatMap(([ui, list]) => list.map((step, i) => ({ ui, i, step })));
  for (const { ui, i, step: [name, title, words, , , picture] } of all) {
    if (!picture) throw Error(`The step "${name}" has no picture`);
    pane.insertAdjacentHTML('beforeend', `<div data-step="${ui}-${i}" hidden>${picture}</div>`);
    bubble.insertAdjacentHTML('beforeend', `<div data-step="${ui}-${i}" hidden><h3>${title}</h3>${words}</div>`);
  }
  let now, at = 0;
  function show(i, moved = true) {
    at = Math.max(0, Math.min(now.length - 1, i)); const [, , , mood, prop] = now[at], id = SyamiChoice.now + '-' + at;
    for (const el of [...pane.children, ...bubble.children]) el.hidden = el.dataset.step !== id;
    [...strip.children].forEach((li, j) => { const b = li.firstChild; j === at ? b.setAttribute('aria-current', 'step') : b.removeAttribute('aria-current'); });
    const li = strip.children[at]; if (strip.scrollWidth > strip.clientWidth) strip.scrollTo({ left: li.offsetLeft - strip.offsetLeft - strip.clientWidth / 2 + li.clientWidth / 2, behavior: 'smooth' });
    back.disabled = at === 0; next.disabled = at === now.length - 1;
    if (!moved) return;
    bubble.classList.remove('pop'); void bubble.offsetWidth; bubble.classList.add('pop'); pet.prop(prop); mood === 'idle' ? pet.set('idle') : pet.react(mood, 1800);
  }
  next.onclick = () => { const held = document.activeElement === next; show(at + 1); if (held && next.disabled) back.focus({ preventScroll: true }); };
  back.onclick = () => { const held = document.activeElement === back; show(at - 1); if (held && back.disabled) next.focus({ preventScroll: true }); };
  strip.onclick = e => { const b = e.target.closest('button'); if (b) show(+b.dataset.at); };
  function load(ui) { now = steps[ui]; strip.innerHTML = now.map(([name], i) => `<li><button type="button" data-at="${i}">${name}</button></li>`).join(''); show(0, false); }
  stage.hidden = false; load(SyamiChoice.now); SyamiChoice.heard(load);
};
