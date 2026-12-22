/* The "new test" wizard: arrange building blocks (drag to reorder) into a real measurements/*.py,
   or get a portable AI prompt for anything the blocks don't cover. window.Wizard. */
(function () {
  const $ = K.$;
  const jpost = window.jpost || ((url, data) => fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data || {}) }));
  let BLOCKS = [], STEPS = [], TAB = 'blocks', dragFrom = -1;

  async function ensureBlocks() {
    if (BLOCKS.length) return true;
    try { BLOCKS = (await K.getJSON('/api/wizard/blocks')).blocks || []; } catch (e) { BLOCKS = []; }
    return BLOCKS.length > 0;
  }
  async function open() {
    const host = $('wizard');
    host.style.display = 'flex';
    host.innerHTML = sheet();
    bind();                 // renders the Blocks tab; palette shows a loading note meanwhile
    await ensureBlocks();
    renderPalette(); renderSteps();
  }
  function close() { $('wizard').style.display = 'none'; }

  function sheet() {
    return '<div class="sheet"><div class="bar"><h2 style="flex:1">New test</h2>'
      + '<button class="hbtn" id="wzclose">Close</button></div>'
      + '<div class="fld"><label>File name</label><input id="wzname" placeholder="e.g. my_sweep → measurements/my_sweep.py"></div>'
      + '<div class="fld"><label>Title</label><input id="wztitle" placeholder="shown in the catalogue"></div>'
      + '<div class="fld"><label>Description</label><input id="wzdesc" placeholder="one line: what it measures"></div>'
      + '<div class="seg" style="margin:12px 0"><button id="tab-blocks" class="on">Blocks</button><button id="tab-ai">AI assist</button></div>'
      + '<div id="wzbody"></div></div>';
  }

  function bind() {
    $('wzclose').onclick = close;
    $('wizard').onclick = (e) => { if (e.target === $('wizard')) close(); };
    $('tab-blocks').onclick = () => setTab('blocks');
    $('tab-ai').onclick = () => setTab('ai');
    setTab(TAB);
  }
  function setTab(t) {
    if (TAB === 'blocks') readSteps();
    TAB = t;
    $('tab-blocks').className = t === 'blocks' ? 'on' : '';
    $('tab-ai').className = t === 'ai' ? 'on' : '';
    $('wzbody').innerHTML = t === 'blocks' ? blocksView() : aiView();
    if (t === 'blocks') { renderPalette(); renderSteps(); wireBlocks(); }
    else wireAI();
  }

  // ---------------------------------------------------------------- blocks tab
  function blocksView() {
    return '<div class="wz"><div class="palette"><div class="mut" style="font-size:12px;margin-bottom:4px">Click or drag to add</div><div id="palette"></div></div>'
      + '<div style="flex:1;min-width:0"><div class="steps" id="steps"></div>'
      + '<div class="bar" style="margin-top:10px"><button id="wzprev">Preview script</button>'
      + '<button id="wzsave">Save &amp; use</button><span class="mut" id="wzmsg"></span></div>'
      + '<pre class="gen" id="wzgen" style="display:none"></pre></div></div>';
  }
  function wireBlocks() {
    $('wzprev').onclick = preview;
    $('wzsave').onclick = () => generate(true);
    const steps = $('steps');
    steps.ondragover = (e) => { e.preventDefault(); steps.classList.add('drag'); };
    steps.ondragleave = () => steps.classList.remove('drag');
    steps.ondrop = (e) => {
      e.preventDefault(); steps.classList.remove('drag');
      const t = e.dataTransfer.getData('add');
      if (t) addStep(t);
    };
  }
  function renderPalette() {
    const box = $('palette'); if (!box) return; box.innerHTML = '';
    if (!BLOCKS.length) {
      box.innerHTML = '<p class="mut" style="font-size:12px">Loading blocks… <a href="#" id="blkretry">retry</a></p>';
      const r = $('blkretry'); if (r) r.onclick = async (e) => { e.preventDefault(); if (await ensureBlocks()) renderPalette(); };
      return;
    }
    BLOCKS.forEach((b) => {
      const d = document.createElement('div');
      d.className = 'blk'; d.draggable = true; d.textContent = b.label; d.title = b.help || '';
      d.onclick = () => addStep(b.type);
      d.ondragstart = (e) => e.dataTransfer.setData('add', b.type);
      box.appendChild(d);
    });
  }
  function addStep(type) {
    const b = BLOCKS.find((x) => x.type === type); if (!b) return;
    readSteps();   // keep what's typed in the other blocks: renderSteps redraws them all
    const params = {};
    (b.params || []).forEach((p) => { params[p.name] = p.default; });
    STEPS.push({ type, params }); renderSteps();
  }
  function renderSteps() {
    const box = $('steps'); if (!box) return; box.innerHTML = '';
    if (!STEPS.length) { box.innerHTML = '<p class="mut" style="margin:6px">No steps yet — add blocks from the left.</p>'; return; }
    STEPS.forEach((s, i) => {
      const b = BLOCKS.find((x) => x.type === s.type) || { label: s.type, params: [] };
      const el = document.createElement('div');
      el.className = 'step'; el.draggable = true;
      el.ondragstart = () => { dragFrom = i; };
      el.ondragover = (e) => e.preventDefault();
      el.ondrop = (e) => { e.preventDefault(); if (dragFrom > -1 && dragFrom !== i) { readSteps(); const m = STEPS.splice(dragFrom, 1)[0]; STEPS.splice(i, 0, m); dragFrom = -1; renderSteps(); } };
      let h = '<div class="sh"><span style="cursor:grab">⣿</span><b>' + K.esc(b.label) + '</b>'
        + '<button class="hbtn" data-up="' + i + '">↑</button><button class="hbtn" data-dn="' + i + '">↓</button>'
        + '<button class="hbtn" data-rm="' + i + '">✕</button></div>';
      if ((b.params || []).length) {
        h += '<div class="sp2">';
        b.params.forEach((p) => {
          const id = 'st_' + i + '_' + p.name;
          if (p.type === 'flag') h += '<label>' + K.esc(p.label) + '</label><input type="checkbox" id="' + id + '"' + (s.params[p.name] ? ' checked' : '') + '>';
          else if (p.type === 'choice') h += '<label>' + K.esc(p.label) + '</label><select id="' + id + '">' + (p.choices || []).map((c) => '<option' + (String(s.params[p.name]) === c ? ' selected' : '') + '>' + K.esc(c) + '</option>').join('') + '</select>';
          else h += '<label>' + K.esc(p.label) + '</label><input id="' + id + '"' + (p.type === 'int' || p.type === 'float' ? ' type="number" step="any"' : '') + ' value="' + K.esc(s.params[p.name] == null ? '' : s.params[p.name]) + '">';
        });
        h += '</div>';
      }
      el.innerHTML = h; box.appendChild(el);
    });
    box.querySelectorAll('[data-up]').forEach((b) => b.onclick = () => { const i = +b.dataset.up; if (i > 0) { readSteps(); [STEPS[i - 1], STEPS[i]] = [STEPS[i], STEPS[i - 1]]; renderSteps(); } });
    box.querySelectorAll('[data-dn]').forEach((b) => b.onclick = () => { const i = +b.dataset.dn; if (i < STEPS.length - 1) { readSteps(); [STEPS[i + 1], STEPS[i]] = [STEPS[i], STEPS[i + 1]]; renderSteps(); } });
    box.querySelectorAll('[data-rm]').forEach((b) => b.onclick = () => { readSteps(); STEPS.splice(+b.dataset.rm, 1); renderSteps(); });
  }
  function readSteps() {
    STEPS.forEach((s, i) => {
      const b = BLOCKS.find((x) => x.type === s.type) || { params: [] };
      (b.params || []).forEach((p) => {
        const el = $('st_' + i + '_' + p.name); if (!el) return;
        s.params[p.name] = p.type === 'flag' ? el.checked : el.value;
      });
    });
  }

  function payload() {
    readSteps();
    return { name: $('wzname').value.trim(), title: $('wztitle').value.trim(),
      desc: $('wzdesc').value.trim(), blocks: STEPS };
  }
  async function preview() {
    const r = await (await jpost('/api/wizard/generate', payload())).json();
    const g = $('wzgen'); g.style.display = ''; g.textContent = r.source || r.error || '';
  }
  async function generate(save) {
    const p = payload();
    if (!p.name) { $('wzmsg').textContent = 'needs a file name'; return; }
    const g = await (await jpost('/api/wizard/generate', p)).json();
    if (!g.ok) { $('wzmsg').textContent = g.error || 'generate failed'; return; }
    if (!save) { $('wzgen').style.display = ''; $('wzgen').textContent = g.source; return; }
    await doSave(p.name, g.source);
  }

  // ---------------------------------------------------------------- AI tab
  function aiView() {
    return '<p class="mut">Describe the test above, then build a prompt to paste into any AI assistant '
      + '(Claude, ChatGPT, a local model — nothing here is tied to one). Paste the script it returns back here to save it.</p>'
      + '<div class="bar"><button id="wzbuild">Build prompt</button><button class="hbtn" id="wzcopy" style="display:none">Copy</button></div>'
      + '<pre class="gen" id="wzprompt" style="display:none"></pre>'
      + '<div class="fld" style="margin-top:10px"><label>Paste the script</label><textarea id="wzpaste" rows="8" style="width:100%;max-width:none"></textarea></div>'
      + '<div class="bar"><button id="wzaisave">Save &amp; use</button><span class="mut" id="wzaimsg"></span></div>';
  }
  function wireAI() {
    $('wzbuild').onclick = async () => {
      const r = await (await jpost('/api/wizard/ai_prompt', payloadAI())).json();
      const p = $('wzprompt'); p.style.display = ''; p.textContent = r.prompt || '';
      $('wzcopy').style.display = '';
      $('wzcopy').onclick = () => navigator.clipboard && navigator.clipboard.writeText(r.prompt);
    };
    $('wzaisave').onclick = async () => {
      const name = $('wzname').value.trim(), src = $('wzpaste').value;
      if (!name) { $('wzaimsg').textContent = 'needs a file name'; return; }
      await doSave(name, src, 'wzaimsg');
    };
  }
  function payloadAI() {
    return { name: $('wzname').value.trim(), title: $('wztitle').value.trim(),
      desc: $('wzdesc').value.trim(), blocks: TAB === 'ai' && STEPS.length ? STEPS : null };
  }

  async function doSave(name, source, msgId) {
    let r = await (await jpost('/api/wizard/save', { name, source })).json();
    if (r.exists && confirm(r.error + ' Replace it?')) r = await (await jpost('/api/wizard/save', { name, source, overwrite: true })).json();
    const msg = $(msgId || 'wzmsg');
    if (!r.ok) { if (msg) msg.textContent = r.error || 'save failed'; return; }
    close();
    if (window.reloadAfterWizard) window.reloadAfterWizard(r.id);
  }

  ensureBlocks();  // warm the palette so the first open is instant
  window.Wizard = { open, close };
})();
