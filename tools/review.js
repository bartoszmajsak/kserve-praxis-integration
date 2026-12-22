(() => {
  // Use the HTML revision even if the server rebuilt between the page and script requests.
  const {revision: version, project, lines, page: pageHash} = document.currentScript.dataset;
  const hashes = lines.split(',');
  const page = document.querySelector('.page');
  const file = location.pathname.slice(1) || 'index.html';
  const $ = selector => document.querySelector(selector);
  const el = (tag, cls, text) => {
    const node = document.createElement(tag);
    node.className = cls;
    node.textContent = text;
    return node;
  };
  function button(label, fn, cls = '') {
    const b = el('button', cls, label);
    b.type = 'button';
    b.onclick = fn;
    return b;
  }

  const dock = el('div', 'rv rv-dock');
  const panel = el('aside', 'rv rv-panel');
  panel.setAttribute('aria-label', 'Document review');
  panel.hidden = true;
  const top = el('div', 'rv-top');
  const status = el('div', 'rv-status');
  status.setAttribute('role', 'status');
  const list = el('div', 'rv-list');
  const editor = el('div', 'rv-editor');
  const count = button('Comments', () => { open(); refresh(); }, 'rv-primary');
  const bubble = button('+ Comment', () => compose(selection), 'rv rv-bubble rv-primary');
  bubble.hidden = true;
  const pin = button('Pin diagram', () => pinMode(!pinning), 'rv-tool');
  const pins = el('div', 'rv rv-pins');
  const filter = button('Resolved', () => {
    resolved = !resolved;
    active = null;
    render();
  }, 'rv-filter');
  const close = button('×', hide, 'rv-close');
  close.setAttribute('aria-label', 'Close comments');
  top.append(el('strong', '', 'Comments'), filter, close);
  const reviewURL = new URL(location.href);
  const params = reviewURL.searchParams;
  const incoming = params.has('herdr');
  let binding = null;
  let target = '';
  const connection = el('details', 'rv-connect');
  const agent = el('summary', '', 'Connect Herdr');
  const help = el('small', 'rv-agent-help', '');
  const bind = el('form', 'rv-form');
  const address = el('input', '');
  address.placeholder = 'Agent name or pane ID';
  address.setAttribute('aria-label', address.placeholder);
  address.required = true;
  bind.append(address, el('button', '', 'Connect'));
  bind.onsubmit = e => {
    e.preventDefault();
    refresh({action: 'connect', target: address.value.trim()});
  };
  const copy = button('Copy review link', async () => {
    const url = new URL(location.href);
    url.searchParams.set('herdr', binding.pane);
    url.searchParams.set('session', binding.session);
    url.searchParams.set('key', binding.key);
    if (active) url.searchParams.set('review', active);
    else url.searchParams.delete('review');
    try {
      await navigator.clipboard.writeText(url.href);
      status.textContent = 'Review link copied';
    } catch {
      prompt('Copy review link', url.href);
    }
  });
  copy.hidden = true;
  const errorMessage = el('small', 'rv-changed', '');
  connection.append(agent, errorMessage, help, bind, copy);
  const outbox = el('details', 'rv-queue');
  outbox.hidden = true;
  const queueTitle = el('summary', '');
  const queueList = el('ol', '');
  outbox.append(queueTitle, queueList);
  let queue = [];
  const batch = el('div', 'rv-batch');
  const selectAll = button('', () => {
    const ready = pending();
    const clear = chosen.size === ready.length;
    chosen.clear();
    if (!clear) for (const t of ready) chosen.set(t.id, t.messages.length);
    render();
  });
  const sendBatch = button('', previewBatch);
  batch.append(selectAll, sendBatch);
  batch.hidden = true;
  const footer = el('div', 'rv-footer');
  footer.append(el('small', '', 'All pages'), button('Clear all comments', previewClear, 'rv-danger'));
  footer.hidden = true;
  const preview = el('dialog', 'rv rv-preview');
  preview.setAttribute('aria-labelledby', 'rv-preview-title');
  const selectionKey = 'review-selected-threads';
  const chosen = new Map(tabRead(selectionKey, []));
  let synced = false, revision;
  panel.append(top, status, connection, outbox, batch, editor, list, footer);
  document.body.append(preview);
  document.body.append(dock, bubble, panel, pins);
  const hasFigures = !!page.querySelector('svg[data-figure]');
  function controls(parent) {
    if (hasFigures) parent.append(pin);
    parent.append(count);
  }
  controls(dock);

  let active = params.get('review');
  let threads = [], resolved = false, selection, draft, moving, pinning = false, busy = false;
  const anchors = new Map();
  function tabRead(key, fallback) {
    try { return JSON.parse(sessionStorage.getItem(key)) ?? fallback; }
    catch { return fallback; }
  }
  function tabWrite(key, value) {
    try {
      if (value == null) sessionStorage.removeItem(key);
      else sessionStorage.setItem(key, JSON.stringify(value));
      return true;
    } catch { return false; }
  }

  // One new comment per page and one reply per thread. Keep each in a separate
  // slot so typing on one page cannot replace drafts on another.
  const commentKey = 'page:' + file;
  const drafts = new Map();
  const savedView = history.state?.reviewView;
  const resume = savedView?.project === project && savedView.page === file ? savedView : null;
  function slot(id) {
    if (drafts.has(id)) return drafts.get(id);
    const key = 'review:' + project + ':draft:' + id;
    const entry = {key, value: tabRead(key, null), storage: 'tab'};
    if (!entry.value) {
      try {
        entry.raw = localStorage.getItem(key);
        entry.value = JSON.parse(entry.raw);
        entry.storage = 'browser';
      } catch { /* Storage is disabled or this draft is unreadable. */ }
    }
    drafts.set(id, entry);
    return entry;
  }
  function keep(id, value) {
    const entry = slot(id);
    entry.value = value;
    // If another tab changed this slot, keep our edits separate for this tab.
    if (entry.storage === 'browser') {
      try {
        if (localStorage.getItem(entry.key) === entry.raw) {
          const raw = value && JSON.stringify(value);
          if (raw) localStorage.setItem(entry.key, raw);
          else localStorage.removeItem(entry.key);
          entry.raw = raw;
          return;
        }
      } catch { /* Fall back to the tab when local storage is full. */ }
    }
    const stored = tabWrite(entry.key, value);
    // A failed update can leave the shorter, older draft behind after a save.
    if (entry.raw && (stored || !value)) {
      try {
        if (localStorage.getItem(entry.key) === entry.raw) localStorage.removeItem(entry.key);
      } catch { /* The browser also blocked removal. */ }
    }
    entry.storage = stored ? 'tab' : 'memory';
  }
  addEventListener('storage', event => {
    for (const [id, entry] of drafts) {
      if (event.key !== entry.key || entry.storage !== 'browser' || event.newValue === entry.raw) continue;
      if (entry.value) {
        keep(id, entry.value);
        for (const f of panel.querySelectorAll('form')) f.update?.();
      } else if (id !== commentKey && id !== active) drafts.delete(id);
    }
  });
  for (const [id, value] of resume?.memory || []) Object.assign(slot(id), {value, storage: 'memory'});
  // Bring forward replies written before the first live update.
  for (const [id, text] of tabRead('review-drafts', [])) {
    if (!slot(id).value) keep(id, {text});
  }
  if (![...drafts.values()].some(d => d.storage === 'memory')) tabWrite('review-drafts', null);
  const onPage = t => t.page === file;
  const messagesOf = t => t.messages.filter(m => m.action === 'comment' || m.action === 'reply');
  const pending = () => threads.filter(t => t.batch === 'ready');

  function open() {
    tabWrite('review-open', true);
    dock.hidden = true;
    panel.hidden = false;
    document.body.classList.add('rv-open');
    if (hasFigures) top.insertBefore(pin, filter);
  }
  function hide() {
    tabWrite('review-open', null);
    if (!moving) {
      const url = new URL(location.href);
      url.searchParams.delete('review');
      history.replaceState(history.state, '', url);
    }
    panel.hidden = true;
    dock.hidden = false;
    controls(dock);
    document.body.classList.remove('rv-open');
    pinMode(false);
  }

  function reattach(t) {
    moving = t;
    hide();
    bubble.textContent = 'Attach here';
    dock.replaceChildren(el('span', '', 'Select replacement text'));
    if (hasFigures) dock.append(pin);
    dock.append(button('Cancel', () => finishMove()));
  }
  function finishMove(location) {
    const t = moving;
    moving = null;
    getSelection().removeAllRanges();
    bubble.textContent = '+ Comment';
    dock.replaceChildren();
    controls(dock);
    pinMode(false);
    open();
    if (t === draft) {
      if (location) editDraft(location, editor.querySelector('textarea').value);
      editor.querySelector('textarea').focus({preventScroll: true});
    } else if (location) refresh({action: 'reattach', id: t.id, count: t.messages.length, ...location});
  }

  function pinMode(enabled) {
    pinning = enabled;
    document.body.classList.toggle('rv-pinning', enabled);
    pin.textContent = enabled ? 'Cancel pin' : 'Pin diagram';
    pin.setAttribute('aria-pressed', String(enabled));
    bubble.hidden = true;
    if (enabled && matchMedia('(max-width: 920px)').matches && !panel.hidden) {
      hide();
      pinMode(true);
    }
  }

  function heading(node) {
    return (node.closest('section')?.querySelector('h2') || page.querySelector('h1')).textContent.trim();
  }

  // Selection offsets are relative to the first element on the source line.
  // This also handles phrases spanning links, inline code and table cells.
  function selected() {
    const sel = getSelection();
    if (sel.isCollapsed || !sel.rangeCount || page.hidden || pinning) return;
    const r = sel.getRangeAt(0);
    if (!page.contains(r.commonAncestorContainer) || !r.toString().trim()) return;
    // A whole paragraph selection may begin at an element boundary.
    const first = r.startContainer.childNodes[r.startOffset] || r.startContainer;
    const start = first.nodeType === Node.ELEMENT_NODE ? first : first.parentElement;
    const card = start.closest('.field-card');
    let node = start.closest('[data-rv]');
    if (card) {
      const resource = card.dataset.resource;
      const key = ['local', 'gateway'].includes(resource) && page.querySelector('.binding-model')
        ? (resource === 'local' ? 'binding-model' : 'binding-root')
        : (resource === 'gateway' ? 'binding-root' : resource);
      const source = page.querySelector('.' + CSS.escape(key) + ' pre[data-rv]');
      if (source) node = source;
    }
    if (!node || node.closest('svg')) return;
    const line = Number(node.dataset.rv);
    const prefix = r.cloneRange();
    if (card) prefix.setStartBefore(card.querySelector('pre'));
    else prefix.setStartBefore(page.querySelector('[data-rv="' + line + '"]'));
    prefix.setEnd(r.startContainer, r.startOffset);
    const delta = start.closest('pre') ? prefix.toString().split('\n').length - 1 : 0;
    return {page: file, line, delta, start: prefix.toString().length, quote: r.toString(), heading: heading(node)};
  }
  function positionBubble() {
    if (!selection || !getSelection().rangeCount || pinning || page.hidden) {
      bubble.hidden = true;
      return;
    }
    const rect = getSelection().getRangeAt(0).getBoundingClientRect();
    const visibleHeight = document.body.classList.contains('rv-open') && matchMedia('(max-width: 920px)').matches
      ? panel.getBoundingClientRect().top : innerHeight;
    bubble.hidden = rect.bottom <= 0 || rect.top >= visibleHeight;
    if (bubble.hidden) return;
    bubble.style.left = Math.max(8, Math.min(innerWidth - bubble.offsetWidth - 8, rect.right - 40)) + 'px';
    bubble.style.top = (rect.top > 55 ? rect.top - 45 : rect.bottom + 5) + 'px';
  }
  document.addEventListener('selectionchange', () => {
    selection = selected();
    positionBubble();
  });
  bubble.onmousedown = e => e.preventDefault();
  addEventListener('scroll', positionBubble, {passive: true});
  addEventListener('resize', positionBubble, {passive: true});
  addEventListener('keydown', e => {
    if (preview.open) return;
    if (e.key === 'Escape') {
      if (moving) finishMove();
      else if (pinning) pinMode(false);
      else if (draft && !editor.querySelector('textarea').value) cancel();
      else hide();
    }
    if ((e.ctrlKey || e.metaKey) && e.altKey && e.key.toLowerCase() === 'm' && selected()) {
      e.preventDefault();
      compose(selected());
    }
  });

  function locate(t) {
    if (t.stale) return;
    let first = page.querySelector('[data-rv="' + (t.anchor || t.line) + '"]');
    if (!first) return;
    if (t.pin) {
      if (first.dataset.figure !== t.figure) return null;
      return t.compact ? first.nextElementSibling : first;
    }
    const pre = first.matches('pre') ? first : first.querySelector('pre');
    if (pre && !pre.getClientRects().length) {
      const live = [...page.querySelectorAll('.field-card pre')].find(n => n.textContent === pre.textContent);
      if (live) first = live;
    }
    const walker = document.createTreeWalker(page, NodeFilter.SHOW_TEXT);
    walker.currentNode = first;
    const range = new Range();
    let offset = t.start, end = offset + t.quote.length;
    for (let n = walker.nextNode(); n; n = walker.nextNode()) {
      if (offset >= 0 && offset < n.length) range.setStart(n, offset);
      if (end <= n.length) {
        range.setEnd(n, end);
        return range.toString() === t.quote ? range : null;
      }
      offset -= n.length;
      end -= n.length;
    }
  }
  function paint() {
    const normal = [], focus = [];
    pins.replaceChildren();
    anchors.clear();
    const all = draft ? [...threads, draft] : threads;
    for (const t of all.filter(onPage)) {
      const anchor = locate(t);
      if (!anchor) continue;
      anchors.set(t.id, anchor);
      if (t.resolved && t.id !== active) continue;
      const focused = t === draft || t.id === active;
      if (!t.pin) {
        (focused ? focus : normal).push(anchor);
        continue;
      }
      const marker = button('', () => go(t), 'rv-marker' + (focused ? ' rv-current' : ''));
      marker.title = t.messages?.[0].text || 'New comment';
      marker.setAttribute('aria-label', marker.title);
      marker.disabled = t === draft;
      marker.anchor = anchor;
      marker.point = t.pin;
      pins.append(marker);
    }
    if (CSS.highlights) {
      CSS.highlights.set('review', new Highlight(...normal));
      CSS.highlights.set('review-focus', new Highlight(...focus));
    }
    positionPins();
  }
  function positionPins() {
    for (const marker of pins.children) {
      const box = marker.anchor.getBoundingClientRect();
      const [x, y] = marker.point;
      const left = box.left + x * box.width, top = box.top + y * box.height;
      const clip = marker.anchor.closest('.scroll')?.getBoundingClientRect();
      marker.hidden = !box.width || page.hidden || (clip && (left < clip.left || left > clip.right));
      marker.style.left = (scrollX + left) + 'px';
      marker.style.top = (scrollY + top) + 'px';
    }
  }
  new ResizeObserver(positionPins).observe(page);
  page.addEventListener('scroll', positionPins, true);
  page.addEventListener('click', e => {
    if (pinning) {
      const svg = e.target.closest('.scroll svg');
      if (!svg) return;
      const original = svg.dataset.figure ? svg : svg.previousElementSibling;
      if (!original?.dataset.rv) return;
      e.preventDefault();
      e.stopImmediatePropagation();
      const box = svg.getBoundingClientRect();
      const x = (e.clientX - box.left) / box.width, y = (e.clientY - box.top) / box.height;
      if (!(x >= 0 && y >= 0 && x <= 1 && y <= 1)) return;
      const label = e.target.closest('text, [aria-label]:not(svg)')?.textContent.trim();
      const figure = original.dataset.figure;
      pinMode(false);
      compose({page: file, line: Number(original.dataset.rv), compact: svg !== original, pin: [x, y], figure,
        quote: 'Diagram · ' + figure + (label ? ' / ' + label.slice(0, 120) : ''), heading: heading(svg)});
    } else if (!moving && getSelection().isCollapsed && !e.target.closest('a, button, summary, svg')) {
      for (const [id, r] of anchors) {
        if (id && r instanceof Range && [...r.getClientRects()].some(rect =>
          rect.left <= e.clientX && rect.right >= e.clientX && rect.top <= e.clientY && rect.bottom >= e.clientY)) {
          go(threads.find(t => t.id === id));
          break;
        }
      }
    }
  }, true);

  function go(t) {
    if (moving) return;
    if (!onPage(t) || page.hidden) {
      location.href = '/' + t.page + '?review=' + t.id;
      return;
    }
    open();
    active = t.id;
    const url = new URL(location.href);
    url.searchParams.set('review', active);
    history.replaceState(history.state, '', url);
    resolved = t.resolved;
    render();
    const anchor = anchors.get(active);
    const node = anchor instanceof Range ? anchor.startContainer.parentElement : anchor;
    for (let n = node; n; n = n.parentElement) if (n.tagName === 'DETAILS') n.open = true;
    node?.scrollIntoView({block: 'center', inline: 'nearest'});
    positionPins();
    const card = list.querySelector('.rv-active');
    if (card) {
      const item = card.getBoundingClientRect(), view = list.getBoundingClientRect();
      if (item.bottom > view.bottom || item.height > view.height) list.scrollTop += item.bottom - view.bottom + 12;
      else if (item.top < view.top) list.scrollTop += item.top - view.top - 12;
    }
  }

  function form(t, dismiss) {
    const reply = !!t.id;
    const id = t.id || commentKey;
    const detached = !reply && t.stale;
    const form = el('form', 'rv-form');
    const input = el('textarea', '');
    input.placeholder = reply ? 'Write a reply…' : 'Write a comment…';
    input.setAttribute('aria-label', input.placeholder);
    input.rows = reply ? 2 : 4;
    input.maxLength = 8000;
    input.value = slot(id).value?.text || '';
    const note = el('small', 'rv-draft');
    const save = el('button', '', reply ? 'Save reply' : 'Save comment');
    save.type = 'submit';
    const send = button('Send to agent', deliver, 'rv-primary');
    const change = () => reply
      ? {action: 'reply', id: t.id, text: input.value}
      : {...t, action: 'comment', text: input.value};
    function deliver() {
      if (busy || detached) return;
      const text = input.value.trim();
      const action = text ? change() : {action: 'send', id: t.id, count: t.messages.length, binding};
      previewSend([{...t, text: text || messagesOf(t).at(-1).text}], action);
    }
    function updateForm() {
      const writing = !!input.value.trim();
      save.disabled = detached || !writing;
      send.hidden = detached || !target || !synced || (reply && t.batch === 'unavailable');
      save.className = send.hidden ? 'rv-primary' : '';
      send.disabled = !writing && (!reply || t.batch !== 'ready');
      note.hidden = !input.value;
      const {storage} = slot(id);
      note.textContent = storage === 'browser' ? 'Draft saved in this browser'
        : storage === 'tab' ? 'Draft saved in this tab only' : 'Draft in memory · keep this tab open';
    }
    input.oninput = () => {
      keep(id, input.value ? {...(reply ? {} : draftAnchor), text: input.value} : null);
      updateForm();
    };
    input.onkeydown = e => {
      if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') form.requestSubmit();
    };
    form.onsubmit = e => {
      e.preventDefault();
      if (busy || detached || !input.value.trim()) return;
      refresh(change());
    };
    form.append(input, note);
    if (dismiss) form.append(button('Discard', dismiss));
    if (detached) form.append(button('Reattach', () => reattach(t), 'rv-primary'));
    save.hidden = !!detached;
    form.append(save, send);
    form.update = updateForm;
    updateForm();
    return form;
  }

  function cancel() {
    keep(commentKey, null);
    draft = null;
    draftAnchor = null;
    editor.replaceChildren();
    updateBatch();
    paint();
  }
  function compose(target) {
    if (!target) return;
    if (moving) {
      if (moving === draft || confirm('Reattach thread #' + moving.id + ' here?\n\n' + target.quote)) finishMove(target);
      return;
    }
    open();
    if (draft && editor.querySelector('textarea').value) {
      editor.querySelector('textarea').focus();
      status.textContent = 'Save or discard your draft first.';
      return;
    }
    active = null;
    const url = new URL(location.href);
    url.searchParams.delete('review');
    history.replaceState(history.state, '', url);
    editDraft(target);
    editor.querySelector('textarea').focus({preventScroll: true});
  }

  // Keep the original signature even while editing a detached draft. A line
  // number alone can point at a different paragraph after a rebuild.
  let draftAnchor;
  function candidates(hash, inner, delta) {
    const matches = [];
    hashes.forEach((value, i) => {
      if (value === hash && hashes[i + delta] === inner) matches.push(i + 1);
    });
    return matches;
  }
  function editDraft(target, text, previous) {
    const {line, delta = 0} = target;
    const hash = hashes[line - 1], inner = hashes[line - 1 + delta];
    draftAnchor = previous || {target, hash, inner, pageHash, unique: candidates(hash, inner, delta).length === 1};
    if (text && !previous) keep(commentKey, {...draftAnchor, text});
    draft = target;
    bubble.hidden = true;
    getSelection().removeAllRanges();
    editor.replaceChildren(el('blockquote', '', target.quote));
    if (target.stale) editor.append(el('small', 'rv-changed', 'The original location is unclear. Reattach this draft to text or a diagram.'));
    editor.append(form(target, cancel));
    render();
  }
  function restoreDraft(saved) {
    const {target, hash, inner, unique} = saved;
    if (target?.page !== file || typeof target.quote !== 'string' || typeof saved.text !== 'string') return;
    const matches = candidates(hash, inner, target.delta || 0);
    const line = saved.pageHash === pageHash ? target.line : unique && matches.length === 1 && matches[0];
    const next = {...target, line};
    const anchor = line && locate(next);
    if (anchor) next.heading = heading(page.querySelector('[data-rv="' + line + '"]'));
    editDraft(anchor ? next : {...target, stale: true}, saved.text, saved);
  }

  function updateQueue(jobs) {
    if (JSON.stringify(queue) === JSON.stringify(jobs)) return;
    const newIssue = jobs.some(j => j.issue && !queue.some(old => old.id === j.id && old.issue));
    queue = jobs;
    const paused = queue.filter(j => j.issue).length;
    const waiting = queue.length - paused;
    queueTitle.textContent = ['Send queue', waiting && waiting + ' waiting', paused && paused + ' paused']
      .filter(Boolean).join(' · ');
    outbox.hidden = !queue.length;
    if (!queue.length || newIssue) outbox.open = newIssue;
    queueList.replaceChildren();
    for (const job of queue) {
      const row = el('li', '');
      const many = job.threads.length > 1;
      const recipient = job.pane + ' · ' + (many ? job.threads.length + ' threads' : '1 thread');
      row.append(el('strong', '', recipient));
      const cancel = button(job.issue ? 'Remove' : many ? 'Cancel batch' : 'Cancel send',
        () => refresh({action: 'cancel', job: job.id}));
      cancel.setAttribute('aria-label', cancel.textContent + ' for ' + recipient);
      row.append(cancel);
      if (job.issue) row.append(el('small', 'rv-changed', job.issue));
      const details = el('details', '');
      details.append(el('summary', '', 'View comments' + (job.instructions ? ' and instructions' : '')));
      if (job.instructions) details.append(el('p', 'rv-text', job.instructions));
      for (const id of job.threads) {
        const t = threads.find(thread => thread.id === id);
        if (t) details.append(button('#' + id.slice(0, 5) + ' · ' + t.heading, () => {
          outbox.open = false;
          go(t);
        }));
      }
      row.append(details);
      queueList.append(row);
    }
  }
  function updateBatch() {
    const ready = pending();
    const selected = ready.filter(t => chosen.get(t.id) === t.messages.length);
    chosen.clear();
    for (const t of selected) chosen.set(t.id, t.messages.length);
    tabWrite(selectionKey, [...chosen]);
    footer.hidden = !!draft || !threads.length || !revision;
    batch.hidden = !target || resolved || !!draft || !ready.length;
    selectAll.textContent = chosen.size === ready.length ? 'Clear selection' : 'Select all · ' + ready.length;
    selectAll.title = 'Select or clear unsent comments across all pages';
    sendBatch.textContent = 'Send selected · ' + chosen.size;
    sendBatch.disabled = !synced || !chosen.size;
  }
  function previewClear() {
    if (busy || !threads.length) return;
    const expected = revision;
    const title = el('h2', '', 'Clear all comments?');
    title.id = 'rv-preview-title';
    const done = threads.filter(t => t.resolved).length;
    const pages = new Set(threads.map(t => t.page)).size;
    const scope = el('p', 'rv-scope', (threads.length - done) + ' open · ' + done + ' resolved · ' +
      pages + (pages === 1 ? ' page' : ' pages'));
    const summary = el('p', '', 'This permanently deletes all threads and replies across all pages in this local review.');
    preview.replaceChildren(title, scope, summary);
    if (queue.length) preview.append(el('p', '', 'This also clears the send queue and its instructions.'));
    if (threads.some(t => slot(t.id).value)) preview.append(el('p', '', 'Reply drafts in this browser will also be discarded.'));
    if (threads.some(t => t.dispatched)) {
      preview.append(el('p', '', 'Work already sent to an agent continues. Further replies to these threads cannot be saved.'));
    }
    const actions = el('div', 'rv-form');
    const cancelButton = button('Cancel', () => preview.close());
    const confirm = button('Clear all comments', async () => {
      cancelButton.disabled = confirm.disabled = true;
      confirm.textContent = 'Clearing…';
      preview.oncancel = e => e.preventDefault();
      try {
        await refresh({action: 'clear', revision: expected}, {inDialog: true});
      } catch (error) {
        await refresh();
        status.textContent = error.message;
      } finally {
        preview.oncancel = null;
        preview.close();
        if (!threads.length) filter.focus();
      }
    }, 'rv-danger');
    actions.append(cancelButton, confirm);
    preview.append(actions);
    preview.showModal();
  }
  function previewBatch() {
    if (busy || !synced) return;
    const items = pending().filter(t => chosen.get(t.id) === t.messages.length);
    if (!items.length) return;
    if (items.some(t => slot(t.id).value?.text?.trim())) {
      status.textContent = 'Save or clear the draft reply on the selected thread first.';
      return;
    }
    const selection = Object.fromEntries(items.map(t => [t.id, t.messages.length]));
    previewSend(items, {action: 'batch', threads: selection, binding});
  }
  function previewSend(items, action) {
    const recipient = binding;
    const title = el('h2', '', items.length === 1 ? 'Send comment?' : 'Send comments?');
    title.id = 'rv-preview-title';
    const pages = new Set(items.map(t => t.page)).size;
    const scope = el('p', 'rv-scope', target + ' · ' + items.length +
      (items.length === 1 ? ' thread' : ' threads') + ' · ' + pages + (pages === 1 ? ' page' : ' pages'));
    const summary = el('p', '', items.every(t => t.stale)
      ? 'Earlier quotes are for replies only. Reattach a quote before requesting an edit.'
      : 'The agent answers questions, makes clearly requested local edits and asks when your intent is unclear.');
    const rows = el('ol', '');
    for (const t of items) {
      const row = el('li', '');
      const where = t.file ? t.file + ':' + t.line : t.heading;
      const text = t.text || messagesOf(t).at(-1).text;
      row.append(el('small', '', where + (t.stale ? ' · reply only' : '')), el('p', '', text));
      rows.append(row);
    }
    const field = el('label', 'rv-instructions', 'Overall instructions');
    const instructions = el('textarea', '');
    instructions.rows = 3;
    instructions.maxLength = 8000;
    instructions.placeholder = 'Suggest wording first. Keep each reply under three sentences.';
    field.append(el('span', '', 'Optional · this send only'), instructions);
    const error = el('p', 'rv-delivery-error');
    error.setAttribute('role', 'alert');
    error.hidden = true;
    const actions = el('div', 'rv-form');
    const cancelButton = button('Cancel', () => preview.close());
    let saved = false;
    const send = button('Send', async () => {
      if (busy || send.disabled) return;
      cancelButton.disabled = send.disabled = instructions.disabled = true;
      preview.oncancel = e => e.preventDefault();
      send.textContent = 'Sending…';
      error.hidden = true;
      try {
        // A busy agent can reject delivery after a successful local save.
        // Retry the saved message without adding a duplicate reply.
        if (action.action === 'comment' || action.action === 'reply') {
          const thread = await refresh(action, {inDialog: true});
          action = {action: 'send', id: thread.id, count: thread.messages.length, binding: recipient};
          saved = true;
        }
        await refresh({...action, instructions: instructions.value.trim()}, {inDialog: true});
        preview.close();
      } catch (e) {
        error.textContent = (saved ? 'Saved locally. ' : '') + e.message;
        error.hidden = false;
      } finally {
        preview.oncancel = null;
        cancelButton.disabled = send.disabled = instructions.disabled = false;
        send.textContent = 'Send';
      }
    }, 'rv-primary');
    actions.append(cancelButton, send);
    const delivery = el('p', 'rv-delivery', 'If the agent is busy, this send waits in the local queue.');
    preview.replaceChildren(title, scope, summary, rows, field, delivery, error, actions);
    preview.showModal();
  }

  function card(t) {
    const current = active === t.id;
    const box = el('article', 'rv-card' + (current ? ' rv-active' : ''));
    const where = onPage(t) ? t.heading : t.page.replace('.html', '') + ' / ' + t.heading;
    const jump = button('', () => go(t), 'rv-jump');
    jump.append(el('small', '', where), el('blockquote', '', t.quote));
    const meta = el('div', 'rv-meta');
    meta.append(el('small', '', '#' + t.id.slice(0, 5)));
    if (target && t.batch === 'ready') {
      const select = el('label', 'rv-select', 'Select');
      const checkbox = el('input', '');
      checkbox.type = 'checkbox';
      checkbox.checked = chosen.has(t.id);
      checkbox.setAttribute('aria-label', 'Select comment ' + t.id.slice(0, 5));
      checkbox.onchange = () => {
        if (checkbox.checked) chosen.set(t.id, t.messages.length);
        else chosen.delete(t.id);
        updateBatch();
      };
      select.prepend(checkbox);
      meta.append(select);
    }
    box.append(meta, jump);
    const source = el('div', 'rv-source', t.file + ':' + t.line + (t.renderer ? ' · renderer' : ''));
    box.append(source);
    if (t.embed) box.append(el('div', 'rv-source', 'In ' + t.embed + ':' + t.embedLine));
    if (current && t.previous?.length) {
      const history = el('details', 'rv-history');
      history.append(el('summary', '', 'Previous quotes'));
      for (const old of t.previous) history.append(el('blockquote', '', old.quote));
      box.append(history);
    }
    if (t.stale) {
      const hint = current && !t.resolved ? ' Replies only until you reattach the quote.' : '';
      box.append(el('small', 'rv-changed', 'Quote from an earlier version.' + hint));
    } else if (onPage(t) && !anchors.has(t.id)) {
      box.append(el('small', 'rv-changed', 'Could not locate this quote in the rendered page.'));
    }
    const messages = messagesOf(t);
    for (const msg of current ? messages : messages.slice(-1)) {
      box.append(el('strong', 'rv-author', msg.author), el('p', 'rv-text', msg.text));
    }
    const actions = el('div', 'rv-actions');
    const job = queue.find(j => j.threads.includes(t.id));
    if (job) {
      const queued = (job.issue ? 'Paused' : 'Queued') + ' · ' + job.pane;
      const label = job.threads.length > 1 ? queued + ' · batch of ' + job.threads.length : queued;
      box.append(el('small', job.issue ? 'rv-changed' : 'rv-pending', label));
      actions.append(button('View queue', () => {
        outbox.open = true;
        queueTitle.focus();
        queueList.children[queue.indexOf(job)].scrollIntoView({block: 'nearest'});
      }));
    }
    if (t.batch === 'ready') box.append(el('small', 'rv-pending', target ? 'Saved locally · not sent' : 'Saved locally · connect Herdr to send'));
    if (t.batch === 'sent') box.append(el('small', 'rv-sent', 'Sent · awaiting reply'));
    if (t.batch === 'answered') box.append(el('small', 'rv-sent', 'Agent replied'));
    if (!current) {
      const label = slot(t.id).value?.text && !resolved ? 'Resume reply' : 'View thread';
      actions.append(button(label + (messages.length > 1 ? ' · ' + messages.length : ''), () => go(t)));
    }
    if (!job && current && !t.resolved && t.stale && !draft) {
      actions.append(button('Reattach', () => reattach(t)));
    }
    if (!job) actions.append(button(t.resolved ? 'Reopen' : '✓ Resolve', () => refresh({action: t.resolved ? 'reopen' : 'resolve', id: t.id})));
    box.append(actions);
    if (current && !resolved && !job) box.append(form(t));
    return box;
  }
  function render() {
    paint();
    updateBatch();
    const previousTop = list.scrollTop;
    list.replaceChildren();
    count.textContent = 'Comments · ' + threads.filter(t => !t.resolved).length;
    filter.textContent = resolved ? 'Open' : 'Resolved';
    const visible = threads.filter(t => t.resolved === resolved).reverse();
    for (const local of [true, false]) {
      const group = visible.filter(t => onPage(t) === local);
      if (!group.length) continue;
      list.append(el('div', 'rv-label', (local ? 'This page' : 'Other pages') + ' · ' + group.length));
      for (const t of group) list.append(card(t));
    }
    list.scrollTop = previousTop;
    if (!visible.length && !draft) {
      list.append(el('strong', 'rv-empty', resolved ? 'No resolved comments' : 'Start a review'));
      if (!resolved) list.append(el('p', 'rv-help', 'Select a passage and choose Comment.' +
        (hasFigures ? ' To mark a specific part of a figure, choose Pin diagram and click it.' : '')));
    }
  }

  async function request(change) {
    const headers = {'X-Page-Review': '1', 'X-Revision': version, 'Content-Type': 'application/json'};
    const result = await fetch('/__review', {method: change ? 'POST' : 'GET', headers, body: JSON.stringify(change)});
    if (!result.ok) throw Error('Review server unavailable.');
    const data = await result.json();
    if (data.error?.startsWith('Page updated.')) {
      throw Error(preview.open ? 'Close this preview to load the updated page. Review your draft before sending.'
        : 'Page updated. Review the refreshed page before submitting.');
    }
    if (data.error) throw Error(data.error);
    return data;
  }

  async function refresh(change, {inDialog = false} = {}) {
    if (busy) return;
    busy = true;
    const writing = change?.action === 'comment' ? editor.querySelector('textarea')
      : change?.action === 'reply' ? list.querySelector('textarea') : null;
    if (writing) writing.readOnly = true;
    try {
      const data = await request(change);
      if (change?.action === 'reply') keep(change.id, null);
      if (!change && revision === data.revision && synced === data.connected && list.children.length
          && count.textContent !== 'Review offline' && JSON.stringify(data.threads) === JSON.stringify(threads)) return;
      status.textContent = data.connected ? 'Local review  ·  Hunk ' + data.session.slice(0, 8) : 'Saved locally · Hunk sync pending';
      synced = data.connected;
      if (data.binding) {
        binding = data.binding;
        target = binding.agent + ' · ' + binding.pane;
        tabWrite('review-herdr', binding);
        copy.hidden = false;
        connection.open = false;
        errorMessage.textContent = '';
      }
      help.textContent = data.environment
        ? 'Choose an agent in ' + data.environment + '. Find its name or pane ID with herdr agent list. Review the list before sending a batch.'
        : 'To send a thread to an agent, start make review inside Herdr.';
      bind.hidden = !data.environment;
      agent.textContent = target ? 'Herdr · ' + data.environment + ' / ' + target : 'Connect Herdr';
      editor.querySelector('form')?.update();
      if (data.delivery) {
        const job = data.queue.find(item => item.id === data.delivery);
        status.textContent = job?.issue ? 'Check the send queue.' : job ? 'Queued for ' + target : 'Sent to ' + target;
      }
      if (change?.action === 'cancel') status.textContent = 'Removed from queue. Comments kept.';
      if (change?.action === 'reattach') status.textContent = 'Thread reattached · no message sent';
      if (change?.action === 'clear') status.textContent = 'All comments cleared.';
      status.title = 'hunk session comment list ' + data.session + ' --type all --json';
      if (change?.action === 'comment') cancel();
      if (!data.threads.length && (threads.length || active)) {
        active = null;
        resolved = false;
        for (const t of threads) keep(t.id, null);
        const url = new URL(location.href);
        url.searchParams.delete('review');
        history.replaceState(history.state, '', url);
      }
      revision = data.revision;
      threads = data.threads;
      updateQueue(data.queue);
      if (data.id) active = data.id;
      if (data.delivery || change?.action === 'cancel') return render();
      const selectedThread = threads.find(t => t.id === active);
      if (selectedThread && (!change || ['comment', 'reply', 'connect', 'reattach'].includes(change.action))) {
        if (change || !list.children.length) go(selectedThread);
        else render();
      } else {
        if (change) active = null;
        render();
      }
      return selectedThread;
    } catch (error) {
      if (inDialog) throw error;
      if (change?.action === 'connect') {
        errorMessage.textContent = error.message;
        connection.open = true;
        if (!binding) {
          tabWrite('review-herdr', null);
          open();
          setTimeout(() => refresh(), 0);
        }
      } else status.textContent = error.message;
      if (!change) count.textContent = 'Review offline';
    } finally {
      if (writing) writing.readOnly = false;
      busy = false;
    }
  }
  if (incoming || tabRead('review-open', false)) open();
  const warning = el('div', 'rv rv-warning');
  warning.hidden = true;
  document.body.append(warning);

  // Never replay a save or send. History state can carry a draft through a
  // live reload even when both browser storage areas are unavailable.
  let composing = false, typed = 0, reloading = false;
  document.addEventListener('compositionstart', () => { composing = true; });
  document.addEventListener('compositionend', () => { composing = false; });
  document.addEventListener('input', () => { typed = Date.now(); });
  function rememberView() {
    const input = document.activeElement;
    const view = {project, page: file, hidden: panel.hidden, resolved, top: scrollY, list: list.scrollTop, memory: [],
      editor: editor.scrollTop, empty: draft && !slot(commentKey).value ? draftAnchor : null};
    for (const [id, d] of drafts) {
      if (d.value && d.storage === 'memory') view.memory.push([id, d.value]);
    }
    if (input.matches('.rv-panel textarea')) {
      view.focus = editor.contains(input) ? commentKey : active;
      view.caret = [input.selectionStart, input.selectionEnd, input.selectionDirection];
      view.input = input.scrollTop;
      const rect = anchors.get(view.focus === commentKey ? undefined : active)?.getBoundingClientRect();
      if (rect?.bottom > 0 && rect.top < innerHeight) view.quoteTop = rect.top;
    }
    history.replaceState({...history.state, reviewView: view}, '', location.href);
  }
  function restoreView() {
    const view = resume;
    const local = slot(commentKey).value;
    if (view) history.replaceState({...history.state, reviewView: null}, '', location.href);
    if (local || view?.empty) {
      if (!view?.hidden) open();
      restoreDraft(local || {...view.empty, text: ''});
    }
    if (!view) return;
    if (view.hidden) hide();
    else open();
    if (view.resolved !== resolved) {
      resolved = view.resolved;
      render();
    }
    const quote = anchors.get(view.focus === commentKey ? undefined : active);
    const top = view.quoteTop != null && quote
      ? scrollY + quote.getBoundingClientRect().top - view.quoteTop : view.top;
    scrollTo({top, behavior: 'instant'});
    list.scrollTop = view.list;
    editor.scrollTop = view.editor;
    if (view.focus) {
      const input = view.focus === commentKey ? editor.querySelector('textarea')
        : view.focus === active && list.querySelector('textarea');
      if (input) {
        input.focus({preventScroll: true});
        input.setSelectionRange(...view.caret);
        input.scrollTop = view.input;
      }
    }
  }
  function canReload() {
    return !document.hidden && !busy && !preview.open && !moving && !pinning && !selection &&
      !composing && Date.now() - typed > 650 && document.activeElement !== address && !reloading;
  }
  async function checkVersion() {
    if (!canReload()) return;
    try {
      const data = await (await fetch('/__version')).json();
      if (!canReload()) return;
      if (data.version !== version && !data.error) {
        try { rememberView(); }
        catch {
          warning.hidden = false;
          warning.textContent = 'Live reload paused. The browser could not preserve this review.';
          return;
        }
        reloading = true;
        location.reload();
        return;
      }
      warning.hidden = !data.error;
      warning.textContent = data.error || '';
    } catch {
      warning.hidden = false;
      warning.textContent = 'Waiting for the local review server…';
    }
  }
  setInterval(checkVersion, 1300);
  document.addEventListener('visibilitychange', checkVersion);
  // A link selects a recipient only. Sending feedback always requires a separate click.
  const saved = tabRead('review-herdr', null);
  let initial;
  if (incoming) {
    const request = {action: 'connect', target: params.get('herdr')};
    for (const key of ['session', 'key']) if (params.has(key)) request[key] = params.get(key);
    for (const key of ['herdr', 'session', 'key']) params.delete(key);
    history.replaceState(history.state, '', reviewURL.href);
    initial = refresh(request);
  } else if (saved) {
    initial = refresh({action: 'connect', target: saved.pane, session: saved.session, key: saved.key});
  } else initial = refresh();
  initial.then(restoreView);
  let nextPoll = 0;
  setInterval(() => {
    if (document.hidden || panel.hidden || preview.open || draft || list.querySelector('textarea')?.value) return;
    if (queue.length || Date.now() >= nextPoll) {
      nextPoll = Date.now() + 10000;
      refresh();
    }
  }, 2000);
})();
