(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const reduceMotion = matchMedia("(prefers-reduced-motion: reduce)");
  const S = {
    view: "news", loaded: {},
    trades: [], perf: null, byMember: new Map(), perfByMember: new Map(),
    rankSort: "avg_ret", rankParty: "", rankChamber: "", kMode: "rank",
    tType: "", tChamber: "", shown: 60, filtered: [],
    inst: null, ins: null, insMin: 100000, insShown: 60,
    trump: null, trumpType: "", trumpShown: 60,
    markets: null, mSel: "^GSPC", mRange: "1M",
    sheetKey: "", ccy: "USD", fx: null, insMode: "buy",
  };
  try { if (localStorage.getItem("ccy") === "EUR") S.ccy = "EUR"; } catch (_) { /* storage blocked */ }

  // ================================================================ formatting
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const nf1 = new Intl.NumberFormat("de-DE", { minimumFractionDigits: 1, maximumFractionDigits: 1 });
  const nf2 = new Intl.NumberFormat("de-DE", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const nf0 = new Intl.NumberFormat("de-DE", { maximumFractionDigits: 0 });
  const pct = (x, sign = true) => {
    if (x == null) return "–";
    const r = Math.round(x * 1000) / 10;
    return (sign && r > 0 ? "+" : r < 0 ? "−" : "") + nf1.format(Math.abs(r)) + " %";
  };
  const cls = (x) => { const r = x == null ? 0 : Math.round(x * 1000); return r > 0 ? "up" : r < 0 ? "down" : ""; };
  const fmtDate = (d) => (d ? new Date(d.length === 10 ? d + "T00:00:00" : d).toLocaleDateString("de-DE", { day: "2-digit", month: "2-digit", year: "numeric" }) : "–");
  const conv = (n, cur = "USD") => (n == null || !S.fx || cur === S.ccy ? n : cur === "USD" ? n / S.fx : n * S.fx);
  const sym = () => (S.ccy === "EUR" && S.fx ? "€" : "$");
  const money = (n, cur = "USD") => {
    if (n == null) return "–";
    if (!S.fx && cur === "EUR") return nf0.format(n) + " €";
    n = conv(n, cur);
    const a = Math.abs(n), c = sym();
    if (a >= 1e9) return nf1.format(n / 1e9).replace(",0", "") + " Mrd. " + c;
    if (a >= 1e6) return nf1.format(n / 1e6).replace(",0", "") + " Mio. " + c;
    if (a >= 1e3) return nf0.format(n / 1e3) + " Tsd. " + c;
    return nf0.format(n) + " " + c;
  };
  const price = (n, cur = "USD") => (n == null ? "–" : !S.fx && cur === "EUR" ? nf2.format(n) + " €" : nf2.format(conv(n, cur)) + " " + sym());
  const amount = (t) => (t.amount_min == null ? esc(t.amount || "–") : t.amount_max == null ? "über " + money(t.amount_min - 1) : money(t.amount_min) + " bis " + money(t.amount_max));
  const partyCode = (p) => (p === "Democrat" ? "D" : p === "Republican" ? "R" : p === "Independent" ? "I" : "");
  const partyName = (p) => ({ Democrat: "Demokrat", Republican: "Republikaner", Independent: "Unabhängig" }[p] || "Partei unbekannt");
  const initials = (n) => {
    const w = String(n).replace(/,?\s+(Jr|Sr|II|III|IV|Inc|LLC|LP|Corp)\.?$/i, "").split(/\s+/).filter((x) => /^[A-ZÀ-Ý0-9]/i.test(x));
    return ((w[0] || "?")[0] + (w.length > 1 ? w[w.length - 1][0] : "")).toUpperCase();
  };
  const where = (m) => [m.chamber === "Senate" ? "Senat" : "Haus", m.district || m.state].filter(Boolean).join(" · ");
  const typeClass = (t) => (t === "Kauf" ? "buy" : t === "Tausch" ? "swap" : "sell");
  const chevron = '<svg class="chev" viewBox="0 0 8 14" aria-hidden="true"><path d="M1 1l6 6-6 6"/></svg>';
  const titleCase = (s) => String(s || "").toLowerCase().replace(/(^|[\s\-/&.(])([a-zà-ý])/g, (m, a, b) => a + b.toUpperCase()).replace(/\b(Inc|Corp|Co|Ltd|Plc|Llc|Lp|Etf|Spdr|Adr|Reit)\b/gi, (x) => (x.toUpperCase() === "INC" ? "Inc" : x.toUpperCase()));

  // ================================================================ springs
  function spring({ from, to, velocity = 0, damping = 1, response = 0.35, onUpdate, onDone }) {
    if (reduceMotion.matches) { onUpdate(to, 0); onDone && onDone(); return { stop() {}, value: () => to, velocity: () => 0 }; }
    const k = Math.pow((2 * Math.PI) / response, 2);
    const c = (4 * Math.PI * damping) / response;
    let x = from, v = velocity, last = performance.now(), raf = 0, done = false;
    const step = (now) => {
      let dt = Math.min(0.064, (now - last) / 1000);
      last = now;
      while (dt > 0) { const h = Math.min(dt, 1 / 240); const a = -k * (x - to) - c * v; v += a * h; x += v * h; dt -= h; }
      if (Math.abs(x - to) < 0.3 && Math.abs(v) < 2) { x = to; v = 0; done = true; }
      onUpdate(x, v);
      if (done) { onDone && onDone(); return; }
      raf = requestAnimationFrame(step);
    };
    raf = requestAnimationFrame(step);
    return { stop() { cancelAnimationFrame(raf); done = true; }, value: () => x, velocity: () => v };
  }
  const project = (v, d = 0.998) => ((v / 1000) * d) / (1 - d);
  const rubberband = (o, dim, c = 0.55) => (o * dim * c) / (dim + c * Math.abs(o));

  // ================================================================ segmented controls
  function segmented(el, onChange) {
    if (!el) return null;
    const thumb = el.querySelector(".seg-thumb") || el.appendChild(Object.assign(document.createElement("span"), { className: "seg-thumb" }));
    let anim = null, cur = null;
    const buttons = [...el.querySelectorAll("button")];
    const attr = buttons[0].hasAttribute("aria-selected") ? "aria-selected" : "aria-pressed";
    const val = (b) => b.dataset.v ?? b.dataset.view;
    const place = (btn, animate) => {
      if (!btn.offsetWidth) return;
      const x = btn.offsetLeft - 2, w = btn.offsetWidth;
      thumb.style.width = w + "px";
      if (!animate || cur == null) { anim && anim.stop(); anim = null; cur = x; thumb.style.transform = `translateX(${x}px)`; return; }
      const from = anim ? anim.value() : cur, vel = anim ? anim.velocity() : 0;
      anim && anim.stop();
      anim = spring({ from, to: x, velocity: vel, damping: 1, response: 0.3, onUpdate: (v) => { cur = v; thumb.style.transform = `translateX(${v}px)`; }, onDone: () => (anim = null) });
    };
    const select = (btn, animate = true, fire = true) => {
      buttons.forEach((b) => b.setAttribute(attr, String(b === btn)));
      place(btn, animate);
      if (fire) onChange(val(btn));
    };
    buttons.forEach((b) => {
      b.addEventListener("pointerdown", (e) => { if (e.button === 0 && b.getAttribute(attr) !== "true") select(b); });
      b.addEventListener("click", (e) => { if (e.detail === 0 && b.getAttribute(attr) !== "true") select(b); });
    });
    const api = {
      set(v, fire = false) { const b = buttons.find((x) => val(x) === v); if (b) select(b, false, fire); },
      relayout() { const b = buttons.find((x) => x.getAttribute(attr) === "true"); b && place(b, false); },
    };
    el._api = api;
    requestAnimationFrame(api.relayout);
    return api;
  }
  const relayoutAll = () => document.querySelectorAll(".segmented").forEach((s) => s._api && s._api.relayout());

  // ================================================================ sheet
  const sheet = $("sheet"), scrim = $("scrim");
  let sheetY = 0, sheetAnim = null, sheetOpen = false, lastFocus = null;
  const sheetH = () => sheet.getBoundingClientRect().height || innerHeight;
  const setY = (y) => { sheetY = y; sheet.style.transform = `translateY(${y}px)`; scrim.style.opacity = String(Math.max(0, Math.min(1, 1 - y / sheetH()))); };
  function animateSheet(to, { velocity, damping = 1, response = 0.4, done } = {}) {
    const vel = velocity ?? (sheetAnim ? sheetAnim.velocity() : 0);
    sheetAnim && sheetAnim.stop();
    sheetAnim = spring({ from: sheetY, to, velocity: vel, damping, response, onUpdate: setY, onDone: () => { sheetAnim = null; done && done(); } });
  }
  function openSheet({ key, avatar, avatarCls, title, meta, body, after }) {
    S.sheetKey = key || "";
    $("sheetAvatar").className = `avatar big ${avatarCls || ""}`;
    $("sheetAvatar").textContent = avatar;
    $("sheetName").textContent = title;
    $("sheetMeta").textContent = meta;
    $("sheetBody").innerHTML = body;
    $("sheetScroll").scrollTop = 0;
    if (!sheetOpen) {
      lastFocus = document.activeElement;
      sheet.hidden = false; scrim.hidden = false;
      if (!sheetAnim) setY(sheetH());
      document.documentElement.style.overflow = "hidden";
    }
    sheetOpen = true;
    animateSheet(0, { damping: 1, response: 0.42 });
    sheet.focus({ preventScroll: true });
    after && requestAnimationFrame(after);
    saveUrl();
  }
  function closeSheet(velocity) {
    if (!sheetOpen) return;
    sheetOpen = false; S.sheetKey = "";
    document.documentElement.style.overflow = "";
    animateSheet(sheetH(), { velocity, damping: 1, response: 0.36, done: () => { if (!sheetOpen) { sheet.hidden = true; scrim.hidden = true; } } });
    lastFocus && lastFocus.focus && lastFocus.focus({ preventScroll: true });
    saveUrl();
  }
  (() => { // drag to dismiss with velocity handoff
    let drag = null;
    sheet.addEventListener("pointerdown", (e) => {
      if (e.button !== 0 || e.target.closest(".close, a, button, .segmented")) return;
      const inScroll = e.target.closest(".sheet-scroll");
      if (inScroll && $("sheetScroll").scrollTop > 0) return;
      if (sheetAnim) { sheetAnim.stop(); sheetAnim = null; }
      drag = { id: e.pointerId, y0: e.clientY, s0: sheetY, hist: [[e.timeStamp, e.clientY]], active: !inScroll };
    });
    sheet.addEventListener("pointermove", (e) => {
      if (!drag || e.pointerId !== drag.id) return;
      const dy = e.clientY - drag.y0;
      if (!drag.active) {
        if (dy > 10 && $("sheetScroll").scrollTop <= 0) { drag.active = true; drag.y0 = e.clientY; }
        else if (Math.abs(dy) > 10) { drag = null; return; } else return;
      }
      if (!sheet.hasPointerCapture(e.pointerId)) sheet.setPointerCapture(e.pointerId);
      const raw = drag.s0 + (e.clientY - drag.y0);
      setY(raw < 0 ? -rubberband(-raw, sheetH()) : raw);
      drag.hist.push([e.timeStamp, e.clientY]); if (drag.hist.length > 6) drag.hist.shift();
      e.preventDefault();
    });
    const end = (e) => {
      if (!drag || e.pointerId !== drag.id) return;
      const was = drag; drag = null;
      if (!was.active) { if (sheetY !== 0 && sheetOpen) animateSheet(0); return; }
      const h = was.hist, a = h[0], b = h[h.length - 1];
      const v = b[0] - a[0] > 0 ? ((b[1] - a[1]) / (b[0] - a[0])) * 1000 : 0;
      if (sheetY + project(v) > sheetH() * 0.45 || v > 1200) closeSheet(v);
      else animateSheet(0, { velocity: v, damping: 0.8, response: 0.35 });
    };
    sheet.addEventListener("pointerup", end);
    sheet.addEventListener("pointercancel", end);
  })();
  scrim.addEventListener("click", () => closeSheet());
  $("sheetClose").addEventListener("click", () => closeSheet());
  document.addEventListener("keydown", (e) => {
    if (!sheetOpen) return;
    if (e.key === "Escape") closeSheet();
    if (e.key === "Tab") {
      const f = [...sheet.querySelectorAll("button, a, [tabindex]")].filter((x) => x.offsetParent);
      if (!f.length) return;
      if (e.shiftKey && document.activeElement === f[0]) { e.preventDefault(); f[f.length - 1].focus(); }
      else if (!e.shiftKey && document.activeElement === f[f.length - 1]) { e.preventDefault(); f[0].focus(); }
    }
  });
  addEventListener("resize", () => { if (!sheetOpen && !sheet.hidden) setY(sheetH()); relayoutAll(); });

  // ================================================================ data loading
  const getJSON = (u) => fetch(u, { cache: "no-cache" }).then((r) => (r.ok ? r.json() : null)).catch(() => null);
  const loaders = {
    kongress: () => Promise.all([getJSON("data/trades.json"), getJSON("data/performance.json")]).then(([d, perf]) => initKongress(d, perf)),
    investoren: () => getJSON("data/institutions.json").then(initInvestors),
    news: () => Promise.all([getJSON("data/news.json"), getJSON("data/recap.json"), getJSON("data/calendar.json")]).then(([n, r, c]) => { renderCalendar(c); initNews(n, r); }),
    insider: () => Promise.all([getJSON("data/insiders.json"), getJSON("data/bafin.json")]).then(([a, b]) => initInsider(a, b)),
    maerkte: () => Promise.all([getJSON("data/markets.json"), getJSON("data/sectors.json"), getJSON("data/rates.json")]).then(([m, sec, r]) => { S.sectors = sec || S.sectors; initMarkets(m); renderRates(r); }),
    krypto: () => Promise.all([S.markets ? Promise.resolve(S.markets) : getJSON("data/markets.json"), getJSON("data/btc_indicators.json"), getJSON("data/btc_backtest.json"), getJSON("data/literature_test.json")]).then(([m, ind, bt, lit]) => { S.btcInd = ind; S.btcBt = bt; S.lit = S.lit || lit; initKrypto(m); }),
    empfehlungen: () => Promise.all([getJSON("data/signals.json"), getJSON("data/backtest.json"), getJSON("data/sectors.json"), getJSON("data/shorts.json"), getJSON("data/calibration.json"), getJSON("data/rotation_test.json"), getJSON("data/backtest_5y.json"), getJSON("data/research.json"), getJSON("data/hold_test.json"), getJSON("data/hold_test_45.json"), getJSON("data/hold_test_50.json"), getJSON("data/company_info.json").then((ci) => { S.company = ci || {}; }), getJSON("data/paper.json").then(renderPaper), getJSON("data/variants.json").then((v) => { S.variants = v; }), getJSON("data/kgv_test.json").then((v) => { S.kgv = v; }), getJSON("data/hold_profit_test.json").then((v) => { S.holdProfit = v; }), getJSON("data/winner_test.json").then((v) => { S.winner = v; }), getJSON("data/strategies_test.json").then((v) => { S.strat = v; }), getJSON("data/paper_test.json").then((v) => { S.paper = v; }), getJSON("data/newer_test.json").then((v) => { S.newer = v; }), getJSON("data/paper_model.json").then(renderPaperModel), getJSON("data/leverage_test.json").then((v) => { S.lev = v; }), getJSON("data/short_test.json").then((v) => { S.shortT = v; }), getJSON("data/extension_test.json").then((v) => { S.ext = v; }), getJSON("data/tech_test.json").then((v) => { S.techT = v; }), getJSON("data/literature_test.json").then((v) => { S.lit = v; }), getJSON("data/insider_detail_test.json").then((v) => { S.idt = v; }), getJSON("data/tr_momentum.json").then(renderTrm), getJSON("data/apps.json").then((a) => { S.apps = (a && a.tickers) || {}; S.appsChecked = !!(a && a.ls_checked); }).then(() => getJSON("data/ai_biotech.json")).then(renderAiBio)])
      .then(([a, b, c, d, e, f, g, h, k, l, m50]) => { if (b) b.hold50 = m50; S.backtest = b; if (b) { b.calibration = e || b.calibration; b.rotation = f; b.fiveyear = g; b.research = h; b.hold = k; b.hold45 = l; } initSignals(a, c, d); initBacktest(b); }),
  };
  const ensure = (view) => (S.loaded[view] = S.loaded[view] || loaders[view]());
  const updatedText = (iso, extra = "") => {
    if (!iso) return "Noch keine Daten vorhanden";
    const d = new Date(iso);
    return `Aktualisiert am ${d.toLocaleDateString("de-DE", { day: "numeric", month: "long", year: "numeric" })} um ${d.toLocaleTimeString("de-DE", { hour: "2-digit", minute: "2-digit" })} Uhr${extra}`;
  };

  // ================================================================ router
  const TITLES = { news: "News", investoren: "Investoren", insider: "Insider", maerkte: "Märkte", krypto: "Krypto", empfehlungen: "Kauftipps" };
  const ORDER = Object.keys(TITLES);
  const subtitles = {};
  let topTabs = null;
  function setView(v, { scroll = true, dir = 0 } = {}) {
    if (v === "trump" || v === "kongress") { setInsMode(v); v = "insider"; }
    if (!TITLES[v]) v = "news";
    S.view = v;
    document.querySelectorAll(".page").forEach((p) => {
      p.hidden = p.id !== "page-" + v;
      p.classList.remove("from-right", "from-left");
      if (!p.hidden && dir) { void p.offsetWidth; p.classList.add(dir > 0 ? "from-right" : "from-left"); }
    });
    document.querySelectorAll(".tabbar button").forEach((b) => (b.dataset.view === v ? b.setAttribute("aria-current", "page") : b.removeAttribute("aria-current")));
    topTabs && topTabs.set(v);
    $("title").textContent = TITLES[v];
    $("barTitle").textContent = TITLES[v];
    document.title = v === "news" ? "Kongress Trades" : `${TITLES[v]} · Kongress Trades`;
    $("subtitle").textContent = subtitles[v] || "Daten werden geladen";
    if (scroll) scrollTo({ top: 0 });
    ensure(v).then(() => { if (S.view === v) $("subtitle").textContent = subtitles[v] || ""; requestAnimationFrame(relayoutAll); });
    requestAnimationFrame(relayoutAll);
    saveUrl();
  }
  addEventListener("hashchange", () => { const v = location.hash.slice(1); if (v && v !== S.view) setView(v); });
  // swipe left and right to change the page
  (() => {
    let sx = 0, sy = 0, st = 0, ok = false;
    const blocked = (el) => {
      if (sheetOpen) return true;
      if (el.closest("input, select, textarea, .segmented, #mdChart, .sheet, .scrim, [data-noswipe]")) return true;
      for (let n = el; n && n !== document.body; n = n.parentElement) {
        if (n.scrollWidth > n.clientWidth + 2 && /(auto|scroll)/.test(getComputedStyle(n).overflowX)) return true;
      }
      return false;
    };
    document.addEventListener("touchstart", (e) => {
      ok = e.touches.length === 1 && !blocked(e.target);
      if (ok) { sx = e.touches[0].clientX; sy = e.touches[0].clientY; st = Date.now(); }
    }, { passive: true });
    document.addEventListener("touchend", (e) => {
      if (!ok) return;
      ok = false;
      const t = e.changedTouches[0], dx = t.clientX - sx, dy = t.clientY - sy;
      if (Math.abs(dx) < 70 || Math.abs(dx) < Math.abs(dy) * 2 || Date.now() - st > 700) return;
      const i = ORDER.indexOf(S.view) + (dx < 0 ? 1 : -1);
      if (i < 0 || i >= ORDER.length) return;
      setView(ORDER[i], { dir: dx < 0 ? 1 : -1 });
    }, { passive: true });
  })();
  topTabs = segmented($("topTabs"), (v) => setView(v));
  document.querySelectorAll(".tabbar button").forEach((b) => b.addEventListener("click", () => setView(b.dataset.view)));
  const bar = $("bar");
  addEventListener("scroll", () => bar.classList.toggle("scrolled", scrollY > 48), { passive: true });

  // ================================================================ KONGRESS
  function initKongress(d, perf) {
    if (!d) { subtitles.kongress = "Daten konnten nicht geladen werden"; return; }
    for (const t of d.trades) {
      t._search = `${t.member} ${t.ticker} ${t.asset}`.toLowerCase();
      const dl = t.date && t.filed ? Math.round((new Date(t.filed) - new Date(t.date)) / 864e5) : null;
      t._delay = dl != null && dl >= 0 ? dl : null;
      if (!S.byMember.has(t.member)) S.byMember.set(t.member, []);
      S.byMember.get(t.member).push(t);
    }
    S.trades = d.trades; S.perf = perf;
    if (perf) perf.members.forEach((m) => S.perfByMember.set(m.member, m));
    subtitles.kongress = updatedText(d.updated, perf ? ` · Kurse vom ${fmtDate(perf.asof)}` : "");
    S.committees = d.committees || {};
    renderSummary(); renderRank(); applyTrades(); renderConflicts();
    const who = new URLSearchParams(location.search).get("politiker");
    if (who && S.byMember.has(who)) openMember(who);
  }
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
      <span class="stack"><span class="name">${esc(m.member)}</span>
        <span class="meta"><span class="hit" title="Trefferquote"><i style="width:${Math.round(m.hit_rate * 100)}%"></i></span>${Math.round(m.hit_rate * 100)} % Treffer · ${m.n} Trades · ${esc(where(m))}</span></span>
      <span class="ret"><span class="pct ${cls(m.avg_ret)}">${pct(m.avg_ret)}</span><span class="vs">vs. S&amp;P ${pct(m.avg_excess)}</span></span>
      ${chevron}</button></li>`;
  }
  function renderRank() {
    const p = S.perf;
    if (!p) { $("rankList").innerHTML = `<li class="empty">Für die Rangliste liegen noch keine Kursdaten vor.</li>`; $("fewList").innerHTML = ""; $("fewHead").hidden = true; return; }
    const q = $("rankQ").value.trim().toLowerCase();
    const list = p.members.filter((m) => (!S.rankParty || m.party === S.rankParty) && (!S.rankChamber || m.chamber === S.rankChamber) && (!q || m.member.toLowerCase().includes(q)));
    const key = S.rankSort;
    const sorted = (a) => [...a].sort((x, y) => y[key] - x[key] || y.n - x.n);
    const ranked = sorted(list.filter((m) => m.ranked)), few = sorted(list.filter((m) => !m.ranked));
    $("minTrades").textContent = p.min_trades;
    $("rankList").innerHTML = ranked.length ? ranked.map(rankRow).join("") : `<li class="empty">Keine Politiker für diese Auswahl.</li>`;
    $("fewHead").hidden = !few.length;
    $("fewList").innerHTML = few.map((m) => rankRow(m, null)).join("");
    $("method").textContent = `Bewertet werden alle Aktientrades mit Ticker, deren Handelstag zwischen dem ${fmtDate(p.window_start)} und dem ${fmtDate(p.asof)} liegt (${p.priced_trades.toLocaleString("de-DE")} von ${p.window_trades.toLocaleString("de-DE")} Trades mit Kursdaten). Bei Käufen zählt die Kursentwicklung seit dem Handelstag einschließlich Dividenden. Bei Verkäufen zählt die Gegenrichtung, ein Verkauf war also gut, wenn die Aktie danach gefallen ist. „vs. S&P“ ist der Unterschied zum S&P 500 ETF (SPY) über denselben Zeitraum. Jeder Trade zählt gleich viel, unabhängig vom Betrag. Jüngere Trades hatten weniger Zeit, sich zu entwickeln.`;
  }
  function tradeRow(t, { showMember = true } = {}) {
    const late = t._delay != null && t._delay > 45;
    const right = t.ret != null ? `<div class="tret ${cls(t.ret)}">${pct(t.ret)}</div><div class="sub">S&amp;P ${pct(t.bench)}</div>` : `<div class="amt">${amount(t)}</div>`;
    const who = showMember ? `<span class="who" data-member="${esc(t.member)}">${esc(t.member)}</span> · ` : "";
    const filed = `gemeldet ${fmtDate(t.filed)}${t._delay != null ? ` <span class="${late ? "late" : ""}">(${t._delay} T.)</span>` : ""}`;
    return `<li class="trow">
      <div class="top">${t.ticker ? `<span class="tk click" data-ticker="${esc(t.ticker)}">${esc(t.ticker)}</span>` : ""}<span class="pill ${typeClass(t.type)}">${esc(t.type)}</span>${/^(OP|Stock Option)$/.test(t.asset_type || "") ? '<span class="pill swap">Option</span>' : ""}${t.conflict ? `<span class="pill cut" title="${esc(conflictText(t))}">Ausschuss</span>` : ""}<span class="asset" title="${esc(t.asset)}">${esc(t.asset)}</span></div>
      <div class="right">${right}</div>
      <div class="sub">${who}${fmtDate(t.date)} · ${t.ret != null ? amount(t) + " · " : ""}${filed}</div>
      ${t.conflict ? `<div class="sub conflict">${esc(conflictText(t))}</div>` : ""}</li>`;
  }
  function conflictText(t) {
    const c = t.conflict.map((x) => x.committee + (x.title ? ` (${x.title === "Chair" ? "Vorsitz" : x.title === "Ranking Member" ? "Sprecher der Minderheit" : x.title})` : "")).join(" und ");
    return `${t.member.split(" ").slice(-1)[0]} sitzt im ${c}, der die Branche ${t.sector} beaufsichtigt.`;
  }
  function renderConflicts() {
    const cut = new Date(Date.now() - 365 * 864e5).toISOString().slice(0, 10);
    const by = new Map();
    for (const t of S.trades) {
      if (!t.conflict || (t.filed || "") < cut) continue;
      if (!by.has(t.member)) by.set(t.member, { member: t.member, party: t.party, chamber: t.chamber, state: t.state, district: t.district, n: 0, buys: 0, sells: 0, sectors: new Set(), committees: new Set() });
      const g = by.get(t.member);
      g.n++; if (t.type === "Kauf") g.buys++; else g.sells++;
      g.sectors.add(t.sector); t.conflict.forEach((c) => g.committees.add(c.committee));
    }
    const list = [...by.values()].sort((a, b) => b.n - a.n);
    $("conflictHead").textContent = `Mögliche Interessenkonflikte · ${list.length} Politiker`;
    $("conflictList").innerHTML = list.length ? list.slice(0, 15).map((g) => `<li><button type="button" class="row" data-member="${esc(g.member)}" style="grid-template-columns:40px minmax(0,1fr) auto 14px;padding-left:14px">
      <span class="avatar ${partyCode(g.party)}" aria-hidden="true">${esc(initials(g.member))}</span>
      <span class="stack"><span class="name">${esc(g.member)}</span><span class="meta">${esc([...g.committees].join(", "))}</span><span class="meta">Branchen ${esc([...g.sectors].join(", "))}</span></span>
      <span class="ret"><span class="pct">${g.n}</span><span class="vs">${g.buys} Käufe · ${g.sells} Verk.</span></span>${chevron}</button></li>`).join("")
      : `<li class="empty">Keine Trades in Branchen, die der eigene Ausschuss beaufsichtigt.</li>`;
  }
  function applyTrades() {
    const q = $("q").value.trim().toLowerCase();
    const period = +$("period").value;
    const since = period ? new Date(Date.now() - period * 864e5).toISOString().slice(0, 10) : "";
    const only = $("tickerOnly").checked;
    S.filtered = S.trades.filter((t) => (!since || (t.filed || "") >= since) && (!S.tChamber || t.chamber === S.tChamber) &&
      (!S.tType || (S.tType === "Kauf" ? t.type === "Kauf" : t.type === "Verkauf" || t.type === "Teilverkauf")) && (!only || t.ticker) && (!q || t._search.includes(q)));
    S.shown = 60; renderTrades();
  }
  function renderTrades() {
    const r = S.filtered;
    $("count").textContent = `${r.length.toLocaleString("de-DE")} Transaktionen`;
    $("tradeList").innerHTML = r.length ? r.slice(0, S.shown).map((t) => tradeRow(t)).join("") : `<li class="empty">Keine Transaktionen für diese Auswahl.</li>`;
    $("more").hidden = S.shown >= r.length;
  }
  function scatter(trades, perf) {
    const pts = trades.filter((t) => t.ret != null);
    if (!pts.length) return `<p class="empty">Keine bewerteten Aktientrades in den letzten 12 Monaten.</p>`;
    const W = 640, H = 230, L = 44, R = 12, T = 12, B = 26;
    const x0 = +new Date(perf.window_start), x1 = +new Date(perf.asof);
    const maxAbs = Math.max(0.1, ...pts.map((t) => Math.abs(t.ret)));
    const stepY = [0.1, 0.2, 0.25, 0.5, 1, 2, 5].find((s) => maxAbs / s <= 3) || 5;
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
      const col = t.ret >= 0 ? "var(--green-dot)" : "var(--red-dot)", sell = t.type !== "Kauf";
      return `<circle cx="${sx(t.date).toFixed(1)}" cy="${sy(t.ret).toFixed(1)}" r="4.5" fill="${sell ? "var(--card)" : col}" stroke="${col}" stroke-width="${sell ? 2 : 0}" fill-opacity="${sell ? 1 : 0.85}"><title>${esc(t.ticker)} ${esc(t.type)} ${fmtDate(t.date)}: ${pct(t.ret)}</title></circle>`;
    }).join("");
    return `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Rendite der einzelnen Trades nach Handelsdatum">${g}${dots}</svg>
      <div class="legend"><span><i style="background:var(--green-dot)"></i>Kauf</span><span><i style="border:2px solid var(--green-dot);width:9px;height:9px"></i>Verkauf</span><span>Grün im Plus, Rot im Minus</span></div>`;
  }
  function openMember(name) {
    const trades = S.byMember.get(name) || [];
    const m = S.perfByMember.get(name);
    const any = trades[0] || {};
    const info = m || { member: name, party: any.party, chamber: any.chamber, state: any.state, district: any.district };
    const metrics = m ? `<div class="metrics">
      <div class="metric"><div class="k">Ø Rendite</div><div class="v ${cls(m.avg_ret)}">${pct(m.avg_ret)}</div><div class="s">je Trade, 12 Monate</div></div>
      <div class="metric"><div class="k">vs. S&amp;P 500</div><div class="v ${cls(m.avg_excess)}">${pct(m.avg_excess)}</div><div class="s">Überrendite je Trade</div></div>
      <div class="metric"><div class="k">Trefferquote</div><div class="v">${Math.round(m.hit_rate * 100)} %</div><div class="s">Trades im Plus</div></div>
      <div class="metric"><div class="k">Trades</div><div class="v">${m.n}</div><div class="s">${m.buys} Käufe · ${m.sells} Verkäufe</div></div></div>`
      : `<div class="metrics"><div class="metric" style="grid-column:1/-1"><div class="k">Bewertung</div><div class="s" style="white-space:normal">Keine Aktientrades mit Kursdaten in den letzten 12 Monaten.</div></div></div>`;
    const hist = [...trades].sort((a, b) => (b.date || "").localeCompare(a.date || ""));
    const bio = (trades.find((t) => t.bioguide) || {}).bioguide;
    const coms = (S.committees || {})[bio] || [];
    const nConf = trades.filter((t) => t.conflict).length;
    const comHtml = coms.length ? `<h3 class="section-head">Ausschüsse mit Branchenbezug</h3><ol class="list reasons">${coms.map((c) => `<li><b>${esc(c.name)}</b>${c.title ? ` · ${esc(c.title === "Chair" ? "Vorsitz" : c.title === "Ranking Member" ? "Sprecher der Minderheit" : c.title)}` : ""}<br><span class="meta" style="white-space:normal">beaufsichtigt ${esc(c.sectors.join(", "))}</span></li>`).join("")}</ol>${nConf ? `<p class="footnote">${nConf} Transaktionen betreffen Branchen, die diese Ausschüsse beaufsichtigen. Sie sind unten mit „Ausschuss“ markiert.</p>` : ""}` : "";
    const chart = S.perf ? `<h3 class="section-head">Rendite je Trade seit Handelstag</h3><div class="card chart-card">${scatter(trades.filter((t) => t.date >= S.perf.window_start), S.perf)}</div>` : "";
    openSheet({
      key: "politiker:" + name, avatar: initials(name), avatarCls: partyCode(info.party), title: name,
      meta: `${partyName(info.party)} · ${where(info)}`,
      body: metrics + comHtml + chart + `<h3 class="section-head">Historie · ${hist.length.toLocaleString("de-DE")} Transaktionen</h3><ol class="list trades">${hist.slice(0, 300).map((t) => tradeRow(t, { showMember: false })).join("")}${hist.length > 300 ? `<li class="empty">Die ältesten ${hist.length - 300} Transaktionen sind ausgeblendet.</li>` : ""}</ol>`,
    });
  }
  segmented($("kongressMode"), (v) => { S.kMode = v; $("kRank").hidden = v !== "rank"; $("kTrades").hidden = v !== "trades"; requestAnimationFrame(relayoutAll); });
  segmented($("rankSort"), (v) => { S.rankSort = v; renderRank(); });
  segmented($("rankParty"), (v) => { S.rankParty = v; renderRank(); });
  segmented($("rankChamber"), (v) => { S.rankChamber = v; renderRank(); });
  segmented($("tType"), (v) => { S.tType = v; applyTrades(); });
  segmented($("tChamber"), (v) => { S.tChamber = v; applyTrades(); });
  const timers = {};
  const debounce = (fn, ms = 140) => { const id = Math.random(); return () => { clearTimeout(timers[id]); timers[id] = setTimeout(fn, ms); }; };
  $("rankQ").addEventListener("input", debounce(renderRank));
  $("q").addEventListener("input", debounce(applyTrades));
  $("period").addEventListener("change", applyTrades);
  $("tickerOnly").addEventListener("change", applyTrades);
  $("more").addEventListener("click", () => { S.shown += 60; renderTrades(); });

  // ================================================================ INVESTOREN
  const statusPill = (h) => {
    const map = { Neu: "new", Aufgestockt: "add", Reduziert: "cut", Verkauft: "out", Unverändert: "same" };
    const chg = h.change != null && h.status !== "Unverändert" && h.status !== "Neu" ? " " + pct(h.change) : "";
    return `<span class="pill ${map[h.status] || "same"}">${esc(h.status)}${chg}</span>`;
  };
  const staleNote = (i, latest) => {
    if (i.notice_period) return `Seit ${fmtDate(i.notice_period)} meldet ein anderes Unternehmen die Positionen (13F‑NT)`;
    if (latest && (new Date(latest) - new Date(i.period)) / 864e5 > 80) return `Keine neuere 13F Meldung als ${fmtDate(i.period)}`;
    return "";
  };
  function initInvestors(d) {
    S.inst = d;
    if (!d || !d.investors.length) { subtitles.investoren = "Noch keine 13F Daten vorhanden"; $("invList").innerHTML = `<li class="empty">Die 13F Daten werden beim nächsten Lauf geladen.</li>`; return; }
    const latest = d.investors.map((i) => i.period).sort().pop();
    subtitles.investoren = `13F Meldungen bei der SEC · Stichtag ${fmtDate(latest)}`;
    $("invHead").textContent = `${d.investors.length} Investoren`;
    $("invList").innerHTML = [...d.investors].sort((a, b) => b.value - a.value).map((i) => `<li><button type="button" class="row" data-investor="${esc(i.key)}" style="grid-template-columns:40px minmax(0,1fr) auto 14px;padding-left:14px">
      <span class="avatar inst" aria-hidden="true">${esc(initials(i.name))}</span>
      <span class="stack"><span class="name">${esc(i.name)}</span><span class="meta">${esc(i.manager)}</span><span class="meta">${money(i.value)} · ${i.positions.toLocaleString("de-DE")} Positionen · Stichtag ${fmtDate(i.period)}</span>${staleNote(i, latest) ? `<span class="meta late">${staleNote(i, latest)}</span>` : ""}</span>
      <span class="ret"><span class="pct ${cls(i.since_period)}">${pct(i.since_period)}</span><span class="vs">seit Stichtag</span></span>${chevron}</button></li>`).join("");
  }
  function holdingRow(h, maxW) {
    const name = titleCase(h.issuer) + (h.put_call ? ` (${h.put_call === "Put" ? "Put" : "Call"} Option)` : "");
    const right = h.status === "Verkauft"
      ? `<div class="amt">${money(h.value)}</div><div class="sub">im Vorquartal</div>`
      : `<div class="amt">${money(h.value)}</div><div class="sub">${h.since != null ? `<span class="${cls(h.since)}">${pct(h.since)}</span> seit Stichtag` : nf1.format((h.weight || 0) * 100) + " % Anteil"}</div>`;
    return `<li class="hrow"><div class="top" style="min-width:0;display:flex;gap:8px;align-items:baseline">${h.ticker ? `<span class="tk">${esc(h.ticker)}</span>` : ""}${statusPill(h)}<span class="asset">${esc(name)}</span></div>
      <div class="right" style="grid-row:span 2;text-align:right">${right}</div>
      <div class="sub">${h.status !== "Verkauft" ? `${nf1.format((h.weight || 0) * 100)} % des Portfolios · ` : ""}${nf0.format(h.shares)} Stück${h.status !== "Verkauft" ? `<div class="wbar"><i style="width:${Math.min(100, ((h.weight || 0) / maxW) * 100)}%"></i></div>` : ""}</div></li>`;
  }
  function openInvestor(key) {
    const i = S.inst.investors.find((x) => x.key === key);
    if (!i) return;
    const maxW = Math.max(...i.holdings.map((h) => h.weight || 0), 0.0001);
    const buys = i.holdings.filter((h) => h.status === "Neu" || h.status === "Aufgestockt").sort((a, b) => b.value - a.value);
    const cuts = i.holdings.filter((h) => h.status === "Reduziert").sort((a, b) => b.value - a.value).concat(i.exits);
    const list = (arr, empty) => (arr.length ? arr.map((h) => holdingRow(h, maxW)).join("") : `<li class="empty">${empty}</li>`);
    const c = i.counts || {};
    openSheet({
      key: "investor:" + key, avatar: initials(i.name), avatarCls: "inst", title: i.name, meta: `${i.manager} · Stichtag ${fmtDate(i.period)} · gemeldet ${fmtDate(i.filed)}`,
      body: `<div class="metrics">
        <div class="metric"><div class="k">Portfoliowert</div><div class="v">${money(i.value)}</div><div class="s">US Aktien laut 13F</div></div>
        <div class="metric"><div class="k">Positionen</div><div class="v">${i.positions.toLocaleString("de-DE")}</div><div class="s">am ${fmtDate(i.period)}</div></div>
        <div class="metric"><div class="k">Seit Stichtag</div><div class="v ${cls(i.since_period)}">${pct(i.since_period)}</div><div class="s">Top 60, gewichtet</div></div>
        <div class="metric"><div class="k">Vorquartal</div><div class="v" style="font-size:1.0625rem;line-height:1.9">${fmtDate(i.prev_period)}</div><div class="s">Vergleichsbasis</div></div></div>
        ${staleNote(i, S.inst.investors.map((x) => x.period).sort().pop()) ? `<div class="card note-card warn"><p>${staleNote(i, S.inst.investors.map((x) => x.period).sort().pop())}. Die Daten unten zeigen deshalb einen älteren Stand.</p></div>` : ""}
        <div class="chips-row"><span class="chip-s"><b>${c.Neu || 0}</b> neu</span><span class="chip-s"><b>${c.Aufgestockt || 0}</b> aufgestockt</span><span class="chip-s"><b>${c.Reduziert || 0}</b> reduziert</span><span class="chip-s"><b>${c.Verkauft || 0}</b> verkauft</span></div>
        <div class="controls" style="margin-top:16px"><div class="segmented small" id="invSeg" role="radiogroup" aria-label="Ansicht">
          <button type="button" data-v="top" aria-pressed="true">Größte Positionen</button><button type="button" data-v="buy" aria-pressed="false">Käufe</button><button type="button" data-v="sell" aria-pressed="false">Verkäufe</button></div></div>
        <ol class="list trades" id="invTop">${list(i.holdings.slice(0, 60), "Keine Positionen.")}</ol>
        <ol class="list trades" id="invBuy" hidden>${list(buys.slice(0, 80), "Keine Käufe gegenüber dem Vorquartal.")}</ol>
        <ol class="list trades" id="invSell" hidden>${list(cuts.slice(0, 80), "Keine Verkäufe gegenüber dem Vorquartal.")}</ol>
        <p class="footnote">Werte zum Stichtag laut Meldung. Die Kursentwicklung seit dem Stichtag beruht auf Schlusskursen von Yahoo Finance.</p>`,
      after: () => segmented($("invSeg"), (v) => { $("invTop").hidden = v !== "top"; $("invBuy").hidden = v !== "buy"; $("invSell").hidden = v !== "sell"; }),
    });
  }

  // ================================================================ INSIDER (USA purchases, USA sales, Germany)
  const insRows = () => {
    if (S.insMode === "de") return (S.bafin && S.bafin.trades) || [];
    if (!S.ins) return [];
    return S.ins.trades.filter((t) => (t.type || "Kauf") === (S.insMode === "sell" ? "Verkauf" : "Kauf"));
  };
  const nm = (x, cur) => (cur === "EUR" ? x : titleCase(x));
  const usd = (t) => (t.currency === "EUR" ? (S.fx ? t.value * S.fx : t.value * 1.08) : t.value);
  function initInsider(d, bafin) {
    S.ins = d; S.bafin = bafin;
    if (S.insMode === "trump" || S.insMode === "kongress") return;
    [d && d.trades, bafin && bafin.trades].forEach((arr) => (arr || []).forEach((t) => (t._search = `${t.issuer} ${t.ticker || ""} ${t.owner} ${t.isin || ""}`.toLowerCase())));
    subtitles.insider = S.insMode === "de"
      ? (bafin ? updatedText(bafin.updated, " · Eigengeschäfte von Führungskräften bei der BaFin") : "Noch keine BaFin Daten vorhanden")
      : (d ? updatedText(d.updated, " · Formular 4 bei der SEC") : "Noch keine Insiderdaten vorhanden");
    if (S.view === "insider") $("subtitle").textContent = subtitles.insider;
    const rows = insRows();
    const since30 = new Date(Date.now() - 30 * 864e5).toISOString().slice(0, 10);
    const recent = rows.filter((t) => (t.filed || t.date) >= since30);
    const vol = recent.reduce((s, t) => s + t.value, 0);
    const cur = S.insMode === "de" ? "EUR" : "USD";
    const biggest = [...recent].sort((a, b) => usd(b) - usd(a))[0];
    const kind = S.insMode === "sell" ? "Verkäufe" : S.insMode === "de" ? "Geschäfte" : "Käufe";
    const groups = new Map();
    for (const t of recent.filter((x) => (x.type || "Kauf") === "Kauf")) {
      const k = t.ticker || t.isin || t.issuer;
      if (!groups.has(k)) groups.set(k, { key: k, ticker: t.ticker, issuer: t.issuer, owners: new Set(), value: 0, last: "", since: null, cur: t.currency || "USD" });
      const g = groups.get(k); g.owners.add(t.owner); g.value += t.value;
      if (t.date > g.last) { g.last = t.date; g.since = t.since; }
    }
    const clusters = [...groups.values()].filter((g) => g.owners.size >= 2).sort((a, b) => b.owners.size - a.owners.size || b.value - a.value);
    const planned = S.insMode === "sell" ? recent.filter((t) => t.planned).length : 0;
    $("insSummary").innerHTML = !rows.length ? "" : `
      <div class="tile"><div class="k">${kind} in 30 Tagen</div><div class="v">${recent.length.toLocaleString("de-DE")}</div><div class="s">zusammen ${money(vol, cur)}</div></div>
      ${biggest ? `<div class="tile link" data-cluster="${esc(biggest.ticker || biggest.isin || biggest.issuer)}"><div class="k">${S.insMode === "de" ? `Größtes Geschäft (${biggest.type})` : S.insMode === "sell" ? "Größter Verkauf" : "Größter Kauf"}</div><div class="v">${money(biggest.value, cur)}</div><div class="s">${esc(biggest.ticker || nm(biggest.issuer, cur))} · ${esc(nm(biggest.owner, cur))}</div></div>` : ""}
      <div class="tile"><div class="k">${S.insMode === "sell" ? "Davon geplant (10b5‑1)" : "Mehrere Insider kaufen"}</div><div class="v">${S.insMode === "sell" ? planned.toLocaleString("de-DE") : clusters.length}</div><div class="s">${S.insMode === "sell" ? "lange vorher festgelegte Verkäufe" : "Aktien mit Käufen von 2 oder mehr Personen"}</div></div>`;
    $("insClusterBox").hidden = S.insMode === "sell";
    $("clusterList").innerHTML = clusters.length ? clusters.slice(0, 12).map((g) => `<li><button type="button" class="row" data-cluster="${esc(g.key)}" style="grid-template-columns:40px minmax(0,1fr) auto 14px;padding-left:14px">
      <span class="avatar co" aria-hidden="true">${esc((g.ticker || initials(g.issuer)).slice(0, 4))}</span>
      <span class="stack"><span class="name">${esc(nm(g.issuer, g.cur))}</span><span class="meta">${g.owners.size} Personen · zuletzt ${fmtDate(g.last)}</span></span>
      <span class="ret"><span class="pct">${money(g.value, g.cur)}</span><span class="vs">${g.since != null ? `<span class="${cls(g.since)}">${pct(g.since)}</span> seit Kauf` : "gekauft"}</span></span>${chevron}</button></li>`).join("")
      : `<li class="empty">In den letzten 30 Tagen haben keine zwei Personen dieselbe Aktie gekauft.</li>`;
    $("insFoot").textContent = S.insMode === "de"
      ? "Führungskräfte börsennotierter Unternehmen in Deutschland und ihnen nahestehende Personen müssen eigene Geschäfte nach Artikel 19 der Marktmissbrauchsverordnung innerhalb von drei Geschäftstagen melden, sobald sie 20.000 Euro im Jahr übersteigen. Die BaFin veröffentlicht diese Meldungen. Gezeigt werden Käufe und Verkäufe von Aktien der letzten 120 Tage, die Kursentwicklung stammt von Xetra Kursen bei Yahoo Finance."
      : S.insMode === "sell"
        ? "Insiderverkäufe sagen weniger aus als Käufe, weil Insider oft aus privaten Gründen verkaufen, etwa für Steuern oder einen Hauskauf. Verkäufe nach einem 10b5‑1 Plan wurden Monate vorher festgelegt und sind deshalb markiert. In der Branchen Heatmap zählen nur ungeplante Verkäufe. „Kurs seither“ zeigt die Kursentwicklung seit dem Verkauf."
        : "Vorstände, Direktoren und Großaktionäre mit mehr als 10 % müssen jeden Handel innerhalb von zwei Geschäftstagen mit Formular 4 bei der SEC melden. Studien zeigen, dass vor allem ungewöhnliche Käufe und Käufe mehrerer Insider zugleich auf eine bessere Kursentwicklung hindeuten. Im eigenen Backtest dieser Seite hat sich das für 2025 und 2026 allerdings nicht bestätigt.";
    renderInsider();
  }
  function insRow(t) {
    const cur = t.currency || "USD";
    const isDe = cur === "EUR";
    const sell = (t.type || "Kauf") === "Verkauf";
    const right = `<div class="amt" style="font-weight:600">${money(t.value, cur)}</div><div class="sub">${t.since != null ? `<span class="${cls(t.since)}">${pct(t.since)}</span> ${sell && !isDe ? "Kurs seither" : sell ? "seit Verkauf" : "seit Kauf"}` : t.price ? price(t.price, cur) + " je Aktie" : ""}</div>`;
    return `<li class="trow"><div class="top">${t.ticker ? `<span class="tk">${esc(t.ticker)}</span>` : ""}${isDe || sell ? `<span class="pill ${sell ? "sell" : "buy"}">${sell ? "Verkauf" : "Kauf"}</span>` : ""}${t.planned ? '<span class="pill same">geplant 10b5‑1</span>' : ""}<span class="asset">${esc(nm(t.issuer, cur))}</span></div>
      <div class="right">${right}</div>
      <div class="sub">${esc(nm(t.owner, cur))}${t.role ? ` · ${esc(t.role)}` : ""} · ${fmtDate(t.date)}</div></li>`;
  }
  function renderInsider() {
    const all = insRows();
    if (!all.length) { $("insList").innerHTML = `<li class="empty">${S.insMode === "de" ? "Die BaFin Meldungen werden beim nächsten Lauf geladen." : "Die Insidermeldungen werden beim nächsten Lauf geladen."}</li>`; $("insMore").hidden = true; $("insCount").textContent = ""; return; }
    const q = $("insQ").value.trim().toLowerCase();
    const r = all.filter((t) => usd(t) >= S.insMin && (!q || t._search.includes(q)));
    const since = S.insMode === "de" ? S.bafin.since : S.ins.days[0];
    $("insCount").textContent = `${r.length.toLocaleString("de-DE")} ${S.insMode === "sell" ? "Insiderverkäufe" : S.insMode === "de" ? "Geschäfte von Führungskräften" : "Insiderkäufe"} seit ${fmtDate(since)}`;
    $("insList").innerHTML = r.length ? r.slice(0, S.insShown).map(insRow).join("") : `<li class="empty">Keine Geschäfte für diese Auswahl.</li>`;
    $("insMore").hidden = S.insShown >= r.length;
  }
  function openCluster(key) {
    const rows = insRows().filter((t) => (t.ticker || t.isin || t.issuer) === key).sort((a, b) => b.date.localeCompare(a.date));
    if (!rows.length) return;
    const cur = rows[0].currency || "USD";
    const total = rows.reduce((s, t) => s + t.value, 0);
    const owners = new Set(rows.map((t) => t.owner)).size;
    openSheet({
      key: "insider:" + key, avatar: (rows[0].ticker || initials(rows[0].issuer)).slice(0, 4), avatarCls: "co", title: nm(rows[0].issuer, cur),
      meta: `${rows[0].ticker ? rows[0].ticker + " · " : ""}${rows[0].isin ? rows[0].isin + " · " : ""}${owners} Personen · ${rows.length} Geschäfte`,
      body: `<div class="metrics"><div class="metric"><div class="k">Volumen</div><div class="v">${money(total, cur)}</div><div class="s">alle Geschäfte</div></div>
        <div class="metric"><div class="k">Personen</div><div class="v">${owners}</div><div class="s">verschiedene Melder</div></div>
        <div class="metric"><div class="k">Seither</div><div class="v ${cls(rows[0].since)}">${pct(rows[0].since)}</div><div class="s">letztes Geschäft</div></div>
        <div class="metric"><div class="k">Letztes Geschäft</div><div class="v" style="font-size:1.0625rem;line-height:1.9">${fmtDate(rows[0].date)}</div><div class="s">Handelstag</div></div></div>
        <h3 class="section-head">Geschäfte</h3><ol class="list trades">${rows.map(insRow).join("")}</ol>`,
    });
  }
  function setInsMode(v) {
    S.insMode = v;
    const tr = v === "trump", ko = v === "kongress";
    $("insMain").hidden = tr || ko; $("insTrump").hidden = !tr; $("insKongress").hidden = !ko;
    insSeg && insSeg.set(v);
    if (ko) {
      ensure("kongress").then(() => {
        subtitles.insider = subtitles.kongress || "";
        if (S.view === "insider" && S.insMode === "kongress") $("subtitle").textContent = subtitles.insider;
        requestAnimationFrame(relayoutAll);
      });
      requestAnimationFrame(relayoutAll);
      return;
    }
    if (tr) {
      (S.loaded.trump = S.loaded.trump || getJSON("data/trump.json").then(initTrump)).then(() => {
        subtitles.insider = subtitles.trump || "";
        if (S.view === "insider" && S.insMode === "trump") $("subtitle").textContent = subtitles.insider;
      });
      return;
    }
    S.insShown = 60;
    if (S.ins || S.bafin) initInsider(S.ins, S.bafin);
  }
  const insSeg = segmented($("insModeSeg"), (v) => setInsMode(v));
  segmented($("insMin"), (v) => { S.insMin = +v; S.insShown = 60; renderInsider(); });
  $("insQ").addEventListener("input", debounce(() => { S.insShown = 60; renderInsider(); }));
  $("insMore").addEventListener("click", () => { S.insShown += 60; renderInsider(); });

  // ================================================================ TRUMP
  function initTrump(d) {
    S.trump = d;
    if (!d || !d.reports.length) { subtitles.trump = "Noch keine Berichte vorhanden"; $("trumpList").innerHTML = `<li class="empty">Die Berichte werden beim nächsten Lauf geladen.</li>`; $("trumpMore").hidden = true; return; }
    S.trumpTx = [];
    d.reports.forEach((r) => r.transactions.forEach((t) => S.trumpTx.push({ ...t, report: r.url, filed: r.filed, _search: (t.asset || "").toLowerCase() })));
    S.trumpTx.sort((a, b) => (b.date || "").localeCompare(a.date || ""));
    subtitles.trump = updatedText(d.updated, " · OGE Formular 278‑T");
    const buys = S.trumpTx.filter((t) => t.type === "Kauf"), sells = S.trumpTx.filter((t) => t.type === "Verkauf");
    const mid = (t) => (t.amount_min == null ? 0 : t.amount_max == null ? t.amount_min : (t.amount_min + t.amount_max) / 2);
    $("trumpSummary").innerHTML = `
      <div class="tile"><div class="k">Erkannte Transaktionen</div><div class="v">${S.trumpTx.length.toLocaleString("de-DE")}</div><div class="s">aus ${d.reports.length} Berichten</div></div>
      <div class="tile"><div class="k">Käufe</div><div class="v">${buys.length.toLocaleString("de-DE")}</div><div class="s">geschätzt ${money(buys.reduce((s, t) => s + mid(t), 0))}</div></div>
      <div class="tile"><div class="k">Verkäufe</div><div class="v">${sells.length.toLocaleString("de-DE")}</div><div class="s">geschätzt ${money(sells.reduce((s, t) => s + mid(t), 0))}</div></div>`;
    S.trumpShown = 60; renderTrump();
  }
  function renderTrump() {
    if (!S.trumpTx) return;
    const q = $("trumpQ").value.trim().toLowerCase();
    const r = S.trumpTx.filter((t) => (!S.trumpType || t.type === S.trumpType) && (!q || t._search.includes(q)));
    $("trumpCount").textContent = `${r.length.toLocaleString("de-DE")} Transaktionen`;
    $("trumpList").innerHTML = r.length ? r.slice(0, S.trumpShown).map((t) => `<li class="trow"><div class="top"><span class="pill ${typeClass(t.type)}">${esc(t.type)}</span><span class="asset wrap2" style="color:var(--label);font-size:.9375rem" title="${esc(t.asset)}">${esc(t.asset)}</span></div>
      <div class="right"><div class="amt">${amount(t)}</div></div><div class="sub">${fmtDate(t.date)} · gemeldet ${fmtDate(t.filed)}</div></li>`).join("") : `<li class="empty">Keine Transaktionen für diese Auswahl.</li>`;
    $("trumpMore").hidden = S.trumpShown >= r.length;
  }
  segmented($("trumpType"), (v) => { S.trumpType = v; S.trumpShown = 60; renderTrump(); });
  $("trumpQ").addEventListener("input", debounce(() => { S.trumpShown = 60; renderTrump(); }));
  $("trumpMore").addEventListener("click", () => { S.trumpShown += 60; renderTrump(); });

  // ================================================================ MÄRKTE
  const RANGES = [["1T", 0], ["1W", 7], ["1M", 30], ["1J", 365], ["5J", 1830]];
  const RANGE_TEXT = { "1T": "heute", "1W": "in einer Woche", "1M": "in einem Monat", "1J": "in einem Jahr", "5J": "in fünf Jahren" };
  const rangeChange = (m) => ({ "1T": m.change_1d, "1W": m.change_1w, "1M": m.change_1m, "1J": m.change_1y, "5J": m.change_5y }[S.mRange]);
  const nf4 = new Intl.NumberFormat("de-DE", { minimumFractionDigits: 4, maximumFractionDigits: 4 });
  const fmtPrice = (m, v) => (v == null ? "–" : m.unit.startsWith("$") ? price(v) : m.kind === "Währung" ? nf4.format(v) + " $" : nf2.format(v));
  function seriesFor(m, range) {
    if (range === "1T") return (m.intraday || []).slice();
    const days = RANGES.find((r) => r[0] === range)[1];
    const last = m.history[m.history.length - 1];
    const cut = new Date(new Date(last[0]) - days * 864e5).toISOString().slice(0, 10);
    const s = m.history.filter(([d]) => d >= cut);
    if (s.length && s[s.length - 1][1] !== m.price) s.push([m.time || last[0], m.price]);
    return s;
  }
  function spark(m) {
    const s = seriesFor(m, "1M").map((p) => p[1]);
    if (s.length < 2) return "";
    const W = 160, H = 44, lo = Math.min(...s), hi = Math.max(...s), span = hi - lo || 1;
    const pts = s.map((v, i) => `${((i / (s.length - 1)) * W).toFixed(1)},${(H - 3 - ((v - lo) / span) * (H - 6)).toFixed(1)}`).join(" ");
    const col = s[s.length - 1] >= s[0] ? "var(--green-dot)" : "var(--red-dot)";
    return `<svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" aria-hidden="true"><polyline points="${pts}" fill="none" stroke="${col}" stroke-width="1.8" stroke-linejoin="round" vector-effect="non-scaling-stroke"/></svg>`;
  }
  const chgPill = (x) => `<span class="chg ${x == null ? "flat" : x > 0.0005 ? "up" : x < -0.0005 ? "down" : "flat"}">${pct(x)}</span>`;
  function initMarkets(d) {
    S.markets = d;
    if (!d || !d.markets.length) { subtitles.maerkte = "Noch keine Kursdaten vorhanden"; return; }
    subtitles.maerkte = updatedText(d.updated, " · tägliche Aktualisierung");
    $("mNote").textContent = "Kurse von Yahoo Finance. Indizes in Punkten, Gold und Silber als Terminkontrakt je Feinunze in US Dollar, Öl als Terminkontrakt je Barrel (159 Liter) in US Dollar, Brent für die Nordsee und WTI für die USA, Kryptowährungen in US Dollar. Die Kurse werden einmal täglich am Morgen aktualisiert und zeigen den letzten Schlusskurs, bei Kryptowährungen den Stand am Morgen. Zum Abfahren des Diagramms mit dem Finger oder der Maus über die Kurve fahren.";
    renderMarketGrid(); renderMarketDetail(); renderRotation();
  }
  function renderRates(r) {
    const box = $("mRates");
    if (!box) return;
    if (!r) { box.innerHTML = `<p class="empty">Die Leitzinsen werden beim nächsten täglichen Lauf geladen.</p>`; return; }
    const now = Date.now(), pc = (x) => (x == null ? "–" : nf2.format(x) + " %");
    const next = (ms) => ms.find((x) => new Date(x.time).getTime() > now - 2 * 3600e3);
    const days = (x) => { const d = Math.round((new Date(x.date + "T12:00:00") - new Date(new Date().toDateString() + " 12:00")) / 864e5); return d <= 0 ? "heute" : d === 1 ? "morgen" : `in ${d} Tagen`; };
    const dLong = (iso) => new Date(iso + "T12:00:00").toLocaleDateString("de-DE", { weekday: "short", day: "numeric", month: "long", year: "numeric" });
    const move = (cur, prev) => (prev == null ? "" : cur > prev ? `<span class="rate-move up">▲ +${nf2.format(cur - prev)} Pp.</span>` : cur < prev ? `<span class="rate-move down">▼ −${nf2.format(prev - cur)} Pp.</span>` : "");
    const tile = (name, sub, value, mv, since, ms) => {
      const n = next(ms), rest = ms.filter((x) => n && x.date > n.date);
      return `<div class="rate-tile"><div class="rate-top"><span class="rate-name">${name}</span>${mv}</div>
        <div class="rate-val">${value}</div><div class="rate-sub">${sub} · gilt seit ${fmtDate(since)}</div>
        ${n ? `<div class="rate-next"><span class="k">Nächster Zinsentscheid</span><b>${dLong(n.date)}, ${n.time_de} Uhr</b><span class="rate-days">${days(n)}${n.note ? " · " + esc(n.note) : ""}</span></div>` : ""}
        ${rest.length ? `<details class="rate-more"><summary>Weitere Termine</summary><ul>${rest.map((x) => `<li>${dLong(x.date)}, ${x.time_de} Uhr${x.note ? ` <i>${esc(x.note)}</i>` : ""}</li>`).join("")}</ul></details>` : ""}</div>`;
    };
    const f = r.fed, e = r.ecb;
    box.innerHTML = `<div class="rate-grid">
      ${tile("Fed", "Zielspanne Federal Funds Rate", `${nf2.format(f.lower)} bis ${pc(f.upper)}`, move(f.upper, f.prev_upper), f.since, r.fed_meetings || [])}
      ${tile("EZB", `Einlagensatz · Hauptrefinanzierungssatz ${pc(e.mro)}`, pc(e.deposit), move(e.deposit, e.prev_deposit), e.since, r.ecb_meetings || [])}</div>
      ${e.announced ? `<p class="rate-note">Die EZB hat am ${fmtDate(e.announced.decided)} beschlossen, den Einlagensatz auf ${pc(e.announced.deposit)} und den Hauptrefinanzierungssatz auf ${pc(e.announced.mro)} anzuheben. Das gilt ab ${fmtDate(e.announced.from)}.</p>` : ""}
      <p class="footnote">Der Einlagensatz ist der Zins, den Banken für Geld bei der EZB bekommen, und steuert die kurzfristigen Zinsen im Euroraum. Die Fed legt eine Zielspanne für den Zins fest, zu dem sich Banken über Nacht Geld leihen. Uhrzeiten in deutscher Zeit, bei der Fed die Veröffentlichung der Entscheidung, bei der EZB die Bekanntgabe vor der Pressekonferenz. Quelle ${esc([r.sources && r.sources.fed, r.sources && r.sources.ecb].filter(Boolean).join(" und ") || "Fed und EZB")}, die Termine aus den Kalendern beider Notenbanken.</p>`;
  }
  function initKrypto(d) {
    S.markets = S.markets || d;
    if (!S.markets) { subtitles.krypto = "Noch keine Kursdaten vorhanden"; return; }
    subtitles.krypto = updatedText(S.markets.updated, " · Bitcoin und Ethereum");
    const rows = [["1 Tag", "change_1d"], ["1 Woche", "change_1w"], ["1 Monat", "change_1m"], ["1 Jahr", "change_1y"]];
    $("cGrid").innerHTML = S.markets.markets.filter((m) => m.kind === "Kryptowährung").map((m) => `<div class="mcard ccard">
      <span class="mname"><span>${esc(m.name)}</span>${chgPill(m.change_1d)}</span><span class="mkind">in US Dollar</span>
      <span class="mprice">${fmtPrice(m, m.price)}</span>${spark(m)}
      <span class="cchg">${rows.map(([k, f]) => `<span><i>${k}</i><b class="${cls(m[f])}">${pct(m[f])}</b></span>`).join("")}</span></div>`).join("");
    renderBtc();
    renderBtcInd();
    renderBtcBt();
  }
  function renderBtcBt() {
    const d = S.btcBt;
    if (!d || !d.windows) { $("btcBt").innerHTML = `<p class="empty">Der Test wird beim nächsten monatlichen Lauf erstellt.</p>`; return; }
    const wkey = S.btcBtWin || "5y", w = d.windows[wkey], H = d.holds, n = Object.keys(d.indicators).length;
    const HN = { 30: "1 Monat", 90: "3 Monate", 180: "6 Monate", 365: "1 Jahr" };
    const kSel = S.btcBtK || 5;
    const cell = (x) => (x ? `<td><b class="${cls(x.avg)}">${pct(x.avg)}</b><span class="bt-sub">${nf0.format(x.hit * 100)} % im Plus · ${x.episodes} ${x.episodes === 1 ? "Phase" : "Phasen"}</span></td>` : `<td class="bt-none">kein Fall</td>`);
    const rows = w.levels.map((l) => `<tr${l.k === kSel ? ' class="bt-sel"' : ""}><th scope="row">${l.k === n ? `alle ${n}` : `mindestens ${l.k}`}<span class="bt-sub">${nf0.format(l.signal_days)} Tage, ${l.episodes.length} Phasen</span></th>${H.map((h) => cell(l.hold[h])).join("")}</tr>`).join("");
    const base = `<tr class="bt-base"><th scope="row">Jeder Tag gekauft<span class="bt-sub">Vergleich</span></th>${H.map((h) => { const x = w.baseline[h]; return `<td><b class="${cls(x.avg)}">${pct(x.avg)}</b><span class="bt-sub">${nf0.format(x.hit * 100)} % im Plus</span></td>`; }).join("")}</tr>`;
    const lvl = w.levels.find((l) => l.k === kSel);
    const eps = lvl && lvl.episodes.length ? lvl.episodes.slice().reverse().map((e) => `<tr><th scope="row">${fmtDate(e.start)}<span class="bt-sub">${e.days} ${e.days === 1 ? "Tag" : "Tage"} Signal · Kurs ${nf0.format(e.price)} $</span></th>${H.map((h) => { const v = e.ret[h]; return v == null ? `<td class="bt-none">läuft noch</td>` : `<td class="${cls(v)}">${pct(v)}</td>`; }).join("")}</tr>`).join("") : `<tr><td colspan="${H.length + 1}" class="bt-none">In diesem Zeitraum gab es keinen Tag mit so vielen Signalen.</td></tr>`;
    const l7 = w.levels.find((l) => l.k === n);
    $("btcBt").innerHTML = `<div class="card note-card"><p>Gekauft wurde an jedem Tag, an dem mindestens die angegebene Zahl der ${n} Indikatoren auf günstig stand, jeweils zum Schlusskurs des Folgetags, gehalten für den angegebenen Zeitraum. Der Terminaufschlag fehlt, weil es für ihn keinen freien Verlauf gibt. ${l7 && !l7.signal_days ? `An keinem einzigen Tag standen alle ${n} Indikatoren gleichzeitig auf günstig. Meist fehlte das Wachstum der Stablecoins, weil in Ausverkäufen auch Geld aus Stablecoins abfließt.` : ""}</p></div>
      <div class="controls"><div class="segmented small" id="btcBtWin" role="radiogroup" aria-label="Zeitraum"><button type="button" data-v="5y" aria-pressed="${wkey === "5y"}">Letzte 5 Jahre</button><button type="button" data-v="all" aria-pressed="${wkey === "all"}">Seit ${d.windows.all.first.slice(0, 4)}</button></div></div>
      <div class="card table-card"><table class="bt btc-bt"><thead><tr><th>Signale</th>${H.map((h) => `<th>${HN[h]}</th>`).join("")}</tr></thead><tbody>${rows}${base}</tbody></table></div>
      <h3 class="section-head">Die einzelnen Phasen</h3>
      <div class="controls"><div class="segmented small" id="btcBtK" role="radiogroup" aria-label="Signalstufe">${w.levels.filter((l) => l.k < n && l.k >= 4).map((l) => `<button type="button" data-v="${l.k}" aria-pressed="${l.k === kSel}">ab ${l.k} von ${n}</button>`).join("")}</div></div>
      <div class="card table-card"><table class="bt btc-bt"><thead><tr><th>Beginn</th>${H.map((h) => `<th>${HN[h]}</th>`).join("")}</tr></thead><tbody>${eps}</tbody></table></div>
      <p class="footnote">Ergebnis beim Kauf am ersten Tag jeder Phase. Tage mit Signal, die höchstens 14 Tage auseinanderliegen, zählen als eine Phase. Weil aufeinanderfolgende Tage fast dasselbe Ergebnis haben, beruhen die Prozentwerte oben in Wahrheit nur auf so vielen unabhängigen Fällen, wie es Phasen gibt. Der Vergleich kauft an jedem Tag des Zeitraums. Ohne Gebühren und Steuern, Kurse von Coin Metrics.</p>`;
    segmented($("btcBtWin"), (v) => { S.btcBtWin = v; renderBtcBt(); });
    segmented($("btcBtK"), (v) => { S.btcBtK = +v; renderBtcBt(); });
  }
  const TONE = { good: ["add", "var(--green-dot)"], neutral: ["same", "var(--label-3, #8e8e93)"], warn: ["cut", "#ff9f0a"], bad: ["out", "var(--red-dot)"] };
  function indSpark(k, x) {
    const h = x.history || [];
    if (h.length < 2) return `<div class="ind-nohist">Verlauf wird ab heute gesammelt</div>`;
    const W = 300, H = 64, vals = h.map((p) => p[1]).concat((x.lines || []).filter((l) => l >= Math.min(...h.map((p) => p[1])) && l <= Math.max(...h.map((p) => p[1]))));
    const lo = Math.min(...vals), hi = Math.max(...vals), span = hi - lo || 1;
    const sy = (v) => (H - 4 - ((v - lo) / span) * (H - 8)).toFixed(1);
    const pts = h.map((p, i) => `${((i / (h.length - 1)) * W).toFixed(1)},${sy(p[1])}`).join(" ");
    const lines = (x.lines || []).filter((l) => l > lo && l < hi).map((l) => `<line x1="0" x2="${W}" y1="${sy(l)}" y2="${sy(l)}" stroke="var(--sep, #c6c6c8)" stroke-dasharray="3 3" vector-effect="non-scaling-stroke"/>`).join("");
    return `<svg class="ind-spark" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" aria-hidden="true">${lines}<polyline points="${pts}" fill="none" stroke="${TONE[x.tone][1]}" stroke-width="1.8" stroke-linejoin="round" vector-effect="non-scaling-stroke"/></svg>
      <div class="ind-range"><span>${fmtDate(h[0][0])}</span><span>${fmtDate(h[h.length - 1][0])}</span></div>`;
  }
  function renderBtcInd() {
    const d = S.btcInd;
    if (!d || !d.indicators) { $("btcInd").innerHTML = `<p class="empty">Die Indikatoren werden beim nächsten täglichen Lauf geladen.</p>`; return; }
    const c = d.count, n = Object.keys(d.indicators).length;
    const verdict = c.bad + c.warn > c.good ? "Mehrere Werte zeigen eine erhitzte Phase." : c.good > c.bad + c.warn + 1 ? "Mehrere Werte zeigen eine kühle Phase, wie sie bisher eher an Tiefs auftrat." : "Die Werte zeigen ein gemischtes Bild ohne klare Überhitzung oder Ausverkaufsstimmung.";
    const tiles = Object.entries(d.indicators).map(([k, x]) => `<div class="card ind-card">
      <div class="ind-head"><span class="ind-name">${esc(x.name)}</span><span class="pill ${TONE[x.tone][0]}">${esc(x.label)}</span></div>
      <div class="ind-val">${esc(x.display)}</div>
      ${k === "stable" ? `<div class="ind-sub">30 Tage <b class="${cls(x.change_30d)}">${pct(x.change_30d)}</b> · 90 Tage <b class="${cls(x.change_90d)}">${pct(x.change_90d)}</b></div>` : ""}
      ${k === "hash" && x.hashrate_eh ? `<div class="ind-sub">Hashrate ${nf0.format(x.hashrate_eh)} EH/s</div>` : ""}
      ${k === "mvrv_z" && x.mvrv ? `<div class="ind-sub">MVRV ${nf2.format(x.mvrv)}</div>` : ""}
      ${indSpark(k, x)}
      <p class="ind-text">${esc(x.text)}${x.stale ? " Heute nicht abrufbar, angezeigt wird der letzte Stand." : ""}</p></div>`).join("");
    $("btcInd").innerHTML = `<div class="summary">
        <div class="tile"><div class="k">Kühl oder günstig</div><div class="v up">${c.good}</div><div class="s">von ${n} Indikatoren</div></div>
        <div class="tile"><div class="k">Neutral</div><div class="v">${c.neutral}</div><div class="s">von ${n} Indikatoren</div></div>
        <div class="tile"><div class="k">Erhöht oder überhitzt</div><div class="v down">${c.warn + c.bad}</div><div class="s">von ${n} Indikatoren</div></div></div>
      <div class="card prose" style="margin-top:10px"><p>${verdict} Bitcoin hat erst vier volle Zyklen hinter sich, die Schwellen beruhen deshalb auf wenigen Fällen und zeigen eher extreme Phasen als genaue Zeitpunkte. Gestrichelte Linien im Verlauf markieren die Schwellen.</p></div>
      ${btcTrendHtml(d.trend, (S.lit || {}).btc)}
      <div class="ind-grid">${tiles}</div>`;
  }
  function btcTrendHtml(t, b) {
    if (!t) return "";
    const on = t.B1 && t.B2, off = !t.B1 && !t.B2;
    const row = (k, name) => { const x = b && b[k]; return x ? `<tr${k !== "hold" ? "" : ' class="bt-sel"'}><th scope="row">${name}<span class="bt-sub">${k === "hold" ? "immer investiert" : `${nf0.format(x.in_market * 100)} % der Tage investiert`}</span></th><td class="${cls(x.all.cagr)}">${pct(x.all.cagr)}<span class="bt-sub">max. ${pct(x.all.max_dd)}</span></td><td class="t-wide ${cls(x.since_2018.cagr)}">${pct(x.since_2018.cagr)}<span class="bt-sub">${pct(x.since_2018.max_dd)}</span></td><td class="${cls(x.since_2022.cagr)}">${pct(x.since_2022.cagr)}<span class="bt-sub">max. ${pct(x.since_2022.max_dd)}</span></td><td class="t-wide">${nf2.format(x.all.sharpe)}</td></tr>` : ""; };
    return `<div class="card note-card btc-trend" style="margin-top:10px">
      <div class="ind-head"><span class="ind-name">Trendsignal</span><span class="pill ${on ? "add" : off ? "out" : "same"}">${on ? "Aufwärtstrend" : off ? "Abwärtstrend" : "gemischt"}</span></div>
      <p>Bitcoin steht ${pct(t.r365)} gegenüber dem Vorjahr und ${t.B2 ? "über" : "unter"} seinem 200 Tage Durchschnitt von ${nf0.format(t.sma200)}\u00a0$. ${off ? "Beide Trendregeln wären damit gerade nicht investiert." : on ? "Beide Trendregeln wären damit investiert." : "Die beiden Trendregeln widersprechen sich gerade."} Nach Moskowitz, Ooi und Pedersen (2012) sowie Liu, Tsyvinski und Wu (2022) ist Momentum bei Kryptowährungen der stärkste bekannte Effekt.</p>
      ${b ? `<div class="trend-scroll"><table class="bt btc-bt trend-tbl"><thead><tr><th>Regel</th><th>pro Jahr seit 2013</th><th class="t-wide">seit 2018</th><th>seit 2022</th><th class="t-wide">Sharpe</th></tr></thead><tbody>${row("hold", "Kaufen und halten")}${row("B1", "Halten bei positivem Jahrestrend")}${row("B2", "Halten über der 200 Tage Linie")}</tbody></table></div>
      <p class="footnote">Die kleine Zahl unter jeder Rendite ist der größte Verlust vom Hoch zum Tief. Die Trendregeln brachten vor allem kleinere Verluste, seit 2022 lag der größte Rückgang bei rund 30 % statt 67 %. Das Signal eines Tages wirkt ab dem nächsten Tag, jeder Wechsel kostet 0,25 %. Bitcoin hat erst wenige volle Zyklen hinter sich, die Zahlen beruhen deshalb auf wenigen langen Trends. Keine Anlageberatung.</p>` : ""}</div>`;
  }
  const QCLS = { "Führend": "add", "Schwächer werdend": "cut", "Nachlaufend": "out", "Sich erholend": "new" };
  const QCOL = { "Führend": "var(--green-dot)", "Schwächer werdend": "#ff9f0a", "Nachlaufend": "var(--red-dot)", "Sich erholend": "var(--blue)" };


  function oiHtml(o) {
    const step = o.spot > 30000 ? 5000 : 2500;
    const lo = Math.floor((o.spot * 0.5) / step) * step, hi = Math.ceil((o.spot * 1.7) / step) * step;
    const buckets = [];
    for (let k = lo; k < hi; k += step) buckets.push({ from: k, to: k + step, calls: 0, puts: 0 });
    for (const [k, c, p] of o.all) { const b = buckets.find((x) => k >= x.from && k < x.to); if (b) { b.calls += c; b.puts += p; } }
    const center = (b) => (b.from + b.to) / 2;
    const above = buckets.filter((b) => center(b) > o.spot), below = buckets.filter((b) => center(b) < o.spot);
    const cw = [...above].sort((a, b) => b.calls - a.calls)[0], pw = [...below].sort((a, b) => b.puts - a.puts)[0];
    const sumUp = above.reduce((s, b) => s + b.calls, 0);
    const sumDown = below.reduce((s, b) => s + b.puts, 0);
    const usd = (k) => nf0.format(k / 1000) + " Tsd. $";
    const range = (b) => `${nf0.format(b.from / 1000)} bis ${nf0.format(b.to / 1000)} Tsd. $`;
    const W = Math.max(320, Math.min(900, ($("btcBox").clientWidth || 640) - 16)), H = W < 560 ? 300 : 320, L = 8, R = 8, T = 22, B = 30;
    const mid = T + (H - T - B) / 2, half = (H - T - B) / 2 - 4;
    const max = Math.max(1, ...buckets.map((b) => Math.max(b.calls, b.puts)));
    const bw = (W - L - R) / buckets.length;
    const sx = (v) => L + ((v - lo) / (hi - lo)) * (W - L - R);
    let g = `<line x1="${L}" x2="${W - R}" y1="${mid}" y2="${mid}" stroke="var(--sep)"/>`;
    buckets.forEach((b, i) => {
      const x = L + i * bw + bw * 0.12, w = bw * 0.76;
      const hc = (b.calls / max) * half, hp = (b.puts / max) * half;
      const tip = `${range(b)}: ${nf0.format(b.calls)} BTC Calls, ${nf0.format(b.puts)} BTC Puts`;
      if (hc > 0.5) g += `<rect x="${x.toFixed(1)}" y="${(mid - hc).toFixed(1)}" width="${w.toFixed(1)}" height="${hc.toFixed(1)}" rx="2" fill="var(--green-dot)" opacity="${(0.45 + 0.55 * b.calls / max).toFixed(2)}"><title>${tip}</title></rect>`;
      if (hp > 0.5) g += `<rect x="${x.toFixed(1)}" y="${mid.toFixed(1)}" width="${w.toFixed(1)}" height="${hp.toFixed(1)}" rx="2" fill="var(--red-dot)" opacity="${(0.45 + 0.55 * b.puts / max).toFixed(2)}"><title>${tip}</title></rect>`;
    });
    const tick = step * (W < 560 ? 4 : 2);
    for (let k = Math.ceil(lo / tick) * tick; k <= hi; k += tick) { const x = sx(k); g += `<text x="${x.toFixed(1)}" y="${H - 8}" text-anchor="${x > W - 22 ? "end" : x < 22 ? "start" : "middle"}">${nf0.format(k / 1000)}k</text>`; }
    const xs = sx(o.spot);
    g += `<line x1="${xs.toFixed(1)}" x2="${xs.toFixed(1)}" y1="${T - 4}" y2="${H - B}" stroke="var(--blue)" stroke-width="2" stroke-dasharray="4 3"/>
      <text x="${(xs + 5).toFixed(1)}" y="${T + 6}" class="oi-spotlbl">Kurs heute ${nf0.format(o.spot)} $</text>`;
    if (cw) g += `<text x="${sx((cw.from + cw.to) / 2).toFixed(1)}" y="${(mid - (cw.calls / max) * half - 5).toFixed(1)}" text-anchor="middle" class="oi-wall">${nf0.format(cw.from / 1000)}k</text>`;
    if (pw) g += `<text x="${sx((pw.from + pw.to) / 2).toFixed(1)}" y="${Math.min(mid + (pw.puts / max) * half + 13, H - B - 3).toFixed(1)}" text-anchor="middle" class="oi-wall">${nf0.format(pw.from / 1000)}k</text>`;
    const pcr = o.puts / o.calls;
    return `<div class="summary oi-sum">
        <div class="tile"><div class="k">Größte Ballung darüber</div><div class="v up">${cw ? range(cw).replace(" Tsd. $", "") : "–"}<span class="unit"> Tsd. $</span></div><div class="s">${cw ? nf0.format(cw.calls) + " BTC in Calls" : ""}</div></div>
        <div class="tile"><div class="k">Größte Ballung darunter</div><div class="v down">${pw ? range(pw).replace(" Tsd. $", "") : "–"}<span class="unit"> Tsd. $</span></div><div class="s">${pw ? nf0.format(pw.puts) + " BTC in Puts" : ""}</div></div>
        <div class="tile"><div class="k">Stimmung</div><div class="v">${pcr < 0.7 ? "optimistisch" : pcr > 1 ? "vorsichtig" : "ausgeglichen"}</div><div class="s">Put Call Verhältnis ${nf2.format(pcr)}</div></div></div>
      <div class="card chart-card" style="margin-top:10px"><svg viewBox="0 0 ${W} ${H}" class="oi-svg" role="img" aria-label="Open Interest der Bitcoin Optionen nach Preis">${g}</svg>
        <div class="legend"><span><i style="background:var(--green-dot)"></i>Calls, Wetten auf steigende Kurse (${nf0.format(sumUp)} BTC über dem Kurs)</span><span><i style="background:var(--red-dot)"></i>Puts, Wetten auf fallende Kurse (${nf0.format(sumDown)} BTC unter dem Kurs)</span></div></div>
      <p class="footnote">So liest du das Diagramm. Von links nach rechts stehen die Bitcoin Preise in Schritten von ${nf0.format(step / 1000)} Tausend Dollar. Grüne Säulen zeigen, wie viele Bitcoin in Calls auf diesen Preis laufen, rote Säulen das Gleiche für Puts. Hohe Säulen nahe am Kurs wirken oft wie Magnete oder Bremsen, weil Händler dort ihre Positionen absichern. Der große Verfall am ${fmtDate(o.big_expiry)} betrifft ${nf0.format(o.big_expiry_oi)} BTC, sein Max Pain Preis liegt bei ${usd(o.max_pain)}. Quelle Deribit, Stand ${new Date(o.time).toLocaleString("de-DE", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" })} Uhr, täglich aktualisiert.</p>`;
  }
  const WL = [
    { key: "s20", name: "20 Wochen", n: 20, ema: false, col: "#0a84ff", note: "Teil des Bull Market Support Band" },
    { key: "e21", name: "21 Wochen EMA", n: 21, ema: true, col: "#64d2ff", note: "exponentiell, zweiter Teil des Support Band" },
    { key: "s50", name: "50 Wochen", n: 50, ema: false, col: "#30d158", note: "rund ein Jahr" },
    { key: "s100", name: "100 Wochen", n: 100, ema: false, col: "#ff9f0a", note: "rund zwei Jahre" },
    { key: "s200", name: "200 Wochen", n: 200, ema: false, col: "#ff453a", note: "rund vier Jahre, ein voller Zyklus" },
  ];
  function wlLines(wk) {
    const c = wk.map((p) => p[1]), out = {};
    for (const l of WL) {
      const a = new Array(c.length).fill(null);
      if (l.ema) {
        const k = 2 / (l.n + 1); let e = null;
        c.forEach((v, i) => { e = i < l.n - 1 ? null : e == null ? c.slice(0, l.n).reduce((s, x) => s + x, 0) / l.n : v * k + e * (1 - k); a[i] = e; });
      } else {
        let s = 0;
        c.forEach((v, i) => { s += v; if (i >= l.n) s -= c[i - l.n]; if (i >= l.n - 1) a[i] = s / l.n; });
      }
      out[l.key] = a;
    }
    return out;
  }
  function wlHtml(wk) {
    const lines = wlLines(wk), last = wk.length - 1, px = wk[last][1];
    const range = S.wlRange || "4J";
    const years = { "1J": 1, "2J": 2, "4J": 4, "Alles": 99 }[range];
    const cut = new Date(new Date(wk[last][0]) - years * 365.25 * 864e5).toISOString().slice(0, 10);
    const idx = wk.map((p, i) => i).filter((i) => wk[i][0] >= cut);
    const W = Math.max(320, Math.min(900, ($("btcBox").clientWidth || 640) - 16)), H = W < 560 ? Math.round(W * 0.85) : 380, L = 56, R = 12, T = 12, B = 26;
    const lp = (v) => Math.log10(v);
    const vals = idx.flatMap((i) => [wk[i][1], ...WL.map((l) => lines[l.key][i]).filter((v) => v != null)]);
    const lo = lp(Math.min(...vals)) - 0.03, hi = lp(Math.max(...vals)) + 0.03;
    const t0 = +new Date(wk[idx[0]][0]), t1 = +new Date(wk[last][0]);
    const sx = (d) => L + ((+new Date(d) - t0) / (t1 - t0 || 1)) * (W - L - R), sy = (v) => T + ((hi - lp(v)) / (hi - lo)) * (H - T - B);
    let g = "";
    // grid: powers of ten and their 2x and 5x steps when the range is small
    const steps = hi - lo < 1.2 ? [1, 2, 5] : [1];
    for (let e = Math.floor(lo); e <= Math.ceil(hi); e++) for (const m of steps) {
      const v = m * 10 ** e; if (lp(v) < lo || lp(v) > hi) continue;
      const y = sy(v).toFixed(1);
      g += `<line class="grid" x1="${L}" x2="${W - R}" y1="${y}" y2="${y}"/><text x="${L - 6}" y="${(+y + 4).toFixed(1)}" text-anchor="end">${v >= 1000 ? nf0.format(v / 1000) + " Tsd." : nf0.format(v)}</text>`;
    }
    const y0 = +wk[idx[0]][0].slice(0, 4), y1 = +wk[last][0].slice(0, 4), every = y1 - y0 > 6 ? 2 : 1;
    if (years <= 1) { for (let i = 0; i < idx.length; i += Math.ceil(idx.length / 5)) { const d = wk[idx[i]][0]; g += `<text x="${sx(d).toFixed(1)}" y="${H - 6}" text-anchor="middle">${new Date(d).toLocaleDateString("de-DE", { month: "short", year: "2-digit" })}</text>`; } }
    else for (let y = y0 + 1; y <= y1; y += every) g += `<text x="${sx(y + "-01-01").toFixed(1)}" y="${H - 6}" text-anchor="middle">${y}</text>`;
    const path = (get) => { let d = "", pen = false; for (const i of idx) { const v = get(i); if (v == null) { pen = false; continue; } d += `${pen ? "L" : "M"}${sx(wk[i][0]).toFixed(1)},${sy(v).toFixed(1)}`; pen = true; } return d; };
    // bull market support band between 20W SMA and 21W EMA
    const band = idx.filter((i) => lines.s20[i] != null && lines.e21[i] != null);
    if (band.length > 1) g += `<path d="${band.map((i, k) => `${k ? "L" : "M"}${sx(wk[i][0]).toFixed(1)},${sy(lines.s20[i]).toFixed(1)}`).join("")}${band.slice().reverse().map((i) => `L${sx(wk[i][0]).toFixed(1)},${sy(lines.e21[i]).toFixed(1)}`).join("")}Z" fill="#0a84ff" opacity=".18"/>`;
    for (const l of WL.slice().reverse()) g += `<path d="${path((i) => lines[l.key][i])}" fill="none" stroke="${l.col}" stroke-width="${l.key === "s200" ? 2.2 : 1.6}"/>`;
    g += `<path d="${path((i) => wk[i][1])}" fill="none" stroke="var(--label)" stroke-width="1.6"/>`;
    g += `<circle cx="${sx(wk[last][0]).toFixed(1)}" cy="${sy(px).toFixed(1)}" r="3.5" fill="var(--label)"/>`;
    const rows = WL.map((l) => {
      const v = lines[l.key][last], v4 = lines[l.key][last - 4];
      if (v == null) return "";
      const dist = px / v - 1, slope = v4 ? v / v4 - 1 : null;
      return `<tr><th scope="row"><i class="wl-dot" style="background:${l.col}"></i>${l.name}<span class="wl-note">${l.note}</span></th><td>${nf0.format(conv(v, "USD"))} ${sym()}</td><td class="${cls(dist)}">${pct(dist)}</td><td class="${cls(slope)}"><span class="wl-dir">${slope == null ? "" : slope > 0.002 ? "steigend " : slope < -0.002 ? "fallend " : "flach "}</span>${slope == null ? "–" : pct(slope)}</td></tr>`;
    }).join("");
    const above = WL.filter((l) => lines[l.key][last] != null && px > lines[l.key][last]);
    const below = WL.filter((l) => lines[l.key][last] != null && px <= lines[l.key][last]);
    const bandLo = Math.min(lines.s20[last], lines.e21[last]), bandHi = Math.max(lines.s20[last], lines.e21[last]);
    const bandTxt = px > bandHi ? "über dem Bull Market Support Band, das galt in früheren Aufwärtsphasen als gesund" : px < bandLo ? "unter dem Bull Market Support Band, das war in früheren Zyklen typisch für Abwärtsphasen" : "mitten im Bull Market Support Band, also an einer Entscheidungsstelle";
    const summary = `Bitcoin notiert bei ${price(px)} und liegt ${bandTxt}. ${above.length ? `Über ${above.length === 1 ? "der Linie" : "den Linien"} ${above.map((l) => l.name).join(", ").replace(/, ([^,]*)$/, " und $1")} ` : ""}${above.length && below.length ? "und unter " : below.length ? "Unter " : ""}${below.length ? `${below.length === 1 ? "der Linie" : "den Linien"} ${below.map((l) => l.name).join(", ").replace(/, ([^,]*)$/, " und $1")}` : ""}.`;
    return `<div class="card note-card"><p>${summary}</p></div>
      <div class="controls"><div class="segmented small" id="wlRange" role="radiogroup" aria-label="Zeitraum">${["1J", "2J", "4J", "Alles"].map((r) => `<button type="button" data-v="${r}" aria-pressed="${r === range}">${r}</button>`).join("")}</div></div>
      <div class="card chart-card"><svg viewBox="0 0 ${W} ${H}" class="btc-wma" role="img" aria-label="Bitcoin Kurs mit gleitenden Wochendurchschnitten">${g}</svg>
        <div class="legend"><span><i style="background:var(--label)"></i>Kurs</span>${WL.map((l) => `<span><i style="background:${l.col}"></i>${l.name}</span>`).join("")}<span><i style="background:#0a84ff;opacity:.3"></i>Support Band</span></div></div>
      <div class="card table-card" style="margin-top:10px"><table class="wl-table"><thead><tr><th>Linie</th><th>Wert</th><th>Kurs dazu</th><th>Linie 4 Wo.</th></tr></thead><tbody>${rows}</tbody></table></div>
      <p class="footnote">Gleitende Durchschnitte der Wochenschlusskurse von Yahoo Finance seit September 2014, logarithmische Darstellung. Die laufende Woche zählt mit ihrem aktuellen Kurs. Die 200 Wochen Linie war bisher in jedem Zyklus nahe am Tief, die 50 und 100 Wochen Linie dienten oft als Unterstützung oder Widerstand. Das Bull Market Support Band aus 20 Wochen Linie und 21 Wochen EMA hielt in Aufwärtsphasen meist als Boden.</p>`;
  }
  function renderBtc() {
    const b = S.markets && S.markets.btc;
    if (!b) { $("btcBox").innerHTML = `<p class="empty">Die Bitcoin Daten werden beim nächsten täglichen Lauf geladen.</p>`; return; }
    const mode = S.btcMode || (S.markets.btc_oi ? "oi" : b.weekly ? "wl" : "wma");
    const seg = `<div class="controls"><div class="segmented small" id="btcSeg" role="radiogroup" aria-label="Ansicht">
      ${S.markets.btc_oi ? `<button type="button" data-v="oi" aria-pressed="${mode === "oi"}">Open Interest</button>` : ""}
      ${b.weekly ? `<button type="button" data-v="wl" aria-pressed="${mode === "wl"}">Wochenlinien</button>` : ""}
      <button type="button" data-v="wma" aria-pressed="${mode === "wma"}">200 Wochen</button></div></div>`;
    let body = "";
    if (mode === "oi" && S.markets.btc_oi) {
      body = oiHtml(S.markets.btc_oi);
    } else if (mode === "wl" && b.weekly) {
      body = wlHtml(b.weekly);
    } else {
      const pts = b.wma;
      const W = Math.max(320, Math.min(900, ($("btcBox").clientWidth || 640) - 16)), H = W < 560 ? Math.round(W * 0.9) : 380, L = 56, R = 12, T = 12, B = 26;
      const lp = (v) => Math.log10(v);
      const vals = pts.flatMap((p) => [p[1], p[2]]);
      const lo = lp(Math.min(...vals)) - 0.05, hi = lp(Math.max(...vals)) + 0.05;
      const t0 = +new Date(pts[0][0]), t1 = +new Date(pts[pts.length - 1][0]);
      const sx = (d) => L + ((+new Date(d) - t0) / (t1 - t0)) * (W - L - R), sy = (v) => T + ((hi - lp(v)) / (hi - lo)) * (H - T - B);
      const STOPS = [[0, [61, 90, 254]], [0.02, [0, 176, 255]], [0.04, [0, 200, 83]], [0.06, [255, 214, 0]], [0.08, [255, 145, 0]], [0.1, [255, 23, 68]]];
      const colorOf = (c) => {
        if (c == null) return "rgb(142,142,147)";
        if (c <= 0) return `rgb(${STOPS[0][1]})`;
        for (let i = 1; i < STOPS.length; i++) if (c <= STOPS[i][0]) { const [a, ca] = STOPS[i - 1], [z, cz] = STOPS[i], f = (c - a) / (z - a); return `rgb(${ca.map((x, k) => Math.round(x + (cz[k] - x) * f)).join(",")})`; }
        return `rgb(${STOPS[STOPS.length - 1][1]})`;
      };
      let g = "";
      for (let e = Math.ceil(lo); e <= Math.floor(hi); e++) { const v = 10 ** e, y = sy(v).toFixed(1); g += `<line class="grid" x1="${L}" x2="${W - R}" y1="${y}" y2="${y}"/><text x="${L - 6}" y="${(+y + 4).toFixed(1)}" text-anchor="end">${v >= 1000 ? nf0.format(v / 1000) + " Tsd." : nf0.format(v)}</text>`; }
      for (let y = +pts[0][0].slice(0, 4) + 1; y <= +pts[pts.length - 1][0].slice(0, 4); y += 2) g += `<text x="${sx(y + "-01-01").toFixed(1)}" y="${H - 6}" text-anchor="middle">${y}</text>`;
      g += `<path d="${pts.map((p, i) => `${i ? "L" : "M"}${sx(p[0]).toFixed(1)},${sy(p[2]).toFixed(1)}`).join("")}" fill="none" stroke="var(--label-2)" stroke-width="2"/>`;
      g += pts.map((p) => `<circle cx="${sx(p[0]).toFixed(1)}" cy="${sy(p[1]).toFixed(1)}" r="${W < 560 ? 2.2 : 3}" fill="${colorOf(p[3])}"><title>${fmtDate(p[0])}: ${nf0.format(p[1])} $, 200 Wochen Linie ${nf0.format(p[2])} $, Anstieg der Linie ${pct(p[3])} in 4 Wochen</title></circle>`).join("");
      const last = pts[pts.length - 1];
      const dist = last[1] / last[2] - 1;
      const legend = STOPS.map(([v, c]) => `<span><i style="background:rgb(${c})"></i>${v === 0.1 ? "ab " : ""}${nf0.format(v * 100)} %</span>`).join("");
      body = `<div class="card note-card"><p>Jeder Punkt ist der Bitcoin Kurs am Ende einer Woche. Die graue Linie ist der Durchschnitt der letzten 200 Wochen, also rund vier Jahre. Die Farbe zeigt, wie stark diese Linie in den letzten vier Wochen gestiegen ist. Rote und orange Punkte markierten in der Vergangenheit überhitzte Phasen nahe an Hochs, blaue Punkte ruhige Phasen. Aktuell liegt Bitcoin ${pct(Math.abs(dist), false)} ${dist >= 0 ? "über" : "unter"} der 200 Wochen Linie, und die Linie ist in vier Wochen um ${pct(last[3])} gestiegen.</p></div>
        <div class="card chart-card" style="margin-top:10px"><svg viewBox="0 0 ${W} ${H}" class="btc-wma" role="img" aria-label="Bitcoin 200 Wochen Heatmap">${g}</svg>
          <div class="legend">${legend}<span>Anstieg der 200 Wochen Linie in 4 Wochen</span></div></div>
        <p class="footnote">Logarithmische Darstellung, Wochenschlusskurse von Yahoo Finance in US Dollar. Die Kurse reichen bei Yahoo bis September 2014 zurück, für den ersten Punkt braucht es 200 Wochen Vorlauf, deshalb beginnt die Grafik im Sommer 2018 und zeigt den Hochpunkt von 2017 nicht. Die Idee stammt von der verbreiteten „200 Week Moving Average Heatmap“. Sie beschreibt vergangene Muster und ist keine Vorhersage.</p>`;
    }
    $("btcBox").innerHTML = seg + body;
    segmented($("btcSeg"), (v) => { S.btcMode = v; renderBtc(); });
    if ($("wlRange")) segmented($("wlRange"), (v) => { S.wlRange = v; renderBtc(); });
  }
  function renderRotation() {
    const r = S.markets && S.markets.rotation;
    if (!r || !r.sectors.length) { $("rotBox").innerHTML = `<p class="empty">Die Sektordaten werden beim nächsten täglichen Lauf geladen.</p>`; return; }
    const secs = r.sectors.filter((x) => x.tail && x.tail.length);
    // summary sentences
    const by1m = [...secs].sort((a, b) => (b.rel["1m"] ?? -9) - (a.rel["1m"] ?? -9));
    const into = secs.filter((x) => (x.quadrant === "Führend" || x.quadrant === "Sich erholend") && x.quadrant_4w && x.quadrant_4w !== x.quadrant && (x.quadrant_4w === "Nachlaufend" || x.quadrant_4w === "Sich erholend" || x.quadrant_4w === "Schwächer werdend"));
    const out = secs.filter((x) => (x.quadrant === "Schwächer werdend" || x.quadrant === "Nachlaufend") && x.quadrant_4w === "Führend");
    const names = (a) => a.map((x) => x.name).join(", ").replace(/, ([^,]*)$/, " und $1");
    let text = `Im letzten Monat am stärksten gegenüber dem S&P 500 waren ${names(by1m.slice(0, 3))}, am schwächsten ${names(by1m.slice(-3).reverse())}.`;
    if (into.length) text += ` In den letzten vier Wochen neu ins Blickfeld gerückt sind ${names(into)}.`;
    if (out.length) text += ` Ihre Führungsrolle verloren haben ${names(out)}, hier fließt relativ gesehen Geld ab.`;
    // RRG chart
    const boxW = ($("rotBox").clientWidth || 640) - 16;
    const W = Math.max(320, Math.min(900, boxW)), H = W < 560 ? Math.round(W * 1.05) : 440, P = 30;
    const PAL = ["#0a84ff", "#30b0c7", "#34c759", "#ff9f0a", "#ff375f", "#af52de", "#a2845e", "#5e5ce6", "#ff6b00", "#64d2ff", "#8e8e93"];
    const xs = secs.flatMap((x) => x.tail.map((t) => t.x)), ys = secs.flatMap((x) => x.tail.map((t) => t.y));
    const span = Math.max(1.5, ...xs.map((v) => Math.abs(v - 100)), ...ys.map((v) => Math.abs(v - 100))) * 1.12;
    const sx = (v) => P + ((v - (100 - span)) / (2 * span)) * (W - 2 * P), sy = (v) => H - P - ((v - (100 - span)) / (2 * span)) * (H - 2 * P);
    const cx = sx(100), cy = sy(100);
    let g = `<rect x="${cx}" y="${P}" width="${W - P - cx}" height="${cy - P}" fill="var(--green-dot)" opacity=".08"/>
      <rect x="${cx}" y="${cy}" width="${W - P - cx}" height="${H - P - cy}" fill="#ff9f0a" opacity=".08"/>
      <rect x="${P}" y="${cy}" width="${cx - P}" height="${H - P - cy}" fill="var(--red-dot)" opacity=".08"/>
      <rect x="${P}" y="${P}" width="${cx - P}" height="${cy - P}" fill="var(--blue)" opacity=".08"/>
      <line x1="${cx}" x2="${cx}" y1="${P}" y2="${H - P}" class="grid"/><line x1="${P}" x2="${W - P}" y1="${cy}" y2="${cy}" class="grid"/>
      <text x="${W - P - 6}" y="${P + 16}" text-anchor="end" class="q">Führend</text><text x="${W - P - 6}" y="${H - P - 8}" text-anchor="end" class="q">Schwächer werdend</text>
      <text x="${P + 6}" y="${H - P - 8}" class="q">Nachlaufend</text><text x="${P + 6}" y="${P + 16}" class="q">Sich erholend</text>
      <text x="${W / 2}" y="${H - 8}" text-anchor="middle">relative Stärke (RS‑Ratio) →</text>
      <text x="12" y="${H / 2}" text-anchor="middle" transform="rotate(-90 12 ${H / 2})">Momentum (RS‑Momentum) →</text>`;
    const placed = [];
    secs.forEach((x, idx) => { x._col = PAL[idx % PAL.length]; });
    for (const x of secs) {
      const sel = !S.rotSel || S.rotSel === x.symbol;
      const col = x._col;
      const pts = x.tail.map((t) => `${sx(t.x).toFixed(1)},${sy(t.y).toFixed(1)}`).join(" ");
      const last = x.tail[x.tail.length - 1];
      g += `<g opacity="${sel ? 1 : 0.18}" data-rot="${x.symbol}" style="cursor:pointer"><polyline points="${pts}" fill="none" stroke="${col}" stroke-width="1.6" stroke-linejoin="round"/>
        ${x.tail.slice(0, -1).map((t) => `<circle cx="${sx(t.x).toFixed(1)}" cy="${sy(t.y).toFixed(1)}" r="2" fill="${col}"/>`).join("")}
        <circle cx="${sx(last.x).toFixed(1)}" cy="${sy(last.y).toFixed(1)}" r="5.5" fill="${col}" stroke="var(--card)" stroke-width="1.5"/>
        <text x="${(sx(last.x) + 8).toFixed(1)}" y="${labelY(sx(last.x), sy(last.y) + 4).toFixed(1)}" class="lbl">${esc(x.symbol)}</text></g>`;
    }
    function labelY(lx, ly) { // nudge labels so they do not overlap
      let y = ly;
      while (placed.some(([px, py]) => Math.abs(px - lx) < 34 && Math.abs(py - y) < 12)) y += 12;
      placed.push([lx, y]);
      return y;
    }
    const heat = (S.sectors && S.sectors.heat) || {};
    const net = (sec, grp) => { const v = heat[sec] && heat[sec][grp]; if (!v || v.buy + v.sell === 0) return "–"; const n = (v.buy - v.sell) / (v.buy + v.sell); return `<span class="${cls(n)}">${n >= 0 ? "+" : "−"}${nf0.format(Math.abs(n) * 100)} %</span>`; };
    const relc = (v) => `<span class="${cls(v)}">${pct(v)}</span>`;
    // simple view: diverging bars, better or worse than the whole market
    const rng = S.rotRange || "1m";
    const rngText = { "1w": "in der letzten Woche", "1m": "im letzten Monat", "3m": "in den letzten drei Monaten" }[rng];
    const rows = [...secs].filter((x) => x.rel[rng] != null).sort((a, b) => b.rel[rng] - a.rel[rng]);
    const maxAbs = Math.max(0.01, ...rows.map((x) => Math.abs(x.rel[rng])));
    const hot = rows.filter((x) => x.rel[rng] > 0.005).slice(0, 3), cold = rows.filter((x) => x.rel[rng] < -0.005).slice(-3).reverse();
    const trend = (x) => { const t = x.tail[x.tail.length - 1]; return t.y >= 100 ? ["wird stärker", "up", "↗"] : ["wird schwächer", "down", "↘"]; };
    // insiders and investors: buy share in a sector compared with their average buy share over all sectors
    const heatAll = (S.sectors && S.sectors.heat) || {};
    const avgShare = (grp) => { let b = 0, t = 0; Object.values(heatAll).forEach((v) => { if (v[grp]) { b += v[grp].buy; t += v[grp].buy + v[grp].sell; } }); return t ? b / t : null; };
    const avg = { Insider: avgShare("Insider"), Investoren: avgShare("Investoren") };
    const who = (x, grp) => {
      const v = heatAll[x.sector] && heatAll[x.sector][grp];
      if (!v || avg[grp] == null || v.n_buy + v.n_sell < 3 || v.buy + v.sell === 0) return { st: "none" };
      const diff = v.buy / (v.buy + v.sell) - avg[grp];
      return { st: diff > 0.1 ? "buy" : diff < -0.1 ? "sell" : "neutral", diff, n: v.n_buy + v.n_sell };
    };
    const chip = (x, grp, v) => {
      const w = who(x, grp);
      if (w.st === "none") return `<span class="who-chip none" title="Zu wenige Meldungen in diesem Sektor">${grp} ·</span>`;
      const against = (w.st === "buy" && v < 0) || (w.st === "sell" && v > 0);
      const txt = w.st === "buy" ? `${grp} kaufen mehr als üblich` : w.st === "sell" ? `${grp} verkaufen mehr als üblich` : `${grp} verhalten sich wie üblich`;
      return `<span class="who-chip ${w.st}${against ? " against" : ""}" title="${txt}${against ? ", also gegen den Markt" : ""}">${grp} ${w.st === "buy" ? "▲" : w.st === "sell" ? "▼" : "="}</span>`;
    };
    const contra = [];
    secs.forEach((x) => { const v = x.rel[rng]; if (v == null) return; ["Insider", "Investoren"].forEach((g) => { const w = who(x, g); if ((w.st === "buy" && v < 0) || (w.st === "sell" && v > 0)) contra.push({ x, g, st: w.st }); }); });
    const bars = rows.map((x) => {
      const v = x.rel[rng], w = (Math.abs(v) / maxAbs) * 50, tr = trend(x);
      return `<div class="flow-row">
        <span class="flow-name">${esc(x.name)}</span>
        <span class="flow-track"><span class="flow-mid"></span><i class="${v >= 0 ? "pos" : "neg"}" style="${v >= 0 ? `left:50%;width:${w}%` : `right:50%;width:${w}%`}"></i></span>
        <span class="flow-val ${cls(v)}">${pct(v)}</span>
        <span class="flow-trend ${tr[1]}" title="${tr[0]}">${tr[2]} <span>${tr[0]}</span></span>
        <span class="flow-who">${chip(x, "Insider", v)}${chip(x, "Investoren", v)}</span></div>`;
    }).join("");
    const simple = `${hot.length || cold.length ? `<div class="flow-sum">
        <div class="tile"><div class="k">Geld fließt hinein</div><div class="v sm2 up">${esc(hot.map((x) => x.name).join(", ") || "–")}</div><div class="s">besser als der Gesamtmarkt ${rngText}</div></div>
        <div class="tile"><div class="k">Geld fließt heraus</div><div class="v sm2 down">${esc(cold.map((x) => x.name).join(", ") || "–")}</div><div class="s">schlechter als der Gesamtmarkt ${rngText}</div></div></div>` : ""}
      ${contra.length ? (() => {
        const group = (st) => {
          const by = new Map();
          contra.filter((c) => c.st === st).forEach((c) => { if (!by.has(c.x.name)) by.set(c.x.name, []); by.get(c.x.name).push(c.g); });
          return [...by.entries()].map(([sec, gs]) => `${sec} (${gs.join(" und ")})`);
        };
        const join = (a) => a.join(", ").replace(/, ([^,]*)$/, " und $1");
        const buys = group("buy"), sells = group("sell");
        return `<div class="card note-card contra">${buys.length ? `<p><b>Kaufen gegen den Markt:</b> ${esc(join(buys))}. Hier wird mehr als üblich gekauft, obwohl der Sektor schwächer läuft als der Markt.</p>` : ""}${sells.length ? `<p${buys.length ? ' style="margin-top:6px"' : ""}><b>Verkaufen gegen den Markt:</b> ${esc(join(sells))}. Hier wird mehr als üblich verkauft, obwohl der Sektor stärker läuft.</p>` : ""}</div>`;
      })() : ""}
      <div class="controls"><div class="segmented small" id="rotRange" role="radiogroup" aria-label="Zeitraum">
        <button type="button" data-v="1w" aria-pressed="${rng === "1w"}">1 Woche</button><button type="button" data-v="1m" aria-pressed="${rng === "1m"}">1 Monat</button><button type="button" data-v="3m" aria-pressed="${rng === "3m"}">3 Monate</button></div></div>
      <div class="card flow-card">
        <div class="flow-head"><span>← schlechter als der Markt</span><span>S&amp;P 500</span><span>besser als der Markt →</span></div>
        ${bars}
      </div>
      <p class="footnote">So liest du das Diagramm. Die Mittellinie ist der Gesamtmarkt, also der S&amp;P 500. Ein grüner Balken nach rechts heißt, der Sektor ist ${rngText} stärker gestiegen als der Markt, Anleger schichten also eher in diesen Sektor um. Ein roter Balken nach links heißt das Gegenteil, hier wird eher Geld abgezogen. Der Pfeil rechts zeigt, ob sich das gerade verstärkt (↗) oder abschwächt (↘). Die kleinen Etiketten zeigen, was Insider (letzte 60 Tage, ohne geplante Verkäufe und reine Finanzinvestoren) und große Investoren (letztes 13F Quartal) in diesem Sektor tun, verglichen mit ihrem Durchschnitt über alle Sektoren. ▲ heißt, sie kaufen hier mehr als üblich, ▼ heißt, sie verkaufen hier mehr als üblich, = heißt unauffällig. Ein oranger Rand bedeutet, dass sie damit gegen die Richtung des Marktes handeln. Die 13F Daten sind bis zu viereinhalb Monate alt.</p>`;
    const advanced = `<details class="adv"><summary>Mehr Details für Fortgeschrittene</summary>
      <div class="card note-card"><p>${esc(text)}</p></div>
      <div class="card chart-card rrg-card"><svg viewBox="0 0 ${W} ${H}" class="rrg" role="img" aria-label="Relative Rotation Graph der elf Sektoren">${g}</svg>
        <p class="footnote" style="margin:4px 6px 2px">Jeder Punkt ist ein Sektor ETF, der Schweif zeigt die letzten ${r.tail_weeks} Wochen. Sektoren drehen typischerweise im Uhrzeigersinn von „sich erholend“ über „führend“ und „schwächer werdend“ nach „nachlaufend“. Tippe auf einen Sektor, um ihn hervorzuheben.</p></div>
      <div class="card table-card" style="margin-top:10px"><table class="bt rot"><thead><tr><th></th><th>Phase</th><th>vor 4 Wochen</th><th>1 Woche</th><th>1 Monat</th><th>3 Monate</th><th>1 Jahr</th><th>Insider netto</th><th>Investoren netto</th></tr></thead><tbody>
        ${by1m.map((x) => `<tr data-rot="${x.symbol}" class="${S.rotSel === x.symbol ? "sel" : ""}"><th scope="row"><i class="dot" style="background:${x._col || "var(--label-3)"}"></i><b>${esc(x.symbol)}</b> ${esc(x.name)}</th><td><span class="pill ${QCLS[x.quadrant] || "same"}">${esc(x.quadrant || "–")}</span></td><td>${esc(x.quadrant_4w || "–")}</td><td>${relc(x.rel["1w"])}</td><td>${relc(x.rel["1m"])}</td><td>${relc(x.rel["3m"])}</td><td>${relc(x.rel["1y"])}</td><td>${net(x.sector, "Insider")}</td><td>${net(x.sector, "Investoren")}</td></tr>`).join("")}
      </tbody></table></div>
      <p class="footnote">Die Prozentwerte zeigen die Mehr oder Minderrendite jedes SPDR Sektor ETFs gegenüber dem S&amp;P 500 ETF (SPY). Der Graph ist eine Annäherung an den Relative Rotation Graph nach Julius de Kempenaer. Die relative Stärke und ihr Momentum werden über ${r.window_weeks} Wochen normiert, 100 ist neutral. Die Spalten Insider und Investoren zeigen den Nettokaufanteil aus der Branchen Heatmap, so siehst du, ob sie mit dem Markt gehen oder dagegen. Echte Mittelzuflüsse in Dollar sind nicht frei verfügbar, die relative Stärke ist der übliche Ersatz dafür.</p></details>`;
    $("rotBox").innerHTML = simple + advanced;
    segmented($("rotRange"), (v) => { S.rotRange = v; renderRotation(); });
    $("rotBox").querySelectorAll("[data-rot]").forEach((el) => el.addEventListener("click", () => { S.rotSel = S.rotSel === el.dataset.rot ? "" : el.dataset.rot; renderRotation(); }));
  }
  function renderMarketGrid() {
    const kinds = [...new Set(S.markets.markets.map((m) => m.kind))];
    $("mGrid").innerHTML = kinds.map((k) => `<div class="mlist-group"><div class="mlist-head">${esc(k === "Index" ? "Indizes" : k === "Rohstoff" ? "Rohstoffe" : k === "Währung" ? "Währung" : "Kryptowährungen")}</div>
      ${S.markets.markets.filter((m) => m.kind === k).map((m) => `<button type="button" class="mrow" data-market="${esc(m.symbol)}" aria-pressed="${m.symbol === S.mSel}">
        <span class="mrow-name"><b>${esc(m.name)}</b><i>${esc(m.unit === "$" ? "US Dollar" : m.unit)}</i></span>${spark(m)}
        <span class="mrow-px"><b>${fmtPrice(m, m.price)}</b>${chgPill(m.change_1d)}</span></button>`).join("")}</div>`).join("");
  }
  function marketChips() {
    return `<div class="m-chips" id="mChips" role="tablist" aria-label="Markt wählen">${S.markets.markets.map((m) => `<button type="button" role="tab" data-market="${esc(m.symbol)}" data-chip="1" aria-selected="${m.symbol === S.mSel}">${esc(m.name)}</button>`).join("")}</div>`;
  }
  function renderMarketDetail() {
    const m = S.markets.markets.find((x) => x.symbol === S.mSel) || S.markets.markets[0];
    S.mSel = m.symbol;
    const rc = rangeChange(m);
    const keep = $("mChips") ? $("mChips").scrollLeft : 0;
    $("mDetail").innerHTML = `${marketChips()}<div class="md-head"><div><div class="md-name">${esc(m.name)}</div><div class="md-unit">${esc(m.kind)} · ${esc(m.unit)}</div></div>
      <div class="segmented small" id="mRange" role="radiogroup" aria-label="Zeitraum">${RANGES.map(([r]) => `<button type="button" data-v="${r}" aria-pressed="${r === S.mRange}">${r}</button>`).join("")}</div></div>
      <div class="md-price" id="mdPrice">${fmtPrice(m, m.price)}</div>
      <div class="md-change ${cls(rc)}" id="mdChange">${pct(rc)} <span style="color:var(--label-2);font-weight:400">${RANGE_TEXT[S.mRange]}</span></div>
      <div class="md-scrub" id="mdScrub">${m.time ? "Stand " + new Date(m.time).toLocaleString("de-DE", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" }) + " Uhr" : ""}</div>
      <div class="md-chart" id="mdChart"></div>
      <div class="md-stats">
        <div><div class="k">Vortag</div><div class="v">${fmtPrice(m, m.prev_close)}</div></div>
        <div><div class="k">Seit Jahresbeginn</div><div class="v ${cls(m.change_ytd)}">${pct(m.change_ytd)}</div></div>
        <div><div class="k">1 Jahr</div><div class="v ${cls(m.change_1y)}">${pct(m.change_1y)}</div></div>
        <div><div class="k">5 Jahre</div><div class="v ${cls(m.change_5y)}">${pct(m.change_5y)}</div></div>
        <div><div class="k">52W Hoch</div><div class="v">${fmtPrice(m, m.high_52w)}</div></div>
        <div><div class="k">52W Tief</div><div class="v">${fmtPrice(m, m.low_52w)}</div></div></div>`;
    segmented($("mRange"), (v) => { S.mRange = v; renderMarketDetail(); });
    const ch = $("mChips"); ch.scrollLeft = keep;
    const on = ch.querySelector('[aria-selected="true"]');
    if (on) { const a = on.offsetLeft - 16, b = on.offsetLeft + on.offsetWidth - ch.clientWidth + 16; if (ch.scrollLeft > a) ch.scrollLeft = a; else if (ch.scrollLeft < b) ch.scrollLeft = b; }
    drawMarketChart(m);
  }
  function drawMarketChart(m) {
    const box = $("mdChart");
    if (!box) return;
    const s = seriesFor(m, S.mRange);
    if (s.length < 2) { box.innerHTML = `<p class="empty">Für diesen Zeitraum liegen keine Kurse vor.</p>`; return; }
    const W = Math.max(300, box.clientWidth || 640), H = 230, L = 4, R = 58, T = 10, B = 24;
    const vals = s.map((p) => p[1]), lo = Math.min(...vals), hi = Math.max(...vals), pad = (hi - lo) * 0.08 || hi * 0.01;
    const y0 = lo - pad, y1 = hi + pad;
    const sx = (i) => L + (i / (s.length - 1)) * (W - L - R);
    const sy = (v) => T + ((y1 - v) / (y1 - y0)) * (H - T - B);
    const ref = S.mRange === "1T" && m.prev_close ? m.prev_close : vals[0];
    const rc0 = rangeChange(m), col = (rc0 != null ? rc0 >= 0 : vals[vals.length - 1] >= ref) ? "var(--green-dot)" : "var(--red-dot)";
    const line = s.map((p, i) => `${i ? "L" : "M"}${sx(i).toFixed(1)},${sy(p[1]).toFixed(1)}`).join("");
    const area = `${line}L${sx(s.length - 1).toFixed(1)},${H - B}L${sx(0).toFixed(1)},${H - B}Z`;
    let grid = "";
    for (let k = 0; k <= 3; k++) {
      const v = y0 + ((y1 - y0) * k) / 3, y = sy(v).toFixed(1);
      grid += `<line class="grid" x1="${L}" x2="${W - R}" y1="${y}" y2="${y}" stroke-width="1"/><text x="${W - R + 6}" y="${(+y + 4).toFixed(1)}">${v >= 100 ? nf0.format(v) : nf2.format(v)}</text>`;
    }
    const lbl = (d) => (S.mRange === "1T" ? new Date(d).toLocaleTimeString("de-DE", { hour: "2-digit", minute: "2-digit" })
      : new Date(d.length === 10 ? d + "T00:00:00" : d).toLocaleDateString("de-DE", S.mRange === "5J" ? { year: "numeric" } : S.mRange === "1J" ? { month: "short", year: "2-digit" } : { day: "2-digit", month: "2-digit" }));
    for (const f of [0, 0.5, 1]) {
      const i = Math.round(f * (s.length - 1));
      grid += `<text x="${sx(i).toFixed(1)}" y="${H - 6}" text-anchor="${f === 0 ? "start" : f === 1 ? "end" : "middle"}">${lbl(s[i][0])}</text>`;
    }
    const prevLine = S.mRange === "1T" && m.prev_close && m.prev_close >= y0 && m.prev_close <= y1 ? `<line x1="${L}" x2="${W - R}" y1="${sy(m.prev_close).toFixed(1)}" y2="${sy(m.prev_close).toFixed(1)}" stroke="var(--label-3)" stroke-dasharray="3 4"/>` : "";
    box.innerHTML = `<svg viewBox="0 0 ${W} ${H}" style="height:${H}px" role="img" aria-label="Kursverlauf ${esc(m.name)}">
      <defs><linearGradient id="mGrad" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="${col}" stop-opacity=".28"/><stop offset="1" stop-color="${col}" stop-opacity="0"/></linearGradient></defs>
      ${grid}${prevLine}<path d="${area}" fill="url(#mGrad)"/><path d="${line}" fill="none" stroke="${col}" stroke-width="2" stroke-linejoin="round"/>
      <g id="mdCursor" opacity="0"><line id="mdCurLine" y1="${T}" y2="${H - B}" stroke="var(--label-2)" stroke-width="1"/><circle id="mdCurDot" r="5" fill="${col}" stroke="var(--card)" stroke-width="2"/></g></svg>`;
    const svg = box.querySelector("svg"), cur = $("mdCursor");
    const base = { price: $("mdPrice").innerHTML, change: $("mdChange").innerHTML, cls: $("mdChange").className, scrub: $("mdScrub").textContent };
    const show = (clientX) => { // 1:1 tracking while scrubbing, like the Stocks app
      const r = svg.getBoundingClientRect();
      const x = ((clientX - r.left) / r.width) * W;
      const i = Math.max(0, Math.min(s.length - 1, Math.round(((x - L) / (W - L - R)) * (s.length - 1))));
      cur.setAttribute("opacity", "1");
      $("mdCurLine").setAttribute("x1", sx(i)); $("mdCurLine").setAttribute("x2", sx(i));
      $("mdCurDot").setAttribute("cx", sx(i)); $("mdCurDot").setAttribute("cy", sy(s[i][1]));
      $("mdPrice").textContent = fmtPrice(m, s[i][1]);
      const ch = s[i][1] / ref - 1;
      $("mdChange").className = "md-change " + cls(ch);
      $("mdChange").textContent = pct(ch) + (S.mRange === "1T" ? " zum Vortag" : " seit Beginn des Zeitraums");
      const d = s[i][0];
      $("mdScrub").textContent = S.mRange === "1T" ? new Date(d).toLocaleTimeString("de-DE", { hour: "2-digit", minute: "2-digit" }) + " Uhr" : fmtDate(d.slice(0, 10));
    };
    const hide = () => { cur.setAttribute("opacity", "0"); $("mdPrice").innerHTML = base.price; $("mdChange").innerHTML = base.change; $("mdChange").className = base.cls; $("mdScrub").textContent = base.scrub; };
    let active = false, start = null, hold = 0;
    const begin = (e) => { active = true; clearTimeout(hold); try { box.setPointerCapture(e.pointerId); } catch (_) { /* ignore */ } show(e.clientX); };
    box.onpointerdown = (e) => {
      if (e.pointerType === "mouse") return begin(e);
      start = { x: e.clientX, y: e.clientY }; // touch: wait for intent, a sideways move or a short hold
      hold = setTimeout(() => begin(e), 220);
    };
    box.onpointermove = (e) => {
      if (active || e.pointerType === "mouse") return show(e.clientX);
      if (!start) return;
      const dx = Math.abs(e.clientX - start.x), dy = Math.abs(e.clientY - start.y);
      if (dy > 8 && dy > dx) { clearTimeout(hold); start = null; } else if (dx > 8) begin(e);
    };
    box.onpointerup = box.onpointercancel = () => { active = false; start = null; clearTimeout(hold); hide(); };
    box.onpointerleave = () => { if (!active) hide(); };
  }
  addEventListener("resize", debounce(() => { if (S.view === "maerkte" && S.markets) drawMarketChart(S.markets.markets.find((x) => x.symbol === S.mSel)); }, 120));


  // ================================================================ EMPFEHLUNGEN
  const RATING_CLS = { "Starkes Kaufsignal": "add", Kaufsignal: "new", Beobachten: "same", Vorsicht: "out", "Unter 200 Tage Linie": "same" };
  const COMP = [["insider", "Insider", 40], ["inst", "Investoren", 30], ["congress", "Kongress", 20], ["tech", "Technik", 12], ["news", "Nachrichten", 6]];
  const FLAG = { buy: ["Kauf", "add"], sell: ["Verkauf", "out"], neutral: ["Neutral", "same"] };
  function pnfChart(p) {
    if (!p || !p.columns || !p.columns.length) return `<p class="empty">Zu wenige Kursbewegungen für ein Point and Figure Diagramm.</p>`;
    const cols = p.columns, lo = Math.min(...cols.map((c) => c.lo)), hi = Math.max(...cols.map((c) => c.hi));
    const rows = hi - lo + 1, cell = 14, W = cols.length * cell + 52, H = Math.min(rows, 60) * cell + 8;
    const scale = Math.min(1, 60 / rows);
    const ch = cell * scale;
    let g = "";
    cols.forEach((c, i) => {
      for (let b = c.lo; b <= c.hi; b++) {
        const x = i * cell + cell / 2 + 4, y = (hi - b) * ch + ch / 2 + 4, r = Math.max(2.5, ch * 0.36);
        g += c.d === "X"
          ? `<path d="M${x - r},${y - r}L${x + r},${y + r}M${x + r},${y - r}L${x - r},${y + r}" stroke="var(--green-dot)" stroke-width="1.6"/>`
          : `<circle cx="${x}" cy="${y}" r="${r}" fill="none" stroke="var(--red-dot)" stroke-width="1.6"/>`;
      }
    });
    const price = (b) => Math.exp(b * Math.log(1 + p.box_pct));
    const lab = (b, y) => `<text x="${cols.length * cell + 10}" y="${y}">${nf2.format(price(b))}</text>`;
    g += lab(hi, 14) + lab(lo, rows * ch + 2);
    return `<svg viewBox="0 0 ${W} ${rows * ch + 8}" class="pnf" role="img" aria-label="Point and Figure Diagramm">${g}</svg>
      <p class="footnote" style="margin:6px 4px 0">Kästchengröße ${nf0.format(p.box_pct * 100)} %, Umkehr nach ${p.reversal} Kästchen. X steht für steigende, O für fallende Kurse. Letztes Signal: ${p.signal === "buy" ? "Kauf (Double Top Breakout)" : p.signal === "sell" ? "Verkauf (Double Bottom Breakdown)" : "keins"}${p.signal_age != null ? `, vor ${p.signal_age} Handelstagen` : ""}.</p>`;
  }
  function sigSpark(p) {
    const s = p.spark || [];
    if (s.length < 2) return "";
    const W = 90, H = 30, lo = Math.min(...s), hi = Math.max(...s), span = hi - lo || 1;
    const pts = s.map((v, i) => `${((i / (s.length - 1)) * W).toFixed(1)},${(H - 2 - ((v - lo) / span) * (H - 4)).toFixed(1)}`).join(" ");
    const col = s[s.length - 1] >= s[0] ? "var(--green-dot)" : "var(--red-dot)";
    return `<svg class="sig-spark" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" aria-hidden="true"><polyline points="${pts}" fill="none" stroke="${col}" stroke-width="1.6" vector-effect="non-scaling-stroke"/></svg>`;
  }
  const APPS_BANKS = "ING, comdirect, Consorsbank";
  function appList(tk) {
    const a = (S.apps || {})[tk];
    if (!a) return null;
    const out = [];
    if (a.tr) out.push({ n: "Trade Republic wahrscheinlich", s: "Trade Republic" });
    if (a.scalable) out.push({ n: "Scalable Capital", s: "Scalable" });
    if (a.smart) out.push({ n: "Smartbroker+", s: "Smartbroker+" });
    if (a.zero) out.push({ n: "finanzen.net zero", s: "finanzen.net zero" });
    out.push({ n: a.banks === "de" ? APPS_BANKS : a.banks === "abroad" ? APPS_BANKS + " über die Heimatbörse" : APPS_BANKS + " über die US Börse", s: "Banken", bank: a.banks });
    return { list: out, trMissing: a.tr == null && S.appsChecked, trNo: a.tr === false };
  }
  function appChips(tk) {
    const r = appList(tk);
    if (!r) return `<span class="app-none">Keine Angaben zu Apps gefunden.</span>`;
    return `<div class="app-chips">${r.list.map((x) => `<span class="app-chip${x.sure ? " sure" : ""}${x.bank && x.bank !== "de" ? " far" : ""}">${x.sure ? "✓ " : ""}${esc(x.n)}</span>`).join("")}${r.trMissing ? `<span class="app-chip miss">Trade Republic nicht gefunden</span>` : ""}${r.trNo ? `<span class="app-chip no">Nicht bei Trade Republic</span>` : ""}</div>`;
  }
  const appNote = `Keine dieser Angaben ist direkt in den Apps geprüft. Trade Republic handelt nur über die LS Exchange. Taucht die Aktie in deren Handelsdaten auf, ist sie dort wahrscheinlich handelbar, die LS Exchange führt aber mehr Aktien als die App. Fehlt eine Aktie nachweislich, steht das ausdrücklich da. Die übrigen Apps sind aus den deutschen Börsenplätzen abgeleitet. Scalable Capital nutzt Xetra, gettex und die Börse Hannover, finanzen.net zero nur gettex, Smartbroker+ alle deutschen Börsen. Vor dem Kauf lohnt ein kurzer Blick in die Suche der App.`;
  const companyLine = (tk) => {
    const c = (S.company || {})[tk];
    if (!c) return "";
    const d = c.description && (c.description.short || c.description.text);
    const r = appList(tk);
    const apps = r ? r.list.filter((x) => !x.bank) : [];
    const v = apps.length ? apps.slice(0, 3).map((x) => x.s).join(", ") + (apps.length > 3 ? " u. a." : "") : "";
    return `<span class="meta co-line">${d ? esc(d.length > 90 ? d.slice(0, 88) + "…" : d) : ""}${d && v ? " · " : ""}${v ? `<span class="co-apps">${esc(v)}</span>` : ""}</span>`;
  };
  function companyCard(tk, name) {
    const c = (S.company || {})[tk] || {};
    const d = c.description;
    const copyBtn = (label, val) => `<button type="button" class="copy-btn" data-copy="${esc(val)}">${label}</button>`;
    return `<h3 class="section-head">Über das Unternehmen</h3><div class="card prose co-card">
      ${d && d.text ? `<p>${esc(d.text)}</p><p class="co-src">${esc(d.source || "")}</p>` : `<p>Keine Beschreibung gefunden.</p>`}
      <div class="co-grid">
        <div class="co-apps-row"><div class="k">Handelbar in diesen Apps</div><div class="v">${appChips(tk)}</div><p class="co-src">${esc(appNote)}</p></div>
        ${c.isin ? `<div><div class="k">ISIN</div><div class="v mono">${esc(c.isin)}</div></div>` : ""}
        ${c.de_ticker ? `<div><div class="k">Kürzel in Deutschland</div><div class="v mono">${esc(c.de_ticker)}</div></div>` : ""}
        <div><div class="k">Kürzel in den USA</div><div class="v mono">${esc(tk)}</div></div>
      </div>
      <div class="copy-row">${copyBtn("Namen kopieren", name)}${c.isin ? copyBtn("ISIN kopieren", c.isin) : ""}${copyBtn("Kürzel kopieren", c.de_ticker || tk)}</div></div>`;
  }
  document.addEventListener("click", (e) => {
    const b = e.target.closest("[data-copy]");
    if (!b) return;
    e.stopPropagation();
    const text = b.dataset.copy, old = b.textContent;
    const done = () => { b.textContent = "Kopiert"; b.classList.add("ok"); setTimeout(() => { b.textContent = old; b.classList.remove("ok"); }, 1400); };
    const fallback = () => { const t = document.createElement("textarea"); t.value = text; t.style.position = "fixed"; t.style.opacity = "0"; document.body.appendChild(t); t.select(); try { document.execCommand("copy"); done(); } catch (_) { b.textContent = text; } t.remove(); };
    if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(text).then(done, fallback); else fallback();
  }, true);
  function paperPill(tk) {
    const g = (S.pmGrades || {})[tk];
    if (!g) return "";
    return g.fit ? ` <span class="pill add">Paper Modell ✓${g.momentum ? " Momentum" : ""}${g.technical ? " Technik" : ""}${g.big ? " Groß" : ""}</span>` : ` <span class="pill same">Paper ✗ ${esc(g.grade)}</span>`;
  }
  function paperEv(g) {
    const e = g.size_ev;
    return e ? `Insiderkäufe in Firmen dieser Größe (${esc(g.size_group)}) lagen in der Ereignisstudie seit 2015 nach 3 Monaten im Mittel ${pct(e.excess)} über dem S&amp;P 500, der Median lag bei ${pct(e.median)} und ${nf0.format(e.beat * 100)} % der Fälle schlugen den Index.` : "";
  }
  function paperSummary(buys) {
    const G = S.pmGrades || {};
    const gs = buys.map((b) => G[b.ticker]).filter(Boolean);
    if (!gs.length) return "";
    const fit = buys.filter((b) => G[b.ticker] && G[b.ticker].fit), no = buys.filter((b) => G[b.ticker] && !G[b.ticker].fit);
    const by = {};
    no.forEach((b) => { (by[G[b.ticker].grade] = by[G[b.ticker].grade] || []).push(b.ticker); });
    return `<div class="card note-card"><p><b>Neu bewertet mit dem Paper Modell.</b> ${fit.length} von ${gs.length} Kandidaten erfüllen dessen Regeln, also einen eigenen Insiderkauf ab 100 Tsd. $ in den letzten 3 Monaten bei einem Börsenwert zwischen 100 Mio. und 2 Mrd. $${fit.length ? ` (${fit.map((b) => esc(b.ticker)).join(", ")})` : ""}. ${(() => { const m = fit.filter((b) => G[b.ticker].momentum); return m.length ? `Am stärksten sind ${m.map((b) => esc(b.ticker)).join(", ")}, weil dort zusätzlich der Kurs im Monat vor der Meldung um mehr als 10 % stieg. Solche Käufe liefen im Test deutlich besser. ` : "Bei keinem stieg der Kurs im Monat vor der Meldung um mehr als 10 %, was im Test das stärkste zusätzliche Merkmal war. "; })()}${Object.entries(by).map(([k, v]) => `${esc(k)} für das Modell sind ${v.map(esc).join(", ")}.`).join(" ")} Bei großen Werten fanden weder die Literatur noch der eigene Test einen Vorteil durch Insiderkäufe, das Punktesystem bewertet sie trotzdem hoch.</p></div>`;
  }
  function sigRow(p, i) {
    const comps = COMP.filter(([k]) => p.components[k]).map(([k, n]) => `${n} ${p.components[k] > 0 ? "+" : "−"}${nf0.format(Math.abs(p.components[k]))}`).join(" · ");
    const w = Math.max(4, Math.min(100, (Math.abs(p.score) / 60) * 100));
    return `<li${p.contra ? ' class="contra-li"' : ""}><button type="button" class="row sig-row" data-signal="${esc(p.ticker)}">
      <span class="rank">${i + 1}</span>
      <span class="avatar co" aria-hidden="true">${esc(p.ticker.slice(0, 4))}</span>
      <span class="stack"><span class="name">${esc(p.name)} <span class="pill ${RATING_CLS[p.rating] || "same"}">${esc(p.rating)}</span>${p.short && p.short.dtc >= 8 ? ' <span class="pill cut">Short</span>' : ""}${p.contra ? ' <span class="pill contra">Gegen den Markt</span>' : ""}${paperPill(p.ticker)}</span>
        <span class="meta">${esc(comps)}</span>
        ${companyLine(p.ticker)}
        <span class="meta sig-reason">${esc(p.reasons[0] || "")}</span></span>
      <span class="ret"><span class="pct">${nf0.format(p.score)} <small>Pkt.</small></span><span class="sig-bar"><i class="${p.score < 0 ? "neg" : ""}" style="width:${w}%"></i></span>${sigSpark(p)}</span>
      ${chevron}</button></li>`;
  }
  function renderHeat(sec) {
    if (!sec || !Object.keys(sec.heat || {}).length) { $("heatBox").innerHTML = `<p class="empty">Die Branchenauswertung wird beim nächsten Lauf erstellt.</p>`; return; }
    const groups = ["Kongress", "Insider", "Investoren"];
    const cell = (v) => {
      if (!v || v.buy + v.sell === 0) return `<td class="hm-empty">–</td>`;
      const net = (v.buy - v.sell) / (v.buy + v.sell);
      const vol = v.buy + v.sell;
      const strength = Math.min(1, 0.25 + Math.log10(Math.max(vol, 1e4) / 1e4) / 6);
      const col = net >= 0 ? "var(--green-dot)" : "var(--red-dot)";
      const alpha = Math.round(Math.abs(net) * strength * 100);
      return `<td style="background:color-mix(in srgb, ${col} ${alpha}%, transparent)" title="${v.n_buy} Käufe, ${v.n_sell} Verkäufe"><b>${net >= 0 ? "+" : "−"}${nf0.format(Math.abs(net) * 100)} %</b><span>${money(vol)}</span></td>`;
    };
    const rows = Object.entries(sec.heat).slice(0, 16);
    $("heatBox").innerHTML = `<div class="card table-card"><table class="heat"><thead><tr><th></th>${groups.map((g) => `<th>${g}</th>`).join("")}</tr></thead>
      <tbody>${rows.map(([name, v]) => `<tr><th scope="row">${esc(name)}</th>${groups.map((g) => cell(v[g])).join("")}</tr>`).join("")}</tbody></table></div>
      <p class="footnote">Netto Kaufanteil je Branche, also Käufe minus Verkäufe geteilt durch das gesamte Volumen. Grün heißt, es wird überwiegend gekauft, rot heißt, es wird überwiegend verkauft. Je kräftiger die Farbe, desto eindeutiger und größer das Volumen. Kongress zählt Meldungen der letzten 90 Tage nach Mitte der Betragsspanne, Insider die Käufe und ungeplanten Verkäufe der letzten 60 Tage, Investoren die Veränderungen im letzten 13F Quartal ohne JPMorgan und Renaissance.</p>`;
  }

  function renderAiBio(d) {
    S.ovBio = d; queueOverview();
    const box = $("aiBioBox");
    if (!box) return;
    if (!d || !(d.companies || []).length) { box.innerHTML = `<p class="empty">Die Auswertung wird beim nächsten Lauf erstellt.</p>`; return; }
    const PARTS = [["ki", "KI Plattform", 15], ["daten", "Eigene Daten", 15], ["partner", "Partner", 15], ["reife", "Pipeline", 15], ["reichweite", "Reichweite", 15], ["barwert", "Barmittel", 10], ["signale", "Signale", 15]];
    const tierCls = { stark: "buy", solide: "aib-ok", spekulativ: "aib-spec", "sehr spekulativ": "sell" };
    const lp = (x, cur) => (x == null ? "–" : cur && cur !== "USD" ? nf2.format(x) + " " + (cur === "EUR" ? "€" : cur) : price(x));
    const bar = (c) => `<div class="aib-bar" aria-hidden="true">${PARTS.map(([k, , m]) => `<i class="aib-${k}" style="flex-basis:${(c.parts[k] / 100) * 100}%" title="${k}"></i>`).join("")}</div>`;
    const cp = (label, val) => `<button type="button" class="copy-btn" data-copy="${esc(val)}">${label}</button>`;
    const where = (c) => {
      const de = ((c.venues_de || [])[0] || {}).ticker;
      return `${appChips(c.ticker)}${c.isin ? `<p class="aib-isin">Suche in der App am besten mit der ISIN <b class="mono">${esc(c.isin)}</b></p>` : ""}
        <div class="copy-row">${cp("Namen kopieren", c.name)}${c.isin ? cp("ISIN kopieren", c.isin) : ""}${cp("Kürzel kopieren", de || c.ticker)}</div>`;
    };
    const fin = (c) => {
      if (c.cash == null) return `<p>${esc(c.cash_note || "Für diese Firma liegen keine Bilanzdaten bei der SEC vor.")}</p>`;
      const burn = c.ocf == null ? "unbekannt" : c.ocf >= 0 ? `positiv mit ${money(c.ocf)} in zwölf Monaten` : `${money(-c.ocf)} in zwölf Monaten`;
      return `<p>Barmittel und Wertpapiere ${money(c.cash)} zum ${fmtDate(c.cash_asof)}. Geldverbrauch aus dem Geschäft ${burn}.${c.runway != null ? ` Das Geld reicht rechnerisch etwa ${nf1.format(c.runway)} Jahre.` : ""}${c.cap ? ` Börsenwert ${money(c.cap)}, die Barmittel entsprechen ${nf0.format((c.cash_ratio || 0) * 100)} % davon.` : ""}</p>`;
    };
    const sig = (c) => {
      const x = c.signals || {}, out = [];
      if (x.above_200) out.push("Kurs über der 200 Tage Linie");
      if (x.pnf_buy) out.push("Point and Figure Kaufsignal");
      (x.insider || []).forEach((t) => out.push(`Insiderkauf ${esc(t.name || "")} über ${money(t.value)} am ${fmtDate(t.filed)}`));
      return out.length ? out.join(", ") : (c.history_days < 200 ? "Zu kurze Kurshistorie für die technischen Signale." : "Derzeit kein Signal.");
    };
    const row = (c, i) => `<li class="aib-item"><details><summary>
        <span class="aib-rank">${i + 1}</span>
        <div class="aib-main"><div class="top"><span class="tk">${esc(c.ticker)}</span><span class="asset">${esc(c.name)}</span></div>
          ${bar(c)}
          <div class="sub">${esc(c.group)} · ${esc(c.country)} · ${lp(c.price, c.currency)}${c.r1y != null ? ` · 1 Jahr ${pct(c.r1y)}` : ""}</div></div>
        <div class="aib-score"><b>${c.score}</b><span class="pill ${tierCls[c.tier] || "swap"}">${esc(c.tier)}</span></div>
      </summary>
      <div class="aib-body">
        <table class="aib-pts"><tbody>${PARTS.map(([k, n, m]) => `<tr><td>${n}</td><td><span class="aib-mini"><i class="aib-${k}" style="width:${(c.parts[k] / m) * 100}%"></i></span></td><td>${c.parts[k]} von ${m}</td></tr>`).join("")}</tbody></table>
        <h4>Was die Firma macht</h4><p>${esc(c.what)}</p>
        <h4>KI und Daten</h4><p>${esc(c.ai)}</p>
        <h4>Partner</h4><p>${esc(c.partners)}</p>
        <h4>Pipeline</h4><p>${esc(c.pipeline)}</p>
        <h4>Finanzen</h4>${fin(c)}
        <h4>Signale</h4><p>${sig(c)}</p>
        <h4>Risiko</h4><p>${esc(c.risk)}</p>
        <h4>In welchen Apps</h4>${where(c)}
        ${(c.sources || []).length ? `<p class="aib-src">Quellen ${c.sources.map(([t, u]) => `<a href="${esc(u)}" target="_blank" rel="noopener">${esc(t)}</a>`).join(", ")}</p>` : ""}
      </div></details></li>`;
    const cs = d.companies;
    const top = cs.filter((c) => c.tier === "stark" || c.tier === "solide").length;
    box.innerHTML = `<div class="card note-card"><p>Diese Liste sammelt kleinere börsennotierte Firmen, die Biotechnologie mit künstlicher Intelligenz verbinden und eigene große Datenbestände aufbauen. Sie könnten profitieren, wenn Pharmakonzerne und KI Labore weiter viel Geld für gute biologische Daten zahlen. Die Punkte zeigen, wie gut eine Firma dafür aufgestellt ist. Sie sind keine Kursprognose. ${top} von ${cs.length} Firmen erreichen mindestens die Stufe solide.</p></div>
      <div class="aib-legend">${PARTS.map(([k, n, m]) => `<span><i class="aib-${k}"></i>${n} ${m}</span>`).join("")}</div>
      <ol class="list aib-list card">${cs.map(row).join("")}</ol>
      <h3 class="section-head">So entstehen die Punkte</h3>
      <div class="card note-card"><p>Höchstens 100 Punkte. 60 Punkte stammen aus der Recherche und werden von Hand vergeben, je bis zu 15 für die Stärke der KI Plattform, für eigene und schwer kopierbare Daten, für zahlende Pharmapartner und für die Reife der Wirkstoffe. 25 Punkte kommen täglich aus den Pflichtmeldungen bei der SEC. Eine Reichweite der Barmittel ab drei Jahren bringt 15 Punkte, zwei bis drei Jahre 12, ein bis zwei Jahre 7 und weniger als ein Jahr 2. Bis zu 10 Punkte gibt es, wenn Barmittel einen großen Teil des Börsenwerts decken. Die letzten 15 Punkte sind Signale, je 5 für einen Kurs über der 200 Tage Linie, ein Point and Figure Kaufsignal und einen Insiderkauf ab 100.000 $ in den letzten 95 Tagen. Ab 70 Punkten gilt eine Firma als stark, ab 55 als solide, ab 40 als spekulativ und darunter als sehr spekulativ.</p></div>
      <h3 class="section-head">Warum diese Auswahl</h3>
      <div class="card note-card aib-why">
        <p><b>Daten sind der Engpass.</b> Gute KI Modelle für die Wirkstoffsuche brauchen große Mengen sauberer Labordaten, die es öffentlich kaum gibt. Pharmakonzerne schlossen allein im ersten Halbjahr 2026 rund 40 Plattformverträge mit KI Biotechs und zahlten dabei im Median etwa 62 Mio. $ im Voraus. Auch KI Labore wie Anthropic bemühen sich inzwischen um Biotechdaten. Wer große eigene Datensätze erzeugt, hat deshalb ein Gut, das sich lizenzieren lässt.</p>
        <p><b>KI hilft bisher vor allem früh.</b> Laut der Auswertung von Jayatunga und Kollegen aus dem Jahr 2024 bestanden 80 bis 90 % der KI entdeckten Wirkstoffe die Phase 1, deutlich mehr als der historische Schnitt. In Phase 2 lag die Quote mit etwa 40 % aber nur auf dem üblichen Niveau. Die Technik macht die Suche schneller, garantiert aber keine Wirksamkeit.</p>
        <p><b>Geld entscheidet über das Überleben.</b> Bei kleinen Biotechs bewegen Barmittel und Reichweite den Kurs stärker als die Wissenschaft. Firmen mit höchstens sechs Monaten Reichweite fielen nach einer Kapitalerhöhung im Median um 24 %. Von den Firmen, die unter ihrem Barwert notierten, erholten sich nur etwa 30 %. Deshalb fließen Reichweite und Barmittel mit 25 Punkten ein.</p>
        <p><b>Eigener Test.</b> Insiderkäufe in Biotechfirmen liefen auf dieser Seite seit 2015 mit durchschnittlich +2,5 % gegenüber +1,7 % bei anderen Branchen kaum besser, der Unterschied ist statistisch nicht gesichert. Extreme Ausreißer waren aber doppelt so häufig, 11 % der Fälle stiegen um mehr als 50 % und 15 % fielen um mehr als 30 %.</p>
        <p><b>Vorsicht vor der Blase.</b> Viele KI Biotechs sind seit ihren Höchstständen um 70 bis 90 % gefallen, obwohl die Technik besser wurde. Wer hier investiert, sollte die Firmen breit streuen, nur einen kleinen Teil des Vermögens einsetzen und mit Totalverlusten einzelner Werte rechnen.</p>
        <p class="aib-src">Quellen <a href="https://bcg.com/publication/2024/how-successful-are-ai-discovered-drugs-in-clinical-trials-a-first-analysis-and-emerging-lessons" target="_blank" rel="noopener">Jayatunga und andere bei BCG</a>, <a href="https://kirschbaumdevelopment.com/signal/life-sciences-pharma-ai-q2-2026" target="_blank" rel="noopener">Pharma und KI im zweiten Quartal 2026</a>, <a href="https://intuitionlabs.ai/articles/pharma-ai-data-licensing-deal-structures" target="_blank" rel="noopener">Datenlizenzen in der Pharmabranche</a>, <a href="https://finance.yahoo.com/technology/ai/articles/anthropic-wants-biotech-data-industry-193756814.html" target="_blank" rel="noopener">Anthropic und Biotechdaten</a>, <a href="https://medicinetomarket.com/biotechs-trading-below-enterprise-value-zombies-comebacks-and-caution-ahead/" target="_blank" rel="noopener">Biotechs unter Barwert</a>, <a href="https://bioradar.io/biotech-stocks-to-avoid/" target="_blank" rel="noopener">Bioradar zu Kapitalerhöhungen</a></p>
      </div>
      ${(d.excluded || []).length ? `<h3 class="section-head">Bewusst nicht aufgenommen</h3><div class="card note-card">${d.excluded.map((x) => `<p><b>${esc(x.name)}</b> ${esc(x.why)}</p>`).join("")}</div>` : ""}
      <p class="footnote">Recherche Stand ${fmtDate(d.stand)}, Kurse und Finanzdaten vom ${fmtDate(d.updated)}. ${esc(appNote)} Keine Anlageberatung.</p>`;
  }
  function renderTrm(d) {
    S.ovTrm = d; queueOverview();
    const box = $("trmBox");
    if (!box) return;
    if (!d || !d.nav) { box.innerHTML = `<p class="empty">Das Depot startet beim nächsten täglichen Lauf.</p>`; return; }
    const nav = d.nav[d.nav.length - 1][1] - 1, b = d.bench || {};
    const done = d.closed || [], open = d.positions || [];
    const hit = done.length ? done.filter((x) => x.ret > 0).length / done.length : null;
    const row = (x, closed) => `<li class="trow"><div class="top"><span class="tk">${esc(x.ticker)}</span>${x.start_stock ? `<span class="pill same">Startbestand</span>` : ""}<span class="asset">${esc(x.name)}</span></div>
      <div class="right"><div class="tret ${cls(x.ret)}">${pct(x.ret || 0)}</div><div class="amt">${closed ? `verkauft ${fmtDate(x.exit)}` : `noch ${nf0.format(x.days_left ?? 0)} Tage`}</div></div>
      <div class="sub">gekauft ${fmtDate(x.entry)} zu ${price(x.entry_price)}${x.mom != null ? ` · Kurs im Monat vor der Meldung ${pct(x.mom)}` : ""}</div></li>`;
    box.innerHTML = `<p class="footnote" style="margin-top:0">Seit ${fmtDate(d.start)} läuft dieses Depot ohne echtes Geld mit festen Regeln mit. Gekauft werden nur Signale des Paper Modells mit Momentum, also Insiderkäufe ab 100 Tsd. $ in Firmen mit 100 Mio. bis 2 Mrd. $ Börsenwert, nach denen der Kurs im Monat vor der Meldung um mehr als 10 % gestiegen war, und nur, wenn die Aktie über Trade Republic handelbar ist. Kauf zum Schlusskurs am Tag nach der Meldung, Verkauf nach 3 Monaten, gleiche Gewichte und 0,25 % Kosten je Kauf und Verkauf. Signale, die beim Start schon liefen, wurden zum letzten Schlusskurs übernommen.</p>
      <div class="metrics">
        <div class="metric"><div class="k">Depot</div><div class="v ${cls(nav)}">${pct(nav)}</div><div class="s">seit ${fmtDate(d.start)}</div></div>
        <div class="metric"><div class="k">Russell 2000</div><div class="v ${cls((b.IWM || {}).ret)}">${pct((b.IWM || {}).ret || 0)}</div><div class="s">gleicher Zeitraum</div></div>
        <div class="metric"><div class="k">S&amp;P 500</div><div class="v ${cls((b.SPY || {}).ret)}">${pct((b.SPY || {}).ret || 0)}</div><div class="s">gleicher Zeitraum</div></div>
        <div class="metric"><div class="k">Positionen</div><div class="v">${open.length}</div><div class="s">${done.length} verkauft${hit != null ? `, ${nf0.format(hit * 100)} % im Plus` : ""}</div></div></div>
      <h3 class="section-head">Offene Positionen</h3>
      <ol class="list trades">${open.length ? open.map((x) => row(x, false)).join("") : `<li class="empty">Derzeit keine offene Position.</li>`}</ol>
      ${done.length ? `<h3 class="section-head">Verkauft</h3><ol class="list trades">${done.slice().reverse().map((x) => row(x, true)).join("")}</ol>` : ""}
      ${(d.skipped || []).length ? `<p class="footnote">Nicht bei Trade Republic handelbar und deshalb ausgelassen sind derzeit ${d.skipped.map((x) => esc(x.ticker)).join(", ")}. Als handelbar gilt eine Aktie, wenn sie seit dem Start an der LS Exchange gehandelt wurde, über die Trade Republic handelt. Die LS Exchange führt aber mehr Aktien als die App. Aktien, die in der App nachweislich fehlen, werden deshalb von Hand ausgeschlossen. UPBD wurde am 18.12.2026 so nachträglich aus dem Depot genommen und der Verlauf ohne UPBD neu berechnet.</p>` : ""}
      <p class="footnote">Nach wenigen Wochen sagt das Ergebnis noch nichts aus. Im Backtest hielt diese Regel im Schnitt nur etwa 5 Aktien gleichzeitig, einzelne Kursbewegungen entscheiden also viel. Stand ${fmtDate((d.updated || "").slice(0, 10))}.</p>`;
  }
  function renderPaperModel(d) {
    S.ovPm = d; queueOverview();
    const box = $("pmBox");
    if (!box) return;
    S.pmGrades = (d && d.grades) || {};
    if (!d || !d.variants) { box.innerHTML = `<p class="empty">Das Paper Modell wird gerade berechnet.</p>`; return; }
    const A = d.variants[0], g = A.periods.gesamt;
    // chart: model against S&P 500 and Russell 2000, log scale
    const series = [[A.curve, "var(--blue)", A.name], [d.bench_curve.SPY, "var(--label-2)", "S&P 500"], [d.bench_curve.IWM, "var(--red-dot)", "Russell 2000"]];
    const W = 600, Hh = 220, L = 6, R = 6, T = 10, B = 22;
    const all = series.flatMap((x) => x[0].map((p) => Math.log(p[1])));
    const lo = Math.min(...all), hi = Math.max(...all), n = A.curve.length;
    const sx = (i, len) => L + (W - L - R) * i / (len - 1), sy = (v) => T + (Hh - T - B) * (1 - (Math.log(v) - lo) / (hi - lo));
    const path = (c) => c.map((p, i) => `${i ? "L" : "M"}${sx(i, c.length).toFixed(1)},${sy(p[1]).toFixed(1)}`).join("");
    const yrs = [...new Set(A.curve.map((p) => p[0].slice(0, 4)))].filter((y, i) => i % 2 === 0);
    let grid = yrs.map((y) => { const i = A.curve.findIndex((p) => p[0].slice(0, 4) === y); return `<line x1="${sx(i, n)}" x2="${sx(i, n)}" y1="${T}" y2="${Hh - B}" stroke="var(--sep)"/><text x="${sx(i, n) + 3}" y="${Hh - 6}" font-size="11" fill="var(--label-2)">${y}</text>`; }).join("");
    const chart = `<svg viewBox="0 0 ${W} ${Hh}" class="pm-chart" role="img" aria-label="Wertentwicklung Paper Modell gegenüber S&amp;P 500 und Russell 2000">${grid}${series.map(([c, col]) => `<path d="${path(c)}" fill="none" stroke="${col}" stroke-width="2" vector-effect="non-scaling-stroke"/>`).join("")}</svg>
      <div class="pm-legend">${series.map(([c, col, name]) => `<span><i style="background:${col}"></i>${esc(name)} ${pct(c[c.length - 1][1] - 1)}</span>`).join("")}</div>`;
    const P = ["2015 bis 2018", "2019 bis 2021", "2022 bis 2024", "seit 2025"];
    // Harvey, Liu & Zhu 2016: t of at least 3; McLean & Pontiff 2016: about a third of the edge goes after publication
    const evid = (x) => { const t = x.periods.gesamt.IWM.t || 0; return x.key === "C" ? `<span class="pill same">Gegenprobe</span>` : t >= 3 ? `<span class="pill add">robust</span>${x.key === "E" || x.key === "F" ? ` <span class="pill swap">nachträglich</span>` : ""}` : t >= 2 ? `<span class="pill same">schwach belegt</span>` : `<span class="pill out">nicht belegt</span>`; };
    const cautious = (x) => { const g = x.periods.gesamt, b = g.IWM.cagr; return b + (g.cagr - b) * (x.key === "E" || x.key === "F" ? 0.5 : 2 / 3); };
    const prow = (x) => `<tr${x.key === "A" ? ' class="bt-sel"' : ""}><th scope="row">${esc(x.name)}<span class="bt-sub">${nf0.format(x.trades)} Käufe · Ø ${nf0.format(x.avg_open)} Positionen</span></th>
      <td class="${cls(x.periods.gesamt.cagr - x.periods.gesamt.IWM.cagr)}">${pct(x.periods.gesamt.cagr)}<span class="bt-sub">t ${nf1.format(x.periods.gesamt.IWM.t)} gg. Russell</span></td>
      <td>${evid(x)}<span class="bt-sub">vorsichtig ${pct(cautious(x))}</span></td>
      ${P.map((p) => { const y = x.periods[p]; return y ? `<td class="${cls(y.cagr - y.IWM.cagr)}">${pct(y.cagr)}<span class="bt-sub">Russell ${pct(y.IWM.cagr)}</span></td>` : "<td>–</td>"; }).join("")}<td class="down">${pct(x.periods.gesamt.max_dd)}</td></tr>`;
    const live = (d.live || []);
    const lrow = (x) => `<li class="trow"><div class="top"><span class="tk">${esc(x.ticker)}</span>${x.strict ? `<span class="pill add">streng</span>` : ""}${x.momentum ? `<span class="pill contra">Momentum</span>` : ""}${x.technical ? `<span class="pill new">Technik</span>` : ""}${x.big ? `<span class="pill add">Groß</span>` : ""}<span class="asset">${esc(x.name)}</span></div>
      <div class="right">${x.ret != null ? `<div class="tret ${cls(x.ret)}">${pct(x.ret)}</div>` : `<div class="tret">neu</div>`}<div class="amt">${x.entry ? `noch ${x.days_left} Tage` : "Kauf folgt"}</div></div>
      <div class="sub">${x.people} Insider für ${money(x.value)}${x.ceo ? " inkl. CEO oder CFO" : ""} · gemeldet ${fmtDate(x.filed)} · Wert ${money(x.cap)}</div></li>`;
    box.innerHTML = `<div class="card note-card"><p><b>Ein neues Modell, das nur auf Aussagen aus Studien beruht.</b> Es kauft jeden Insiderkauf ab 100.000 $ in Firmen mit 100 Mio. bis 2 Mrd. $ Börsenwert am Tag nach der Meldung, alle mit gleichem Gewicht, und hält jede Aktie drei Monate. Die Regeln standen vor dem Test fest. Seit ${fmtDate(d.start)} kam es nach Kosten auf ${pct(g.cagr)} pro Jahr, der S&amp;P 500 auf ${pct(g.SPY.cagr)} und der Russell 2000 der kleineren Firmen auf ${pct(g.IWM.cagr)}. Der größte zwischenzeitliche Verlust lag bei ${pct(g.max_dd)}.</p></div>
      <div class="card chart-card" style="margin-top:10px;padding:12px 12px 8px">${chart}</div>
      <div class="card table-card" style="margin-top:10px"><table class="bt btc-bt"><thead><tr><th>Variante</th><th>pro Jahr gesamt</th><th>Beleg und Erwartung</th>${P.map((p) => `<th>${p}</th>`).join("")}<th>größter Verlust</th></tr></thead><tbody>${d.variants.map(prow).join("")}</tbody></table></div>
      <p class="footnote">Robust heißt, der Vorsprung vor dem Russell 2000 erreicht einen t Wert von mindestens 3. Diese Hürde empfehlen Harvey, Liu und Zhu (2016), weil auf denselben Daten viele Ideen ausprobiert werden und einzelne Treffer sonst Zufall sein können. Auf dieser Seite wurden inzwischen über 30 Ideen an denselben Insiderkäufen geprüft. Vorsichtig ist eine Erwartung für die Zukunft. Nach McLean und Pontiff (2016) schrumpft der Vorsprung veröffentlichter Strategien danach um rund ein Drittel, deshalb zählt hier nur zwei Drittel des Vorsprungs vor dem Russell 2000. Bei der technischen Variante und der Variante Momentum groß, deren Regeln erst nach den Tests feststanden, zählt nur die Hälfte.</p>
      <p class="footnote">Je Kauf ${pct(A.trade_avg)} im Schnitt und ${pct(A.trade_median)} im Median nach drei Monaten, ${nf0.format(A.trade_hit * 100)} % der Käufe im Plus. Kosten 0,25 % je Kauf und Verkauf. Firmen, die nach einer Pleite von der Börse verschwunden sind, fehlen bei Yahoo meist, das schönt das Ergebnis. Die Gegenprobe mit großen Firmen zeigt, ob der Vorsprung wirklich aus der Größe kommt. ${d.variants.map((x) => `${esc(x.name)}: ${esc(x.rule)}`).join(" ")}</p>
      <h3 class="section-head">Aktuelle Positionen nach den Regeln (${live.length})</h3>
      ${live.length ? `<ol class="list trades">${live.slice(0, 30).map(lrow).join("")}</ol>${live.length > 30 ? `<details class="card recap-hist"><summary>${live.length - 30} ältere Positionen</summary><ol class="list trades">${live.slice(30).map(lrow).join("")}</ol></details>` : ""}<p class="footnote">Das Modell hält jede dieser Aktien mit gleichem Gewicht. Bei so vielen Positionen ist es eher ein breites Depot als eine Liste von Einzeltipps. Gerade darin liegt laut den Studien sein Vorteil.</p>` : `<p class="empty">Gerade keine offenen Positionen.</p>`}`;
  }
  function renderPaper(d) {
    S.ovPaper = d; queueOverview();
    if (!d || !d.strategies) { $("paperBox").innerHTML = `<p class="empty">Die Musterdepots starten beim nächsten täglichen Lauf.</p>`; return; }
    const cards = Object.entries(d.strategies).map(([k, s]) => {
      const c = s.current || { picks: [] };
      const months = (s.history || []).length + 1;
      return `<div class="card paper-card"><div class="paper-head"><div><div class="name">${esc(s.name)}</div><div class="meta">${months} ${months === 1 ? "Monat" : "Monate"} · aktuell gekauft am ${fmtDate(c.opened)}</div></div>
        <div class="paper-tot"><span class="${cls(s.total)}">${pct(s.total)}</span><small>S&amp;P 500 ${pct(s.spy_total)}</small></div></div>
        <ol class="paper-list">${c.picks.map((p) => { const r = p.last / p.entry - 1; return `<li><span class="tk">${esc(p.ticker)}</span><span class="nm">${esc(p.name || "")}</span><span class="${cls(r)}">${pct(r)}</span></li>`; }).join("")}</ol></div>`;
    }).join("");
    $("paperBox").innerHTML = `<p class="footnote" style="margin-top:0">Seit ${fmtDate(d.start)} laufen zwei Depots mit festen Regeln mit, die nachträglich nicht mehr angepasst werden. Jeden Monatsanfang werden zehn Aktien zum Schlusskurs gekauft und zum nächsten Monatsanfang wieder verkauft. Das erste Depot folgt dem aktuellen Modell dieser Seite, das zweite nur den Neukäufen und Aufstockungen der großen Investoren laut 13F. So zeigt sich mit echten zukünftigen Kursen, ob die Signale etwas taugen. Nach wenigen Monaten sagen die Zahlen noch wenig aus.</p><div class="paper-grid">${cards}</div>`;
  }
  function initSignals(d, sec, shorts) {
    S.sig = d; S.sectors = sec || S.sectors; S.shorts = shorts || S.shorts; queueOverview();
    renderHeat(S.sectors);
    if (!d) { subtitles.empfehlungen = "Noch keine Auswertung vorhanden"; $("sigBuys").innerHTML = `<li class="empty">Die Auswertung wird beim nächsten Lauf erstellt.</li>`; return; }
    subtitles.empfehlungen = updatedText(d.updated, " · automatische Auswertung");
    $("sigMarket").innerHTML = `<p>${esc(d.market ? d.market.text : "Keine Marktdaten vorhanden.")}</p>`;
    $("sigBuyHead").textContent = `${d.buys.length} Kaufkandidaten`;
    $("sigPaper").innerHTML = paperSummary(d.buys);
    $("sigBuys").innerHTML = d.buys.length ? d.buys.map(sigRow).join("") : `<li class="empty">Derzeit erreicht keine Aktie genug Punkte.</li>`;
    $("sigContra").innerHTML = (d.contra || []).length ? d.contra.map((p, i) => sigRow({ ...p, rating: p.rating || (p.eligible ? "Beobachten" : "Unter 200 Tage Linie") }, i)).join("") : `<li class="empty">Derzeit kaufen keine Insider gegen einen schwachen Sektor.</li>`;
    $("sigWarn").innerHTML = d.warnings.length ? d.warnings.map(sigRow).join("") : `<li class="empty">Derzeit keine auffälligen Verkaufssignale.</li>`;
  }



  function rotTestHtml(r) {
    if (!r) return "";
    const ex = (m) => (m && m.excess != null ? `<span class="${cls(m.excess)}">${pct(m.excess)}</span>` : "–");
    const base = r.variants[0], best = r.variants.find((v) => v.name === r.best_variant);
    const strong = r.info.find((i) => i.name.startsWith("Sektor stärker als der Markt (3")), weak = r.info.find((i) => i.name.startsWith("Sektor schwächer als der Markt (3"));
    const verdict = r.robust
      ? `Die Sektorrotation verbessert das Modell auch in der Prüfphase und auch ohne den besten Monat.`
      : `Die Sektorrotation verbessert das Modell nicht verlässlich. Die Variante, die in der Lernphase am besten war („${best.name}“), lag in der Prüfphase bei ${pct(best.test.avg_excess)} pro Monat gegenüber dem Index, das Modell ohne Rotation bei ${pct(base.test.avg_excess)}.`;
    const mr = strong && weak && strong.train.excess < weak.train.excess && strong.test.excess < weak.test.excess
      ? ` Auffällig ist das Gegenteil des Erwarteten. Aktien aus Sektoren, die drei Monate lang stärker waren als der Markt, liefen danach im Schnitt schlechter als Aktien aus schwachen Sektoren, und zwar in beiden Phasen. Kurzfristig hat sich die Rotation also eher umgekehrt, als dass sie sich fortgesetzt hat.` : "";
    const hi = r.regimes[0];
    return `<h3 class="section-head">Test: Hilft die Sektorrotation?</h3>
      <div class="card note-card ${r.robust ? "" : "warn"}"><p><b>${verdict}</b>${mr} In Monaten, in denen sich die Sektoren stark auseinanderentwickeln, war die Rotationsvariante in ${hi.better_months} von ${hi.months} Monaten besser. Getrennt nach Lern und Prüfphase hält das aber nicht, der Vorteil stammt vor allem aus einem einzigen Monat.</p></div>
      <div class="card table-card" style="margin-top:10px"><table class="bt"><thead><tr><th>Aktien zum Signalzeitpunkt</th><th>Fälle</th><th>Lernphase</th><th>Prüfphase</th></tr></thead><tbody>
        ${r.info.map((i) => `<tr><th scope="row">${esc(i.name)}</th><td>${nf0.format(i.all.n)}</td><td>${ex(i.train)}</td><td>${ex(i.test)}</td></tr>`).join("")}</tbody></table></div>
      <div class="card table-card" style="margin-top:10px"><table class="bt"><thead><tr><th>Modellvariante</th><th>Lernphase je Monat</th><th>Prüfphase je Monat</th><th>Prüfphase gesamt</th><th>ohne besten Monat</th></tr></thead><tbody>
        ${r.variants.map((v) => `<tr${v.name === r.best_variant ? ' class="sel"' : ""}><th scope="row">${esc(v.name)}${v.name === r.best_variant ? " · in der Lernphase gewählt" : ""}</th><td>${pct(v.train.avg_excess)}</td><td><span class="${cls(v.test.avg_excess)}">${pct(v.test.avg_excess)}</span></td><td>${pct(v.test.total)}</td><td><span class="${cls(v.test.avg_excess_without_best)}">${pct(v.test.avg_excess_without_best)}</span></td></tr>`).join("")}</tbody></table></div>
      <p class="footnote">Werte sind die durchschnittliche Mehrrendite gegenüber dem S&amp;P 500 über einen Monat. Der Sektor jeder Aktie stammt aus dem SIC Code der SEC, die Stärke des Sektors aus dem passenden SPDR Sektor ETF, berechnet nur mit Kursen vor dem jeweiligen Stichtag. ${nf0.format(r.with_sector)} von ${nf0.format(r.observations)} Fällen ließen sich einem Sektor zuordnen. Eine Variante, die nur in der Prüfphase gut aussieht, wurde bewusst nicht übernommen, denn sie dort auszuwählen wäre ein nachträgliches Anpassen an die Vergangenheit.</p>`;
  }


  const FACTOR_DE = { insider: "Insider", opportunistic_only: "nur ungewöhnliche Insiderkäufe", ceo: "CEO und CFO Bonus", inst: "Investoren", sma200: "200 Tage Linie", rsi: "RSI", mom: "Momentum 12 Monate", rev: "Umkehr 1 Monat", lowvol: "niedrige Schwankung", require_above_200: "nur über 200 Tage Linie" };
  const factorList = (w) => Object.keys(FACTOR_DE).filter((k) => w[k]).map((k) => (w[k] === true || w[k] === 1 ? FACTOR_DE[k] : `${FACTOR_DE[k]} ${nf1.format(w[k])} ×`)).join(", ");

  const curHold = () => (!S.backtest ? null : S.holdThr === 50 && S.backtest.hold50 ? S.backtest.hold50 : S.holdThr === 45 && S.backtest.hold45 ? S.backtest.hold45 : S.backtest.hold);

  function variantsHtml(v) {
    if (!v || !v.variants) return "";
    const base = v.variants[0];
    const best = v.variants.find((x) => x.key === v.best_before_2025);
    const b = best.before_2025, a0 = base.before_2025;
    const verdict = v.any_robust
      ? `Mindestens eine Variante hat den S&P 500 in den Jahren vor 2025, die das Modell nie gesehen hat, auch ohne ihren besten Monat geschlagen.`
      : `Keine der vier Verbesserungen hat den S&P 500 in den Jahren vor 2025 verlässlich geschlagen.`;
    const rows = v.variants.map((x) => `<tr${x.key === best.key ? ' class="sel"' : ""}><th scope="row"><b>${x.key}</b> ${esc(x.name)}</th>
      <td><span class="${cls(x.before_2025.total - x.before_2025.spy_total)}">${pct(x.before_2025.total)}</span></td><td>${pct(x.before_2025.spy_total)}</td>
      <td><span class="${cls(x.cagr - x.cagr_spy)}">${pct(x.cagr)}</span> zu ${pct(x.cagr_spy)}</td>
      <td>${nf0.format(x.total.hit * 100)} %</td><td>${pct(x.max_drawdown)}</td></tr>`).join("");
    const W = 640, H = 220, L = 50, R = 12, T = 12, B = 26, c = best.curve, n = c.length;
    const cb = base.curve;
    const vals = c.flatMap((x) => x.values).concat(cb.map((x) => x.values[0]), [1]);
    const lo = Math.min(...vals) * 0.95, hi = Math.max(...vals) * 1.05;
    const sx = (i) => L + (i / (n - 1)) * (W - L - R), sy = (val) => T + ((hi - val) / (hi - lo)) * (H - T - B);
    let g = "";
    for (let k = 0; k <= 3; k++) { const val = lo + ((hi - lo) * k) / 3, y = sy(val).toFixed(1); g += `<line class="grid" x1="${L}" x2="${W - R}" y1="${y}" y2="${y}"/><text x="${L - 6}" y="${(+y + 4).toFixed(1)}" text-anchor="end">${pct(val - 1)}</text>`; }
    [...new Set(c.map((x) => x.day.slice(0, 4)))].forEach((y, j) => { const i = c.findIndex((x) => x.day.slice(0, 4) === y); if (i > 0 && j % 2 === 1) g += `<text x="${sx(i)}" y="${H - 6}" text-anchor="middle">${y}</text>`; });
    const path = (arr, k) => arr.map((x, i) => `${i ? "L" : "M"}${sx(i).toFixed(1)},${sy(x.values[k]).toFixed(1)}`).join("");
    return `<h3 class="section-head">Vorher festgelegte Verbesserungen im Test</h3>
      <div class="card note-card ${v.any_robust ? "" : "warn"}"><p><b>${verdict}</b> Die Regeln B bis E wurden festgelegt, bevor ein Ergebnis bekannt war, und danach nicht mehr verändert. Am besten schnitt vor 2025 die Variante ${best.key} ab, „${esc(best.name)}“, mit ${pct(b.total)} gegenüber ${pct(b.spy_total)} beim S&amp;P 500. Das aktuelle Modell kam im selben Zeitraum auf ${pct(a0.total)}.</p></div>
      <div class="card table-card" style="margin-top:10px"><table class="bt"><thead><tr><th>Variante</th><th>vor 2025</th><th>S&amp;P 500 vor 2025</th><th>pro Jahr seit ${v.first.slice(0, 4)}</th><th>Monate vorn</th><th>größter Verlust</th></tr></thead><tbody>${rows}</tbody></table></div>
      <div class="card chart-card" style="margin-top:10px"><svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Beste Variante gegen aktuelles Modell und S&P 500">${g}
        <path d="${path(c, 1)}" fill="none" stroke="var(--label-2)" stroke-width="1.8" stroke-dasharray="5 4"/><path d="${path(cb, 0)}" fill="none" stroke="var(--label-3)" stroke-width="1.6"/><path d="${path(c, 0)}" fill="none" stroke="var(--blue)" stroke-width="2.4"/></svg>
        <div class="legend"><span><i style="background:var(--blue)"></i>Variante ${best.key}</span><span><i style="background:var(--label-3)"></i>Aktuelles Modell</span><span><i style="background:var(--label-2)"></i>S&amp;P 500</span></div></div>
      <p class="footnote">Monatlich die zehn Aktien mit den meisten Punkten, einen Monat gehalten, ohne Kosten, von ${fmtDate(v.first)} bis ${fmtDate(v.last)}. Fundamentaldaten aus den XBRL Daten der SEC, berücksichtigt erst nach ihrer Veröffentlichung, für ${nf0.format(v.with_fundamentals)} von ${nf0.format(v.observations)} Fällen verfügbar. Firmen ohne Zahlen fallen in B bis E heraus. In Monaten mit weniger als drei passenden Aktien liegt das Geld im S&amp;P 500, bei Variante ${best.key} war das in ${best.empty_months} von ${best.total.months} Monaten so. Ein Teil ihrer Nähe zum Index kommt also einfach daher, dass sie oft gar nicht investiert war. Die SEC Daten enthalten spätere Korrekturen, und Firmen, die ihr Kürzel geändert haben oder nicht mehr gelistet sind, fehlen teilweise.</p>`;
  }
  function kgvHtml(v) {
    if (!v || !v.variants) return "";
    const rows = v.variants.map((x) => `<tr><th scope="row"><b>${x.key}</b> ${esc(x.name)}</th>
      <td><span class="${cls(x.before_2025.total - x.before_2025.spy_total)}">${pct(x.before_2025.total)}</span><span class="bt-sub">S&amp;P ${pct(x.before_2025.spy_total)}</span></td>
      <td>${pct(x.cagr)}<span class="bt-sub">S&amp;P ${pct(x.cagr_spy)}</span></td>
      <td>${x.invested.months} von ${x.total.months}</td>
      <td class="${cls(x.invested.avg_excess)}">${pct(x.invested.avg_excess, true)}</td><td>${pct(x.max_drawdown)}</td></tr>`).join("");
    const a = v.variants[0], best = v.variants.slice(1).reduce((m, x) => (x.invested.avg_excess > m.invested.avg_excess ? x : m));
    return `<h3 class="section-head">Kurs Gewinn Verhältnis im Test</h3>
      <div class="card note-card ${v.any_robust ? "" : "warn"}"><p><b>${v.any_robust ? "Mindestens eine KGV Regel hat den S&amp;P 500 vor 2025 verlässlich geschlagen." : "Das KGV verbessert das Modell nicht."}</b> In den Monaten, in denen tatsächlich Aktien gekauft wurden, lag das aktuelle Modell im Schnitt ${pct(a.invested.avg_excess)} pro Monat neben dem S&amp;P 500, die beste KGV Variante ${best.key} bei ${pct(best.invested.avg_excess)}. Je strenger der KGV Filter, desto schlechter wurde es. Die Gesamtrendite einiger Varianten sieht nur deshalb besser aus, weil sie oft gar keine passende Aktie fanden und das Geld dann im Index lag.</p></div>
      <div class="card table-card" style="margin-top:10px"><table class="bt btc-bt"><thead><tr><th>Variante</th><th>vor 2025</th><th>pro Jahr seit ${v.first.slice(0, 4)}</th><th>Monate investiert</th><th>Ø Mehrrendite je investiertem Monat</th><th>größter Verlust</th></tr></thead><tbody>${rows}</tbody></table></div>
      <p class="footnote">Die Regeln wurden festgelegt, bevor ein Ergebnis bekannt war. KGV aus dem Börsenwert am Vortag und dem Jahresgewinn des letzten bereits veröffentlichten Geschäftsjahrs laut SEC. Ein KGV war für ${nf0.format(v.candidates_with_kgv)} von ${nf0.format(v.candidates)} Kaufkandidaten berechenbar, davon waren nur ${nf0.format(v.candidates_profitable)} profitabel. Viele Firmen mit Insiderkäufen schreiben also Verluste. Monatlich die zehn Aktien mit den meisten Punkten, einen Monat gehalten, ohne Kosten.</p>`;
  }
  function newerHtml(h) {
    if (!h || !h.insider) return "";
    const c = (x) => x ? `<td class="${cls(x.excess)}">${pct(x.excess)}<span class="bt-sub">Median ${pct(x.median)} · t ${nf1.format(x.t)}</span></td>` : "<td>–</td>";
    let topic = null;
    const rows = h.insider.map((g) => { const head = g.topic !== topic && g.topic ? `<tr><th colspan="4" class="bt-group">${esc(g.topic)}</th></tr>` : ""; topic = g.topic;
      return `${head}<tr${g.topic ? "" : ' class="bt-sel"'}><th scope="row">${esc(g.name)}<span class="bt-sub">${nf0.format(g.events)} Meldungen</span></th>${c(g["fast_1 Monat"])}${c(g["fast_3 Monate"])}${c(g["month_3 Monate"])}</tr>`; }).join("");
    const all = h.insider[0], m = h.insider_meta;
    const con = h.congress.filter((g) => g["filed_1 Monat"]).map((g, i) => `<tr${i === 0 ? ' class="bt-sel"' : ""}><th scope="row">${esc(g.name)}<span class="bt-sub">${nf0.format(g.n)} Käufe · ${g.members} Personen</span></th>${c(g["filed_1 Monat"])}${c(g["filed_3 Monate"])}${c(g["filed_6 Monate"])}</tr>`).join("");
    const lead = h.congress.find((g) => g.name === "Führung der Fraktionen"), rest = h.congress.find((g) => g.name === "Übrige Abgeordnete");
    return `<h3 class="section-head">Neuere Studien von 2023 bis 2026</h3>
      <div class="card note-card"><p><b>Insiderkäufe bringen im Schnitt einen kleinen Vorsprung, der aber an wenigen großen Gewinnern hängt.</b> Gemessen wurde jeder einzelne Insiderkauf ab 100.000 $ seit 2015 ab dem Tag der Meldung. Nach drei Monaten lagen die Aktien im Schnitt ${pct(all["fast_3 Monate"].excess)} vor dem S&amp;P 500, der Median aber bei ${pct(all["fast_3 Monate"].median)}. Schnelles Kaufen am Tag nach der Meldung brachte etwas mehr als das Warten bis zum Monatsanfang, wie es das Modell dieser Seite tut. Käufe weit unter dem Jahreshoch sahen im Schnitt stark aus, wie es eine Studie von 2026 beschreibt. Der Vorsprung stammt aber fast ganz aus den Jahren 2019 bis 2021 mit der Erholung nach dem Coronacrash, und ohne die besten 5 % der Fälle ist er weg. Seit 2022 lagen diese Käufe im Median hinten. Das passt zu einer Abschlussarbeit von 2025, nach der der Vorsprung nach Insiderkäufen um rund zwei Drittel geschrumpft ist.</p></div>
      <div class="card table-card" style="margin-top:10px"><table class="bt btc-bt"><thead><tr><th>Insiderkäufe</th><th>sofort, 1 Monat</th><th>sofort, 3 Monate</th><th>ab Monatsanfang, 3 Monate</th></tr></thead><tbody>${rows}</tbody></table></div>
      <p class="footnote">${nf0.format(m.events)} Meldungen von ${fmtDate(m.first)} bis ${fmtDate(m.last)}, je Aktie höchstens eine pro Monat. Gemessen werden konnten ${nf0.format(m.measured)} Meldungen von Aktien, deren Kurse schon für die anderen Tests geladen waren. Das sind vor allem Aktien aus den Signalen dieser Seite. Firmen, die später von der Börse verschwunden sind, fehlen, was die Ergebnisse besonders bei kleinen Firmen schönt. „Sofort“ heißt Kauf zum Schlusskurs des ersten Handelstags nach der Meldung. Jeder Wert ist gegenüber dem S&amp;P 500 über dieselben Tage gemessen.</p>
      <h3 class="section-head">Fraktionsführung und Ausschussvorsitzende</h3>
      <div class="card note-card ${lead && lead["filed_3 Monate"] && lead["filed_3 Monate"].excess > 0 ? "" : "warn"}"><p><b>Die NBER Studie „Captain Gains“ von Wei und Zhou (2025) lässt sich mit den Daten dieser Seite nicht bestätigen.</b> Sie fand, dass Fraktionsführer und Ausschussvorsitzende den Markt deutlich schlagen, gewöhnliche Abgeordnete aber nicht. In den Daten dieser Seite handeln von der Führung fast nur Lisa McClain, die Vorsitzende der republikanischen Konferenz. Ihre Käufe lagen ab der Meldung nach drei Monaten bei ${lead && lead["filed_3 Monate"] ? pct(lead["filed_3 Monate"].excess) : "–"} gegenüber dem Index, die der übrigen Abgeordneten bei ${rest && rest["filed_3 Monate"] ? pct(rest["filed_3 Monate"].excess) : "–"}. Die bekannten Führungsfiguren mit den größten Gewinnen in der Studie handeln in diesem Zeitraum kaum oder gar nicht.</p></div>
      <div class="card table-card" style="margin-top:10px"><table class="bt btc-bt"><thead><tr><th>Gruppe, ab der Meldung</th><th>1 Monat</th><th>3 Monate</th><th>6 Monate</th></tr></thead><tbody>${con}</tbody></table></div>`;
  }
  function paperHtml(h) {
    if (!h || !h.insider) return "";
    const ex = (x) => x ? `<span class="${cls(x.excess)}">${pct(x.excess)}</span>` : "–";
    const tcell = (x) => x ? `<td>${ex(x)}<span class="bt-sub">t ${nf1.format(x.t)} · ${nf0.format(x.stocks)} Aktien</span></td>` : "<td>–</td>";
    const ins = h.insider.map((g) => `<tr${g.key === "pool" ? ' class="bt-sel"' : ""}><th scope="row">${esc(g.name)}<span class="bt-sub">${esc(g.paper || "Vergleichsbasis")}</span></th>
      ${tcell(g.group.all)}<td>${ex(g.group.before_2025)}</td><td>${ex(g.group.since_2025)}</td>
      <td>${g.counter && g.counter.all ? `${ex(g.counter.all)}<span class="bt-sub">${esc(g.counter_name)}</span>` : "–"}</td></tr>`).join("");
    const sig = h.insider.filter((g) => g.group.all && g.group.all.t >= 2 && g.key !== "pool");
    const cg = h.congress || [];
    const H = ["1 Monat", "3 Monate", "12 Monate"];
    const cell = (x) => x ? `<td class="${cls(x.excess)}">${pct(x.excess)}<span class="bt-sub">${nf0.format(x.n)} Käufe · ±${pct(x.se, false)}</span></td>` : "<td>–</td>";
    const con = cg.map((g, i) => `<tr${i === 0 ? ' class="bt-sel"' : ""}><th scope="row">${esc(g.name)}</th>${H.map((k) => cell(g.h["trade_" + k]) + cell(g.h["filed_" + k])).join("")}</tr>`).join("");
    const all = cg[0] && cg[0].h, a12 = all && all["trade_12 Monate"], f12 = all && all["filed_12 Monate"];
    const m = h.congress_meta || {};
    return `<h3 class="section-head">Studien mit den Daten dieser Seite geprüft</h3>
      <div class="card note-card ${sig.length ? "" : "warn"}"><p><b>${sig.length ? `${sig.length} Aussage${sig.length === 1 ? " ließ" : "n ließen"} sich bestätigen.` : "Keine der Aussagen aus den Studien ließ sich mit den Daten dieser Seite verlässlich bestätigen."}</b> Für jede Aussage wurde jeden Monat ein gleich gewichtetes Depot aus allen passenden Aktien gebildet und einen Monat gehalten. Die Zahlen zeigen, wie viel das Depot im Schnitt pro Monat besser oder schlechter lief als der S&amp;P 500. Ab einem t Wert von etwa 2 gilt ein Unterschied als statistisch gesichert.</p></div>
      <div class="card table-card" style="margin-top:10px"><table class="bt btc-bt"><thead><tr><th>Aussage und Studie</th><th>pro Monat gegenüber S&amp;P 500</th><th>vor 2025</th><th>seit 2025</th><th>Gegengruppe</th></tr></thead><tbody>${ins}</tbody></table></div>
      <p class="footnote">Grundlage sind jeden Monat seit ${fmtDate(h.insider_meta.first)} die 60 Aktien mit den stärksten Insider und 13F Signalen, zusammen ${nf0.format(h.insider_meta.observations)} Beobachtungen. Den Börsenwert gibt es für ${nf0.format(h.insider_meta.with_cap)} davon. Weil die Auswahl schon nach Insiderkäufen vorsortiert ist, kaufen fast immer mehrere Insider, und fast alle gelten als opportunistisch. Die Studien beziehen sich dagegen auf alle Insiderkäufe am Markt.</p>
      ${cg.length ? `<h3 class="section-head">Käufe von Kongressmitgliedern</h3>
      <div class="card note-card"><p><b>${!a12 ? "" : Math.abs(a12.excess) < 0.02 ? "Im Schnitt lagen die Käufe der Abgeordneten über ein Jahr etwa gleichauf mit dem S&amp;P 500." : a12.excess > 0 ? "Die Käufe der Abgeordneten lagen über ein Jahr vor dem S&amp;P 500." : "Die Käufe der Abgeordneten lagen über ein Jahr hinter dem S&amp;P 500."}</b> Über 12 Monate ab dem Handelstag war es im Schnitt ${a12 ? pct(a12.excess) : "–"} gegenüber dem Index, ab dem Tag der Meldung ${f12 ? pct(f12.excess) : "–"}. Nur ab der Meldung kann man selbst nachkaufen, im Median vergehen bis dahin ${m.lag_median != null ? nf0.format(m.lag_median) : "–"} Tage. Frühe Studien wie Ziobrowski (2004) fanden einen großen Vorsprung der Senatoren, neuere wie Eggers und Hainmueller (2013) und Belmont und Kollegen (2022) keinen. ${(() => { const big = cg.find((g) => g.name === "Käufe ab 15.001 $"), b3 = big && big.h["filed_3 Monate"]; return b3 ? `Auffällig sind die größeren Käufe ab 15.001 $. Sie lagen auch ab der Meldung nach 3 Monaten im Schnitt ${pct(b3.excess)} vor dem Index. Die Daten reichen aber erst bis Anfang 2024 zurück und decken damit fast nur die Jahre 2025 und 2026 ab, was für ein sicheres Urteil zu kurz ist.` : ""; })()}</p></div>
      <div class="card table-card" style="margin-top:10px"><table class="bt btc-bt"><thead><tr><th rowspan="2">Gruppe</th>${H.map((k) => `<th colspan="2">${k}</th>`).join("")}</tr><tr>${H.map(() => "<th>ab Handel</th><th>ab Meldung</th>").join("")}</tr></thead><tbody>${con}</tbody></table></div>
      <p class="footnote">${nf0.format(m.priced || 0)} von ${nf0.format(m.purchases || 0)} Aktienkäufen seit ${fmtDate(m.first)} mit Kursen bei Yahoo, jeweils gegenüber dem S&amp;P 500 über dieselben Tage. Der Standardfehler ist eine Untergrenze, weil Käufe derselben Person oft zusammenhängen. Käufe der letzten Monate fehlen bei den längeren Zeiträumen.</p>` : ""}`;
  }
  function idtHtml(h) {
    if (!h || !h.variants || !h.variants.A) return "";
    const A = h.variants.A, D = h.variants.D || { rules: [], portfolios: [] };
    const dBy = Object.fromEntries(D.rules.map((x) => [x.key, x])), aBy = Object.fromEntries(A.rules.map((x) => [x.key, x]));
    const res = (x) => x ? (x.robust ? '<span class="pill add">robust</span>' : x.confirmed ? '<span class="pill add">bestätigt</span>' : x.contradicted ? '<span class="pill out">widerlegt</span>' : '<span class="pill same">offen</span>') : "–";
    const exp = (e) => (e === "+" ? "erwartet besser" : e === "-" ? "erwartet schlechter" : "Richtung offen");
    const rows = A.rules.map((x) => { const a = x.all, d = dBy[x.key]; return `<tr${x.confirmed || (d && d.confirmed) ? ' class="bt-sel"' : ""}><th scope="row">${esc(x.name)}<span class="bt-sub">${esc(x.source)} · ${exp(x.expect)} · ${nf0.format(a.n)} Fälle${x.key.startsWith("X") ? " · ab 2018" : ""}</span></th>
      <td class="${cls(a.diff)}">${a.diff == null ? "–" : pct(a.diff)}<span class="bt-sub">t ${a.t == null ? "–" : nf1.format(a.t)}</span></td><td>${res(x)}</td>
      <td class="${cls(d && d.all.diff)}">${d && d.all.diff != null ? pct(d.all.diff) : "–"}<span class="bt-sub">${d && d.all.t != null ? "t " + nf1.format(d.all.t) : "zu wenige Fälle"}</span></td><td>${res(d)}</td></tr>`; }).join("");
    const dP = Object.fromEntries(D.portfolios.map((x) => [x.key, x]));
    const prow = (x) => { const y = dP[x.key]; return `<tr${x.key === "P0" ? ' class="bt-sel"' : ""}><th scope="row">${esc(x.name)}</th><td class="${cls(x.all.cagr)}">${pct(x.all.cagr)}<span class="bt-sub">letzte 5 Jahre ${pct(x.five.cagr)}</span></td><td>${nf2.format(x.all.sharpe)}</td>
      <td class="${cls(y && y.all.cagr)}">${y ? pct(y.all.cagr) : "–"}<span class="bt-sub">${y ? "letzte 5 Jahre " + pct(y.five.cagr) : ""}</span></td><td>${y ? nf2.format(y.all.sharpe) : "–"}</td></tr>`; };
    const n = A.rules.length * 2, ok = A.rules.filter((x) => x.confirmed).length + D.rules.filter((x) => x.confirmed).length;
    const s1 = dP.S1, p0 = dP.P0, rm = h.residual_momentum;
    return `<h3 class="section-head">Details des Insiderkaufs geprüft</h3>
      <div class="card note-card"><p><b>Hohe eigene Schwankung ist das einzige robuste neue Merkmal. In der Momentum Variante brachte ein im Verhältnis zur Firma großer Kauf das deutlichste Plus, aber nur knapp belegt.</b> Geprüft wurden acht Merkmale aus Studien an den ${nf0.format(A.events)} Käufen des Paper Modells und den ${nf0.format(D.events)} Käufen der Momentum Variante, mit Daten bis zum Meldetag, über 3 Monate gegenüber dem Russell 2000. Die Regeln standen vor dem ersten Lauf fest. Bei ${n} Prüfungen wäre etwa eine Bestätigung auch durch Zufall zu erwarten, bestätigt wurden ${ok}.</p>
      <p style="margin-top:10px">Ben-David, Birru und Rossi finden, dass Insider ihren Vorsprung vor allem in unübersichtlichen Aktien haben. Das zeigte sich hier deutlich. Käufe in Aktien mit der höchsten eigenen Schwankung liefen um ${pct(aBy.V1.all.diff)} besser, in beiden Hälften des Zeitraums und mit einem t Wert von ${nf1.format(aBy.V1.all.t)}. Auch die Erfolgsbilanz nach Ali und Hirshleifer (2017) bestätigte sich im Paper Modell. Hatten die früheren Käufe desselben Insiders den Index geschlagen, lief auch der neue Kauf besser. In der Momentum Variante wirkten beide Merkmale schwächer.</p>
      <p style="margin-top:10px">Am stärksten wirkte in der Momentum Variante die Größe des Kaufs nach Chung, Sul und Wang. Lag der Kaufbetrag im oberen Drittel im Verhältnis zum Börsenwert, also bei mindestens ${nf2.format(h.size_cut * 100)} % der Firma, kam das Depot auf ${pct(s1.all.cagr)} pro Jahr statt ${pct(p0.all.cagr)}, bei einem Sharpe Verhältnis von ${nf2.format(s1.all.sharpe)} statt ${nf2.format(p0.all.sharpe)}. Mit einem t Wert von ${nf1.format(dBy.S1.all.t)} ist das bestätigt, aber nicht robust. Momentum bereinigt um den Markt nach Blitz, Huij und Martens (2011) wählte bessere Käufe aus als der rohe Anstieg, als Depot kam es aber mit ${pct(rm.all.cagr)} pro Jahr kaum über die bisherige Momentum Variante und lag in den letzten fünf Jahren darunter. Leerverkäufe laut FINRA und der Anlagehorizont der Insider ergaben keinen gesicherten Unterschied, auch wenn Käufe nach stark gestiegenen Leerverkäufen wie erwartet schlechter liefen.</p></div>
      <div class="card table-card" style="margin-top:10px"><table class="bt btc-bt"><thead><tr><th>Merkmal am Meldetag</th><th>Paper Modell Unterschied</th><th>Ergebnis</th><th>Momentum Variante</th><th>Ergebnis</th></tr></thead><tbody>${rows}</tbody></table></div>
      <div class="card table-card" style="margin-top:10px"><table class="bt btc-bt"><thead><tr><th>Nur Käufe mit</th><th>Paper Modell pro Jahr</th><th>Sharpe</th><th>Momentum Variante pro Jahr</th><th>Sharpe</th></tr></thead><tbody>${A.portfolios.map(prow).join("")}</tbody></table></div>
      <p class="footnote">Die Leerverkäufe stammen aus den Meldungen der FINRA ab 2018, gezählt wird der letzte Stand, der vor dem Meldetag veröffentlicht war. Die Erfolgsbilanz zählt nur frühere Käufe, deren drei Monate am Meldetag schon vorbei waren. Aus dem Ergebnis zur Kaufgröße entstand die Variante „Paper Modell Momentum groß“, die seit dem 19.12.2026 beim Paper Modell mitläuft. Laufende Positionen, die sie kaufen würde, tragen den Hinweis „Groß“.</p>`;
  }
  function litHtml(h) {
    if (!h || !h.variants || !h.variants.A) return "";
    const A = h.variants.A, D = h.variants.D || { rules: [], portfolios: [] };
    const dBy = Object.fromEntries(D.rules.map((x) => [x.key, x]));
    const res = (x) => x ? (x.robust ? '<span class="pill add">robust</span>' : x.confirmed ? '<span class="pill add">bestätigt</span>' : x.contradicted ? '<span class="pill out">widerlegt</span>' : '<span class="pill same">offen</span>') : "–";
    const rows = A.rules.map((x) => { const a = x.all, d = dBy[x.key]; return `<tr><th scope="row">${esc(x.name)}<span class="bt-sub">${esc(x.source)} · erwartet ${x.expect === "+" ? "besser" : "schlechter"} · ${nf0.format(a.n)} Fälle</span></th>
      <td class="${cls(a.diff)}">${a.diff == null ? "–" : pct(a.diff)}<span class="bt-sub">t ${a.t == null ? "–" : nf1.format(a.t)}</span></td><td>${res(x)}</td>
      <td class="${cls(d && d.all.diff)}">${d && d.all.diff != null ? pct(d.all.diff) : "–"}<span class="bt-sub">${d && d.all.t != null ? "t " + nf1.format(d.all.t) : "zu wenige Fälle"}</span></td><td>${res(d)}</td></tr>`; }).join("");
    const dP = Object.fromEntries(D.portfolios.map((x) => [x.key, x]));
    const prow = (x) => { const y = dP[x.key]; return `<tr${x.key === "P0" ? ' class="bt-sel"' : ""}><th scope="row">${esc(x.name)}</th><td class="${cls(x.all.cagr)}">${pct(x.all.cagr)}<span class="bt-sub">größter Verlust ${pct(x.all.max_dd)}</span></td><td>${nf2.format(x.all.sharpe)}</td>
      <td class="${cls(y && y.all.cagr)}">${y ? pct(y.all.cagr) : "–"}<span class="bt-sub">${y ? "größter Verlust " + pct(y.all.max_dd) : ""}</span></td><td>${y ? nf2.format(y.all.sharpe) : "–"}</td></tr>`; };
    return `<h3 class="section-head">Literatur seit 2010 geprüft</h3>
      <div class="card note-card"><p><b>Qualität, Absturzschutz und ein Trendfilter für den Gesamtmarkt verbessern das Modell nicht. Bei Insiderkäufen liefen ausgerechnet Firmen mit Gewinn schlechter.</b> Geprüft wurden Erkenntnisse aus Studien seit 2010 an den ${nf0.format(A.events)} Käufen des Paper Modells, mit Zahlen, die am Meldetag bekannt waren, über 3 Monate gegenüber dem Russell 2000. Die Regeln standen vor dem ersten Lauf fest. Als robust gilt eine Regel erst ab einem t Wert von 3, wie es Harvey, Liu und Zhu (2016) empfehlen.</p>
      <p style="margin-top:10px">Asness, Frazzini und Pedersen (2019) sowie Novy-Marx (2013) finden, dass profitable und solide finanzierte Firmen besser laufen. Bei Insiderkäufen zeigte sich das Gegenteil. In der Momentum Variante lagen Käufe in Firmen mit Gewinn um ${pct(Math.abs((dBy.Q1 || { all: {} }).all.diff || 0), false)} hinter dem Rest, in beiden Hälften des Zeitraums. Eine mögliche Erklärung ist, dass ein Insiderkauf bei angeschlagenen Firmen mehr neue Information enthält. Ein Filter auf Qualität kommt deshalb nicht ins Modell. Ebenso wenig der Trendfilter nach Neely und anderen (2014), denn Käufe bei steigendem Gesamtmarkt liefen nicht besser.</p>
      <p style="margin-top:10px">Der Absturzschutz nach Barroso und Santa Clara (2015) sowie Daniel und Moskowitz (2016) senkte den größten Verlust der Momentum Variante von ${pct(Math.abs(dP.P0.all.max_dd), false)} auf bis zu ${pct(Math.abs(Math.max(dP.PC1.all.max_dd, dP.PC2.all.max_dd)), false)}. Er kostete aber mehr Rendite, als er an Risiko sparte, das Sharpe Verhältnis fiel. Das deckt sich mit Cederburg und anderen (2020), nach denen solche Steuerungen außerhalb der Stichprobe selten helfen. Wer ruhiger schlafen will, kann die Positionen im Bärenmarkt halbieren und nimmt dafür eine geringere Rendite in Kauf.</p></div>
      <div class="card table-card" style="margin-top:10px"><table class="bt btc-bt"><thead><tr><th>Merkmal am Meldetag</th><th>Unterschied zum Rest</th><th>Ergebnis</th><th>in der Momentum Variante</th><th>Ergebnis</th></tr></thead><tbody>${rows}</tbody></table></div>
      <div class="card table-card" style="margin-top:10px"><table class="bt btc-bt"><thead><tr><th>Zusatzregel</th><th>Paper Modell pro Jahr</th><th>Sharpe</th><th>mit Momentum pro Jahr</th><th>Sharpe</th></tr></thead><tbody>${A.portfolios.map(prow).join("")}</tbody></table></div>
      <p class="footnote">Schwankung begrenzt heißt, die Position wird verkleinert, wenn das Depot in den letzten 126 Tagen stärker schwankte als im langjährigen Mittel. Halbe Position im Bärenmarkt gilt, solange der Russell 2000 unter seinem Stand von vor 24 Monaten liegt. Jede Änderung der Position kostet 0,25 % des gehandelten Teils. Das Trendsignal für Bitcoin steht auf der Kryptoseite.</p>`;
  }
  function techHtml(h) {
    if (!h || !h.variants || !h.variants.A) return "";
    const A = h.variants.A, D = h.variants.D || { rules: [], exits: [] };
    const dBy = Object.fromEntries(D.rules.map((x) => [x.key, x]));
    const res = (x) => x ? (x.confirmed ? '<span class="pill add">bestätigt</span>' : x.contradicted ? '<span class="pill out">widerlegt</span>' : '<span class="pill same">offen</span>') : "–";
    const rows = A.rules.map((x) => { const a = x.all, d = dBy[x.key]; return `<tr${x.confirmed ? ' class="bt-sel"' : ""}><th scope="row">${esc(x.name)}<span class="bt-sub">${esc(x.source)} · erwartet ${x.expect === "+" ? "besser" : "schlechter"} · ${nf0.format(a.n)} Fälle</span></th>
      <td class="${cls(a.diff)}">${a.diff == null ? "–" : pct(a.diff)}<span class="bt-sub">t ${a.t == null ? "–" : nf1.format(a.t)}</span></td>
      <td class="${cls(x.first_half.diff)}">${x.first_half.diff == null ? "–" : pct(x.first_half.diff)}</td><td class="${cls(x.second_half.diff)}">${x.second_half.diff == null ? "–" : pct(x.second_half.diff)}</td><td>${res(x)}</td>
      <td class="${cls(d && d.all.diff)}">${d && d.all.diff != null ? pct(d.all.diff) : "–"}<span class="bt-sub">${d && d.all.t != null ? "t " + nf1.format(d.all.t) : "zu wenige Fälle"}</span></td></tr>`; }).join("");
    const erow = (x, y) => `<tr${x.key === "X0" ? ' class="bt-sel"' : ""}><th scope="row">${esc(x.name)}<span class="bt-sub">Ø ${nf1.format(x.avg_days)} Handelstage gehalten</span></th><td class="${cls(x.all.cagr)}">${pct(x.all.cagr)}<span class="bt-sub">größter Verlust ${pct(x.all.max_dd)}</span></td><td class="${cls(x.five.cagr)}">${pct(x.five.cagr)}</td>
      <td class="${cls(y && y.all.cagr)}">${y ? pct(y.all.cagr) : "–"}<span class="bt-sub">${y ? "größter Verlust " + pct(y.all.max_dd) : ""}</span></td><td class="${cls(y && y.five.cagr)}">${y ? pct(y.five.cagr) : "–"}</td></tr>`;
    return `<h3 class="section-head">Technische Analyse geprüft</h3>
      <div class="card note-card"><p><b>Von den technischen Werkzeugen dieser Seite tragen nur die 200 Tage Linie, Point and Figure und die Nähe zum Jahreshoch zur Auswahl bei. Der RSI und der Abzug nach starken Anstiegen lagen sogar falsch.</b> Geprüft wurde jedes Werkzeug an den ${nf0.format(A.events)} Käufen des Paper Modells, gemessen mit den Kursen bis zum Meldetag, über 3 Monate gegenüber dem Russell 2000. Die Regeln standen vor dem ersten Lauf fest. Die Literatur ist hier zurückhaltend. Brock, Lakonishok und LeBaron (1992) fanden, dass gleitende Durchschnitte im Dow Jones wirkten, Sullivan, Timmermann und White (1999) zeigten aber, dass ein Teil davon auf dem Durchprobieren vieler Regeln beruht, und die Wirkung nahm in späteren Jahrzehnten ab. Für RSI und MACD gibt es kaum Belege, die nach Kosten und außerhalb der Stichprobe halten. Zu Point and Figure kamen Gerth und Niermann (2004) für deutsche Aktien und Anderson und Faff (2008) für Terminkontrakte eher zu einem negativen Urteil. George und Hwang (2004) fanden, dass Aktien nahe am 52 Wochen Hoch besser laufen.</p>
      <p style="margin-top:10px">Bei Insiderkäufen in kleinen Firmen sieht das anders aus. Lag ein Point and Figure Kaufsignal vor, lief die Aktie im Schnitt um mehrere Prozentpunkte besser, und zwar in beiden Hälften des Zeitraums und auch in der Momentum Variante. Ein RSI über 70, den die Seite bisher als überkauft mit Abzug bewertete, ging dagegen mit besseren Ergebnissen einher. Das passt zu Momentum, denn starke Aktien bleiben oft stark. Ein überverkaufter RSI unter 30 brachte nichts. Daraus folgen diese Änderungen. Für den RSI gibt es keine Punkte mehr, der MACD zählt nur noch halb, der Abzug nach einem Anstieg von über 40 % entfällt, und ein Kurs höchstens 10 % unter dem Jahreshoch bringt neu Punkte. Point and Figure erhält wieder volles Gewicht, nachdem die Kalibrierung über nur zehn Monate es auf null gesetzt hatte. Neu ist außerdem die Variante „Paper Modell technisch“, die nur Käufe mit Point and Figure Kaufsignal über der 200 Tage Linie nimmt. Diese Kombination wurde erst nach dem Test gewählt, ihr Ergebnis ist deshalb etwas zu optimistisch.</p></div>
      <div class="card table-card" style="margin-top:10px"><table class="bt btc-bt"><thead><tr><th>Werkzeug am Meldetag</th><th>Unterschied zum Rest</th><th>2015 bis 2020</th><th>2021 bis 2026</th><th>Ergebnis</th><th>in der Momentum Variante</th></tr></thead><tbody>${rows}</tbody></table></div>
      <h3 class="section-head">Ausstieg nach gleitendem Durchschnitt</h3>
      <div class="card note-card"><p><b>Ein früher Verkauf unter einer gleitenden Linie bringt nichts, unter der 10 Tage Linie kostet er sogar viel.</b> Han, Yang und Zhou (2013) fanden, dass ein 10 Tage Durchschnitt gerade bei schwankungsreichen kleinen Aktien vor Kaufen und Halten liegt. Hier wird dadurch nach wenigen Tagen verkauft, der Vorteil der Insiderkäufe geht verloren und die Kosten fressen den Rest. Ein Verkauf unter der 200 Tage Linie verändert das Ergebnis kaum. Das Modell bleibt deshalb beim festen Halten über 3 Monate.</p></div>
      <div class="card table-card" style="margin-top:10px"><table class="bt btc-bt"><thead><tr><th>Ausstieg</th><th>Paper Modell pro Jahr</th><th>letzte 5 Jahre</th><th>mit Momentum pro Jahr</th><th>letzte 5 Jahre</th></tr></thead><tbody>${A.exits.map((x, i) => erow(x, D.exits[i])).join("")}</tbody></table></div>`;
  }
  function extHtml(h) {
    if (!h || !h.hypotheses) return "";
    const ok = h.hypotheses.filter((x) => x.confirmed), bad = h.hypotheses.filter((x) => x.contradicted);
    const rows = h.hypotheses.map((x) => { const a = x.all, f = x.first_half, s2 = x.second_half; return `<tr${x.confirmed ? ' class="bt-sel"' : ""}><th scope="row">${esc(x.name)}<span class="bt-sub">${esc(x.source)} · erwartet ${x.expect === "+" ? "besser" : x.expect === "-" ? "schlechter" : "kein Unterschied"} · ${nf0.format(a.n)} Fälle</span></th>
      <td class="${cls(a.avg)}">${pct(a.avg)}<span class="bt-sub">Rest ${pct(a.rest)}</span></td><td class="${cls(a.diff)}">${pct(a.diff)}<span class="bt-sub">t ${a.t == null ? "–" : nf1.format(a.t)}</span></td>
      <td class="${cls(f.diff)}">${f.diff == null ? "–" : pct(f.diff)}</td><td class="${cls(s2.diff)}">${s2.diff == null ? "–" : pct(s2.diff)}</td><td>${x.confirmed ? '<span class="pill add">bestätigt</span>' : x.contradicted ? '<span class="pill out">widerlegt</span>' : '<span class="pill same">offen</span>'}</td></tr>`; }).join("");
    const hz = h.horizons || [];
    const hrows = hz.map((x) => `<tr><th scope="row">${x.months} ${x.months === 1 ? "Monat" : "Monate"}</th><td class="${cls(x.avg)}">${pct(x.avg)}</td><td class="${cls(x.median)}">${pct(x.median)}</td><td>${pct(x.per_month)}</td><td>${nf0.format(x.beat * 100)} %</td><td>${nf1.format(x.t)}</td></tr>`).join("");
    const tg = (h.timing || {}).groups || {};
    return `<h3 class="section-head">Weitere Studien geprüft</h3>
      <div class="card note-card"><p><b>Von ${h.hypotheses.length} Aussagen aus weiteren Studien hielt ${ok.length === 1 ? "genau eine" : ok.length} dem Test stand${ok.length ? `, ${ok.map((x) => "„" + esc(x.name) + "“").join(", ")}` : ""}.</b> Geprüft wurde jede Aussage an den ${nf0.format(h.events)} Käufen des Paper Modells seit ${fmtDate(h.first)}, jeweils über 3 Monate gegenüber dem Russell 2000. Die Regeln standen vor dem ersten Lauf fest. Als bestätigt gilt eine Aussage nur, wenn der Unterschied in beiden Hälften des Zeitraums in die erwartete Richtung zeigt und über die ganze Zeit einen t Wert von mindestens 2 erreicht. Bestätigt hat sich der Befund von Zhao (2026). Kauften Insider, nachdem der Kurs im Monat davor schon um mehr als 10 % gestiegen war, lief die Aktie danach deutlich besser als bei den übrigen Käufen. Das widerspricht der verbreiteten Idee, Insider seien vor allem gute Schnäppchenjäger. Ein Kauf nach einem Anstieg zeigt eher, dass die Insider noch mehr erwarten, und kleine Aktien verarbeiten solche Nachrichten offenbar langsam. ${bad.length ? `Widerlegt wurde ${bad.map((x) => "„" + esc(x.name) + "“").join(", ")}.` : "Keine Aussage wurde klar widerlegt, die übrigen blieben aber statistisch offen."} Bei zwölf Prüfungen wäre ein Treffer auch durch Zufall möglich, mit einem t Wert von ${nf1.format((ok[0] || { all: { t: 0 } }).all.t)} ist das aber unwahrscheinlich.</p></div>
      <div class="card table-card" style="margin-top:10px"><table class="bt btc-bt"><thead><tr><th>Aussage</th><th>3 Monate gegenüber Russell 2000</th><th>Unterschied zum Rest</th><th>2015 bis 2020</th><th>2021 bis 2026</th><th>Ergebnis</th></tr></thead><tbody>${rows}</tbody></table></div>
      ${hrows ? `<h3 class="section-head">Wie lange der Vorsprung anhält</h3>
      <div class="card note-card"><p><b>Der Vorsprung wuchs bis 12 Monate weiter, aber nur im Durchschnitt.</b> Lakonishok und Lee (2001) sowie Cohen, Malloy und Pomorski (2012) finden, dass Insiderkäufe über viele Monate nachwirken. Das zeigt sich auch hier im Mittel. Der Median wird aber mit jeder Haltedauer schlechter, und der Anteil der Käufe vor dem Index sinkt. Der Vorteil stammt also immer stärker aus wenigen sehr großen Gewinnern. Pro Monat gerechnet bringt eine längere Haltedauer kaum mehr, deshalb bleibt das Modell bei 3 Monaten.</p></div>
      <div class="card table-card" style="margin-top:10px"><table class="bt btc-bt"><thead><tr><th>Haltedauer</th><th>Ø gegenüber Russell 2000</th><th>Median</th><th>pro Monat</th><th>vor dem Index</th><th>t Wert</th></tr></thead><tbody>${hrows}</tbody></table></div>` : ""}
      ${tg["hoch|12"] ? `<p class="footnote">Gesamtmarkt nach Seyhun (1992). In den Monaten mit ungewöhnlich vielen Firmen mit Insiderkäufen stieg der Russell 2000 in den folgenden 12 Monaten im Mittel um ${pct(tg["hoch|12"].avg)}, sonst um ${pct(tg["übrige|12"].avg)}. Der Unterschied ist klein, und die Monate mit vielen Käufen hängen stark an den Sperrfristen rund um Quartalszahlen. Als Signal für den Ein und Ausstieg taugt das deshalb nicht.</p>` : ""}`;
  }
  function leverHtml(h) {
    if (!h || !h.leverage) return "";
    const P = ["gesamt", "2015 bis 2018", "2019 bis 2021", "2022 bis 2024", "seit 2025"];
    const pm = h.leverage.filter((x) => x.name === "Paper Modell"), one = pm.find((x) => x.L === 1);
    const best = pm.reduce((a, b) => (b.periods.gesamt.cagr > a.periods.gesamt.cagr ? b : a));
    const rows = h.leverage.map((x) => `<tr${x.L === 1 && x.name === "Paper Modell" ? ' class="bt-sel"' : ""}><th scope="row">${esc(x.name)} ${x.L === 1 ? "ohne Hebel" : `mit Hebel ${nf1.format(x.L)}`}</th>
      ${P.map((p) => { const g = x.periods[p]; return g ? `<td class="${cls(g.cagr)}">${pct(g.cagr)}</td>` : "<td>–</td>"; }).join("")}<td class="down">${pct(x.max_dd)}</td></tr>`).join("");
    const o = h.options || {}, st = h.stock_same_trades || {};
    const orows = Object.values(o).map((x) => `<tr${x.prem === 1.15 && x.moneyness === "am Geld" ? ' class="bt-sel"' : ""}><th scope="row">Call ${esc(x.moneyness)}<span class="bt-sub">Volatilität ${x.prem === 1 ? "wie zuletzt gemessen" : `${nf0.format((x.prem - 1) * 100)} % über der gemessenen`}</span></th>
      <td class="${cls(x.avg)}">${pct(x.avg)}</td><td class="${cls(x.median)}">${pct(x.median)}</td><td>${nf0.format(x.hit * 100)} %</td><td class="down">${nf0.format(x.total_loss * 100)} %</td>
      <td class="${cls((x.by_period["seit 2025"] || {}).avg)}">${x.by_period["seit 2025"] ? pct(x.by_period["seit 2025"].avg) : "–"}</td></tr>`).join("");
    return `<h3 class="section-head">Paper Modell mit Hebel</h3>
      <div class="card note-card warn"><p><b>Ein Hebel hat das Paper Modell über die ganze Zeit kaum verbessert und seit 2022 deutlich verschlechtert.</b> Ohne Hebel kam das Modell auf ${pct(one.periods.gesamt.cagr)} pro Jahr. Am besten war ein Hebel von ${nf1.format(best.L)} mit ${pct(best.periods.gesamt.cagr)}, bei einem größten Verlust von ${pct(best.max_dd)}. Mit dreifachem Hebel fiel das Depot zwischendurch um ${pct(Math.abs(pm.find((x) => x.L === 3).max_dd), false)} und lag am Ende nur noch bei ${pct(pm.find((x) => x.L === 3).periods.gesamt.cagr)} pro Jahr. Der Grund ist der Schwankungsverlust. Wer nach einem Minus von 50 % wieder bei null sein will, braucht ein Plus von 100 %, und ein Hebel vergrößert genau diese Schwankungen. Dazu kommen die Kreditzinsen, die seit 2023 bei über 6 % lagen und den kleinen Vorsprung des Modells vollständig aufzehrten. Frazzini und Pedersen (2022) finden dasselbe Muster an den Märkten insgesamt, Anlagen mit eingebautem Hebel bringen je Risikoeinheit weniger.</p></div>
      <div class="card table-card" style="margin-top:10px"><table class="bt btc-bt"><thead><tr><th>Depot</th><th>pro Jahr gesamt</th><th>2015 bis 2018</th><th>2019 bis 2021</th><th>2022 bis 2024</th><th>seit 2025</th><th>größter Verlust</th></tr></thead><tbody>${rows}</tbody></table></div>
      <p class="footnote">Die täglichen Renditen des Paper Modells werden mit dem Hebel multipliziert und täglich neu angepasst, so wie es ein Konto mit Kredit oder ein gehebelter Fonds tut. Geliehenes Geld kostet den Leitzins der USA im Jahresschnitt plus 1,5 %. Zum Vergleich der Russell 2000 mit denselben Hebeln. ${fmtDate(h.start)} bis ${fmtDate(h.end)}.</p>
      <h3 class="section-head">Optionen statt Aktien</h3>
      <div class="card note-card warn"><p><b>Calls auf die Aktien des Paper Modells hätten im Schnitt Geld verloren, sobald die Optionen etwas teurer als ganz fair waren.</b> Jeder der ${nf0.format(st.n || 0)} Käufe wurde zusätzlich als Kauf einer Call Option durchgerechnet. Die Aktie selbst brachte in diesen 3 Monaten im Schnitt ${pct(st.avg)}, im Median ${pct(st.median)}. Eine Option auf eine Aktie, die im Jahr typischerweise um ${nf0.format((st.rv_median || 0) * 100)} % schwankt, kostet aber schon für 4 Monate rund ein Achtel des Aktienkurses. Die Aktie muss also kräftig steigen, damit sich der Call lohnt. Im Median verlor ein Call rund die Hälfte seines Werts, ein großer Teil verfiel fast wertlos. Das passt zu den Studien, nach denen gerade Optionen auf kleine, stark schwankende Aktien zu teuer sind (Boyer und Vorkink 2014) und Privatanleger mit Optionen im Schnitt Geld verlieren (Bryzgalova, Pavlova und Sikorskaya 2023).</p></div>
      <div class="card table-card" style="margin-top:10px"><table class="bt btc-bt"><thead><tr><th>Call mit 4 Monaten Laufzeit, nach 3 Monaten verkauft</th><th>Ø je Kauf</th><th>Median</th><th>im Plus</th><th>Totalverlust</th><th>Ø seit 2025</th></tr></thead><tbody>${orows}</tbody></table></div>
      <p class="footnote">Optionspreise sind hier berechnet und nicht gehandelt. Freie historische Optionskurse gibt es nicht, deshalb wurde jede Option mit der Formel von Black und Scholes bewertet. Als Schwankung diente die tatsächliche Schwankung der 60 Handelstage vor dem Kauf, einmal unverändert und einmal 15 % oder 30 % höher, weil Optionen auf kleine Aktien meist über der gemessenen Schwankung gehandelt werden. Kosten 5 % des Optionspreises bei Kauf und bei Verkauf. Viele kleine Firmen haben gar keine handelbaren Optionen, das Ergebnis ist also eher zu freundlich. Als Totalverlust zählt ein Verlust von mehr als 90 %.</p>`;
  }
  function shortHtml(h) {
    if (!h || !h.groups) return "";
    const g3 = (g) => g["3 Monate|spy"], g1 = (g) => g["1 Monat|spy"];
    const all = h.groups[0], a3 = g3(all) || {};
    const best = h.groups.filter((g) => g3(g) && g.topic !== "Zeitraum").reduce((a, b) => (g3(b).excess < g3(a).excess ? b : a));
    const rows = h.groups.map((g) => { const x = g3(g), y = g1(g); if (!x) return ""; return `<tr${g === all ? ' class="bt-sel"' : ""}><th scope="row">${esc(g.name)}<span class="bt-sub">${esc(g.topic || "Grundlage")} · ${nf0.format(g.n)} Fälle</span></th>
      <td class="${y ? (y.excess < 0 ? "up" : "down") : ""}">${y ? pct(y.excess) : "–"}</td><td class="${x.excess < 0 ? "up" : "down"}">${pct(x.excess)}<span class="bt-sub">t ${nf1.format(x.t)}</span></td><td>${pct(x.median)}</td><td>${nf0.format(x.fall * 100)} %</td><td class="down">${nf1.format((g["3 Monate|squeeze"] || 0) * 100)} %</td></tr>`; }).join("");
    const H = ["gesamt", "2015 bis 2018", "2019 bis 2021", "2022 bis 2024", "seit 2025"];
    const hrows = (h.hedges || []).map((x) => `<tr${x.name === "Paper Modell allein" ? ' class="bt-sel"' : ""}><th scope="row">${esc(x.name)}<span class="bt-sub">Schwankung ${pct(x.periods.gesamt.vol, false)} im Jahr</span></th>${H.map((p) => `<td class="${cls(x.periods[p].cagr)}">${pct(x.periods[p].cagr)}</td>`).join("")}<td class="down">${pct(x.periods.gesamt.max_dd)}</td></tr>`).join("");
    const hz = (h.hedges || []).find((x) => x.name === "Nur Verkaufssignale short");
    return `<h3 class="section-head">Insiderverkäufe als Short Signal</h3>
      <div class="card note-card warn"><p><b>${a3.excess < -0.005 ? "Nach Insiderverkäufen liefen die Aktien etwas schwächer als der Markt, für Shorts reicht das kaum." : "Nach Insiderverkäufen liefen die Aktien insgesamt kaum schwächer als der Markt."}</b> Ausgewertet wurden ${nf0.format(h.events)} Verkaufsmeldungen ab 1 Mio. $ aus ${nf0.format(h.companies)} Firmen seit ${fmtDate(h.first)}. Drei Monate nach der Meldung lagen die Aktien im Schnitt ${pct(a3.excess)} gegenüber dem S&amp;P 500, im Median ${pct(a3.median)}. Am deutlichsten war die Gruppe „${esc(best.name)}“ mit ${pct(g3(best).excess)} bei einem t Wert von ${nf1.format(g3(best).t)}. Seit 2023 müssen Insider angeben, ob ein Verkauf lange vorher in einem 10b5-1 Plan festgelegt wurde. Geplante Verkäufe verrieten nichts, spontane Verkäufe dagegen schon, was zu Cohen, Malloy und Pomorski (2012) passt, nach denen nur die nicht routinemäßigen Geschäfte Information tragen. Dieser Zeitraum umfasst allerdings erst knapp drei Jahre. Das deckt sich mit Jeng, Metrick und Zeckhauser (2003) sowie Lakonishok und Lee (2001), nach denen Insider vor allem aus privaten Gründen verkaufen, etwa für Steuern, Häuser oder Streuung, und Verkäufe deshalb wenig über die Zukunft verraten. Ein Short hat außerdem ein unbegrenztes Verlustrisiko, und bei rund ${nf1.format((all["3 Monate|squeeze"] || 0) * 100)} % der Fälle stieg die Aktie in drei Monaten um mehr als 50 %. ${hz ? `Ein Depot, das alle opportunistischen Verkaufssignale gleichgewichtet leerverkauft, kam auf ${pct(hz.periods.gesamt.cagr)} pro Jahr, weil die Aktien zwar etwas schwächer als der Markt, aber meist trotzdem stiegen.` : ""}</p></div>
      <div class="card table-card" style="margin-top:10px"><table class="bt btc-bt"><thead><tr><th>Gruppe</th><th>1 Monat gegenüber S&amp;P 500</th><th>3 Monate gegenüber S&amp;P 500</th><th>Median 3 Monate</th><th>Aktie fiel gegenüber Index</th><th>stieg über 50 %</th></tr></thead><tbody>${rows}</tbody></table></div>
      <p class="footnote">Negativ heißt, die Aktie lief schlechter als der Index, das wäre gut für einen Short und ist grün markiert. Einstieg zum Schlusskurs des Handelstags nach der Meldung, Firmen ab 100 Mio. $ Börsenwert und 5 $ Kurs. Leihgebühren sind nicht abgezogen, bei kleinen und viel leerverkauften Aktien können sie mehrere Prozent im Jahr betragen. Ein t Wert unter minus 2 gilt als statistisch belastbar. Die Angabe zu 10b5-1 Plänen gibt es in den SEC Daten erst seit 2023.</p>
      ${hrows ? `<h3 class="section-head">Paper Modell absichern</h3>
      <div class="card table-card"><table class="bt btc-bt"><thead><tr><th>Depot</th><th>pro Jahr gesamt</th><th>2015 bis 2018</th><th>2019 bis 2021</th><th>2022 bis 2024</th><th>seit 2025</th><th>größter Verlust</th></tr></thead><tbody>${hrows}</tbody></table></div>
      <p class="footnote">Absicherung mit gleichem Betrag auf der Short Seite. Mit dem Russell 2000 short bleibt nur der Vorsprung des Modells gegenüber kleinen Firmen übrig, unabhängig davon, ob der Markt steigt oder fällt. Ohne Leihgebühren und ohne Zinsen auf die Sicherheiten.</p>` : ""}`;
  }
  function stratHtml(h) {
    if (!h || !h.strategies) return "";
    const P = ["gesamt", "2007 bis 2014", "seit 2015"];
    const bh = h.strategies[0];
    const beatOld = h.strategies.slice(1).filter((x) => x.beats_bh["2007 bis 2014"]).length, beatNew = h.strategies.slice(1).filter((x) => x.beats_bh["seit 2015"]).length;
    const rows = h.strategies.map((x) => `<tr${x.key === "BH" ? ' class="bt-sel"' : ""}><th scope="row">${esc(x.name)}<span class="bt-sub">${esc(x.rule)}</span></th>
      ${P.map((p) => { const g = x.periods[p]; return `<td class="${x.key === "BH" ? "" : g.cagr > bh.periods[p].cagr ? "up" : "down"}">${pct(g.cagr)}<span class="bt-sub">Sharpe ${nf2.format(g.sharpe)}</span></td>`; }).join("")}
      <td class="down">${pct(x.periods.gesamt.max_dd)}</td><td>${nf1.format(x.switches_per_year)}</td></tr>`).join("");
    return `<h3 class="section-head">Bekannte Strategien im Test</h3>
      <div class="card note-card ${beatNew ? "" : "warn"}"><p><b>${beatNew ? `${beatNew} von ${h.strategies.length - 1} Strategien schlugen den S&P 500 seit 2015.` : "Seit 2015 schlug keine der bekannten Strategien den S&P 500."}</b> Getestet wurden Strategien, die online häufig als erfolgreich beschrieben werden, alle mit denselben Regeln, Dividenden und 0,1 % Kosten je Umschichtung. Von 2007 bis 2014 lagen noch ${beatOld} vorne, vor allem weil Trendregeln die Finanzkrise 2008 umgingen. Die meisten Strategien wurden genau in dieser Zeit entwickelt und veröffentlicht. Die Jahre seit 2015 sind deshalb der ehrliche Test, und dort lag ${beatNew ? "meist" : "immer"} einfaches Kaufen und Halten vorne. Was die Trendregeln zuverlässig leisteten, waren kleinere Verluste in Crashs.</p></div>
      <div class="card table-card" style="margin-top:10px"><table class="bt btc-bt"><thead><tr><th>Strategie</th><th>pro Jahr gesamt</th><th>2007 bis 2014</th><th>seit 2015</th><th>größter Verlust</th><th>Umschichtungen pro Jahr</th></tr></thead><tbody>${rows}</tbody></table></div>
      <p class="footnote">Kurse von Yahoo Finance mit wieder angelegten Dividenden, ${fmtDate(h.start)} bis ${fmtDate(h.end)}. Signale nutzen nur Schlusskurse bis zum Vortag. Staatsanleihen sind 7 bis 10 jährige US Anleihen (IEF), Tagesgeld sind kurzlaufende US Anleihen (SHY). Der Sharpe Wert misst die Rendite über Tagesgeld je Einheit Schwankung, höher ist besser. Grün heißt besser als Kaufen und Halten im selben Zeitraum.</p>`;
  }
  function winnerHtml(h, mode = "win") {
    if (!h || !h.levels) return "";
    const lv = h.levels.find((l) => l.min === 45) || h.levels[0];
    const vs = lv.variants.filter((v) => ({ win: ["B", "W1", "W2", "W3"], loss: ["B", "L1", "S3", "S12"], add: ["B", "N1", "N2"] }[mode]).includes(v.key));
    if (vs.length < 2) return "";
    const base = vs[0], ext = vs.slice(1);
    const better = ext.filter((v) => v.per_year > base.per_year);
    const K = Object.keys(h.indices);
    const rows = vs.map((v) => `<tr${v.key === "B" ? ' class="bt-sel"' : ""}><th scope="row">${esc(v.name)}<span class="bt-sub">${v.n} Käufe · Ø ${nf0.format(v.avg_days)} Handelstage${v.extended ? ` · ${nf0.format(v.extended * 100)} % ${mode === "win" ? "verlängert" : "länger als 1 Monat"}` : ""}${v.added ? ` · davon ${v.added} Nachkäufe` : ""}</span></th>
      <td class="${cls(v.avg)}">${pct(v.avg)}<span class="bt-sub">Median ${pct(v.median)}</span></td><td class="${cls(v.per_year)}">${pct(v.per_year)}</td>
      ${K.map((k) => `<td>${pct(v.vs[k].per_year)}<span class="bt-sub">geschlagen ${nf0.format(v.vs[k].beat * 100)} %</span></td>`).join("")}</tr>`).join("");
    return `${mode === "add" ? `<h3 class="section-head">Nach 10 % Verlust nachkaufen</h3>
      <div class="card note-card"><p><b>${(() => { const n2 = ext.find((v) => v.key === "N2"); return n2 && n2.per_year > base.per_year ? "Nachkaufen und einen Monat später verkaufen war besser, aber nicht verlässlich." : "Nachkaufen war nicht besser."; })()}</b> Lag eine Aktie nach dem ersten Monat mehr als 10 % im Minus, wurde fiktiv noch einmal derselbe Betrag gekauft. Der Nachkauf bindet zusätzliches Geld und zählt deshalb als eigener Kauf. Pro Jahr gerechnet kam das heutige Modell auf ${pct(base.per_year)}, die Regeln mit Nachkauf auf ${ext.map((v) => pct(v.per_year)).join(" und ")}. Der Vorteil kommt ganz aus dem Monat nach dem Nachkauf. Wie die Tabelle darunter zeigt, schwankt dieser Monat aber stark zwischen den Zeiträumen und ist bei so wenigen Fällen statistisch nicht vom Zufall zu unterscheiden.</p></div>
      ${(lv.rebound || []).length ? `<div class="card table-card" style="margin-top:10px"><table class="bt btc-bt"><thead><tr><th>Monat nach dem Nachkauf</th><th>Fälle</th><th>Ø Rendite</th><th>Median</th><th>im Plus</th><th>gegenüber S&amp;P 500</th></tr></thead><tbody>${lv.rebound.map((r) => `<tr${r.period === "gesamt" ? ' class="bt-sel"' : ""}><th scope="row">${esc(r.period)}</th><td>${r.n}</td><td class="${cls(r.avg)}">${pct(r.avg)}</td><td class="${cls(r.median)}">${pct(r.median)}</td><td>${nf0.format(r.hit * 100)} %</td><td class="${cls(r.excess)}">${pct(r.excess)}<span class="bt-sub">Standardfehler ±${pct(r.se, false)}</span></td></tr>`).join("")}</tbody></table></div>` : ""}
      ` : mode === "win" ? `<h3 class="section-head">Gewinner länger laufen lassen</h3>
      <div class="card note-card ${better.length ? "" : "warn"}"><p><b>${better.length ? `${better.length} von ${ext.length} Regeln waren besser als ein Monat.` : "Keine der Regeln war besser als nach einem Monat zu verkaufen."}</b> Bei allen drei Regeln stieg zwar das Ergebnis je Kauf, weil einzelne starke Aktien länger mitgenommen wurden. Gleichzeitig blieb aber auch mehr Geld in Aktien gebunden, die nach dem guten ersten Monat wieder fielen. Pro Jahr gerechnet kam das heutige Modell auf ${pct(base.per_year)}, die Regeln mit Verlängerung auf ${ext.map((v) => pct(v.per_year)).join(", ")}. Ein guter erster Monat sagte bei diesen Aktien also kaum etwas über die Monate danach.</p></div>
      ` : `<h3 class="section-head">Nur Verlierer halten oder Stop Loss</h3>
      <div class="card note-card ${better.length ? "" : "warn"}"><p><b>${better.length ? `${better.length} von ${ext.length} Regeln waren pro Jahr besser als nach einem Monat zu verkaufen.` : "Keine der Regeln war besser als nach einem Monat zu verkaufen."}</b> Getestet wurde, nach einem Monat nur die Aktien zu behalten, die mehr als 10 % im Minus liegen, bis sie wieder den Kaufkurs erreichen, und alle anderen zu verkaufen. Zum Vergleich steht der umgekehrte Ansatz daneben, ein Stop Loss, der bei 10 % Verlust sofort verkauft. Pro Jahr gerechnet kam das heutige Modell auf ${pct(base.per_year)}, die Regeln auf ${ext.map((v) => pct(v.per_year)).join(", ")}. Das Halten der Verlierer erhöht zwar den Anteil der Käufe im Plus, bindet aber Geld in Aktien, die oft weiter fallen. Der Stop Loss verkauft dagegen viele Aktien im Tief, die sich später wieder erholt hätten.</p></div>
      `}<div class="card table-card" style="margin-top:10px"><table class="bt btc-bt"><thead><tr><th>Regel ab ${lv.min} Punkten</th><th>Ø je Kauf</th><th>pro Jahr gebundenes Kapital</th>${K.map((k) => `<th>${esc(h.indices[k])} gleiche Tage</th>`).join("")}</tr></thead><tbody>${rows}</tbody></table></div>
      <p class="footnote">Die Regeln standen vor dem Test fest. Verlängert wird nur mit Kursen, die am Tag der Entscheidung bekannt waren, höchstens bis 12 Monate. Jeder Kauf wurde über genau dieselben Tage mit drei Indizes verglichen. Der gleich gewichtete S&amp;P 500 und der Russell 2000 der kleineren Firmen sind für Insiderkäufe der fairere Maßstab, weil diese meist bei kleineren Unternehmen vorkommen. ${(() => { const w = vs.flatMap((v) => K.filter((k) => v.per_year > v.vs[k].per_year).map((k) => `${v.key === "B" ? "das heutige Modell" : "„" + v.name + "“"} gegenüber dem ${h.indices[k]}`)); return w.length ? `Vorne lag nur ${w.join(", ")}.` : "Auch gegen diese Indizes lag aber jede Regel zurück."; })()} Signale von ${fmtDate(h.first)} bis ${fmtDate(h.last)}, ohne Kosten.</p>`;
  }
  function holdProfitHtml(h) {
    if (!h || !h.levels) return "";
    const lv = h.levels.find((l) => l.min === 45) || h.levels[0];
    const rows = lv.holds.map((x) => [["fest", "Fest verkaufen"], ["aussitzen", "Verluste aussitzen"]].map(([k, name]) => { const s = x[k]; return `<tr${k === "aussitzen" ? ' class="bt-sel"' : ""}><th scope="row">${x.months} Monate, ${name}<span class="bt-sub">${s.n} Käufe</span></th>
      <td class="${cls(s.avg)}">${pct(s.avg)}<span class="bt-sub">Median ${pct(s.median)}</span></td><td>${nf0.format(s.hit * 100)} %<span class="bt-sub">vor S&amp;P ${nf0.format(s.beat_spy * 100)} %</span></td>
      <td>${nf0.format(s.avg_days)} Tage<span class="bt-sub">längste ${nf0.format(s.max_days)}</span></td><td class="${cls(s.per_year - s.per_year_spy)}">${pct(s.per_year)}<span class="bt-sub">S&amp;P ${pct(s.per_year_spy)}</span></td>
      <td>${s.open ? `${s.open}<span class="bt-sub">Ø ${pct(s.open_avg)}</span>` : "–"}</td></tr>`; }).join("")).join("");
    const better = lv.holds.filter((x) => x.aussitzen.per_year > x.fest.per_year).length;
    const y12 = lv.holds[lv.holds.length - 1];
    const verdict = `<div class="card note-card ${better ? "" : "warn"}"><p><b>${better ? `Aussitzen war bei ${better} von ${lv.holds.length} Haltedauern besser.` : "Aussitzen war bei keiner Haltedauer besser."}</b> Auf den ersten Blick wirkt Aussitzen stärker, weil mehr Käufe im Plus enden. Rechnet man aber auf die Zeit um, in der das Geld gebunden war, kommt fest verkaufen bei ${y12.months} Monaten auf ${pct(y12.fest.per_year)} pro Jahr und Aussitzen nur auf ${pct(y12.aussitzen.per_year)}. Das liegt an den Verlierern, die nie zurückkommen. ${y12.aussitzen.open} Käufe warten bis heute auf den Kaufkurs und liegen im Schnitt bei ${pct(y12.aussitzen.open_avg)}. In dieser Zeit hätte das Geld im Index arbeiten können.</p></div>`;
    return `<h3 class="section-head">Verluste aussitzen statt fest verkaufen</h3>
      ${verdict}
      <div class="card note-card"><p>Gekauft wurde jede Aktie ab ${lv.min} Punkten. Bei „fest verkaufen“ wird sie nach der Haltedauer in jedem Fall verkauft. Bei „Verluste aussitzen“ werden Gewinner nach der Haltedauer verkauft, Verlierer aber so lange gehalten, bis sie wieder mindestens den Kaufkurs erreichen. Entscheidend ist die Rendite pro Jahr des gebundenen Kapitals, denn ausgesessene Verluste binden Geld oft sehr lange.</p></div>
      <div class="card table-card" style="margin-top:10px"><table class="bt btc-bt"><thead><tr><th>Regel</th><th>Ø Ergebnis je Kauf</th><th>im Plus</th><th>Ø Haltedauer</th><th>pro Jahr gebundenes Kapital</th><th>noch offen</th></tr></thead><tbody>${rows}</tbody></table></div>
      <p class="footnote">Ohne Kosten, Kurse von Yahoo Finance, Signale von ${fmtDate(h.first)} bis ${fmtDate(h.last)}, Kurse bis ${fmtDate(h.data_end)}. „Noch offen“ sind Käufe, die bis heute nicht wieder den Kaufkurs erreicht haben, bewertet zum letzten Kurs. Der S&amp;P 500 wurde jeweils über genau dieselben Tage gemessen. Aktien, die nach einer Pleite von der Börse genommen wurden, fehlen bei Yahoo meist. Das schönt besonders das Aussitzen, denn diese Fälle hätten nie wieder den Kaufkurs erreicht.</p>`;
  }
  function holdHtml(h) {
    if (!h || !h.horizons) return "";
    const thrSeg = S.backtest && S.backtest.hold45 ? `<div class="controls"><div class="segmented small" id="holdThr" role="radiogroup" aria-label="Mindestpunktzahl"><button type="button" data-v="40" aria-pressed="${h.min_score === 40}">ab 40 Punkten</button><button type="button" data-v="45" aria-pressed="${h.min_score === 45}">ab 45 Punkten</button>${S.backtest.hold50 ? `<button type="button" data-v="50" aria-pressed="${h.min_score === 50}">ab 50 Punkten</button>` : ""}</div></div>` : "";
    const exs = h.horizons.map((x) => x.all.excess), exLo = Math.min(...exs), exHi = Math.max(...exs);
    const sel = h.horizons.find((x) => x.months === (S.holdSel || 6)) || h.horizons[0];
    const mon = (m) => (m === 1 ? "1 Monat" : `${m} Monate`);
    const best = [...h.horizons].sort((a, b) => b.portfolio.total - a.portfolio.total)[0];
    const anyBeat = h.horizons.some((x) => x.portfolio.total > x.portfolio.spy_total);
    const rows = h.horizons.map((x) => `<tr${x.months === sel.months ? ' class="sel"' : ""}><th scope="row">${mon(x.months)}</th><td>${nf0.format(x.all.n)}</td><td>${pct(x.all.avg)}</td><td>${pct(x.all.avg_spy)}</td><td><span class="${cls(x.all.excess)}">${pct(x.all.excess)}</span></td><td>${nf0.format(x.all.hit * 100)} %</td><td><span class="${cls(x.portfolio.total - x.portfolio.spy_total)}">${pct(x.portfolio.cagr)}</span> zu ${pct(x.portfolio.cagr_spy)}</td></tr>`).join("");
    const W = 640, H = 220, L = 50, R = 12, T = 12, B = 26, c = sel.curve, n = c.length;
    const vals = c.flatMap((x) => x.values).concat([1]);
    const lo = Math.min(...vals) * 0.95, hi = Math.max(...vals) * 1.05;
    const sx = (i) => L + (i / (n - 1)) * (W - L - R), sy = (v) => T + ((hi - v) / (hi - lo)) * (H - T - B);
    let g = "";
    for (let k = 0; k <= 3; k++) { const v = lo + ((hi - lo) * k) / 3, y = sy(v).toFixed(1); g += `<line class="grid" x1="${L}" x2="${W - R}" y1="${y}" y2="${y}"/><text x="${L - 6}" y="${(+y + 4).toFixed(1)}" text-anchor="end">${pct(v - 1)}</text>`; }
    [...new Set(c.map((x) => x.day.slice(0, 4)))].forEach((y, j) => { const i = c.findIndex((x) => x.day.slice(0, 4) === y); if (i > 0 && j % 2 === 1) g += `<text x="${sx(i)}" y="${H - 6}" text-anchor="middle">${y}</text>`; });
    const path = (k) => c.map((x, i) => `${i ? "L" : "M"}${sx(i).toFixed(1)},${sy(x.values[k]).toFixed(1)}`).join("");
    const ex = (a) => (a ? `<span class="${cls(a.excess)}">${pct(a.excess)}</span>` : "–");
    return `<h3 class="section-head">Nur Aktien ab einer Mindestpunktzahl kaufen und halten</h3>${thrSeg}
      <div class="card note-card ${anyBeat ? "" : "warn"}"><p><b>${anyBeat ? "Mindestens eine Haltedauer hätte den S&P 500 geschlagen." : "Keine Haltedauer hätte den S&P 500 geschlagen."}</b> Von ${fmtDate(h.first)} bis ${fmtDate(h.last)} gab es ${nf0.format(h.signals)} Signale mit mindestens ${h.min_score} Punkten in ${nf0.format(h.stocks)} Aktien. Je Kauf lagen die Aktien im Schnitt zwischen ${pct(exLo)} und ${pct(exHi)} vom Index entfernt, aber weniger als die Hälfte hat ihn geschlagen, weil wenige große Gewinner viele Verlierer ausgleichen. Am besten schnitt das Halten über ${mon(best.months)} ab, das Depot wuchs um ${pct(best.portfolio.total)}, der S&amp;P 500 im selben Zeitraum um ${pct(best.portfolio.spy_total)}. Längeres Halten war durchweg besser als häufiges Umschichten.</p></div>
      <div class="card table-card" style="margin-top:10px"><table class="bt"><thead><tr><th>Haltedauer</th><th>Käufe</th><th>Ø je Kauf</th><th>S&amp;P gleiche Zeit</th><th>Unterschied</th><th>besser als Index</th><th>Depot pro Jahr</th></tr></thead><tbody>${rows}</tbody></table></div>
      <div class="controls"><div class="segmented small" id="holdSeg" role="radiogroup" aria-label="Haltedauer">${h.horizons.map((x) => `<button type="button" data-v="${x.months}" aria-pressed="${x.months === sel.months}">${mon(x.months)}</button>`).join("")}</div></div>
      <div class="card chart-card"><svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Depot bei ${mon(sel.months)} Haltedauer gegen S&P 500">${g}
        <path d="${path(1)}" fill="none" stroke="var(--label-2)" stroke-width="1.8" stroke-dasharray="5 4"/><path d="${path(0)}" fill="none" stroke="var(--blue)" stroke-width="2.4" stroke-linejoin="round"/></svg>
        <div class="legend"><span><i style="background:var(--blue)"></i>Depot, ${mon(sel.months)} halten</span><span><i style="background:var(--label-2)"></i>S&amp;P 500</span></div></div>
      <div class="card table-card" style="margin-top:10px"><table class="bt"><thead><tr><th>${mon(sel.months)} halten</th><th>Käufe</th><th>Ø je Kauf</th><th>Unterschied zum Index</th><th>besser als Index</th></tr></thead><tbody>
        <tr><th scope="row">vor 2025, unbekannte Daten</th><td>${sel.before_2025 ? nf0.format(sel.before_2025.n) : "–"}</td><td>${sel.before_2025 ? pct(sel.before_2025.avg) : "–"}</td><td>${ex(sel.before_2025)}</td><td>${sel.before_2025 ? nf0.format(sel.before_2025.hit * 100) + " %" : "–"}</td></tr>
        <tr><th scope="row">ab 2025, enthält die Lernphase</th><td>${sel.since_2025 ? nf0.format(sel.since_2025.n) : "–"}</td><td>${sel.since_2025 ? pct(sel.since_2025.avg) : "–"}</td><td>${ex(sel.since_2025)}</td><td>${sel.since_2025 ? nf0.format(sel.since_2025.hit * 100) + " %" : "–"}</td></tr></tbody></table></div>
      <p class="footnote">Jede Aktie wurde zum Monatsanfang nach Erreichen von ${h.min_score} Punkten gekauft und nach der Haltedauer verkauft. Eine Aktie im Depot wird erst nach Ablauf der Haltedauer erneut gekauft. Alle offenen Positionen sind gleich gewichtet. Beste Einzelkäufe bei ${mon(sel.months)}: ${sel.best.map((t) => `${t.ticker} ${pct(t.ret)}`).join(", ")}. Schlechteste: ${sel.worst.map((t) => `${t.ticker} ${pct(t.ret)}`).join(", ")}. Ohne Kosten und Steuern.</p>`;
  }
  document.addEventListener("pointerdown", (e) => {
    const bt = e.target.closest("#holdSeg button, #holdThr button");
    if (!bt || !S.backtest || !S.backtest.hold) return;
    if (bt.closest("#holdThr")) S.holdThr = +bt.dataset.v; else S.holdSel = +bt.dataset.v;
    $("holdBox").innerHTML = holdHtml(curHold());
    segmented($("holdSeg"), () => {});
    segmented($("holdThr"), () => {});
  });
  function researchHtml(r) {
    if (!r || !r.curve) return "";
    const wf = r.walk_forward, eq = r.equal_weight, ib = r.in_sample_best;
    const W = 640, H = 240, L = 50, R = 12, T = 12, B = 26, n = r.curve.length;
    const vals = r.curve.flatMap((x) => x.values).concat([1]);
    const lo = Math.min(...vals) * 0.97, hi = Math.max(...vals) * 1.03;
    const sx = (i) => L + (i / (n - 1)) * (W - L - R), sy = (v) => T + ((hi - v) / (hi - lo)) * (H - T - B);
    let g = "";
    for (let k = 0; k <= 3; k++) { const v = lo + ((hi - lo) * k) / 3, y = sy(v).toFixed(1); g += `<line class="grid" x1="${L}" x2="${W - R}" y1="${y}" y2="${y}"/><text x="${L - 6}" y="${(+y + 4).toFixed(1)}" text-anchor="end">${pct(v - 1)}</text>`; }
    [...new Set(r.curve.map((x) => x.day.slice(0, 4)))].forEach((y, j) => { const i = r.curve.findIndex((x) => x.day.slice(0, 4) === y); if (i > 0 && j % 2 === 0) g += `<text x="${sx(i)}" y="${H - 6}" text-anchor="middle">${y}</text>`; });
    const cols = ["var(--blue)", "var(--label-2)", "#ff9f0a"], dash = ["", "5 4", ""];
    const lines = [1, 2, 0].map((k) => `<path d="${r.curve.map((x, i) => `${i ? "L" : "M"}${sx(i).toFixed(1)},${sy(x.values[k]).toFixed(1)}`).join("")}" fill="none" stroke="${cols[k]}" stroke-width="${k ? 1.6 : 2.4}" ${dash[k] ? `stroke-dasharray="${dash[k]}"` : ""}/>`).join("");
    const verdict = r.robust
      ? `Ja. Mit der Walk Forward Methode lag das Modell ${pct(wf.total)} gegenüber ${pct(wf.spy_total)} beim S&P 500, und zwar auch ohne seinen besten Monat.`
      : r.beats_spy
        ? `Nur knapp und nicht belastbar. Mit der Walk Forward Methode kam das Modell auf ${pct(wf.total)} gegenüber ${pct(wf.spy_total)} beim S&P 500, ohne seinen besten Monat lag es aber hinter dem Index.`
        : `Nein. Mit der Walk Forward Methode, bei der jedes Jahr echte Zukunft für das Modell ist, kam es auf ${pct(wf.total)}. Der S&P 500 erreichte im selben Zeitraum ${pct(wf.spy_total)}.`;
    const rows = r.walk_forward_years.map((c) => `<tr><th scope="row">${c.year}</th><td><span class="${cls(c.test.total - c.test.spy_total)}">${pct(c.test.total)}</span></td><td>${pct(c.test.spy_total)}</td><td class="wrapcell">${esc(factorList(c.weights))}</td></tr>`).join("");
    return `<h3 class="section-head">Forschung seit ${r.start.slice(0, 4)}: Lässt sich der S&amp;P 500 schlagen?</h3>
      <div class="card note-card ${r.robust ? "" : "warn"}"><p><b>${verdict}</b> Für jedes Jahr ab ${r.walk_forward_years[0].year} wurden die besten Gewichte nur mit den ${r.train_years} Jahren davor bestimmt und dann unverändert auf das Jahr angewendet. Getestet wurden ${nf0.format(r.combinations)} Kombinationen aus Insiderkäufen, ungewöhnlichen Insiderkäufen, CEO und CFO Käufen, großen Investoren, 200 Tage Linie, RSI, Momentum, kurzfristiger Umkehr und niedriger Schwankung.</p></div>
      <div class="summary">
        <div class="tile"><div class="k">Walk Forward Modell</div><div class="v ${cls(wf.total - wf.spy_total)}">${pct(wf.total)}</div><div class="s">${nf0.format(wf.hit * wf.months)} von ${wf.months} Monaten vor dem Index</div></div>
        <div class="tile"><div class="k">S&amp;P 500</div><div class="v ${cls(wf.spy_total)}">${pct(wf.spy_total)}</div><div class="s">gleicher Zeitraum</div></div>
        <div class="tile"><div class="k">Alle Kandidaten gleich gewichtet</div><div class="v ${cls(eq.total)}">${pct(eq.total)}</div><div class="s">ohne jede Auswahl, als Vergleich</div></div></div>
      <div class="card chart-card" style="margin-top:10px"><svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Walk Forward Modell gegen S&P 500">${g}${lines}</svg>
        <div class="legend">${r.curve_labels.map((l, k) => `<span><i style="background:${cols[k]}"></i>${esc(l)}</span>`).join("")}</div></div>
      <div class="card table-card" style="margin-top:10px"><table class="bt"><thead><tr><th>Jahr</th><th>Modell</th><th>S&amp;P 500</th><th>Gewählte Faktoren aus den drei Jahren davor</th></tr></thead><tbody>${rows}</tbody></table></div>
      <p class="footnote">Zum Vergleich: Die beste feste Kombination über den gesamten Zeitraum (${esc(factorList(ib.weights))}) hätte ${pct(ib.stats.total)} erreicht. Sie wurde aber nachträglich mit Kenntnis aller Ergebnisse ausgesucht und sagt deshalb nichts über die Zukunft. Dass die gewählten Faktoren von Jahr zu Jahr wechseln, zeigt, wie instabil die Zusammenhänge sind. Datenbasis ${nf0.format(r.observations)} Fälle aus ${nf0.format(r.insider_rows)} Insiderkäufen und ${nf0.format(r.f13_filings)} 13F Meldungen, je Monat die 60 Aktien mit den stärksten Signalen, Kurse von Yahoo Finance, ohne Kosten. Aktien, die inzwischen von der Börse verschwunden sind, fehlen.</p>`;
  }
  function fiveYearHtml(f) {
    if (!f || !f.curve || !f.curve.length) return "";
    const pp = (x) => `${x > 0.0005 ? "+" : x < -0.0005 ? "−" : ""}${nf1.format(Math.abs(x * 100))}`;
    const t = f.total, o = f.out_of_sample_before_2025;
    const W = 640, H = 230, L = 50, R = 12, T = 12, B = 26, n = f.curve.length;
    const vals = f.curve.flatMap((x) => x.values).concat([1]);
    const lo = Math.min(...vals) * 0.97, hi = Math.max(...vals) * 1.03;
    const sx = (i) => L + (i / (n - 1)) * (W - L - R), sy = (v) => T + ((hi - v) / (hi - lo)) * (H - T - B);
    let g = "";
    for (let k = 0; k <= 3; k++) { const v = lo + ((hi - lo) * k) / 3, y = sy(v).toFixed(1); g += `<line class="grid" x1="${L}" x2="${W - R}" y1="${y}" y2="${y}"/><text x="${L - 6}" y="${(+y + 4).toFixed(1)}" text-anchor="end">${pct(v - 1)}</text>`; }
    const yrs = [...new Set(f.curve.map((x) => x.day.slice(0, 4)))];
    yrs.forEach((y) => { const i = f.curve.findIndex((x) => x.day.slice(0, 4) === y); if (i > 0) g += `<line x1="${sx(i)}" x2="${sx(i)}" y1="${T}" y2="${H - B}" stroke="var(--sep)"/><text x="${sx(i) + 3}" y="${H - 6}">${y}</text>`; });
    const i25 = f.curve.findIndex((x) => x.day >= "2025-03-01"), i26 = f.curve.findIndex((x) => x.day >= "2026-01-01");
    if (i25 > 0 && i26 > i25) g += `<rect x="${sx(i25)}" y="${T}" width="${sx(i26) - sx(i25)}" height="${H - T - B}" fill="#ff9f0a" opacity=".1"/><text x="${(sx(i25) + sx(i26)) / 2}" y="${T + 12}" text-anchor="middle" style="fill:#c93400">Lernphase</text>`;
    const path = (k) => f.curve.map((x, i) => `${i ? "L" : "M"}${sx(i).toFixed(1)},${sy(x.values[k]).toFixed(1)}`).join("");
    const beat = t.total > t.spy_total, beatO = o && o.total > o.spy_total;
    const verdict = beatO
      ? `In den Jahren vor der Kalibrierung, die das Modell nie gesehen hat, lag es mit ${pct(o.total)} vor dem S&P 500 mit ${pct(o.spy_total)}.`
      : `In den Jahren vor der Kalibrierung, die das Modell nie gesehen hat, lag es mit ${pct(o.total)} hinter dem S&P 500 mit ${pct(o.spy_total)}.`;
    const rows = f.years.map((y) => `<tr${y.calibration ? ' class="sel"' : ""}><th scope="row">${y.year}${y.calibration ? " · enthält die Lernphase" : ""}</th><td><span class="${cls(y.total)}">${pct(y.total)}</span></td><td>${pct(y.spy_total)}</td><td><span class="${cls(y.total - y.spy_total)}">${pp(y.total - y.spy_total)}</span></td><td>${nf0.format(y.hit * y.months)} von ${y.months}</td></tr>`).join("");
    return `<h3 class="section-head">Langzeittest über fünf Jahre</h3>
      <div class="card note-card ${beatO ? "" : "warn"}"><p><b>${verdict}</b> Über den ganzen Zeitraum seit ${fmtDate(f.start)} kam das Modell auf ${pct(t.total)}, der S&amp;P 500 auf ${pct(t.spy_total)}. Es hat den Index in ${nf0.format(t.hit * t.months)} von ${t.months} Monaten geschlagen. Der größte zwischenzeitliche Verlust lag bei ${pct(f.max_drawdown)}, beim S&amp;P 500 bei ${pct(f.max_drawdown_spy)}.</p></div>
      <div class="summary">
        <div class="tile"><div class="k">Modell seit ${fmtDate(f.start)}</div><div class="v ${cls(t.total)}">${pct(t.total)}</div><div class="s">Top 10, monatlich neu, ohne Kosten</div></div>
        <div class="tile"><div class="k">S&amp;P 500</div><div class="v ${cls(t.spy_total)}">${pct(t.spy_total)}</div><div class="s">gleicher Zeitraum</div></div>
        <div class="tile"><div class="k">Vor der Lernphase</div><div class="v ${cls(o.total - o.spy_total)}">${pp(o.total - o.spy_total)} Punkte</div><div class="s">Prozentpunkte Unterschied zum Index, Dez. 2021 bis Feb. 2025</div></div></div>
      <div class="card chart-card" style="margin-top:10px"><svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Fünf Jahre Modell gegen S&P 500">${g}
        <path d="${path(1)}" fill="none" stroke="var(--label-2)" stroke-width="1.8" stroke-dasharray="5 4"/><path d="${path(0)}" fill="none" stroke="var(--blue)" stroke-width="2.4" stroke-linejoin="round"/></svg>
        <div class="legend"><span><i style="background:var(--blue)"></i>Aktuelles Modell</span><span><i style="background:var(--label-2)"></i>S&amp;P 500</span><span>orange markiert die Lernphase</span></div></div>
      <div class="card table-card" style="margin-top:10px"><table class="bt"><thead><tr><th>Jahr</th><th>Modell</th><th>S&amp;P 500</th><th>Unterschied in Prozentpunkten</th><th>Monate vorn</th></tr></thead><tbody>${rows}</tbody></table></div>
      <p class="footnote">Getestet mit den heutigen Gewichten an ${nf0.format(f.observations)} Fällen aus ${nf0.format(f.insider_rows)} Insiderkäufen und ${nf0.format(f.f13_filings)} 13F Meldungen. Kongresstrades fehlen, weil sie im aktuellen Modell kein Gewicht haben. Je Monat wurden die 60 Aktien mit den stärksten Insider und Investorensignalen bewertet, nur aus ihnen wählt das Modell seine zehn Favoriten. Aktien, die inzwischen von der Börse verschwunden sind, fehlen, das schönt das Ergebnis eher.</p>`;
  }
  function calibHtml(c) {
    if (!c) return "";
    const W = 640, H = 210, L = 46, R = 12, T = 12, B = 26, n = c.test_curve.length;
    const vals = c.test_curve.flatMap((x) => [x.values[0], x.values[2]]).concat([1]);
    const lo = Math.min(...vals) * 0.98, hi = Math.max(...vals) * 1.02;
    const sx = (i) => L + (n > 1 ? i / (n - 1) : 0) * (W - L - R), sy = (v) => T + ((hi - v) / (hi - lo)) * (H - T - B);
    const cols = ["var(--blue)", "var(--label-3)", "var(--label-2)"], dash = ["", "", "5 4"];
    let g = "";
    for (let k = 0; k <= 3; k++) { const v = lo + ((hi - lo) * k) / 3, y = sy(v).toFixed(1); g += `<line class="grid" x1="${L}" x2="${W - R}" y1="${y}" y2="${y}"/><text x="${L - 6}" y="${(+y + 4).toFixed(1)}" text-anchor="end">${pct(v - 1)}</text>`; }
    [0, n - 1].forEach((i, j) => { g += `<text x="${sx(i).toFixed(1)}" y="${H - 6}" text-anchor="${j ? "end" : "start"}">${fmtDate(c.test_curve[i].day)}</text>`; });
    const lines = [2, 0].map((k) => `<path d="${c.test_curve.map((x, i) => `${i ? "L" : "M"}${sx(i).toFixed(1)},${sy(x.values[k]).toFixed(1)}`).join("")}" fill="none" stroke="${cols[k]}" stroke-width="${k ? 1.8 : 2.4}" ${dash[k] ? `stroke-dasharray="${dash[k]}"` : ""}/>`).join("");
    const names = { insider: "Insider", inst: "Investoren", congress: "Kongress", sma200: "200 Tage Linie", rsi: "RSI", macd: "MACD", pnf: "Point and Figure", extreme: "Abzug starke Bewegung", require_above_200: "Nur über 200 Tage Linie" };
    const fw = (v) => (v === true ? "ja" : v === false ? "nein" : nf1.format(v) + " ×");
    const tn = c.test_result.new, to = c.test_result.old;
    const verdict = c.robust
      ? `In der Prüfphase lag das Modell mit ${pct(tn.total)} vor dem S&P 500 mit ${pct(tn.spy_total)}, und zwar auch ohne seinen besten Monat.`
      : c.beats_spy
        ? `In der Prüfphase lag das Modell mit ${pct(tn.total)} knapp vor dem S&P 500 mit ${pct(tn.spy_total)}. Dieser Vorsprung stammt aber aus einem einzigen Monat mit ${pct(tn.best_month_excess)} Mehrrendite. In den übrigen Monaten lag das Modell im Schnitt ${pct(Math.abs(tn.avg_excess_without_best), false)} pro Monat ${tn.avg_excess_without_best < 0 ? "hinter" : "vor"} dem Index und hat ihn nur in ${nf0.format(tn.hit * tn.months)} von ${tn.months} Monaten geschlagen. Das Ergebnis ist deshalb nicht belastbar.`
        : `Das Modell hat den S&P 500 in der Prüfphase nicht geschlagen, es kam auf ${pct(tn.total)} gegenüber ${pct(tn.spy_total)}.`;
    const stab = c.top_configs_test_median > 0
      ? `Die 20 besten Kombinationen aus der Lernphase lagen in der Prüfphase im Median ${pct(c.top_configs_test_median)} pro Monat vor dem Index. Das Ergebnis ist also nicht nur einer zufällig passenden Kombination zu verdanken.`
      : `Die 20 besten Kombinationen aus der Lernphase lagen in der Prüfphase im Median ${pct(c.top_configs_test_median)} pro Monat hinter dem Index. Was in der Lernphase gut aussah, hat sich in der Prüfphase also nicht wiederholt.`;
    return `<h3 class="section-head">Aktuelles Modell im Test mit getrennter Prüfphase</h3>
      <div class="card note-card ${c.robust ? "" : "warn"}"><p><b>${verdict}</b> ${stab}</p></div>
      <div class="summary">
        <div class="tile"><div class="k">Lernphase</div><div class="v sm2">${fmtDate(c.train[0])} bis ${fmtDate(c.train[1])}</div><div class="s">${nf0.format(c.combinations)} Kombinationen getestet</div></div>
        <div class="tile"><div class="k">Prüfphase, Modell</div><div class="v ${cls(tn.total)}">${pct(tn.total)}</div><div class="s">${pct(tn.avg_excess)} je Monat gegenüber dem Index</div></div>
        <div class="tile"><div class="k">Prüfphase, S&amp;P 500</div><div class="v ${cls(tn.spy_total)}">${pct(tn.spy_total)}</div><div class="s">${fmtDate(c.test[0])} bis ${fmtDate(c.test[1])}</div></div></div>
      <div class="card chart-card" style="margin-top:10px"><svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Prüfphase neues Modell, altes Modell und S&P 500">${g}${lines}</svg>
        <div class="legend">${c.curve_labels.map((l, k) => (k === 1 ? "" : `<span><i style="background:${cols[k]}"></i>${esc(k === 0 ? "Aktuelles Modell" : l)}</span>`)).join("")}<span>nur Prüfphase</span></div></div>
      <div class="card table-card" style="margin-top:10px"><table class="bt"><thead><tr><th>Gewicht im Modell</th><th>Wert</th></tr></thead><tbody>
        ${Object.keys(names).map((k) => `<tr><th scope="row">${names[k]}</th><td>${fw(c.best_weights[k])}</td></tr>`).join("")}
        <tr><th scope="row">Prüfphase gesamt</th><td>${pct(tn.total)}</td></tr>
        <tr><th scope="row">Prüfphase Monate vor dem Index</th><td>${nf0.format(tn.hit * 100)} % (${nf0.format(tn.hit * tn.months)} von ${tn.months})</td></tr></tbody></table></div>
      <p class="footnote">Die Gewichte wurden nur mit den Daten der Lernphase bestimmt und danach unverändert auf die Prüfphase angewendet. Gekauft werden jeweils die zehn Aktien mit den meisten Punkten zum Monatsanfang, gehalten für einen Monat, ohne Kosten. Die Lernphase umfasst nur zehn Monate, auch ein gutes Ergebnis in der Prüfphase kann deshalb Zufall sein.</p>`;
  }
  function initBacktest(b) {
    if (!b || !b.curve || !b.curve.length) { $("btBox").innerHTML = `<p class="empty">Der Backtest wird beim nächsten monatlichen Lauf erstellt.</p>`; return; }
    const c = b.calibration;
    const fy = b.fiveyear;
    if (!$("sigVerdict")) { /* verdict box removed */ } else if (fy && fy.out_of_sample_before_2025) {
      const o = fy.out_of_sample_before_2025;
      $("sigVerdict").textContent = o.total > o.spy_total
        ? `Im Langzeittest an den Jahren 2021 bis 2025, die das Modell nie gesehen hat, lag es mit ${pct(o.total)} vor dem S&P 500 mit ${pct(o.spy_total)}. Das ist aber kein Beweis für die Zukunft.`
        : `Im Langzeittest an den Jahren 2021 bis Anfang 2025, die das Modell nie gesehen hat, kam es auf ${pct(o.total)}, der S&P 500 dagegen auf ${pct(o.spy_total)}. Das Modell taugt damit nicht als Kaufgrundlage, nutze die Liste höchstens zur Beobachtung.`;
    } else if (c) {
      const tn = c.test_result.new;
      $("sigVerdict").textContent = c.robust
        ? `Im Test an Daten, die das Modell vorher nicht kannte, lag es mit ${pct(tn.total)} vor dem S&P 500 mit ${pct(tn.spy_total)}, das ist aber kein Beweis für die Zukunft.`
        : `Im Test an Daten, die das Modell vorher nicht kannte, kam es auf ${pct(tn.total)} gegenüber ${pct(tn.spy_total)} beim S&P 500. Der Vorsprung stammt aber aus einem einzigen Monat und ist nicht belastbar.`;
    }
    const fmtM = (m) => m ? `<span class="${cls(m.excess)}">${pct(m.excess)}</span>` : "–";
    const row = (r) => `<tr><th scope="row">${esc(r.name)}</th><td>${r.m1 ? nf0.format(r.m1.n) : "–"}</td><td>${r.m1 ? pct(r.m1.avg) : "–"}</td><td>${fmtM(r.m1)}</td><td>${r.m1 ? nf0.format(r.m1.hit * 100) + " %" : "–"}</td><td>${fmtM(r.m3)}</td><td>${r.m3 ? nf0.format(r.m3.hit * 100) + " %" : "–"}</td></tr>`;
    const head = `<thead><tr><th>Signal</th><th>Fälle</th><th>Ø 1 Monat</th><th>vs. S&amp;P 1M</th><th>Treffer 1M</th><th>vs. S&amp;P 3M</th><th>Treffer 3M</th></tr></thead>`;
    requestAnimationFrame(() => { segmented($("holdSeg"), () => {}); segmented($("holdThr"), () => {}); });
    $("btBox").innerHTML = `
      ${variantsHtml(S.variants)}
      ${kgvHtml(S.kgv)}
      ${holdProfitHtml(S.holdProfit)}
      ${winnerHtml(S.winner)}
      ${winnerHtml(S.winner, "loss")}
      ${winnerHtml(S.winner, "add")}
      ${newerHtml(S.newer)}
      ${paperHtml(S.paper)}
      ${extHtml(S.ext)}
      ${idtHtml(S.idt)}
      ${litHtml(S.lit)}
      ${techHtml(S.techT)}
      ${leverHtml(S.lev)}
      ${shortHtml(S.shortT)}
      ${stratHtml(S.strat)}
      <div id="holdBox">${holdHtml(curHold())}</div>
      ${researchHtml(b.research)}
      ${fiveYearHtml(b.fiveyear)}
      ${calibHtml(c)}
      ${rotTestHtml(b.rotation)}
      <h3 class="section-head">Ergebnis je Signal und Analysetool</h3>
      <div class="card table-card"><table class="bt">${head}<tbody>${b.tools.map(row).join("")}</tbody></table></div>
      <p class="footnote">Getestet wurde zu jedem Monatsanfang seit ${fmtDate(b.period[0])} mit genau den Daten, die an diesem Tag öffentlich waren. „vs. S&amp;P“ ist die durchschnittliche Mehrrendite gegenüber dem S&amp;P 500 ETF über 21 beziehungsweise 63 Handelstage, „Treffer“ der Anteil der Fälle, die den Index geschlagen haben. Nicht enthalten sind Nachrichten, weil es keine historischen Schlagzeilen gibt, Handelskosten und Steuern. Aktien, die inzwischen von der Börse verschwunden sind, fehlen, das schönt die Ergebnisse etwas. Der Zeitraum ist mit knapp zwei Jahren kurz, die Zahlen sind deshalb statistisch unsicher.</p>`;
    // backtest figures for the separate list "Insider kaufen gegen den Markt"
    const v = b.rotation && b.rotation.variants.find((x) => x.name.startsWith("Bonus für Insiderkäufe gegen"));
    const base = b.rotation && b.rotation.variants[0];
    $("contraNote").innerHTML = v ? `<p>Insider kaufen hier Aktien, obwohl der Sektor im letzten Monat schwächer lief als der S&amp;P 500. Im Backtest hätte ein Bonus für solche Käufe das Modell in der Prüfphase von Januar bis Oktober 2026 von ${pct(base.test.total)} auf ${pct(v.test.total)} verbessert, im Schnitt ${pct(v.test.avg_excess)} pro Monat gegenüber dem Index. In der Lernphase 2025 war dieselbe Regel aber schlechter als das Modell ohne Bonus (${pct(v.train.avg_excess)} gegenüber ${pct(base.train.avg_excess)} pro Monat), und ohne den besten Monat lag sie mit ${pct(v.test.avg_excess_without_best)} pro Monat hinter dem Index. Deshalb fließt sie nicht in die Punkte ein. Die Liste ist eine Beobachtungsliste, um zu sehen, ob sich das Muster in den nächsten Monaten bestätigt.</p>` : `<p>Insider kaufen hier Aktien, obwohl der Sektor im letzten Monat schwächer lief als der S&amp;P 500.</p>`;
  }
  function openSignal(tk) {
    const p = [...S.sig.buys, ...(S.sig.contra || []), ...S.sig.warnings].find((x) => x.ticker === tk);
    if (!p) return;
    const bars = COMP.map(([k, n, max]) => {
      const v = p.components[k] || 0, w = Math.min(100, (Math.abs(v) / max) * 100);
      return `<div class="comp"><span class="k">${n}</span><span class="track"><i class="${v < 0 ? "neg" : ""}" style="width:${w}%"></i></span><span class="v ${cls(v)}">${v > 0 ? "+" : v < 0 ? "−" : ""}${nf0.format(Math.abs(v))}</span></div>`;
    }).join("");
    openSheet({
      key: "signal:" + tk, avatar: tk.slice(0, 4), avatarCls: "co", title: p.name, meta: `${tk} · ${p.rating} · ${nf0.format(p.score)} Punkte`,
      body: `<div class="metrics">
        <div class="metric"><div class="k">Kurs</div><div class="v">${price(p.price)}</div><div class="s">letzter Schlusskurs</div></div>
        <div class="metric"><div class="k">3 Monate</div><div class="v ${cls(p.change_3m)}">${pct(p.change_3m)}</div><div class="s">Kursveränderung</div></div>
        <div class="metric"><div class="k">200 Tage Linie</div><div class="v ${cls(p.dist_200)}">${pct(p.dist_200)}</div><div class="s">${p.above_200 ? "darüber" : "darunter"}</div></div>
        <div class="metric"><div class="k">Seit dem Signal</div><div class="v ${cls(p.since_signal)}">${pct(p.since_signal)}</div><div class="s">${p.first_signal ? "bekannt seit " + fmtDate(p.first_signal) : "–"}</div></div></div>
        ${p.short ? `<div class="card note-card ${p.short.dtc >= 8 ? "warn" : ""}"><p><b>Leerverkäufe laut FINRA:</b> ${nf0.format(p.short.short)} Aktien sind leerverkauft. Bei durchschnittlichem Handelsvolumen bräuchte es ${nf1.format(p.short.dtc)} Tage, um alle Positionen einzudecken${p.short.change ? `, zur Vorperiode ${pct(p.short.change)}` : ""}. ${p.short.dtc >= 8 ? "Das ist viel und zeigt, dass Profis auf fallende Kurse setzen." : "Das ist unauffällig."}</p></div>` : ""}
        ${p.contra ? `<div class="card note-card contra-note"><p><b>Insider kaufen gegen den Markt.</b> Der Sektor ${esc(p.sector_etf || p.sector || "")} lief im letzten Monat ${pct(Math.abs(p.sector_rel1m), false)} schlechter als der S&amp;P 500, trotzdem haben Insider dieser Firma gekauft.</p></div>` : ""}
        ${(() => { const g = (S.pmGrades || {})[tk]; return g ? `<div class="card note-card ${g.fit ? "" : "warn"}"><p><b>Paper Modell, ${esc(g.grade)}.</b> ${esc(g.why)}${g.cap ? ` Börsenwert etwa ${money(g.cap)}.` : ""} ${paperEv(g)}${g.fit && g.days_left != null ? ` Im Musterdepot des Modells ist die Position seit dem Einstieg ${pct(g.ret)} gelaufen und wird noch ${nf0.format(g.days_left)} Handelstage gehalten.` : ""}</p></div>` : ""; })()}
        ${companyCard(tk, p.name)}
        <h3 class="section-head">Punkte nach Quelle</h3><div class="card comps">${bars}</div>
        ${p.tech ? `<h3 class="section-head">Technische Analyse</h3><div class="tech-grid">
          <div class="metric"><div class="k">200 Tage Linie</div><div class="v sm"><span class="pill ${FLAG[p.tech.flags.sma200 || "neutral"][1]}">${FLAG[p.tech.flags.sma200 || "neutral"][0]}</span></div><div class="s">${pct(p.dist_200)} Abstand</div></div>
          <div class="metric"><div class="k">RSI 14</div><div class="v sm"><span class="pill ${FLAG[p.tech.flags.rsi || "neutral"][1]}">${FLAG[p.tech.flags.rsi || "neutral"][0]}</span></div><div class="s">Wert ${p.tech.rsi == null ? "–" : nf0.format(p.tech.rsi)}</div></div>
          <div class="metric"><div class="k">MACD 12/26/9</div><div class="v sm"><span class="pill ${FLAG[p.tech.flags.macd || "neutral"][1]}">${FLAG[p.tech.flags.macd || "neutral"][0]}</span></div><div class="s">Histogramm ${p.tech.macd_hist == null ? "–" : nf2.format(p.tech.macd_hist)}</div></div>
          <div class="metric"><div class="k">Point and Figure</div><div class="v sm"><span class="pill ${FLAG[p.tech.flags.pnf || "neutral"][1]}">${FLAG[p.tech.flags.pnf || "neutral"][0]}</span></div><div class="s">${p.tech.pnf && p.tech.pnf.current ? "aktuell " + p.tech.pnf.current + " Säule" : "kein Signal"}</div></div></div>
          <div class="card chart-card pnf-card">${pnfChart(p.tech.pnf)}</div>` : ""}
        <h3 class="section-head">Nachrichten der letzten 14 Tage</h3>
        <ol class="list trades">${(p.news || []).length ? p.news.map((n) => `<li class="trow"><div class="top"><span class="pill ${n.tone > 0 ? "add" : n.tone < 0 ? "out" : "same"}">${n.tone > 0 ? "positiv" : n.tone < 0 ? "negativ" : "neutral"}</span><a class="asset wrap2" style="color:var(--label);font-size:.9375rem" href="${esc(n.link)}" target="_blank" rel="noopener">${esc(n.title)}</a></div><div class="sub">${esc(n.publisher)} · ${new Date(n.time).toLocaleString("de-DE", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" })} Uhr</div></li>`).join("") : `<li class="empty">Keine aktuellen Schlagzeilen gefunden.</li>`}</ol>
        <h3 class="section-head">Begründung</h3><ol class="list reasons">${p.reasons.map((r) => `<li>${esc(r)}</li>`).join("")}</ol>
        `,
    });
  }

  // ================================================================ NEWS
  const AREA_CLS = { "Märkte": "same", "Kongress": "new", "Insider": "add", "Deutschland": "add", "Investoren": "new", "Trump": "cut", "Kauftipps": "add", "Krypto": "cut", "News": "same" };
  const timeDe = (iso) => new Date(iso).toLocaleString("de-DE", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" }) + " Uhr";
  const toneTag = (t) => `<span class="pill ${t > 0 ? "add" : t < 0 ? "out" : "same"}">${t > 0 ? "positiv" : t < 0 ? "negativ" : "neutral"}</span>`;
  function initNews(d, r) {
    S.news = d; S.recap = r;
    subtitles.news = d ? updatedText(d.updated, " · Schlagzeilen von Yahoo Finance") : "Noch keine Nachrichten vorhanden";
    if (S.view === "news") $("subtitle").textContent = subtitles.news;
    // recap
    if (!r || !r.items) $("recapBox").innerHTML = `<p class="empty">Der Rückblick entsteht beim nächsten täglichen Lauf.</p>`;
    else {
      const rows = (items) => items.map((i) => `<li><button type="button" class="recap-row" data-goto="${esc(i.view)}"><span class="pill ${AREA_CLS[i.area] || "same"}">${esc(i.area)}</span><span class="recap-text">${esc(i.text)}</span>${chevron}</button></li>`).join("");
      const hist = (r.history || []).filter((h) => h.items && h.items.length);
      $("recapBox").innerHTML = `<div class="card"><ol class="recap-list">${rows(r.items)}</ol></div>
        <p class="footnote">Verglichen mit dem Stand vom ${fmtDate(r.since)}. Neue Meldungen sind solche, die beim letzten Lauf noch nicht auf der Seite standen.</p>
        ${hist.length ? `<details class="card recap-hist"><summary>Frühere Tage</summary>${hist.map((h) => `<h3 class="section-head">${fmtDate(h.date)}</h3><ol class="recap-list">${rows(h.items)}</ol>`).join("")}</details>` : ""}`;
    }
    if (!d) { $("themeBox").innerHTML = `<p class="empty">Die Themen werden beim nächsten täglichen Lauf berechnet.</p>`; $("feedList").innerHTML = ""; $("feedMore").hidden = true; return; }
    // themes
    $("themeBox").innerHTML = (d.themes || []).map(themeCard).join("");
    $("themeHead").hidden = !(d.themes || []).length;
    // feed categories
    const cats = [...new Set(d.items.flatMap((i) => i.cats))];
    $("feedCat").innerHTML = `<option value="">Alle Meldungen</option>` + cats.map((c) => `<option value="${esc(c)}"${S.feedCat === c ? " selected" : ""}>${esc(c)}</option>`).join("");
    S.feedShown = 40; renderFeed();
    renderReact();
  }
  const WD = ["Sonntag", "Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag"];
  function renderCalendar(c) {
    const box = $("calBox");
    if (!c || !c.days || !c.days.length) { box.innerHTML = `<p class="empty">Der Kalender entsteht beim nächsten täglichen Lauf.</p>`; return; }
    const today = new Date().toLocaleDateString("sv-SE", { timeZone: "Europe/Berlin" });
    const dayLabel = (ds) => { const d = new Date(ds + "T12:00:00"); return `${WD[d.getDay()]}, ${d.getDate()}. ${d.toLocaleDateString("de-DE", { month: "long" })}`; };
    const num = (v) => String(v).replace(/(-?\d[\d,]*(?:\.\d+)?)\s*([KMBT%]?)/g, (_, n, u) => n.replace(/,/g, "\u2009").replace(".", ",") + ({ K: " Tsd.", M: " Mio.", B: " Mrd.", T: " Bio.", "%": " %" }[u] || ""));
    const val = (lbl, v) => v ? `${lbl} <b>${esc(num(v))}</b>` : "";
    const day = (x) => {
      const ev = x.events.map((e) => {
        const nums = [val("Ist", e.actual), val("Prognose", e.consensus), val("zuvor", e.previous)].filter(Boolean).join(" · ");
        return `<li class="cal-row${e.level > 1 ? " cal-top" : ""}"><span class="cal-time">${e.time ? esc(e.time) : "–"}</span><div class="cal-main"><div class="cal-name"><span class="pill same">${esc(e.country)}</span> ${esc(e.name)}</div>${e.why ? `<div class="sub">${esc(e.why)}</div>` : ""}${nums ? `<div class="sub cal-nums">${nums}</div>` : ""}</div></li>`;
      }).join("");
      const er = x.earnings.map((r) => `<li class="cal-row"><span class="cal-time cal-when">${r.when === "vor Börsenbeginn" ? "vorbörslich" : r.when === "nach Börsenschluss" ? "nachbörslich" : "Zeit offen"}</span><div class="cal-main"><div class="cal-name"><span class="tk">${esc(r.ticker)}</span> ${esc(r.name)}</div><div class="sub cal-nums">Börsenwert ${money(r.cap)}${r.eps_forecast ? ` · Gewinn je Aktie erwartet <b>${esc(num(r.eps_forecast))}</b>` : ""}${r.eps_last_year ? `, Vorjahr ${esc(num(r.eps_last_year))}` : ""}</div></div></li>`).join("");
      if (!ev && !er) return "";
      return `<article class="card cal-day${x.date === today ? " cal-today" : ""}"><h3 class="cal-date">${dayLabel(x.date)}${x.date === today ? ` <span class="pill add">heute</span>` : ""}</h3>
        ${ev ? `<ol class="cal-list">${ev}</ol>` : ""}${er ? `<h4 class="cal-sub">Quartalszahlen</h4><ol class="cal-list">${er}</ol>` : ""}</article>`;
    };
    const past = c.days.filter((x) => x.date < today), next = c.days.filter((x) => x.date >= today);
    const nextHtml = next.map(day).join("");
    const pastHtml = past.map(day).join("");
    box.innerHTML = (nextHtml || `<p class="empty">Für den Rest der Woche stehen keine wichtigen Termine an.</p>`)
      + (pastHtml ? `<details class="card recap-hist"><summary>Bereits vorbei in dieser Woche</summary>${pastHtml}</details>` : "")
      + `<p class="footnote">Der Kalender wird jeden Sonntag für die neue Woche erstellt. Uhrzeiten in deutscher Zeit. Fett markiert sind Termine, die erfahrungsgemäß den ganzen Markt bewegen. Quartalszahlen sind auf Unternehmen ab 20 Mrd. $ Börsenwert und Werte von den Listen dieser Seite beschränkt. Die Prognose ist der Mittelwert der Schätzungen von Volkswirten und Analysten. Quelle ${c.source || "Nasdaq"}.</p>`;
  }
  function themeCard(t) {
    const W = t.windows.map((w) => w[0]);
    const st0 = t.stats[W[0]], stL = t.stats[W[W.length - 1]];
    const now = t.now ? `<span class="theme-px">${t.ticker} ${price(t.now.price)} <span class="${cls(t.now.change_1d)}">${pct(t.now.change_1d)}</span></span>` : "";
    const when = t.days_to != null ? (t.days_to > 0 ? `noch ${t.days_to} ${t.days_to === 1 ? "Tag" : "Tage"}` : t.days_to === 0 ? "heute" : `vor ${-t.days_to} Tagen`) : "Termin offen";
    const forecast = st0 ? `${st0.n === 1 ? "Im einzigen früheren Fall" : `In den ${st0.n} früheren Fällen`} (${esc(t.analog_label)}) lag die Aktie nach „${esc(W[0])}“ im Schnitt bei ${pct(st0.avg)}, der Median bei ${pct(st0.median)}. In ${nf0.format(st0.hit * 100)} % der Fälle ging es nach oben, die Spanne reichte von ${pct(st0.min)} bis ${pct(st0.max)}.${stL && stL !== st0 ? ` Nach „${esc(W[W.length - 1])}“ waren es im Schnitt ${pct(stL.avg)}, gegenüber dem S&amp;P 500 ${pct(stL.excess)}.` : ""}` : "Für die Vergleichsfälle liegen noch keine Kurse vor.";
    const statRow = W.map((w) => { const x = t.stats[w]; return x ? `<td><b class="${cls(x.avg)}">${pct(x.avg)}</b><span class="bt-sub">Median ${pct(x.median)} · ${nf0.format(x.hit * 100)} % im Plus</span><span class="bt-sub">vs. S&amp;P ${pct(x.excess)}</span></td>` : "<td>–</td>"; }).join("");
    const analogRows = t.analogs.slice().reverse().map((a) => `<tr><th scope="row">${esc(a.label)}<span class="bt-sub">${esc(a.ticker)} · ${fmtDate(a.date)}${a.pre != null ? ` · Vorlauf 20 Tage ${pct(a.pre)}` : ""}</span></th>${W.map((w) => a.ret[w] == null ? "<td>–</td>" : `<td class="${cls(a.ret[w])}">${pct(a.ret[w])}</td>`).join("")}</tr>`).join("");
    const scen = t.scenarios.map((x) => `<li><span class="pill ${x.tone > 0 ? "add" : x.tone < 0 ? "out" : "same"}">${esc(x.name)}</span><p>${esc(x.text)}</p></li>`).join("");
    const heads = t.headlines.length ? `<ol class="list trades theme-heads">${t.headlines.map((h) => `<li class="trow"><div class="top">${toneTag(h.tone)}<a class="asset wrap2" style="color:var(--label);font-size:.9375rem" href="${esc(h.link)}" target="_blank" rel="noopener">${esc(h.title)}</a></div><div class="sub">${esc(h.publisher)} · ${timeDe(h.time)}</div></li>`).join("")}</ol>` : `<p class="footnote">Gerade keine passenden Schlagzeilen.</p>`;
    return `<article class="card theme-card">
      <div class="theme-head"><div><div class="theme-title">${esc(t.title)}</div><div class="theme-status">${esc(t.status)} · ${when}</div></div>${now}</div>
      <p class="theme-sum">${esc(t.summary)}</p>
      <h3 class="theme-sub">Prognose aus früheren Fällen</h3>
      <p class="theme-fc">${forecast}</p>
      <div class="table-card"><table class="bt btc-bt"><thead><tr><th>Ab ${esc(t.base)}</th>${W.map((w) => `<th>${esc(w)}</th>`).join("")}</tr></thead><tbody><tr class="bt-sel"><th scope="row">Durchschnitt<span class="bt-sub">${st0 ? st0.n : 0} Fälle</span></th>${statRow}</tr>${analogRows}</tbody></table></div>
      <h3 class="theme-sub">Szenarien</h3><ol class="theme-scen">${scen}</ol>
      <h3 class="theme-sub">Aktuelle Schlagzeilen</h3>${heads}
    </article>`;
  }
  function renderFeed() {
    const d = S.news; if (!d) return;
    const q = $("feedQ").value.trim().toLowerCase(), c = S.feedCat || "";
    const r = d.items.filter((i) => (!c || i.cats.includes(c)) && (!q || `${i.title} ${i.tickers.join(" ")}`.toLowerCase().includes(q)));
    $("feedHead").textContent = `Nachrichten der letzten drei Tage (${r.length.toLocaleString("de-DE")})`;
    $("feedList").innerHTML = r.length ? r.slice(0, S.feedShown).map((i) => {
      const ty = i.typical ? `<div class="sub feed-typ">Bisher nach ${esc(i.cats[0] || "solchen Meldungen")}: Ø ${pct(i.typical.r5)} gegenüber dem S&amp;P in 5 Tagen, typische Bewegung ±${pct(i.typical.abs5, false)}${i.typical.dir5 != null ? `, bei ${i.tone > 0 ? "positivem" : "negativem"} Ton Ø ${pct(i.typical.dir5)}` : ""} (${i.typical.n} Fälle)</div>` : "";
      return `<li class="trow"><div class="top"><span class="tk">${esc(i.ticker)}</span>${i.cats.slice(0, 2).map((x) => `<span class="pill same">${esc(x)}</span>`).join("")}${i.tone ? toneTag(i.tone) : ""}</div>
        <div class="feed-title"><a href="${esc(i.link)}" target="_blank" rel="noopener">${esc(i.title)}</a></div>
        <div class="sub">${esc(i.publisher)} · ${timeDe(i.time)}${i.tickers.length > 1 ? ` · betrifft auch ${esc(i.tickers.filter((x) => x !== i.ticker).join(", "))}` : ""}</div>${ty}</li>`;
    }).join("") : `<li class="empty">Keine Nachrichten für diese Auswahl.</li>`;
    $("feedMore").hidden = S.feedShown >= r.length;
  }
  function renderReact() {
    const a = S.news && S.news.archive;
    if (!a || !a.categories || !a.categories.length) { $("reactBox").innerHTML = `<div class="card note-card"><p>Die Seite sammelt ab jetzt jede Schlagzeile und misst fünf Handelstage später, wie sich die Aktie im Vergleich zum S&amp;P 500 entwickelt hat. Sobald genug Fälle zusammen sind, steht hier, wie stark welche Art von Meldung die Kurse bisher bewegt hat.</p></div>`; return; }
    const rows = a.categories.slice().sort((x, y) => y.abs5 - x.abs5).map((c) => `<tr><th scope="row">${esc(c.cat)}<span class="bt-sub">${c.n} Fälle</span></th><td class="${cls(c.r1)}">${pct(c.r1)}</td><td class="${cls(c.r5)}">${pct(c.r5)}</td><td>±${pct(c.abs5, false)}</td><td class="${cls(c.pos5)}">${c.pos5 == null ? "–" : pct(c.pos5)}</td><td class="${cls(c.neg5)}">${c.neg5 == null ? "–" : pct(c.neg5)}</td></tr>`).join("");
    $("reactBox").innerHTML = `<div class="card table-card"><table class="bt btc-bt"><thead><tr><th>Art der Meldung</th><th>1 Tag</th><th>5 Tage</th><th>typische Bewegung</th><th>bei positivem Ton</th><th>bei negativem Ton</th></tr></thead><tbody>${rows}</tbody></table></div>
      <p class="footnote">Gemessen an ${a.measured.toLocaleString("de-DE")} von ${a.items.toLocaleString("de-DE")} gesammelten Schlagzeilen seit ${fmtDate(a.since)}, jeweils gegenüber dem S&amp;P 500. Meldungen nach Börsenschluss zählen für den nächsten Handelstag. Die typische Bewegung ist der durchschnittliche Betrag der Abweichung, also wie stark sich die Aktie unabhängig von der Richtung bewegt hat. Bei wenigen Fällen sind die Werte stark vom Zufall geprägt.</p>`;
  }
  $("feedCat").addEventListener("change", () => { S.feedCat = $("feedCat").value; S.feedShown = 40; renderFeed(); });
  $("feedQ").addEventListener("input", debounce(() => { S.feedShown = 40; renderFeed(); }));
  $("feedMore").addEventListener("click", () => { S.feedShown += 40; renderFeed(); });

  // ================================================================ global clicks
  document.addEventListener("click", (e) => {
    if (e.target.closest("a")) return;
    const go = e.target.closest("[data-goto]");
    if (go) { setView(go.dataset.goto); return; }
    const t = e.target.closest("[data-ticker]");
    if (t) {
      if (sheetOpen) closeSheet();
      $("q").value = t.dataset.ticker; $("period").value = "0";
      setView("kongress"); $("kongressMode")._api.set("trades", true); applyTrades();
      return;
    }
    const mk = e.target.closest("[data-market]");
    if (mk) {
      S.mSel = mk.dataset.market; renderMarketGrid(); renderMarketDetail();
      if (!mk.dataset.chip) $("mDetail").scrollIntoView({ behavior: reduceMotion.matches ? "auto" : "smooth", block: "start" });
      return;
    }
    const m = e.target.closest("[data-member]"); if (m) return openMember(m.dataset.member);
    const inv = e.target.closest("[data-investor]"); if (inv) return openInvestor(inv.dataset.investor);
    const cl = e.target.closest("[data-cluster]"); if (cl) return openCluster(cl.dataset.cluster);
    const sg = e.target.closest("[data-signal]"); if (sg) return openSignal(sg.dataset.signal);
  });

  function saveUrl() {
    const p = new URLSearchParams();
    if (S.sheetKey.startsWith("politiker:")) p.set("politiker", S.sheetKey.slice(10));
    try { history.replaceState(null, "", (p.toString() ? "?" + p : location.pathname) + "#" + S.view); } catch (_) { /* sandboxed viewer */ }
  }

  // ================================================================ currency toggle
  const ccySeg = segmented($("ccySeg"), (v) => {
    S.ccy = v;
    try { localStorage.setItem("ccy", v); } catch (_) { /* storage blocked */ }
    if (sheetOpen) closeSheet();
    if (S.trades.length) { renderSummary(); renderRank(); renderTrades(); renderConflicts(); }
    if (S.inst) initInvestors(S.inst);
    if (S.ins) initInsider(S.ins, S.bafin);
    if (S.trump) initTrump(S.trump);
    if (S.markets) { initMarkets(S.markets); if (S.loaded.krypto) initKrypto(S.markets); }
    if (S.sig) { initSignals(S.sig, S.sectors, S.shorts); }
  });
  ccySeg && ccySeg.set(S.ccy);

  // ================================================================ start



  // Überblick: the answers first. Every block links to the pane that holds the details.
  let ovT = 0;
  function queueOverview() { clearTimeout(ovT); ovT = setTimeout(renderOverview, 60); }
  function renderOverview() {
    const box = $("ovBox");
    if (!box) return;
    const tile = (k, label, v, sub, go) => `<button type="button" class="ov-tile" data-go="${go}"><span class="k">${label}</span><span class="v ${cls(v)}">${v == null ? "–" : pct(v)}</span><span class="s">${sub}</span></button>`;
    const tiles = [];
    const ps = S.ovPaper && S.ovPaper.strategies ? Object.values(S.ovPaper.strategies) : [];
    if (ps[0]) tiles.push(tile(0, "Musterdepot Modell", ps[0].total, `S&amp;P 500 ${pct(ps[0].spy_total)}`, "depots"));
    if (ps[1]) tiles.push(tile(1, "Große Investoren", ps[1].total, `S&amp;P 500 ${pct(ps[1].spy_total)}`, "depots"));
    const live = (S.ovPm && S.ovPm.live) || [];
    if (live.length) tiles.push(tile(2, "Paper Modell", live.reduce((a, x) => a + (x.ret || 0), 0) / live.length, `Ø ${live.length} offene Käufe`, "depots"));
    const t = S.ovTrm;
    if (t && t.nav) tiles.push(tile(3, "Momentum Trade Republic", t.nav[t.nav.length - 1][1] - 1, `Russell 2000 ${pct(((t.bench || {}).IWM || {}).ret || 0)}`, "depots"));
    const buys = (S.sig && S.sig.buys) || [];
    const bio = ((S.ovBio && S.ovBio.companies) || []).slice(0, 3);
    const tests = document.querySelectorAll("#btBox > .fold"), bad = document.querySelectorAll("#btBox > .fold-warn");
    box.innerHTML = `
      <h2 class="section-head ov-head">Depots im Vergleich</h2>
      <div class="ov-tiles">${tiles.join("") || `<p class="empty">Die Depots werden geladen.</p>`}</div>
      <div class="ov-head-row"><h2 class="section-head ov-head">Beste Kaufkandidaten</h2><button type="button" class="ov-link" data-go="kandidaten">Alle ${buys.length}</button></div>
      <ol class="list">${buys.length ? buys.slice(0, 5).map(sigRow).join("") : `<li class="empty">Die Kandidaten werden geladen.</li>`}</ol>
      ${bio.length ? `<div class="ov-head-row"><h2 class="section-head ov-head">KI Biotech</h2><button type="button" class="ov-link" data-go="biotech">Alle ${S.ovBio.companies.length}</button></div>
      <ol class="list">${bio.map((c, i) => `<li><button type="button" class="row ov-bio" data-go="biotech" data-bio="${i}"><span class="rank">${i + 1}</span><span class="ov-bio-n"><b>${esc(c.ticker)}</b> ${esc(c.name)}<small>${esc(c.group)}</small></span><span class="ov-bio-s"><b>${c.score}</b><small>${esc(c.tier)}</small></span></button></li>`).join("")}</ol>` : ""}
      ${tests.length ? `<div class="ov-head-row"><h2 class="section-head ov-head">Was die Tests zeigen</h2><button type="button" class="ov-link" data-go="tests">Alle ${tests.length}</button></div>
      <button type="button" class="card ov-note" data-go="tests">Von ${tests.length} geprüften Ideen brachten ${bad.length} keinen verlässlichen Vorteil gegenüber dem Index. Am meisten belegt ist der Vorsprung kleiner Firmen nach großen Insiderkäufen, wie ihn das Paper Modell nutzt.</button>` : ""}`;
  }
  new MutationObserver(queueOverview).observe($("btBox") || document.body, { childList: true });
  // Long result blocks fold into one row each: title plus the first sentence of their verdict. Tap opens the full block.
  function foldSections(box, sel) {
    const heads = [...box.children].filter((e) => e.matches(sel));
    heads.forEach((h) => {
      const parts = [];
      for (let n = h.nextElementSibling; n && !n.matches(sel) && !n.matches("h2, h3, .fold"); n = n.nextElementSibling) parts.push(n);
      if (!parts.length) return;
      const d = document.createElement("details");
      d.className = "fold card";
      const note = parts.find((x) => x.matches(".note-card")) || parts.find((x) => x.matches("p, .footnote"));
      let teaser = note ? note.textContent.trim().replace(/\s+/g, " ") : "";
      const m = teaser.match(/^.{20,160}?[.!?](?=\s|$)/);
      teaser = m ? m[0] : teaser.slice(0, 140) + (teaser.length > 140 ? " …" : "");
      const warn = parts.some((x) => x.matches(".note-card.warn"));
      d.innerHTML = `<summary><span class="fold-t">${h.innerHTML}</span>${teaser ? `<span class="fold-s">${esc(teaser)}</span>` : ""}<svg class="fold-c" viewBox="0 0 24 24" aria-hidden="true"><path d="m9 6 6 6-6 6"/></svg></summary><div class="fold-b"></div>`;
      if (warn) { d.classList.add("fold-warn"); d.querySelector(".fold-t").insertAdjacentHTML("afterbegin", `<span class="fold-tag">kein Vorteil</span>`); }
      h.replaceWith(d);
      parts.forEach((x) => d.lastElementChild.appendChild(x));
    });
  }
  function autoFold(id, sel) {
    const box = $(id);
    if (!box) return;
    const run = () => { if ([...box.children].some((e) => e.matches(sel))) foldSections(box, sel); };
    new MutationObserver(run).observe(box, { childList: true });
    run();
  }
  autoFold("btBox", "h3.section-head");
  autoFold("kpane-tests", "h2[data-fold]");
  // One pattern for every long list: the first entries, then a button that shows all of them.
  function clipList(boxId, sel, noun, n = 10) {
    const box = $(boxId);
    if (!box) return;
    let open = false;
    const sync = () => {
      const ol = box.matches(sel) ? box : box.querySelector(sel);
      if (!ol) return;
      let btn = ol.nextElementSibling && ol.nextElementSibling.classList.contains("more-btn") ? ol.nextElementSibling : null;
      if (!btn) {
        btn = document.createElement("button");
        btn.type = "button"; btn.className = "more-btn";
        btn.addEventListener("click", () => { open = !open; sync(); if (!open) ol.scrollIntoView({ block: "nearest" }); });
        ol.after(btn);
      }
      const count = ol.children.length;
      btn.hidden = count <= n;
      [...ol.children].forEach((li, i) => { const hide = !open && i >= n; if (li.classList.contains("clip-hide") !== hide) li.classList.toggle("clip-hide", hide); });
      const label = open ? "Weniger zeigen" : `Alle ${count} ${noun} zeigen`;
      if (btn.textContent !== label) btn.textContent = label;  // writing the same text again would retrigger the observer
    };
    new MutationObserver(sync).observe(box, { childList: true, subtree: box.matches(sel) ? false : true });
    sync();
  }
  clipList("sigBuys", "#sigBuys", "Kandidaten", 10);
  clipList("sigContra", "#sigContra", "Aktien", 5);
  clipList("sigWarn", "#sigWarn", "Aktien", 5);
  clipList("pmBox", "ol.trades", "Positionen", 10);
  clipList("trmBox", "ol.trades", "Positionen", 10);
  // Kauftipps: five panes side by side. Swipe or tap the icon bar; the indicator and the height follow the finger 1:1.
  (function kPagerInit() {
    const pager = $("kPager"), seg = $("kSeg");
    if (!pager || !seg) return;
    const panes = [...pager.children], tabs = [...seg.querySelectorAll("button")], ind = seg.querySelector(".kseg-ind");
    const reduce = matchMedia("(prefers-reduced-motion: reduce)");
    let cur = 0, raf = 0, settleT = 0;
    try { const k = localStorage.getItem("kpane"); const i = tabs.findIndex((b) => b.dataset.k === k); if (i >= 0) cur = i; } catch (e) { /* storage blocked */ }
    const width = () => pager.clientWidth || 1;
    const pos = () => pager.scrollLeft / width();
    function paint() {
      raf = 0;
      const x = Math.max(0, Math.min(panes.length - 1, pos()));
      ind.style.transform = `translateX(${x * 100}%)`;
      const i = Math.floor(x), f = x - i, a = panes[i], b = panes[Math.min(i + 1, panes.length - 1)];
      // while a swipe is in flight the pager keeps the taller height, so the page never shrinks under the finger and jumps;
      // once it rests on a pane it takes that pane's exact height
      const h = f < 0.001 || f > 0.999 ? panes[Math.round(x)].offsetHeight : Math.max(a.offsetHeight, b.offsetHeight);
      if (h > 0) pager.style.height = h + "px";
      const near = Math.round(x);
      tabs.forEach((t, j) => { const on = j === near; t.setAttribute("aria-selected", on); t.tabIndex = on ? 0 : -1; });
      panes.forEach((p, j) => { p.inert = Math.abs(x - j) > 0.99; });
    }
    const queue = () => { if (!raf) raf = requestAnimationFrame(paint); };
    function settled() {
      const i = Math.round(pos());
      if (i === cur) return;
      cur = i;
      try { localStorage.setItem("kpane", tabs[i].dataset.k); } catch (e) { /* storage blocked */ }
      // the new pane starts at its top: if the bar is pinned, bring the start of the pane under it
      const top = seg.getBoundingClientRect().top, natural = pager.getBoundingClientRect().top - seg.offsetHeight;
      if (natural < top - 1) window.scrollBy({ top: natural - top, behavior: "instant" });
    }
    // A tap jumps straight to the pane instead of scrolling through every pane in between. The thumb glides over,
    // the new pane slides in a little from the side it comes from, so the direction stays readable.
    function go(i) {
      i = Math.max(0, Math.min(panes.length - 1, i));
      const from = Math.round(pos());
      if (i === from) return;
      seg.classList.add("anim");
      clearTimeout(go.t); go.t = setTimeout(() => seg.classList.remove("anim"), 450);
      pager.scrollTo({ left: i * width(), behavior: "instant" });
      const p = panes[i];
      p.classList.remove("enter-l", "enter-r"); void p.offsetWidth;
      p.classList.add(i > from ? "enter-r" : "enter-l");
      p.addEventListener("animationend", () => p.classList.remove("enter-l", "enter-r"), { once: true });
      paint(); settled();
    }
    pager.addEventListener("scroll", () => { queue(); clearTimeout(settleT); settleT = setTimeout(settled, 120); }, { passive: true });
    if ("onscrollend" in window) pager.addEventListener("scrollend", () => { clearTimeout(settleT); settled(); });
    tabs.forEach((t, i) => t.addEventListener("click", () => go(i)));
    pager.addEventListener("click", (e) => {
      const g = e.target.closest("[data-go]");
      if (!g || e.target.closest("[data-signal]")) return;
      const i = tabs.findIndex((b) => b.dataset.k === g.dataset.go);
      if (i >= 0) go(i);
    });
    seg.addEventListener("keydown", (e) => {
      const d = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
      if (!d) return;
      e.preventDefault();
      const i = Math.round(pos()) + d;
      go(i); tabs[Math.max(0, Math.min(tabs.length - 1, i))].focus();
    });
    // content loads later and panes are 0 wide while the page is hidden: re-measure whenever any size changes
    let lastW = 0;
    new ResizeObserver(() => {
      const w = pager.clientWidth;
      if (!w || w === lastW) return;  // only a change of width (rotation, page shown) needs a re-snap, not our own height changes
      lastW = w;
      pager.scrollLeft = Math.max(0, cur) * w;
      queue();
    }).observe(pager);
    panes.forEach((p) => new ResizeObserver(queue).observe(p));
    const sentinel = document.createElement("div");
    sentinel.className = "kseg-sentinel"; sentinel.setAttribute("aria-hidden", "true");
    seg.before(sentinel);
    new IntersectionObserver(([e]) => seg.classList.toggle("pinned", !e.isIntersecting && e.boundingClientRect.top < 200),
      { rootMargin: `-${(document.querySelector(".bar") || { offsetHeight: 52 }).offsetHeight + 1}px 0px 0px 0px` }).observe(sentinel);
    const bar = document.querySelector(".bar");
    const barH = () => document.documentElement.style.setProperty("--bar-h", (bar ? bar.offsetHeight : 0) + "px");
    barH(); addEventListener("resize", barH);
    queue();
  })();
  const startView = location.hash.slice(1);
  getJSON("data/markets.json").then((m) => { if (m && m.eurusd) S.fx = m.eurusd; else { S.ccy = "USD"; ccySeg && ccySeg.set("USD"); $("ccySeg").hidden = true; } })
    .then(() => setView(startView || "news", { scroll: false }));
})();

// iOS Safari ignores user-scalable=no for pinch, so pinch gestures are stopped here as well
["gesturestart", "gesturechange"].forEach((t) => document.addEventListener(t, (e) => e.preventDefault(), { passive: false }));
