/* Guided setup: a question-led flow (server-driven via /api/guided/next) that ends by running an
   existing test through the normal run path. window.Guided. */
(function () {
  const $ = K.$;
  const jpost = window.jpost || ((url, data) => fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data || {}) }));
  let answers = {}, order = [];

  // start: answers already known (a device tile), title: that tile's name
  function open(start, title) {
    answers = Object.assign({}, start); order = [];
    const m = $('gmodal'); m.style.display = 'flex';
    m.innerHTML = '<div class="sheet"><div class="bar"><h2 style="flex:1">' + K.esc(title || 'Guided setup') + '</h2>'
      + '<button class="hbtn" id="gclose">Close</button></div><div id="gbody"></div></div>';
    $('gclose').onclick = close;
    m.onclick = (e) => { if (e.target === m) close(); };
    step();
  }
  function close() { $('gmodal').style.display = 'none'; }

  async function step() {
    $('gbody').innerHTML = '<p class="mut">…</p>';
    let r;
    try { r = await (await jpost('/api/guided/next', { answers })).json(); }
    catch (e) { $('gbody').innerHTML = '<p class="note warn">Couldn\'t reach the server.</p>'; return; }
    render(r);
  }
  function answer(id, val) { if (!(id in answers)) order.push(id); answers[id] = val; step(); }
  function back() { const last = order.pop(); if (last) delete answers[last]; step(); }

  function render(r) {
    if (r.info) return renderInfo(r);
    if (r.plan) return renderPlan(r.plan);
    const q = r.question, b = $('gbody');
    b.innerHTML = '<h3>' + K.esc(q.title) + '</h3>'
      + (q.help ? '<p class="mut" style="margin-top:-4px">' + K.esc(q.help) + '</p>' : '')
      + '<div id="qbody"></div>'
      + '<div class="bar" style="margin-top:12px">' + (order.length ? '<button class="hbtn" id="gback">← Back</button>' : '')
      + '<span class="mut" id="gmsg"></span></div>';
    if ($('gback')) $('gback').onclick = back;
    renderQ(q);
  }

  function renderQ(q) {
    const body = $('qbody');
    if (q.type === 'choice') {
      q.options.forEach((o) => {
        const c = document.createElement('button'); c.className = 'gopt';
        c.innerHTML = '<b>' + K.esc(o.label) + '</b>' + (o.hint ? '<span class="mut"> — ' + K.esc(o.hint) + '</span>' : '');
        c.onclick = () => answer(q.id, o.value); body.appendChild(c);
      });
    } else if (q.type === 'rates') {
      const wrap = document.createElement('div'); wrap.className = 'grates';
      (q.options || []).forEach((r) => {
        const def = (q.default || []).includes(r);
        const l = document.createElement('label');
        l.innerHTML = '<input type="checkbox" value="' + r + '"' + (def ? ' checked' : '') + '> ' + (r / 1000) + ' kHz';
        wrap.appendChild(l);
      });
      body.appendChild(wrap);
      nextBtn(body, () => { const s = [...body.querySelectorAll('input:checked')].map((i) => +i.value); if (!s.length) return msg('pick at least one'); answer(q.id, s); });
    } else if (q.type === 'device' || q.type === 'device_in') {
      const isIn = q.type === 'device_in';
      const sel = document.createElement('select'); sel.innerHTML = '<option value="">(scanning…)</option>';
      body.appendChild(sel); fillAudio(sel, isIn);
      nextBtn(body, () => { if (!sel.value) return msg(isIn ? 'pick the ADC input' : 'pick the DAC output'); answer(q.id, sel.value); });
    } else {
      const inp = document.createElement('input'); if (q.type === 'number') { inp.type = 'number'; inp.step = 'any'; }
      inp.value = q.default || ''; inp.style.maxWidth = '12em'; body.appendChild(inp);
      nextBtn(body, () => answer(q.id, inp.value.trim() || q.default || ''));
    }
  }
  function nextBtn(body, fn) { const n = document.createElement('button'); n.textContent = 'Next'; n.style.marginLeft = '8px'; n.onclick = fn; body.appendChild(n); }
  function msg(t) { if ($('gmsg')) $('gmsg').textContent = t; }

  async function fillAudio(sel, isIn) {
    let list = [];     // scanned each time: the device may have just been plugged in
    try { const d = await K.getJSON(isIn ? '/api/audio-in' : '/api/audio', 22000); list = d.inputs || d.outputs || []; } catch (e) {}
    sel.innerHTML = '<option value="">(pick the ' + (isIn ? 'ADC input' : 'DAC output') + ')</option>'
      + list.map(([i, n]) => '<option value="' + i + '">' + K.esc(i + ' — ' + n) + '</option>').join('');
    if (!list.length) sel.innerHTML += '<option value="" disabled>no WASAPI ' + (isIn ? 'inputs' : 'outputs') + ' found</option>';
  }

  function renderInfo(r) {
    const b = $('gbody');
    b.innerHTML = '<p>' + K.esc(r.info) + '</p><div class="bar">'
      + (order.length ? '<button class="hbtn" id="gback">← Back</button>' : '')
      + (r.offer === 'build-adc' ? '<button class="hbtn" id="gadc">Copy a request for Claude</button><span class="mut" id="gmsg"></span>' : '') + '</div>';
    if ($('gback')) $('gback').onclick = back;
    if ($('gadc')) $('gadc').onclick = () => {
      const t = 'Build an analog→digital (ADC) test script for the UPL web UI, so the guided builder\'s Analog→Digital path can test an ADC / audio-interface input (e.g. the Behringer UCA202 line in): the UPL generates the analog signal, the PC records from the device over USB, and it reports level/FR/THD+N.';
      if (navigator.clipboard) navigator.clipboard.writeText(t).then(() => msg('copied — paste it to Claude Code'), () => msg(t));
      else msg(t);
    };
  }

  function renderPlan(p) {
    const b = $('gbody');
    b.innerHTML = '<h3>Ready to run</h3><p>' + K.esc(p.summary) + '</p>'
      + (p.wiring ? '<p class="mut">' + K.esc(p.wiring) + '</p>' : '')
      + '<pre class="gen">' + K.esc(p.command) + '</pre>'
      + '<div class="fld"><label>Run label</label><input id="glabel" value="' + K.esc(p.label || '') + '"></div>'
      + '<div class="bar" style="margin-top:12px"><button id="grun">Run</button>'
      + '<button class="hbtn" id="gtweak">Tweak in full form</button>'
      + '<span id="gsave"></span>'
      + (order.length ? '<button class="hbtn" id="gback">← Back</button>' : '') + '<span class="mut" id="gmsg"></span></div>';
    if ($('gback')) $('gback').onclick = back;
    saveSetupButton($('gsave'), () => ({ test: p.test, sub: p.sub, args: p.args, note: p.wiring, label: $('glabel').value.trim() }));
    $('gtweak').onclick = () => { const label = $('glabel').value.trim(); close(); if (window.openInForm) openInForm(p.test, p.sub, p.args, label); };
    $('grun').onclick = async () => {
      $('grun').disabled = true;
      const err = await window.startRun({ test: p.test, sub: p.sub, args: p.args,
        label: ($('glabel').value.trim() || p.label), title: 'Guided · ' + p.summary.split(':')[0] });
      if (err) { msg(err); $('grun').disabled = false; } else close();
    };
  }

  window.Guided = { open };
})();
