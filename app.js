(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const reduceMotion = matchMedia("(prefers-reduced-motion: reduce)");
  const S = {
    trades: [], perf: null, byMember: new Map(), perfByMember: new Map(),
    view: "rank", rankSort: "avg_ret", rankParty: "", rankChamber: "",
    tType: "", tChamber: "", shown: 60, filtered: [], sheetMember: "",
  };

  // ---------------------------------------------------------------- formatting
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const nf1 = new Intl.NumberFormat("de-DE", { minimumFractionDigits: 1, maximumFractionDigits: 1 });
  const pct = (x, sign = true) => {
    if (x == null) return "–";
    const r = Math.round(x * 1000) / 10;
    return (sign && r > 0 ? "+" : r < 0 ? "−" : "") + nf1.format(Math.abs(r)) + " %";
  };
  const cls = (x) => { const r = x == null ? 0 : Math.round(x * 1000); return r > 0 ? "up" : r < 0 ? "down" : ""; };
  const fmtDate = (d) => (d ? new Date(d + "T00:00:00").toLocaleDateString("de-DE", { day: "2-digit", month: "2-digit", year: "numeric" }) : "–");
  const money = (n) => {
    if (n == null) return "–";
    if (n >= 1e6) return nf1.format(n / 1e6).replace(",0", "") + " Mio. $";
    if (n >= 1e3) return Math.round(n / 1e3).toLocaleString("de-DE") + " Tsd. $";
    return n.toLocaleString("de-DE") + " $";
  };
  const amount = (t) => (t.amount_min == null ? esc(t.amount || "–") : t.amount_max == null ? "über " + money(t.amount_min - 1) : money(t.amount_min) + " bis " + money(t.amount_max));
  const partyCode = (p) => (p === "Democrat" ? "D" : p === "Republican" ? "R" : p === "Independent" ? "I" : "");
  const partyName = (p) => ({ Democrat: "Demokrat", Republican: "Republikaner", Independent: "Unabhängig" }[p] || "Partei unbekannt");
  const initials = (n) => {
    const w = n.replace(/,?\s+(Jr|Sr|II|III|IV)\.?$/i, "").split(/\s+/).filter((x) => /^[A-ZÀ-Ý]/.test(x));
    return ((w[0] || "?")[0] + (w.length > 1 ? w[w.length - 1][0] : "")).toUpperCase();
  };
  const where = (m) => [m.chamber === "Senate" ? "Senat" : "Haus", m.district || m.state].filter(Boolean).join(" · ");
  const typeClass = (t) => (t === "Kauf" ? "buy" : t === "Tausch" ? "swap" : "sell");
  const chevron = '<svg class="chev" viewBox="0 0 8 14" aria-hidden="true"><path d="M1 1l6 6-6 6"/></svg>';

  // ---------------------------------------------------------------- springs
  // Apple style spring defined by damping ratio and response (seconds). Starts from the
  // current value and velocity, so every animation can be interrupted and re-targeted.
  function spring({ from, to, velocity = 0, damping = 1, response = 0.35, onUpdate, onDone }) {
    if (reduceMotion.matches) { onUpdate(to, 0); onDone && onDone(); return { stop() {}, value: () => to, velocity: () => 0 }; }
    const k = Math.pow((2 * Math.PI) / response, 2);
    const c = (4 * Math.PI * damping) / response;
    let x = from, v = velocity, last = performance.now(), raf = 0, done = false;
    const step = (now) => {
      let dt = Math.min(0.064, (now - last) / 1000);
      last = now;
      while (dt > 0) { // fixed sub steps for stability
        const h = Math.min(dt, 1 / 240);
        const a = -k * (x - to) - c * v;
        v += a * h; x += v * h; dt -= h;
      }
      if (Math.abs(x - to) < 0.3 && Math.abs(v) < 2) { x = to; v = 0; done = true; }
      onUpdate(x, v);
      if (done) { onDone && onDone(); return; }
      raf = requestAnimationFrame(step);
    };
    raf = requestAnimationFrame(step);
    return { stop() { cancelAnimationFrame(raf); done = true; }, value: () => x, velocity: () => v };
  }
  // Momentum projection used by iOS scroll views.
  const project = (v, d = 0.998) => ((v / 1000) * d) / (1 - d);
  const rubberband = (o, dim, c = 0.55) => (o * dim * c) / (dim + c * Math.abs(o));

  // ---------------------------------------------------------------- segmented controls
  function segmented(el, onChange) {
    const thumb = el.querySelector(".seg-thumb") || el.appendChild(Object.assign(document.createElement("span"), { className: "seg-thumb" }));
    let anim = null, cur = null;
    const buttons = [...el.querySelectorAll("button")];
    const attr = buttons[0].hasAttribute("aria-selected") ? "aria-selected" : "aria-pressed";
    const place = (btn, animate) => {
      const x = btn.offsetLeft - 2, w = btn.offsetWidth;
      thumb.style.width = w + "px";
      if (!animate || cur == null) { cur = x; thumb.style.transform = `translateX(${x}px)`; return; }
      const from = anim ? anim.value() : cur, vel = anim ? anim.velocity() : 0;
      anim && anim.stop();
      anim = spring({ from, to: x, velocity: vel, damping: 1, response: 0.3,
        onUpdate: (v) => { cur = v; thumb.style.transform = `translateX(${v}px)`; }, onDone: () => (anim = null) });
    };
    const select = (btn, animate = true, fire = true) => {
      buttons.forEach((b) => b.setAttribute(attr, String(b === btn)));
      place(btn, animate);
      if (fire) onChange(btn.dataset.v ?? btn.dataset.view);
    };
    buttons.forEach((b) => b.addEventListener("pointerdown", () => b.getAttribute(attr) !== "true" && select(b)));
    buttons.forEach((b) => b.addEventListener("click", (e) => { if (e.detail === 0 && b.getAttribute(attr) !== "true") select(b); }));
    const api = {
      set(v) { const b = buttons.find((x) => (x.dataset.v ?? x.dataset.view) === v); if (b) select(b, false, false); },
      relayout() { const b = buttons.find((x) => x.getAttribute(attr) === "true"); b && place(b, false); },
    };
    requestAnimationFrame(api.relayout);
    return api;
  }

  // ---------------------------------------------------------------- ranking view
  function renderSummary() {
    const p = S.perf;
    if (!p) { $("summary").innerHTML = ""; return; }
    const ranked = p.members.filter((m) => m.ranked);
    const best = [...ranked].sort((a, b) => b.avg_ret - a.avg_ret)[0];
    const priced = S.trades.filter((t) => t.ret != null);
    const avgAll = priced.reduce((s, t) => s + t.ret, 0) / (priced.length || 1);
    const avgBench = priced.reduce((s, t) => s + t.bench, 0) / (priced.length || 1);
    const beat = ranked.filter((m) => m.avg_excess > 0).length;
    $("summary").innerHTML = `
      ${best ? `<div class="tile link" data-member="${esc(best.member)}"><div class="k">Beste Ø Rendite</div><div class="v ${cls(best.avg_ret)}">${pct(best.avg_ret)}</div><div class="s">${esc(best.member)} · ${best.n} Trades</div></div>` : ""}
      <div class="tile"><div class="k">Ø aller Trades</div><div class="v ${cls(avgAll)}">${pct(avgAll)}</div><div class="s">S&amp;P 500 im gleichen Zeitraum ${pct(avgBench)}</div></div>
      <div class="tile"><div class="k">Schlagen den Markt</div><div class="v">${beat} von ${ranked.length}</div><div class="s">S&amp;P 500 in 12 Monaten ${pct(p.benchmark_1y)}</div></div>`;
  }

  function rankRow(m, i) {
    const pc = partyCode(m.party);
    return `<li><button type="button" class="row" data-member="${esc(m.member)}">
      <span class="rank">${i == null ? "" : i + 1}</span>
      <span class="avatar ${pc}" aria-hidden="true">${esc(initials(m.member))}</span>
      <span style="min-width:0">
        <span class="name" style="display:block">${esc(m.member)}</span>
        <span class="meta" style="display:block"><span class="hit" title="Trefferquote"><i style="width:${Math.round(m.hit_rate * 100)}%"></i></span>${Math.round(m.hit_rate * 100)} % Treffer · ${m.n} Trades · ${esc(where(m))}</span>
      </span>
      <span class="ret"><span class="pct ${cls(m.avg_ret)}">${pct(m.avg_ret)}</span><span class="vs">vs. S&amp;P ${pct(m.avg_excess)}</span></span>
      ${chevron}
    </button></li>`;
  }

  function renderRank() {
    const p = S.perf;
    if (!p) {
      $("rankList").innerHTML = `<li class="empty">Für die Rangliste liegen noch keine Kursdaten vor.</li>`;
      $("fewList").innerHTML = ""; $("fewHead").hidden = true; return;
    }
    const q = $("rankQ").value.trim().toLowerCase();
    const list = p.members.filter((m) => (!S.rankParty || m.party === S.rankParty) && (!S.rankChamber || m.chamber === S.rankChamber) && (!q || m.member.toLowerCase().includes(q)));
    const key = S.rankSort;
    const sorted = (a) => [...a].sort((x, y) => y[key] - x[key] || y.n - x.n);
    const ranked = sorted(list.filter((m) => m.ranked));
    const few = sorted(list.filter((m) => !m.ranked));
    $("minTrades").textContent = p.min_trades;
    $("rankList").innerHTML = ranked.length ? ranked.map(rankRow).join("") : `<li class="empty">Keine Politiker für diese Auswahl.</li>`;
    $("fewHead").hidden = !few.length;
    $("fewList").innerHTML = few.map((m) => rankRow(m, null)).join("");
    $("method").textContent = `Bewertet werden alle Aktientrades mit Ticker, deren Handelstag zwischen dem ${fmtDate(p.window_start)} und dem ${fmtDate(p.asof)} liegt (${p.priced_trades.toLocaleString("de-DE")} von ${p.window_trades.toLocaleString("de-DE")} Trades mit Kursdaten). Bei Käufen zählt die Kursentwicklung seit dem Handelstag einschließlich Dividenden. Bei Verkäufen zählt die Gegenrichtung, ein Verkauf war also gut, wenn die Aktie danach gefallen ist. „vs. S&P“ ist der Unterschied zum S&P 500 ETF (SPY) über denselben Zeitraum. Der Durchschnitt gewichtet jeden Trade gleich, unabhängig vom Betrag. Trades jüngeren Datums hatten weniger Zeit, sich zu entwickeln.`;
  }

  // ---------------------------------------------------------------- trades view
  function tradeRow(t, { showMember = true } = {}) {
    const late = t._delay != null && t._delay > 45;
    const right = t.ret != null
      ? `<div class="tret ${cls(t.ret)}">${pct(t.ret)}</div><div class="sub">S&amp;P ${pct(t.bench)}</div>`
      : `<div class="amt">${amount(t)}</div>`;
    const who = showMember ? `<span class="who" data-member="${esc(t.member)}">${esc(t.member)}</span> · ` : "";
    const filed = `gemeldet ${fmtDate(t.filed)}${t._delay != null ? ` <span class="${late ? "late" : ""}">(${t._delay} T.)</span>` : ""}`;
    return `<li class="trow">
      <div class="top">${t.ticker ? `<span class="tk click" data-ticker="${esc(t.ticker)}">${esc(t.ticker)}</span>` : ""}<span class="pill ${typeClass(t.type)}">${esc(t.type)}</span>${/^(OP|Stock Option)$/.test(t.asset_type || "") ? '<span class="pill swap">Option</span>' : ""}<span class="asset" title="${esc(t.asset)}">${esc(t.asset)}</span></div>
      <div class="right">${right}</div>
      <div class="sub">${who}${fmtDate(t.date)} · ${t.ret != null ? amount(t) + " · " : ""}${filed} · <a href="${esc(t.source)}" target="_blank" rel="noopener">Original</a></div>
    </li>`;
  }

  function applyTrades() {
    const q = $("q").value.trim().toLowerCase();
    const period = +$("period").value;
    const since = period ? new Date(Date.now() - period * 864e5).toISOString().slice(0, 10) : "";
    const only = $("tickerOnly").checked;
    S.filtered = S.trades.filter((t) =>
      (!since || (t.filed || "") >= since) &&
      (!S.tChamber || t.chamber === S.tChamber) &&
      (!S.tType || (S.tType === "Kauf" ? t.type === "Kauf" : t.type === "Verkauf" || t.type === "Teilverkauf")) &&
      (!only || t.ticker) && (!q || t._search.includes(q)));
    S.shown = 60;
    renderTrades();
  }
  function renderTrades() {
    const r = S.filtered;
    $("count").textContent = `${r.length.toLocaleString("de-DE")} Transaktionen`;
    $("tradeList").innerHTML = r.length ? r.slice(0, S.shown).map((t) => tradeRow(t)).join("") : `<li class="empty">Keine Transaktionen für diese Auswahl.</li>`;
    $("more").hidden = S.shown >= r.length;
  }

  // ---------------------------------------------------------------- chart
  function chart(trades, perf) {
    const pts = trades.filter((t) => t.ret != null);
    if (!pts.length) return `<p class="empty">Keine bewerteten Aktientrades in den letzten 12 Monaten.</p>`;
    const W = 640, H = 230, L = 44, R = 12, T = 12, B = 26;
    const x0 = +new Date(perf.window_start), x1 = +new Date(perf.asof);
    const maxAbs = Math.max(0.1, ...pts.map((t) => Math.abs(t.ret)));
    const steps = [0.1, 0.2, 0.25, 0.5, 1, 2, 5];
    const stepY = steps.find((s) => maxAbs / s <= 3) || 5;
    const top = Math.ceil(maxAbs / stepY) * stepY;
    const sx = (d) => L + ((+new Date(d) - x0) / (x1 - x0)) * (W - L - R);
    const sy = (v) => T + ((top - Math.max(-top, Math.min(top, v))) / (2 * top)) * (H - T - B);
    let g = "";
    for (let v = -top; v <= top + 1e-9; v += stepY) {
      const y = sy(v).toFixed(1);
      g += `<line class="${Math.abs(v) < 1e-9 ? "zero" : "grid"}" x1="${L}" x2="${W - R}" y1="${y}" y2="${y}"/><text x="${L - 6}" y="${(+y + 4).toFixed(1)}" text-anchor="end">${v > 0 ? "+" : v < 0 ? "−" : ""}${Math.round(Math.abs(v) * 100)} %</text>`;
    }
    const start = new Date(perf.window_start);
    for (let i = 0; i <= 12; i += 3) {
      const d = new Date(start.getFullYear(), start.getMonth() + i, 1);
      if (+d < x0 || +d > x1) continue;
      g += `<text x="${sx(d).toFixed(1)}" y="${H - 6}" text-anchor="middle">${d.toLocaleDateString("de-DE", { month: "short", year: "2-digit" })}</text>`;
    }
    const dots = pts.map((t) => {
      const col = t.ret >= 0 ? "var(--green-dot)" : "var(--red-dot)";
      const sell = t.type !== "Kauf";
      return `<circle cx="${sx(t.date).toFixed(1)}" cy="${sy(t.ret).toFixed(1)}" r="4.5" fill="${sell ? "var(--card)" : col}" stroke="${col}" stroke-width="${sell ? 2 : 0}" fill-opacity="${sell ? 1 : 0.85}"><title>${esc(t.ticker)} ${esc(t.type)} ${fmtDate(t.date)}: ${pct(t.ret)}</title></circle>`;
    }).join("");
    return `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Rendite der einzelnen Trades nach Handelsdatum">${g}${dots}</svg>
      <div class="legend"><span><i style="background:var(--green-dot)"></i>Kauf</span><span><i style="border:2px solid var(--green-dot);width:9px;height:9px"></i>Verkauf</span><span>Grün im Plus, Rot im Minus</span></div>`;
  }

  // ---------------------------------------------------------------- sheet
  const sheet = $("sheet"), scrim = $("scrim");
  let sheetY = 0, sheetAnim = null, sheetOpen = false, lastFocus = null;
  const sheetH = () => sheet.getBoundingClientRect().height || innerHeight;
  const setY = (y) => {
    sheetY = y;
    sheet.style.transform = `translateY(${y}px)`;
    scrim.style.opacity = String(Math.max(0, Math.min(1, 1 - y / sheetH())));
  };
  function animateSheet(to, { velocity, damping = 1, response = 0.4, done } = {}) {
    const vel = velocity ?? (sheetAnim ? sheetAnim.velocity() : 0);
    sheetAnim && sheetAnim.stop();
    sheetAnim = spring({ from: sheetY, to, velocity: vel, damping, response, onUpdate: setY, onDone: () => { sheetAnim = null; done && done(); } });
  }

  function fillSheet(name) {
    const trades = S.byMember.get(name) || [];
    const m = S.perfByMember.get(name);
    const any = trades[0] || {};
    const info = m || { member: name, party: any.party, chamber: any.chamber, state: any.state, district: any.district };
    const pc = partyCode(info.party);
    $("sheetAvatar").className = `avatar big ${pc}`;
    $("sheetAvatar").textContent = initials(name);
    $("sheetName").textContent = name;
    $("sheetMeta").textContent = `${partyName(info.party)} · ${where(info)}`;
    $("sheetMetrics").innerHTML = m ? `
      <div class="metric"><div class="k">Ø Rendite</div><div class="v ${cls(m.avg_ret)}">${pct(m.avg_ret)}</div><div class="s">je Trade, 12 Monate</div></div>
      <div class="metric"><div class="k">vs. S&amp;P 500</div><div class="v ${cls(m.avg_excess)}">${pct(m.avg_excess)}</div><div class="s">Überrendite je Trade</div></div>
      <div class="metric"><div class="k">Trefferquote</div><div class="v">${Math.round(m.hit_rate * 100)} %</div><div class="s">Trades im Plus</div></div>
      <div class="metric"><div class="k">Trades</div><div class="v">${m.n}</div><div class="s">${m.buys} Käufe · ${m.sells} Verkäufe</div></div>`
      : `<div class="metric" style="grid-column:1/-1"><div class="k">Bewertung</div><div class="s" style="white-space:normal">Keine Aktientrades mit Kursdaten in den letzten 12 Monaten.</div></div>`;
    const cutoff = S.perf ? S.perf.window_start : "";
    $("sheetChart").innerHTML = S.perf ? chart(trades.filter((t) => t.date >= cutoff), S.perf) : "";
    const hist = [...trades].sort((a, b) => (b.date || "").localeCompare(a.date || ""));
    $("sheetHistHead").textContent = `Historie · ${hist.length.toLocaleString("de-DE")} Transaktionen`;
    $("sheetHist").innerHTML = hist.slice(0, 300).map((t) => tradeRow(t, { showMember: false })).join("") +
      (hist.length > 300 ? `<li class="empty">Die ältesten ${hist.length - 300} Transaktionen sind ausgeblendet.</li>` : "");
    $("sheetScroll").scrollTop = 0;
  }

  function openSheet(name) {
    S.sheetMember = name;
    fillSheet(name);
    if (!sheetOpen) {
      lastFocus = document.activeElement;
      sheet.hidden = false; scrim.hidden = false;
      if (!sheetAnim) setY(sheetH());
      document.documentElement.style.overflow = "hidden";
    }
    sheetOpen = true;
    animateSheet(0, { damping: 1, response: 0.42 });
    sheet.focus({ preventScroll: true });
    saveUrl();
  }
  function closeSheet(velocity) {
    if (!sheetOpen) return;
    sheetOpen = false;
    S.sheetMember = "";
    document.documentElement.style.overflow = "";
    animateSheet(sheetH(), { velocity, damping: 1, response: 0.36, done: () => { if (!sheetOpen) { sheet.hidden = true; scrim.hidden = true; } } });
    lastFocus && lastFocus.focus && lastFocus.focus({ preventScroll: true });
    saveUrl();
  }

  // Drag to dismiss: 1:1 tracking, velocity handoff, projected end point decides.
  (() => {
    let drag = null;
    const start = (e) => {
      if (e.button !== 0 || e.target.closest(".close, a")) return;
      const inScroll = e.target.closest(".sheet-scroll");
      if (inScroll && $("sheetScroll").scrollTop > 0) return;
      drag = { id: e.pointerId, y0: e.clientY, s0: sheetY, hist: [[e.timeStamp, e.clientY]], active: !inScroll };
      if (sheetAnim) { drag.s0 = sheetY; sheetAnim.stop(); sheetAnim = null; } // grab mid flight
    };
    const move = (e) => {
      if (!drag || e.pointerId !== drag.id) return;
      const dy = e.clientY - drag.y0;
      if (!drag.active) {
        if (dy > 10 && $("sheetScroll").scrollTop <= 0) { drag.active = true; drag.y0 = e.clientY; sheet.setPointerCapture(e.pointerId); }
        else if (Math.abs(dy) > 10) { drag = null; return; }
        else return;
      }
      if (!sheet.hasPointerCapture(e.pointerId)) sheet.setPointerCapture(e.pointerId);
      const raw = drag.s0 + (e.clientY - drag.y0);
      setY(raw < 0 ? -rubberband(-raw, sheetH()) : raw);
      drag.hist.push([e.timeStamp, e.clientY]);
      if (drag.hist.length > 6) drag.hist.shift();
      e.preventDefault();
    };
    const end = (e) => {
      if (!drag || e.pointerId !== drag.id) return;
      const was = drag; drag = null;
      if (!was.active) { if (sheetY !== 0 && sheetOpen) animateSheet(0); return; }
      const h = was.hist, a = h[0], b = h[h.length - 1];
      const v = b[0] - a[0] > 0 ? ((b[1] - a[1]) / (b[0] - a[0])) * 1000 : 0; // px/s
      const projected = sheetY + project(v);
      if (projected > sheetH() * 0.45 || v > 1200) closeSheet(v);
      else animateSheet(0, { velocity: v, damping: 0.8, response: 0.35 });
    };
    sheet.addEventListener("pointerdown", start);
    sheet.addEventListener("pointermove", move);
    sheet.addEventListener("pointerup", end);
    sheet.addEventListener("pointercancel", end);
  })();
  scrim.addEventListener("click", () => closeSheet());
  $("sheetClose").addEventListener("click", () => closeSheet());
  document.addEventListener("keydown", (e) => {
    if (!sheetOpen) return;
    if (e.key === "Escape") closeSheet();
    if (e.key === "Tab") { // keep focus inside the sheet
      const f = [...sheet.querySelectorAll("button, a, [tabindex]")].filter((x) => x.offsetParent);
      if (!f.length) return;
      if (e.shiftKey && document.activeElement === f[0]) { e.preventDefault(); f[f.length - 1].focus(); }
      else if (!e.shiftKey && document.activeElement === f[f.length - 1]) { e.preventDefault(); f[0].focus(); }
    }
  });
  addEventListener("resize", () => { if (!sheetOpen && !sheet.hidden) setY(sheetH()); });

  // ---------------------------------------------------------------- view switching
  let viewSeg;
  function setView(v, push = true) {
    S.view = v;
    $("viewRank").hidden = v !== "rank";
    $("viewTrades").hidden = v !== "trades";
    $("title").textContent = v === "rank" ? "Rangliste" : "Transaktionen";
    $("barTitle").textContent = v === "rank" ? "Rangliste" : "Transaktionen";
    if (push) saveUrl();
    requestAnimationFrame(() => document.querySelectorAll(".segmented").forEach((s) => s._api && s._api.relayout()));
  }

  // ---------------------------------------------------------------- events
  document.addEventListener("click", (e) => {
    const t = e.target.closest("[data-ticker]");
    if (t) {
      if (sheetOpen) closeSheet();
      $("q").value = t.dataset.ticker; $("period").value = "0";
      viewSeg.set("trades"); setView("trades"); applyTrades();
      scrollTo({ top: 0, behavior: reduceMotion.matches ? "auto" : "smooth" });
      return;
    }
    const m = e.target.closest("[data-member]");
    if (m && !e.target.closest("a")) openSheet(m.dataset.member);
  });
  const bind = (id, key, fn) => { const el = $(id); el._api = segmented(el, (v) => { S[key] = v; fn(); saveUrl(); }); return el._api; };
  viewSeg = segmented(document.querySelector(".bar .segmented"), (v) => { setView(v); scrollTo({ top: 0 }); });
  document.querySelector(".bar .segmented")._api = viewSeg;
  bind("rankSort", "rankSort", renderRank);
  bind("rankParty", "rankParty", () => { renderRank(); });
  bind("rankChamber", "rankChamber", renderRank);
  bind("tType", "tType", applyTrades);
  bind("tChamber", "tChamber", applyTrades);
  let timer;
  $("rankQ").addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(renderRank, 120); });
  $("q").addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(() => { applyTrades(); saveUrl(); }, 150); });
  $("period").addEventListener("change", applyTrades);
  $("tickerOnly").addEventListener("change", applyTrades);
  $("more").addEventListener("click", () => { S.shown += 60; renderTrades(); });

  const bar = $("bar");
  const onScroll = () => bar.classList.toggle("scrolled", scrollY > 48);
  addEventListener("scroll", onScroll, { passive: true });
  addEventListener("resize", () => document.querySelectorAll(".segmented").forEach((s) => s._api && s._api.relayout()));

  // ---------------------------------------------------------------- URL state
  function saveUrl() {
    const p = new URLSearchParams();
    if (S.view !== "rank") p.set("ansicht", "transaktionen");
    if (S.sheetMember) p.set("politiker", S.sheetMember);
    const q = $("q").value.trim(); if (S.view === "trades" && q) p.set("q", q);
    try { history.replaceState(null, "", p.toString() ? "?" + p : location.pathname); } catch (_) { /* sandboxed */ }
  }
  function loadUrl() {
    const p = new URLSearchParams(location.search);
    if (p.get("ansicht") === "transaktionen") { viewSeg.set("trades"); setView("trades", false); }
    if (p.get("q")) $("q").value = p.get("q");
    return p.get("politiker");
  }

  // ---------------------------------------------------------------- load
  const getJSON = (u) => fetch(u, { cache: "no-cache" }).then((r) => (r.ok ? r.json() : null)).catch(() => null);
  Promise.all([getJSON("data/trades.json"), getJSON("data/performance.json")]).then(([d, perf]) => {
    if (!d) { $("updated").textContent = "Daten konnten nicht geladen werden. Bitte später neu laden."; return; }
    for (const t of d.trades) {
      t._search = `${t.member} ${t.ticker} ${t.asset}`.toLowerCase();
      const dl = t.date && t.filed ? Math.round((new Date(t.filed) - new Date(t.date)) / 864e5) : null;
      t._delay = dl != null && dl >= 0 ? dl : null;
      if (!S.byMember.has(t.member)) S.byMember.set(t.member, []);
      S.byMember.get(t.member).push(t);
    }
    S.trades = d.trades;
    S.perf = perf;
    if (perf) perf.members.forEach((m) => S.perfByMember.set(m.member, m));
    const up = new Date(d.updated);
    $("updated").textContent = `Aktualisiert am ${up.toLocaleDateString("de-DE", { day: "numeric", month: "long", year: "numeric" })}${perf ? ` · Kurse vom ${fmtDate(perf.asof)}` : ""}`;
    const paper = d.filings || [];
    $("paperSummary").textContent = `Nicht auswertbare Meldungen (${paper.length})`;
    $("paper").innerHTML = paper.slice(0, 400).map((f) => `<li>${fmtDate(f.filed)} · ${esc(f.member)} · <a href="${esc(f.source)}" target="_blank" rel="noopener">${f.paper ? "Papiermeldung" : "Meldung"}</a></li>`).join("");
    const who = loadUrl();
    renderSummary();
    renderRank();
    applyTrades();
    if (who && S.byMember.has(who)) openSheet(who);
  });
})();
