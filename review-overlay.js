/* HTML Review Loop overlay — self-contained comment mode for local HTML files.
   Injected inline before </body> by inject.py. No dependencies. */
(() => {
  if (window.__reviewOverlayLoaded) return;
  window.__reviewOverlayLoaded = true;

  const PORT = window.__REVIEW_PORT || 4747;
  const VERSION = window.__REVIEW_VERSION || '0';
  const EDIT = !!window.__REVIEW_EDIT;
  const KEY = 'htmlReview:' + (window.__REVIEW_KEY || location.pathname);
  const TOKEN = window.__REVIEW_TOKEN || '';

  // fresh slate when the review version changes
  let store = { version: VERSION, comments: [] };
  try {
    const prev = JSON.parse(localStorage.getItem(KEY) || 'null');
    if (prev && prev.version === VERSION) store = prev;
  } catch (e) {}
  const comments = store.comments;

  let mode = false;
  let drawMode = false;
  let editPref = true;   // the ✏️ Edit toggle's state — editing is the default (served mode)
  let hoverEl = null;

  /* ---------- styles ---------- */
  const css = document.createElement('style');
  css.textContent = `
  .rv-ui, .rv-ui * { box-sizing: border-box; font-family: -apple-system, Helvetica, sans-serif !important; }
  #rv-bar { position: fixed; bottom: 18px; right: 18px; z-index: 2147483000; display: flex; gap: 8px; }
  .rv-btn { border: none; border-radius: 999px; padding: 10px 16px; font-size: 14px; font-weight: 600;
    cursor: pointer; box-shadow: 0 2px 10px rgba(0,0,0,.25); }
  #rv-toggle { background: #1f1f1f; color: #fff; }
  #rv-toggle.rv-on { background: #c2543a; }
  #rv-draw { background: #1f1f1f; color: #fff; }
  #rv-draw.rv-on { background: #2f6fb0; }
  #rv-edit { background: #1f1f1f; color: #fff; }
  #rv-edit.rv-on { background: #3a8f5f; }
  #rv-done { background: #fff; color: #1f1f1f; display: none; }
  #rv-canvas { position: absolute; top: 0; left: 0; z-index: 2147482998; display: none; cursor: crosshair; }
  #rv-canvas.rv-on { display: block; }
  #rv-drawbar { position: fixed; top: 14px; left: 50%; transform: translateX(-50%); z-index: 2147483003;
    background: #1f1f1f; border-radius: 12px; padding: 8px 10px; display: none; gap: 6px; align-items: center;
    box-shadow: 0 4px 20px rgba(0,0,0,.35); }
  #rv-drawbar.rv-on { display: flex; }
  #rv-drawbar button { border: none; border-radius: 7px; padding: 7px 11px; font-size: 13px; font-weight: 600;
    cursor: pointer; background: #3a3a3a; color: #fff; }
  #rv-drawbar button.rv-tool-on { background: #2f6fb0; }
  #rv-drawbar .rv-sep { width: 1px; height: 22px; background: #555; margin: 0 3px; }
  #rv-drawbar input { border: none; border-radius: 7px; padding: 7px 10px; font-size: 13px; width: 200px; }
  #rv-drawbar #rv-draw-save { background: #c2543a; }
  .rv-hl { outline: 2px solid #c2543a !important; outline-offset: 2px; background-color: rgba(194,84,58,.08) !important; cursor: crosshair !important; }
  .rv-pin { position: absolute; z-index: 2147482999; width: 22px; height: 22px; border-radius: 50% 50% 50% 4px;
    background: #c2543a; color: #fff; font: 700 12px/22px -apple-system, sans-serif; text-align: center;
    cursor: pointer; box-shadow: 0 1px 6px rgba(0,0,0,.35); }
  #rv-box { position: absolute; z-index: 2147483001; width: 280px; background: #fff; border-radius: 10px;
    box-shadow: 0 4px 24px rgba(0,0,0,.3); padding: 10px; display: none; }
  #rv-box textarea { width: 100%; height: 70px; border: 1px solid #ccc; border-radius: 6px; padding: 6px;
    font-size: 13px; resize: vertical; }
  #rv-box .rv-row { display: flex; gap: 6px; margin-top: 6px; justify-content: flex-end; }
  #rv-box .rv-row button { border: none; border-radius: 6px; padding: 6px 12px; font-size: 12px; font-weight: 600; cursor: pointer; }
  #rv-save { background: #c2543a; color: #fff; }
  #rv-cancel { background: #eee; }
  #rv-del { background: #eee; color: #a00; margin-right: auto; display: none; }
  #rv-toast { position: fixed; bottom: 70px; right: 18px; z-index: 2147483002; background: #1f1f1f; color: #fff;
    padding: 8px 14px; border-radius: 8px; font-size: 13px; opacity: 0; transition: opacity .3s; pointer-events: none; }
  #rv-undo { background: #1f1f1f; color: #fff; display: none; }
  body.rv-edit-on [data-rv-edit]:hover { outline: 2px dashed rgba(31,31,31,.45) !important; outline-offset: 3px; }
  body.rv-edit-on [data-rv-edit]:focus { outline: 2px solid #2f6fb0 !important; outline-offset: 3px; }
  `;
  document.head.appendChild(css);

  /* ---------- UI ---------- */
  const bar = document.createElement('div');
  bar.id = 'rv-bar'; bar.className = 'rv-ui';
  bar.innerHTML = `<button id="rv-done" class="rv-btn">Done reviewing</button>
    ${EDIT ? '<button id="rv-undo" class="rv-btn">↶ Undo</button>' : ''}
    ${EDIT ? '<button id="rv-edit" class="rv-btn">✏️ Edit</button>' : ''}
    <button id="rv-draw" class="rv-btn">🖊 Draw</button>
    <button id="rv-toggle" class="rv-btn">💬 Comment</button>`;
  document.body.appendChild(bar);

  const drawbar = document.createElement('div');
  drawbar.id = 'rv-drawbar'; drawbar.className = 'rv-ui';
  drawbar.innerHTML = `
    <button data-tool="pen" class="rv-tool-on">✏️ Pen</button>
    <button data-tool="arrow">↗ Arrow</button>
    <button data-tool="box">▭ Box</button>
    <span class="rv-sep"></span>
    <button id="rv-draw-undo">↶ Undo</button>
    <button id="rv-draw-clear">Clear</button>
    <span class="rv-sep"></span>
    <input id="rv-draw-note" placeholder="Optional: what am I looking at?">
    <button id="rv-draw-cancel">Cancel</button>
    <button id="rv-draw-save">Save drawing</button>`;
  document.body.appendChild(drawbar);

  const canvas = document.createElement('canvas');
  canvas.id = 'rv-canvas'; canvas.className = 'rv-ui';
  document.body.appendChild(canvas);

  const box = document.createElement('div');
  box.id = 'rv-box'; box.className = 'rv-ui';
  box.innerHTML = `<textarea id="rv-note" name="rv-note" placeholder="What should change here?"></textarea>
    <div class="rv-row"><button id="rv-del">Delete</button>
    <button id="rv-cancel">Cancel</button><button id="rv-save">Save</button></div>`;
  document.body.appendChild(box);

  const toast = document.createElement('div');
  toast.id = 'rv-toast'; toast.className = 'rv-ui';
  document.body.appendChild(toast);
  let toastTimer;
  function showToast(msg) {
    toast.textContent = msg; toast.style.opacity = '1';
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => (toast.style.opacity = '0'), 2500);
  }

  const toggleBtn = bar.querySelector('#rv-toggle');
  const doneBtn = bar.querySelector('#rv-done');
  const undoBtn = EDIT ? bar.querySelector('#rv-undo') : null;
  const editBtn = EDIT ? bar.querySelector('#rv-edit') : null;
  const ta = box.querySelector('textarea');
  const isUI = el => el && el.closest && (el.closest('.rv-ui') || el.classList.contains('rv-pin'));

  /* ---------- selector generation ---------- */
  function cssPath(el) {
    if (el.id) return '#' + CSS.escape(el.id);
    const parts = [];
    while (el && el.nodeType === 1 && el !== document.body) {
      let part = el.tagName.toLowerCase();
      const cls = [...el.classList].filter(c => !c.startsWith('rv-'))[0];
      if (cls) part += '.' + CSS.escape(cls);
      const parent = el.parentElement;
      if (parent) {
        const sibs = [...parent.children].filter(s => s.tagName === el.tagName);
        if (sibs.length > 1) part += `:nth-of-type(${sibs.indexOf(el) + 1})`;
      }
      parts.unshift(part);
      if (el.id) { parts[0] = '#' + CSS.escape(el.id); break; }
      el = parent;
    }
    return parts.join(' > ');
  }

  /* ---------- comment data ---------- */
  function persist() {
    localStorage.setItem(KEY, JSON.stringify({ version: VERSION, comments }));
  }
  function mdOf(c, i) {
    return `### Comment ${i + 1}\n- Element: <${c.tag}> "${c.text}"\n- Selector: ${c.selector}\n- Note: ${c.note}`;
  }
  function batchMd() {
    return `## Review comments (${document.title || location.pathname})\n\n` +
      comments.map(mdOf).join('\n\n');
  }
  async function copy(text) {
    try { await navigator.clipboard.writeText(text); return true; }
    catch (e) {
      const t = document.createElement('textarea');
      t.value = text; t.className = 'rv-ui';
      document.body.appendChild(t); t.select();
      const ok = document.execCommand('copy');
      t.remove(); return ok;
    }
  }
  // same-origin when served by review-listener.py; localhost only for the
  // file:// inject.py fallback (cross-origin POSTs preflight and can stall)
  const BASE = location.origin.startsWith('http') ? location.origin : `http://localhost:${PORT}`;
  async function post(path, body) {
    try {
      const r = await fetch(`${BASE}/${path}`, {
        method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Review-Token': TOKEN },
        body: JSON.stringify(body),
      });
      return r.ok;
    } catch (e) { return false; }
  }
  async function postSave(oldText, newText, el, occurrence) {
    try {
      const r = await fetch(`${BASE}/save`, {
        method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Review-Token': TOKEN },
        body: JSON.stringify({ old: oldText, new: newText, occurrence: occurrence || 0 }),
      });
      const data = await r.json().catch(() => null);
      if (data && data.ok) showToast('Saved to file ✓');
      else {
        showToast("Couldn't autosave — saved as a comment for Claude to apply");
        // server is reachable but couldn't match the old text — don't lose the
        // reviewer's typed change, hand it to the comment flow pre-filled
        if (el) {
          openBox(el);
          ta.value = newText;
          ta.focus();
        }
      }
    } catch (e) {
      showToast('Claude offline — edit not saved');
    }
  }

  /* ---------- pins ---------- */
  function renderPins() {
    document.querySelectorAll('.rv-pin').forEach(p => p.remove());
    comments.forEach((c, i) => {
      const el = document.querySelector(c.selector);
      if (!el) return;
      const r = el.getBoundingClientRect();
      const pin = document.createElement('div');
      pin.className = 'rv-pin';
      pin.textContent = i + 1;
      pin.style.left = (r.left + window.scrollX - 10) + 'px';
      pin.style.top = (r.top + window.scrollY - 10) + 'px';
      pin.onclick = e => { e.stopPropagation(); openBox(el, c); };
      document.body.appendChild(pin);
    });
    doneBtn.style.display = comments.length ? 'block' : 'none';
  }
  addEventListener('resize', renderPins);

  /* ---------- note box ---------- */
  let boxTarget = null, boxEditing = null;
  function openBox(el, existing) {
    boxTarget = el; boxEditing = existing || null;
    ta.value = existing ? existing.note : '';
    box.querySelector('#rv-del').style.display = existing ? 'block' : 'none';
    const r = el.getBoundingClientRect();
    box.style.left = Math.min(r.left + window.scrollX, window.scrollX + innerWidth - 300) + 'px';
    box.style.top = (r.bottom + window.scrollY + 8) + 'px';
    box.style.display = 'block';
    ta.focus();
  }
  function closeBox() { box.style.display = 'none'; boxTarget = boxEditing = null; }

  box.querySelector('#rv-cancel').onclick = closeBox;
  box.querySelector('#rv-del').onclick = () => {
    if (boxEditing) {
      comments.splice(comments.indexOf(boxEditing), 1);
      persist(); renderPins();
    }
    closeBox();
  };
  box.querySelector('#rv-save').onclick = saveComment;
  ta.addEventListener('keydown', e => {
    if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) saveComment();
    if (e.key === 'Escape') closeBox();
  });

  async function saveComment() {
    const note = ta.value.trim();
    if (!note || !boxTarget) return closeBox();
    let c;
    if (boxEditing) { c = boxEditing; c.note = note; }
    else {
      c = {
        selector: cssPath(boxTarget),
        tag: boxTarget.tagName.toLowerCase(),
        text: (boxTarget.innerText || '').trim().replace(/\s+/g, ' ').slice(0, 80),
        note,
      };
      comments.push(c);
    }
    persist(); renderPins(); closeBox();
    const md = mdOf(c, comments.indexOf(c));
    await copy(md);
    const sent = await post('comment', c);
    showToast(sent ? 'Saved — sent to Claude ✓ (and copied)' : 'Saved — copied to clipboard (Claude offline)');
  }

  /* ---------- done ---------- */
  doneBtn.onclick = async () => {
    const sent = await post('done', { comments, title: document.title, path: location.pathname });
    if (sent) showToast('Batch sent — Claude is on it ✓');
    else {
      await copy(batchMd());
      showToast("Claude isn't listening — full batch copied, paste it into your session");
    }
  };

  /* ---------- comment mode events ---------- */
  function setCommentMode(on) {
    mode = on;
    toggleBtn.classList.toggle('rv-on', mode);
    toggleBtn.textContent = mode ? '✕ Exit comments' : '💬 Comment';
    if (!mode && hoverEl) { hoverEl.classList.remove('rv-hl'); hoverEl = null; }
    if (mode && drawMode) setDrawMode(false);
    // suspend editing while comment mode is on; exiting returns to the
    // ✏️ Edit toggle's own state (which defaults to on)
    applyEditState();
  }
  toggleBtn.onclick = () => setCommentMode(!mode);
  document.addEventListener('mouseover', e => {
    if (!mode || isUI(e.target)) return;
    if (hoverEl) hoverEl.classList.remove('rv-hl');
    hoverEl = e.target; hoverEl.classList.add('rv-hl');
  });
  document.addEventListener('mouseout', () => {
    if (hoverEl) { hoverEl.classList.remove('rv-hl'); hoverEl = null; }
  });
  document.addEventListener('click', e => {
    if (!mode || isUI(e.target) || box.contains(e.target)) return;
    e.preventDefault(); e.stopPropagation();
    const el = e.target;
    el.classList.remove('rv-hl');
    openBox(el);
  }, true);

  /* ---------- right-click → comment (works from any mode) ---------- */
  document.addEventListener('contextmenu', e => {
    let el = e.target;
    if (isUI(el)) {
      // over the draw canvas, comment on whatever sits underneath it;
      // over real overlay UI (toolbar, note box, pins), keep the native menu
      if (el !== canvas) return;
      el = document.elementsFromPoint(e.clientX, e.clientY)
        .find(n => n !== canvas && !isUI(n) && n !== document.documentElement);
      if (!el) return;
    }
    e.preventDefault();
    if (hoverEl) { hoverEl.classList.remove('rv-hl'); hoverEl = null; }
    openBox(el);
  });

  /* ---------- draw mode ---------- */
  const drawBtn = bar.querySelector('#rv-draw');
  const ctx = canvas.getContext('2d');
  const noteInput = drawbar.querySelector('#rv-draw-note');
  let drawing = false, tool = 'pen', startX = 0, startY = 0;
  let baseSnap = null;              // canvas state before current in-progress shape
  const undoStack = [];            // dataURLs for undo
  const RED = '#c2543a';

  function sizeCanvas() {
    const w = Math.max(document.documentElement.scrollWidth, innerWidth);
    const h = Math.max(document.documentElement.scrollHeight, innerHeight);
    // preserve existing drawing across resize
    let prev = null;
    if (canvas.width) { prev = ctx.getImageData(0, 0, canvas.width, canvas.height); }
    canvas.width = w; canvas.height = h;
    canvas.style.width = w + 'px'; canvas.style.height = h + 'px';
    ctx.lineCap = 'round'; ctx.lineJoin = 'round';
    ctx.strokeStyle = RED; ctx.fillStyle = RED; ctx.lineWidth = 3;
    if (prev) ctx.putImageData(prev, 0, 0);
  }
  function pushUndo() {
    undoStack.push(canvas.toDataURL());
    if (undoStack.length > 25) undoStack.shift();
  }
  function isBlank() { return undoStack.length === 0; }

  function setTool(t) {
    tool = t;
    drawbar.querySelectorAll('[data-tool]').forEach(b =>
      b.classList.toggle('rv-tool-on', b.dataset.tool === t));
  }
  drawbar.querySelectorAll('[data-tool]').forEach(b =>
    b.onclick = () => setTool(b.dataset.tool));

  function arrow(x1, y1, x2, y2) {
    const head = 14, ang = Math.atan2(y2 - y1, x2 - x1);
    ctx.beginPath(); ctx.moveTo(x1, y1); ctx.lineTo(x2, y2); ctx.stroke();
    ctx.beginPath(); ctx.moveTo(x2, y2);
    ctx.lineTo(x2 - head * Math.cos(ang - Math.PI / 6), y2 - head * Math.sin(ang - Math.PI / 6));
    ctx.moveTo(x2, y2);
    ctx.lineTo(x2 - head * Math.cos(ang + Math.PI / 6), y2 - head * Math.sin(ang + Math.PI / 6));
    ctx.stroke();
  }

  canvas.addEventListener('mousedown', e => {
    if (!drawMode) return;
    drawing = true; startX = e.pageX; startY = e.pageY;
    baseSnap = ctx.getImageData(0, 0, canvas.width, canvas.height);
    if (tool === 'pen') { ctx.beginPath(); ctx.moveTo(startX, startY); }
  });
  canvas.addEventListener('mousemove', e => {
    if (!drawing) return;
    const x = e.pageX, y = e.pageY;
    if (tool === 'pen') { ctx.lineTo(x, y); ctx.stroke(); }
    else {
      ctx.putImageData(baseSnap, 0, 0);
      if (tool === 'arrow') arrow(startX, startY, x, y);
      else ctx.strokeRect(Math.min(startX, x), Math.min(startY, y), Math.abs(x - startX), Math.abs(y - startY));
    }
  });
  function endStroke() {
    if (!drawing) return;
    drawing = false; pushUndo();
  }
  canvas.addEventListener('mouseup', endStroke);
  canvas.addEventListener('mouseleave', endStroke);

  drawbar.querySelector('#rv-draw-undo').onclick = () => {
    if (!undoStack.length) return;
    undoStack.pop();
    const img = new Image();
    img.onload = () => { ctx.clearRect(0, 0, canvas.width, canvas.height); ctx.drawImage(img, 0, 0); };
    img.src = undoStack.length ? undoStack[undoStack.length - 1]
      : 'data:image/gif;base64,R0lGODlhAQABAAAAACH5BAEKAAEALAAAAAABAAEAAAICTAEAOw==';
    if (!undoStack.length) ctx.clearRect(0, 0, canvas.width, canvas.height);
  };
  drawbar.querySelector('#rv-draw-clear').onclick = () => {
    ctx.clearRect(0, 0, canvas.width, canvas.height); undoStack.length = 0;
  };

  function setDrawMode(on) {
    drawMode = on;
    if (on && mode) setCommentMode(false);
    if (on) sizeCanvas();
    canvas.classList.toggle('rv-on', on);
    drawbar.classList.toggle('rv-on', on);
    drawBtn.classList.toggle('rv-on', on);
    drawBtn.textContent = on ? '✕ Exit draw' : '🖊 Draw';
    // suspend editing while draw mode is on; exiting returns to the
    // ✏️ Edit toggle's own state (which defaults to on)
    applyEditState();
  }
  drawBtn.onclick = () => setDrawMode(!drawMode);
  drawbar.querySelector('#rv-draw-cancel').onclick = () => {
    ctx.clearRect(0, 0, canvas.width, canvas.height); undoStack.length = 0;
    noteInput.value = ''; setDrawMode(false);
  };

  drawbar.querySelector('#rv-draw-save').onclick = async () => {
    if (isBlank()) { showToast('Draw something first ✏️'); return; }
    const payload = {
      png: canvas.toDataURL('image/png'),
      width: canvas.width, height: canvas.height,
      note: noteInput.value.trim(),
      path: location.pathname, title: document.title,
    };
    const sent = await post('annotation', payload);
    showToast(sent ? 'Drawing sent to Claude ✓' : "Claude offline — drawing not sent (start the listener)");
    if (sent) {
      ctx.clearRect(0, 0, canvas.width, canvas.height);
      undoStack.length = 0; noteInput.value = ''; setDrawMode(false);
    }
  };

  /* ---------- direct text editing (gated on EDIT, toggled by ✏️ Edit) ---------- */
  const editUndo = [];   // {el, prev, occurrence} stack, separate from draw's undoStack
  const EDIT_SELECTOR = 'h1,h2,h3,h4,h5,h6,p,li,span,td,th,a,blockquote,figcaption,div';
  // Inline formatting tags allowed INSIDE an editable element (must match
  // _INLINE_TAGS in review-listener.py). An element whose descendants are
  // all inline is editable as a whole; its inline children are absorbed
  // rather than becoming nested contentEditable hosts.
  const INLINE_OK = new Set(['STRONG', 'B', 'EM', 'I', 'U', 'A', 'SPAN', 'BR',
    'SMALL', 'SUP', 'SUB', 'CODE', 'MARK']);
  let editEls = [];       // eligible elements, fixed at load; document order

  // Occurrence index (0-based) of `el` among editEls whose innerHTML equals
  // `oldHtml`. `el`'s own current innerHTML is ignored in favor of
  // `oldHtml` — callers pass the pre-edit (or pre-undo) snapshot — so the
  // count reflects the state of the page at the moment that content existed,
  // regardless of what el holds right now. This lets the server target the
  // exact duplicate the reviewer touched instead of guessing the first match.
  function computeOccurrence(el, oldHtml) {
    let idx = -1, count = 0;
    for (const candidate of editEls) {
      const rep = candidate === el ? oldHtml : candidate.innerHTML;
      if (rep === oldHtml) {
        if (candidate === el) idx = count;
        count++;
      }
    }
    return idx;
  }

  // Editing is effectively on when the ✏️ Edit toggle is on AND neither
  // comment nor draw mode is active — those suspend it rather than clear it,
  // so exiting them returns to whatever the toggle was set to (default: on).
  function editActive() { return EDIT && editPref && !mode && !drawMode; }

  function applyEditState() {
    if (!EDIT) return;
    const on = editActive();
    document.querySelectorAll('[data-rv-edit]').forEach(el => {
      el.contentEditable = on ? 'true' : 'false';
    });
    document.body.classList.toggle('rv-edit-on', on);
    editBtn.classList.toggle('rv-on', on);
    editBtn.textContent = on ? '✕ Exit edit' : '✏️ Edit';
  }

  if (EDIT) {
    editBtn.onclick = () => {
      if (editActive()) {
        editPref = false;                  // editing visibly on → turn it off
      } else {
        editPref = true;                   // off or suspended → make edit the active mode
        if (mode) setCommentMode(false);
        if (drawMode) setDrawMode(false);
      }
      applyEditState();
    };

    // Eligible: matches EDIT_SELECTOR, has text, isn't overlay UI, and every
    // descendant element (if any) is inline formatting. Document order.
    // Then drop elements sitting inside an already-eligible ancestor — the
    // ancestor's contentEditable covers them (data-rv-edit is assigned in
    // document order, so ancestors are marked before descendants).
    const candidates = [...document.querySelectorAll(EDIT_SELECTOR)].filter(el =>
      el.textContent.trim().length > 0 && !el.closest('.rv-ui') &&
      [...el.querySelectorAll('*')].every(c => INLINE_OK.has(c.tagName)));
    editEls = candidates.filter(el => {
      if (el.parentElement && el.parentElement.closest('[data-rv-edit]')) return false;
      el.setAttribute('data-rv-edit', '');
      return true;
    });
    applyEditState();   // starts ON — editPref defaults to true

    // Links inside an editable element must not navigate while editing —
    // browsers generally suppress this inside contentEditable already, but
    // make it a guarantee (a plain click just places the cursor).
    document.addEventListener('click', e => {
      if (!editActive()) return;
      const a = e.target && e.target.closest && e.target.closest('a');
      if (a && a.closest('[data-rv-edit]')) e.preventDefault();
    }, true);

    let editSnap = null;
    let editHintShown = false;
    editEls.forEach(el => {
      el.addEventListener('focus', () => {
        editSnap = el.innerHTML;
        if (!editHintShown) {
          editHintShown = true;
          showToast('Type your change, then click outside the box to save');
        }
      });
      el.addEventListener('blur', () => {
        // no mode guard: leaving edit mode blurs a focused box, and a real
        // pending change must still reach the file
        if (editSnap !== null && el.innerHTML !== editSnap) {
          const occurrence = computeOccurrence(el, editSnap);
          editUndo.push({ el, prev: editSnap, occurrence });
          undoBtn.style.display = 'block';
          postSave(editSnap, el.innerHTML, el, occurrence);
        }
        editSnap = null;
      });
    });

    undoBtn.onclick = () => {
      const last = editUndo.pop();
      if (!last) return;
      const cur = last.el.innerHTML;
      const occurrence = computeOccurrence(last.el, cur);
      last.el.innerHTML = last.prev;
      postSave(cur, last.prev, last.el, occurrence);
      if (!editUndo.length) undoBtn.style.display = 'none';
    };
  }

  renderPins();
})();
