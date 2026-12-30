/* Explore Syami: the commands are written once, in the page. "Explore myself" shows one topic of them at a time; the
   guided mode walks through some of the same entries, with Syami talking. */
(() => {
  const $ = id => document.getElementById(id);
  const CLI = [
    ['Start', 'c-lockin', 'Two words and I’m up', 'Open PowerShell, type this and press Enter. You type, I answer. That’s all there is to it.', 'happy', null],
    ['Folders', 'c-add', 'Show me where to look', 'I only know the folders you give me. You picked some at the start; here’s how to add another.', 'curious', 'folder'],
    ['Reading', 'c-status', 'Then I read', 'I go through your files in the background. Ask me how far I am whenever you like.', 'look', 'page'],
    ['Search', 'c-search', 'Now ask me something', 'Don’t worry about the file’s name. Tell me what you remember, however you’d say it.', 'curious', 'lens'],
    ['Why', 'c-why', 'Don’t take my word for it', 'Not sure I got it right? Ask, and I’ll show you the words I found.', 'look', 'lens'],
    ['Filters', 'c-filters', 'When you know exactly', 'A type, a folder, a size. Filters are for when you’d rather not leave it to me.', 'idle', 'lens'],
    ['Change', 'c-move', 'I can carry things, too', 'Use the numbers from the list. I tell you my plan first, and I don’t touch a thing.', 'look', 'folder'],
    ['Say yes', 'c-yes', 'Your word, not mine', 'I wait for a yes. A maybe is a no.', 'proud', null],
    ['Undo', 'c-undo', 'Oops is fine', 'I write down everything I do, so I can put it back.', 'happy', 'folder'],
    ['Tidy', 'c-sort', 'My favourite part', 'Give me a messy folder and stand back. Well, read the plan, say yes, then stand back.', 'proud', 'folder'],
    ['Leave', 'c-quit', 'Off you go', 'You know enough to use me now. The rest is here whenever you’re curious.', 'happy', null],
  ];
  const DESKTOP = [
    ['Home', 'd-home', 'My front door', 'Type here to search, or open a workspace. The logo always brings you back.', 'happy', null],
    ['Overview', 'd-overview', 'The lay of the land', 'What you have, sorted by type. A good place to start when you don’t know what you’re after.', 'look', 'folder'],
    ['Search', 'd-search', 'Now ask me something', 'Don’t worry about the file’s name. Tell me what you remember, however you’d say it.', 'curious', 'lens'],
    ['Anywhere', 'd-quick', 'Call me from anywhere', 'Three keys, a few words, and your file is open. You don’t have to come to my window.', 'happy', 'lens'],
    ['Folders', 'd-folders', 'Or walk there', 'If you’d rather look around yourself, your folders are all here.', 'idle', 'folder'],
    ['Ask', 'd-attach', 'Put me to work', 'Give me the files, then the job. No guessing which ones you meant.', 'look', 'page'],
    ['Plan', 'd-plan', 'Or just pick', 'Pick the files, pick what to do. No sentence needed.', 'curious', 'folder'],
    ['Change', 'd-preview', 'Your word, not mine', 'I show you the list and wait. Nothing moves before you click.', 'proud', 'folder'],
    ['Undo', 'd-history', 'Oops is fine', 'I write down everything I do, so I can put it back.', 'happy', 'folder'],
    ['Themes', 'd-themes', 'I noticed something', 'These files seem to belong together. I could be wrong, so I leave them where they are.', 'curious', 'page'],
    ['Settings', 'd-status', 'Make me yours', 'That’s the whole app. If something seems off, look here first.', 'idle', null],
  ];
  let LESSONS;
  const lesson = $('lesson'), commands = $('commands'), modes = $('learn-mode'), card = $('lesson-card'), bubble = $('lesson-bubble'), next = $('lesson-next'), back = $('lesson-back'), strip = $('lesson-stops'), pet = SyamiDragon($('lesson-pet'));
  const topics = [...$('topics').querySelectorAll('a')], sections = [...commands.querySelectorAll('section')];
  let at = 0;

  // --- guided
  let stops;
  for (const [, id] of [...CLI, ...DESKTOP]) {
    const entry = $(id), page = document.createElement('div'), title = document.createElement('h3'), what = document.createElement('p');
    page.dataset.entry = id; title.append(entry.querySelector('summary > :first-child').cloneNode(true)); what.textContent = entry.querySelector('summary span').textContent;
    page.append(title, what, ...[...entry.children].slice(1).map(el => el.cloneNode(true))); card.append(page);
  }
  function show(i, moved = true) {
    at = Math.max(0, Math.min(LESSONS.length - 1, i)); const [, id, title, text, mood, prop] = LESSONS[at];
    for (const c of card.children) c.hidden = c.dataset.entry !== id;
    $('lesson-title').textContent = title; $('lesson-text').textContent = text;
    stops.forEach((li, j) => { li.classList.toggle('done', j < at); const b = li.firstChild; j === at ? b.setAttribute('aria-current', 'step') : b.removeAttribute('aria-current'); });
    const li = stops[at]; if (strip.scrollWidth > strip.clientWidth) strip.scrollTo({ left: li.offsetLeft - strip.clientWidth / 2 + li.clientWidth / 2, behavior: 'smooth' });
    back.disabled = at === 0; next.textContent = at === LESSONS.length - 1 ? 'See the rest' : 'Next';
    if (!moved) return;
    bubble.classList.remove('pop'); void bubble.offsetWidth; bubble.classList.add('pop'); pet.prop(prop); mood === 'idle' ? pet.set('idle') : pet.react(mood, 1800);
    const top = lesson.getBoundingClientRect().top; if (top < 80) scrollBy({ top: top - 90 });
  }
  next.onclick = () => { if (at === LESSONS.length - 1) { mode(true); topics.find(a => a.offsetParent).focus({ preventScroll: true }); $('learn').scrollIntoView(); } else show(at + 1); };
  back.onclick = () => { const held = document.activeElement === back; show(at - 1); if (held && back.disabled) next.focus({ preventScroll: true }); };
  strip.onclick = e => { const b = e.target.closest('button'); if (b) show(+b.dataset.lesson); };

  // --- on your own: one topic at a time
  function topic(id) {
    sections.forEach(s => { s.hidden = s.id !== id; });
    topics.forEach(a => a.getAttribute('href') === '#' + id ? a.setAttribute('aria-current', 'true') : a.removeAttribute('aria-current'));
    const list = [...$(id).querySelectorAll('details')]; if (!list.some(d => d.open)) list[0].open = true;
  }
  $('topics').onclick = e => { const a = e.target.closest('a'); if (!a) return; e.preventDefault(); topic(a.getAttribute('href').slice(1)); const top = commands.getBoundingClientRect().top; if (top < 0) scrollBy({ top: top - 90 }); };
  function mode(free) { lesson.hidden = free; commands.hidden = !free; for (const b of modes.children) b.setAttribute('aria-pressed', String((b.dataset.mode === 'free') === free)); }
  modes.onclick = e => { const b = e.target.closest('button'); if (b) mode(b.dataset.mode === 'free'); };

  // a link to a topic or a command opens it
  function reveal(hash) { const el = /^#[lcwd]-[a-z]+$/.test(hash) && $(hash.slice(1)); if (!el || !commands.contains(el)) return; SyamiChoice.set(/^#[lc]/.test(hash) ? 'cli' : 'desktop'); mode(true); topic(el.closest('section').id); if (el.tagName === 'DETAILS') el.open = true; el.scrollIntoView(); }
  addEventListener('hashchange', () => reveal(location.hash));
  function load(ui) {
    LESSONS = ui === 'desktop' ? DESKTOP : CLI; topic(ui === 'desktop' ? 'w-home' : 'l-start');
    strip.innerHTML = LESSONS.map(([name], i) => `<li><button type="button" data-lesson="${i}">${name}</button></li>`).join(''); stops = [...strip.children]; show(0, false);
  }
  modes.hidden = false; mode(false); load(SyamiChoice.now); SyamiChoice.heard(load); reveal(location.hash);
})();
