/* "Learn to use it": the lessons of the guided walk (walk.js). The commands and the parts of the app are written once, in the page; a lesson
   names the entry it shows. Below it, all of them, one topic at a time. */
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
  const every = $('learn-all'), commands = $('commands'), topics = [...$('topics').querySelectorAll('a')], sections = [...commands.querySelectorAll('section')];
  // the entry's picture or example on the left; what happens and what is good to know beside Syami
  const steps = (list, tips) => list.map(([name, id, title, text, mood, prop]) => {
    const entry = $(id), picture = entry.querySelector('figure, .term'), said = [...entry.querySelectorAll('dd')].map(dd => dd.innerHTML);
    return [name, title, `<p>${text}</p><p>${said[1]}</p>` + (tips ? `<p class="tip">${said[2]}</p>` : ''), mood, prop, picture && picture.outerHTML];
  });
  SyamiWalk($('lesson'), { desktop: steps(DESKTOP, true), cli: steps(CLI, false) });

  function topic(id) {
    sections.forEach(s => { s.hidden = s.id !== id; });
    topics.forEach(a => a.getAttribute('href') === '#' + id ? a.setAttribute('aria-current', 'true') : a.removeAttribute('aria-current'));
    const list = [...$(id).querySelectorAll('details')]; if (!list.some(d => d.open)) list[0].open = true;
  }
  $('topics').onclick = e => { const a = e.target.closest('a'); if (!a) return; e.preventDefault(); topic(a.getAttribute('href').slice(1)); const top = commands.getBoundingClientRect().top; if (top < 0) scrollBy({ top: top - 90 }); };
  // a link to a topic or a command opens it
  function reveal(hash) { const el = /^#[lcwd]-[a-z]+$/.test(hash) && $(hash.slice(1)); if (!el || !commands.contains(el)) return; SyamiChoice.set(/^#[lc]/.test(hash) ? 'cli' : 'desktop'); every.open = true; topic(el.closest('section').id); if (el.tagName === 'DETAILS') el.open = true; el.scrollIntoView(); }
  addEventListener('hashchange', () => reveal(location.hash));
  const load = ui => topic(ui === 'desktop' ? 'w-home' : 'l-start');
  every.open = false; load(SyamiChoice.now); SyamiChoice.heard(load); reveal(location.hash);
})();
