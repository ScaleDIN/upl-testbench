/* The AI prompts: "what do you want to find out?" -> prompt -> the AI's JSON plan, checked by the
   server -> steps to run; and "explain this result" for a finished run. No API key: copy and paste. */
(function () {
  const $ = K.$, jpost = window.jpost;
  const say = (t, cls) => { const m = $('aimsg'); m.textContent = t; m.className = 'msg' + (cls ? ' ' + cls : ''); };

  async function copy(text) {
    try { await navigator.clipboard.writeText(text); return true; } catch (e) { return false; }
  }

  // ---------------------------------------------------------------- the plan
  $('aiwant').value = K.store.get('aiwant', '');
  $('aiwant').addEventListener('input', () => K.store.set('aiwant', $('aiwant').value));

  $('aicopy').onclick = async () => {
    const want = $('aiwant').value.trim(), b = $('aicopy');
    b.disabled = true; say('building the prompt…');
    try {
      const { prompt } = await (await jpost('/api/ai/plan_prompt', { want })).json();
      if (!await copy(prompt)) { $('aireply').value = prompt; say('Clipboard not available: the prompt is in the box below; copy it from there.', 'warn'); }
      else if (want) say('Copied: paste it into your AI, then paste its reply below.', 'ok');
      else say('Copied, but the question is empty: add it at the end after pasting.', 'warn');
    } catch (e) { say('Couldn’t build the prompt.', 'bad'); }
    b.disabled = false;
  };

  $('aicheck').onclick = async () => {
    const text = $('aireply').value.trim(), b = $('aicheck');
    if (!text) { say('Paste the AI’s reply first.', 'warn'); return; }
    b.disabled = true; say('checking…');
    try {
      const p = await (await jpost('/api/ai/plan_check', { text })).json();
      if (!p.ok) { say('Not usable: ' + p.error + '.', 'bad'); $('aiplan').innerHTML = ''; }
      else {
        const bad = p.steps.filter((s) => s.errors.length).length;
        say(bad ? bad + ' of ' + p.steps.length + ' steps can’t run as written.' : 'Every step checks out.', bad ? 'warn' : 'ok');
        render(p);
      }
    } catch (e) { say('Couldn’t check it.', 'bad'); }
    b.disabled = false;
  };

  function render(p) {
    const box = $('aiplan');
    box.innerHTML = '<h3>' + K.esc(p.title) + '</h3>';
    p.steps.forEach((s, i) => {
      const el = document.createElement('div'); el.className = 'aistep';
      const args = Object.entries(s.args).filter(([, v]) => v !== false)
        .map(([k, v]) => k + (v === true ? '' : ' ' + v) + (k === 'device' && s.device_name ? ' (' + s.device_name + ')' : '')).join(', ');
      el.innerHTML = '<b>' + (i + 1) + '. ' + K.esc(s.title) + '</b>'
        + (s.why ? '<div>' + K.esc(s.why) + '</div>' : '')
        + (s.wiring ? '<div class="mut">Connect: ' + K.esc(s.wiring) + '</div>' : '')
        + (args ? '<div class="mut">Settings: ' + K.esc(args) + '</div>' : '')
        + s.warnings.map((w) => '<div class="aiwarn">' + K.esc(w) + '</div>').join('')
        + s.errors.map((w) => '<div class="aibad">Can’t run: ' + K.esc(w) + '</div>').join('')
        + '<div class="bar"></div>';
      const bar = el.querySelector('.bar'), msg = document.createElement('span'); msg.className = 'mut';
      const btn = (label, fn, cls) => { const b = document.createElement('button'); b.textContent = label; if (cls) b.className = cls; b.onclick = fn; bar.appendChild(b); };
      const go = async (extra) => {
        msg.textContent = '';
        const err = await window.startRun({ test: s.test, sub: s.sub, args: Object.assign({}, s.args, extra), label: s.label, title: s.sub ? s.title.slice(0, -(s.sub.length + 3)) : s.title });
        if (err) msg.textContent = err;
      };
      if (!s.errors.length) {
        btn('Run', () => go());
        if (window.canDryRun(s.test)) btn('Dry run', () => go({ dry_run: true }), 'hbtn');
      }
      if (window.hasTest(s.test)) btn('Edit in form', () => window.openInForm(s.test, s.sub, s.args, s.label), 'hbtn');
      if (!s.errors.length) {
        const sv = document.createElement('span'); bar.appendChild(sv);
        window.saveSetupButton(sv, () => ({ test: s.test, sub: s.sub, args: s.args, label: s.label, note: s.wiring }));
      }
      bar.appendChild(msg); box.appendChild(el);
    });
    if (p.dropped) box.insertAdjacentHTML('beforeend', '<p class="mut">' + p.dropped + ' more steps were left out.</p>');
    if (p.look_for) box.insertAdjacentHTML('beforeend', '<p><b>What to look for:</b> ' + K.esc(p.look_for) + '</p>');
  }

  // ---------------------------------------------------------------- explain a finished run
  window.explainRun = async (href, btn) => {
    const label = btn.textContent, back = (t) => { btn.textContent = t; setTimeout(() => { btn.textContent = label; }, 2500); };
    try {
      const r = await (await jpost('/api/ai/explain_prompt', { href })).json();
      if (!r.ok) { back(r.error); return; }
      if (await copy(r.prompt)) back('Copied: paste into your AI');
      else { $('d-ai').open = true; $('aireply').value = r.prompt; say('Clipboard not available: the prompt is in the box below; copy it from there.', 'warn'); $('d-ai').scrollIntoView(); }
    } catch (e) { back('failed'); }
  };
})();
