/* A graph of y against frequency, level or time: K.xy(canvas, tip). The kit's chart only draws against the clock, so this page has its own.
   draw({curves: [{name, color, x: [], y: [], lane, dash, unit, dec}], lanes: [{label, min?, max?, span?}], log, xlabel, fx: v => text})
   null or NaN breaks the line. Move: read values. Drag: zoom. Double-click: all. Click: pin. */
(function () {
  const PAD = { l: 58, r: 12, t: 10, b: 34 };
  function steps(a, b, n) {
    const raw = (b - a) / n, m = Math.pow(10, Math.floor(Math.log10(raw))), r = raw / m, st = (r <= 1 ? 1 : r <= 2 ? 2 : r <= 5 ? 5 : 10) * m, out = [];
    for (let k = Math.ceil(a / st - 1e-9); k * st <= b + st * 1e-9; k++) out.push(k * st);
    return [out, Math.max(0, -Math.floor(Math.log10(st) + 1e-9))];
  }
  K.xy = function (cv, tip) {
    let D = null, zoom = null, drag = null, at = null, pin = null, geo = null;
    const css = K.css, color = (c) => (c.startsWith('--') ? css(c) : c);
    const fin = (v) => v != null && isFinite(v);
    function extent() {
      let a = Infinity, b = -Infinity;
      D.curves.forEach((c) => c.x.forEach((v) => { if (fin(v) && (!D.log || v > 0)) { if (v < a) a = v; if (v > b) b = v; } }));
      if (!(b > a)) { if (!isFinite(a)) { a = D.log ? 20 : 0; b = D.log ? 20000 : 1; } else { b = a * 1.1 + 1e-9; a = a * 0.9; } }
      return [a, b];
    }
    function draw(d) {
      if (d) { if (D && (D.log !== d.log || D.key !== d.key)) { zoom = pin = null; } D = d; }
      if (!D) return;
      const w = cv.clientWidth, h = cv.clientHeight, dpr = window.devicePixelRatio || 1;
      if (!w) return;
      cv.width = Math.round(w * dpr); cv.height = Math.round(h * dpr);
      const g = cv.getContext('2d'); g.setTransform(dpr, 0, 0, dpr, 0, 0); g.clearRect(0, 0, w, h);
      g.font = '12px system-ui,"Segoe UI",sans-serif';
      const [x0, x1] = zoom || extent(), T = D.log ? Math.log10 : (v) => v;
      const X = (v) => PAD.l + (T(v) - T(x0)) / (T(x1) - T(x0)) * (w - PAD.l - PAD.r);
      const inv = (px) => { const u = T(x0) + (px - PAD.l) / (w - PAD.l - PAD.r) * (T(x1) - T(x0)); return D.log ? Math.pow(10, u) : u; };
      const lanes = D.lanes.map((l, i) => Object.assign({ i }, l)).filter((l, i) => i === 0 || D.curves.some((c) => (c.lane || 0) === i));
      const H = (h - PAD.t - PAD.b - 14 * (lanes.length - 1)) / lanes.length;
      const mut = css('--mut'), grid = css('--grid'), line = css('--line');
      let xt = [], xd = 0;
      if (D.log) {
        const wide = x1 / x0 > 5;
        if (wide) for (let e = Math.floor(Math.log10(x0)); e <= Math.log10(x1); e++) for (let m = 1; m < 10; m++) { const v = m * Math.pow(10, e); if (v >= x0 * 0.999 && v <= x1 * 1.001) xt.push([v, m === 1 || (m === 2 || m === 5) && x1 / x0 < 2e4]); }
        else xt = steps(x0, x1, 7)[0].map((v) => [v, true]);
      } else { const s = steps(x0, x1, Math.max(3, Math.min(9, w / 90))); xd = s[1]; xt = s[0].map((v) => [v, true]); }
      lanes.forEach((l, li) => {
        const top = PAD.t + li * (H + 14), bot = top + H, mine = D.curves.filter((c) => (c.lane || 0) === l.i);
        let a = Infinity, b = -Infinity;
        mine.forEach((c) => c.y.forEach((v, i) => { if (fin(v) && c.x[i] >= x0 && c.x[i] <= x1) { if (v < a) a = v; if (v > b) b = v; } }));
        if (!isFinite(a)) { a = l.min != null ? l.min : -1; b = l.max != null ? l.max : 1; }
        const span = Math.max(b - a, l.span || 1e-9), mid = (a + b) / 2;
        a = l.min != null ? Math.max(l.min, a) : a; if (b - a < span) { a = mid - span / 2; b = mid + span / 2; }
        const m = (b - a) * 0.06; a -= m; b += m;
        const Y = (v) => bot - (v - a) / (b - a) * H; l.top = top; l.bot = bot; l.Y = Y;
        g.lineWidth = 1;
        xt.forEach(([v, big]) => { g.strokeStyle = grid; g.globalAlpha = big ? 1 : 0.6; g.beginPath(); g.moveTo(X(v), top); g.lineTo(X(v), bot); g.stroke(); });
        g.globalAlpha = 1;
        const [yt, yd] = steps(a, b, Math.max(2, H / 42));
        g.textAlign = 'right'; g.textBaseline = 'middle';
        yt.forEach((v) => { g.strokeStyle = grid; g.beginPath(); g.moveTo(PAD.l, Y(v)); g.lineTo(w - PAD.r, Y(v)); g.stroke(); g.fillStyle = mut; g.fillText(v.toFixed(yd).replace('-', '\u2212'), PAD.l - 6, Y(v)); });
        g.strokeStyle = line; g.strokeRect(PAD.l, top, w - PAD.l - PAD.r, H);
        g.save(); g.beginPath(); g.rect(PAD.l, top, w - PAD.l - PAD.r, H); g.clip();
        mine.forEach((c) => {
          g.strokeStyle = g.fillStyle = color(c.color); g.lineWidth = c.thin ? 1 : 1.7; g.setLineDash(c.dash ? [6, 4] : []); g.lineJoin = 'round'; g.beginPath();
          let pen = false, last = -1, lo = 0, hi = 0;
          for (let i = 0; i < c.x.length; i++) {
            const v = c.y[i];
            if (!fin(v) || D.log && !(c.x[i] > 0)) { pen = false; continue; }
            const px = X(c.x[i]), py = Y(v);
            if (c.x.length > 1500 && pen && Math.floor(px) === last) { if (py < lo || py > hi) { g.lineTo(px, py); lo = Math.min(lo, py); hi = Math.max(hi, py); } continue; }
            pen ? g.lineTo(px, py) : g.moveTo(px, py); pen = true; last = Math.floor(px); lo = hi = py;
          }
          g.stroke(); g.setLineDash([]);
          if (c.x.length < 50 && !c.thin) for (let i = 0; i < c.x.length; i++) if (fin(c.y[i])) { g.beginPath(); g.arc(X(c.x[i]), Y(c.y[i]), 2.5, 0, 7); g.fill(); }
        });
        g.restore();
        g.textAlign = 'left'; g.textBaseline = 'top'; g.globalAlpha = 0.85; g.fillStyle = css('--card'); g.fillRect(PAD.l + 4, top + 4, g.measureText(l.label).width + 8, 17);
        g.globalAlpha = 1; g.fillStyle = mut; g.fillText(l.label, PAD.l + 8, top + 6);
      });
      g.textAlign = 'center'; g.textBaseline = 'top'; g.fillStyle = mut;
      let right = -1e9;
      xt.forEach(([v, big]) => { if (!big) return; const s = D.log ? D.fx(v) : v.toFixed(xd), tw = g.measureText(s).width, px = X(v); if (px - tw / 2 < right + 8 || px + tw / 2 > w) return; g.fillText(s, px, h - PAD.b + 5); right = px + tw / 2; });
      g.fillText(D.xlabel, PAD.l + (w - PAD.l - PAD.r) / 2, h - 14);
      if (!D.curves.length) { g.textBaseline = 'middle'; g.font = '14px system-ui'; g.fillText(D.empty || 'Nothing measured yet', PAD.l + (w - PAD.l - PAD.r) / 2, PAD.t + H / 2); }
      if (drag && drag.on) { g.fillStyle = css('--sel'); g.fillRect(Math.min(drag.a, drag.b), PAD.t, Math.abs(drag.b - drag.a), h - PAD.t - PAD.b); }
      geo = { X, inv, w, h, x0, x1 };
      const c = pin != null ? pin : at;
      if (c != null && D.curves.length && !(drag && drag.on)) read(g, c, lanes); else tip.style.display = 'none';
    }
    function read(g, want, lanes) {
      // the nearest measured point, so that a value is never made up between two
      const first = D.curves.find((c) => c.x.length); if (!first) { tip.style.display = 'none'; return; }
      const near = (c) => { let k = -1, d = Infinity; const px = geo.X(want); for (let i = 0; i < c.x.length; i++) { if (D.log && !(c.x[i] > 0)) continue; const e = Math.abs(geo.X(c.x[i]) - px); if (e < d) { d = e; k = i; } } return d < 40 ? k : -1; };
      // of many lines in one pixel, the highest is the one you see
      const seen = (c) => { let k = near(c); if (k >= 0 && c.x.length > 1500) { const px = geo.X(want); for (let i = Math.max(0, k - 400); i < Math.min(c.x.length, k + 400); i++) if (Math.abs(geo.X(c.x[i]) - px) <= 3 && c.y[i] > c.y[k]) k = i; } return k; };
      const k0 = seen(first); if (k0 < 0) { tip.style.display = 'none'; return; }
      const xv = first.x[k0], px = geo.X(xv);
      g.strokeStyle = K.css('--mut'); g.lineWidth = 1; g.beginPath(); g.moveTo(px, PAD.t); g.lineTo(px, geo.h - PAD.b); g.stroke();
      const rows = D.curves.map((c) => { const k = c.x === first.x ? k0 : seen(c); if (k < 0) return ''; const v = c.y[k], l = lanes.find((q) => q.i === (c.lane || 0));
        if (fin(v) && l) { g.fillStyle = color(c.color); g.beginPath(); g.arc(geo.X(c.x[k]), l.Y(v), 3.5, 0, 7); g.fill(); }
        return `<div><i style="background:${color(c.color)}"></i>${K.esc(c.name)}: <b>${fin(v) ? v.toFixed(c.dec == null ? 2 : c.dec).replace('-', '\u2212') : 'no value'}</b> ${fin(v) ? K.esc(c.unit || '') : ''}</div>`; });
      tip.innerHTML = `<b>${K.esc(D.fx(xv, true))}</b>` + rows.join(''); tip.className = pin != null ? 'pin' : ''; tip.style.display = 'block';
      const tw = tip.offsetWidth; tip.style.left = (px + tw + 18 > geo.w ? Math.max(0, px - tw - 12) : px + 12) + 'px'; tip.style.top = '14px';
    }
    const pos = (e) => e.clientX - cv.getBoundingClientRect().left;
    cv.addEventListener('pointerdown', (e) => { if (!geo) return; const p = Math.max(PAD.l, Math.min(geo.w - PAD.r, pos(e))); drag = { a: p, b: p, on: false }; if (e.pointerType === 'mouse') cv.setPointerCapture(e.pointerId); });
    cv.addEventListener('pointermove', (e) => { if (!geo) return; const p = Math.max(PAD.l, Math.min(geo.w - PAD.r, pos(e))); if (drag && e.pointerType === 'mouse') { drag.b = p; drag.on = Math.abs(p - drag.a) > 6; } at = geo.inv(p); draw(); });
    cv.addEventListener('pointerup', () => { if (!drag) return; const d = drag; drag = null; if (d.on) { zoom = [geo.inv(Math.min(d.a, d.b)), geo.inv(Math.max(d.a, d.b))]; pin = null; } else pin = pin != null ? null : geo.inv(d.a); draw(); });
    cv.addEventListener('pointercancel', () => { drag = null; draw(); });
    cv.addEventListener('pointerleave', () => { at = null; if (!drag) draw(); });
    cv.addEventListener('dblclick', () => { zoom = pin = null; draw(); });
    cv.addEventListener('keydown', (e) => { if (!geo || !['ArrowLeft', 'ArrowRight'].includes(e.key)) return; e.preventDefault(); const mid = pin != null ? pin : geo.inv(geo.w / 2); pin = geo.inv(Math.max(PAD.l, Math.min(geo.w - PAD.r, geo.X(mid) + (e.key === 'ArrowLeft' ? -8 : 8)))); draw(); });
    new ResizeObserver(() => draw()).observe(cv);
    if (window.matchMedia) matchMedia('(prefers-color-scheme:dark)').addEventListener('change', () => draw());
    return { draw, data: () => D, all: () => { zoom = pin = null; draw(); },
      png: (name) => { const t = document.createElement('canvas'); t.width = cv.width; t.height = cv.height; const g = t.getContext('2d'); g.fillStyle = K.css('--card'); g.fillRect(0, 0, t.width, t.height); g.drawImage(cv, 0, 0); t.toBlob((b) => K.save(name, b)); } };
  };
})();
