(() => {
  "use strict";
  const PAGE = 50;
  const $ = (id) => document.getElementById(id);
  const state = { all: [], filtered: [], page: 0, member: "", ticker: "" };

  const fmtDate = (d) => (d ? new Date(d + "T00:00:00").toLocaleDateString("de-DE", { day: "2-digit", month: "2-digit", year: "numeric" }) : "–");
  const money = (n) => {
    if (n == null) return "–";
    if (n >= 1e9) return (n / 1e9).toLocaleString("de-DE", { maximumFractionDigits: 1 }) + " Mrd. $";
    if (n >= 1e6) return (n / 1e6).toLocaleString("de-DE", { maximumFractionDigits: 1 }) + " Mio. $";
    if (n >= 1e3) return Math.round(n / 1e3).toLocaleString("de-DE") + " Tsd. $";
    return n.toLocaleString("de-DE") + " $";
  };
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const mid = (t) => (t.amount_min == null ? 0 : t.amount_max == null ? t.amount_min : (t.amount_min + t.amount_max) / 2);
  const partyCode = (p) => (p === "Democrat" ? "D" : p === "Republican" ? "R" : p === "Independent" ? "I" : "U");
  const typeClass = (t) => (t === "Kauf" ? "buy" : t.startsWith("Verkauf") || t === "Teilverkauf" ? "sell" : "swap");
  const days = (a, b) => (a && b ? Math.round((new Date(b) - new Date(a)) / 864e5) : null);
  const amountLabel = (t) => {
    if (t.amount_min == null) return esc(t.amount || "–");
    if (t.amount_max == null) return "über " + money(t.amount_min - 1);
    return money(t.amount_min) + " bis " + money(t.amount_max);
  };

  function filters() {
    return {
      q: $("q").value.trim().toLowerCase(),
      chamber: $("chamber").value,
      party: $("party").value,
      type: $("type").value,
      period: +$("period").value,
      tickerOnly: $("tickerOnly").checked,
      sort: $("sort").value,
    };
  }

  function apply() {
    const f = filters();
    const since = f.period ? new Date(Date.now() - f.period * 864e5).toISOString().slice(0, 10) : "";
    let rows = state.all.filter((t) => {
      if (since && (t.filed || "") < since) return false;
      if (f.chamber && t.chamber !== f.chamber) return false;
      if (f.party && t.party !== f.party) return false;
      if (f.type === "Verkauf*" ? !(t.type === "Verkauf" || t.type === "Teilverkauf") : f.type && t.type !== f.type) return false;
      if (f.tickerOnly && !t.ticker) return false;
      if (state.member && t.member !== state.member) return false;
      if (state.ticker && t.ticker !== state.ticker) return false;
      if (f.q && !t._search.includes(f.q)) return false;
      return true;
    });
    const by = {
      filed: (a, b) => (b.filed || "").localeCompare(a.filed || "") || (b.date || "").localeCompare(a.date || ""),
      date: (a, b) => (b.date || "").localeCompare(a.date || ""),
      amount: (a, b) => mid(b) - mid(a),
      delay: (a, b) => (b._delay ?? -1) - (a._delay ?? -1),
    }[f.sort];
    rows.sort(by);
    state.filtered = rows;
    state.page = 0;
    renderStats();
    renderTable();
    renderSide();
    renderChips();
    saveUrl();
  }

  function renderStats() {
    const r = state.filtered;
    const buys = r.filter((t) => t.type === "Kauf");
    const sells = r.filter((t) => t.type === "Verkauf" || t.type === "Teilverkauf");
    const members = new Set(r.map((t) => t.member));
    const vol = (a) => a.reduce((s, t) => s + mid(t), 0);
    const delays = r.map((t) => t._delay).filter((d) => d != null).sort((a, b) => a - b);
    const median = delays.length ? delays[Math.floor(delays.length / 2)] : null;
    const late = delays.filter((d) => d > 45).length;
    $("stats").innerHTML = [
      ["Transaktionen", r.length.toLocaleString("de-DE"), `${members.size.toLocaleString("de-DE")} Politiker`],
      ["Käufe", money(vol(buys)), `${buys.length.toLocaleString("de-DE")} Geschäfte, geschätzt`],
      ["Verkäufe", money(vol(sells)), `${sells.length.toLocaleString("de-DE")} Geschäfte, geschätzt`],
      ["Meldeverzug Median", median == null ? "–" : `${median} Tage`, `${late.toLocaleString("de-DE")} Meldungen nach über 45 Tagen`],
    ].map(([k, v, s]) => `<div class="stat"><div class="k">${k}</div><div class="v">${v}</div><div class="s">${s}</div></div>`).join("");
  }

  function renderTable() {
    const r = state.filtered;
    const pages = Math.max(1, Math.ceil(r.length / PAGE));
    const slice = r.slice(state.page * PAGE, state.page * PAGE + PAGE);
    let title = `${r.length.toLocaleString("de-DE")} Transaktionen`;
    if (state.member) title += ` von ${state.member}`;
    if (state.ticker) title += ` in ${state.ticker}`;
    $("count").textContent = title;
    $("rows").innerHTML = slice.length
      ? slice.map((t) => {
          const pc = partyCode(t.party);
          const where = [t.chamber === "Senate" ? "Senat" : "Haus", t.district || t.state].filter(Boolean).join(" · ");
          const late = t._delay != null && t._delay > 45;
          return `<tr>
            <td class="c-who"><span class="party ${pc}" title="${esc(t.party || "Partei unbekannt")}">${pc === "U" ? "?" : pc}</span><span class="who" data-member="${esc(t.member)}">${esc(t.member)}</span><div class="meta">${esc(where)}</div></td>
            <td class="c-asset">${t.ticker ? `<span class="ticker" data-ticker="${esc(t.ticker)}">${esc(t.ticker)}</span>` : ""}<div class="asset" title="${esc(t.asset)}">${esc(t.asset)}</div></td>
            <td class="c-type"><span class="tag ${typeClass(t.type)}">${esc(t.type)}</span></td>
            <td class="c-amt num">${amountLabel(t)}</td>
            <td class="c-date date">${fmtDate(t.date)}</td>
            <td class="c-filed date">${fmtDate(t.filed)}${t._delay != null ? `<div class="meta ${late ? "late" : ""}">${t._delay} Tage später</div>` : ""}</td>
            <td class="c-owner">${esc(t.owner || "")}</td>
            <td class="c-src src"><a href="${esc(t.source)}" target="_blank" rel="noopener">Original</a></td>
          </tr>`;
        }).join("")
      : `<tr><td colspan="8" class="empty">Keine Transaktionen für diese Auswahl.</td></tr>`;
    $("pageinfo").textContent = `Seite ${state.page + 1} von ${pages}`;
    $("prev").disabled = state.page === 0;
    $("next").disabled = state.page >= pages - 1;
  }

  function bars(el, entries, attr, fmt) {
    const max = Math.max(1, ...entries.map((e) => e[1]));
    el.innerHTML = entries.length
      ? entries.map(([k, v]) => `<li data-${attr}="${esc(k)}"><div class="fill" style="width:${(v / max) * 100}%"></div><span>${esc(k)}</span><span class="n">${fmt(v)}</span></li>`).join("")
      : `<li><span class="n">Keine Daten</span></li>`;
  }

  function renderSide() {
    const tick = new Map(), mem = new Map();
    for (const t of state.filtered) {
      if (t.ticker) tick.set(t.ticker, (tick.get(t.ticker) || 0) + 1);
      mem.set(t.member, (mem.get(t.member) || 0) + mid(t));
    }
    const top = (m) => [...m.entries()].sort((a, b) => b[1] - a[1]).slice(0, 10);
    bars($("topTickers"), top(tick), "ticker", (v) => v.toLocaleString("de-DE"));
    bars($("topMembers"), top(mem), "member", money);
  }

  function renderChips() {
    const counts = new Map();
    for (const t of state.all) counts.set(t.member, (counts.get(t.member) || 0) + 1);
    const famous = ["Nancy Pelosi"].filter((n) => counts.has(n));
    const active = [...counts.entries()].sort((a, b) => b[1] - a[1]).map((e) => e[0]).filter((n) => !famous.includes(n)).slice(0, 8);
    const names = [...famous, ...active];
    if (state.member && !names.includes(state.member)) names.unshift(state.member);
    let html = names.map((n) => `<button type="button" class="chip ${n === state.member ? "on" : ""}" data-member="${esc(n)}">${esc(n)}</button>`).join("");
    if (state.ticker) html = `<button type="button" class="chip on" data-ticker="${esc(state.ticker)}">${esc(state.ticker)} ✕</button>` + html;
    $("quick").innerHTML = html;
  }

  function renderPaper(filings) {
    $("paperSummary").textContent = `Nicht auswertbare Meldungen (${filings.length.toLocaleString("de-DE")})`;
    $("paper").innerHTML = filings.slice(0, 400).map((f) =>
      `<li>${fmtDate(f.filed)} · ${esc(f.member)} (${f.chamber === "Senate" ? "Senat" : "Haus"}) · <a href="${esc(f.source)}" target="_blank" rel="noopener">${f.paper ? "Papiermeldung" : "Meldung"}</a></li>`).join("");
  }

  function toggleMember(m) { state.member = state.member === m ? "" : m; apply(); }
  function toggleTicker(t) { state.ticker = state.ticker === t ? "" : t; if (state.ticker) $("tickerOnly").checked = true; apply(); }

  document.addEventListener("click", (e) => {
    const m = e.target.closest("[data-member]");
    const t = e.target.closest("[data-ticker]");
    if (m) { toggleMember(m.dataset.member); window.scrollTo({ top: $("quick").offsetTop - 10, behavior: "smooth" }); }
    else if (t) toggleTicker(t.dataset.ticker);
  });
  let timer;
  $("q").addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(apply, 150); });
  for (const id of ["chamber", "party", "type", "period", "tickerOnly", "sort"]) $(id).addEventListener("change", apply);
  $("reset").addEventListener("click", () => {
    $("q").value = ""; $("chamber").value = ""; $("party").value = ""; $("type").value = "";
    $("period").value = "90"; $("tickerOnly").checked = true; $("sort").value = "filed";
    state.member = ""; state.ticker = ""; apply();
  });
  $("prev").addEventListener("click", () => { state.page--; renderTable(); });
  $("next").addEventListener("click", () => { state.page++; renderTable(); window.scrollTo({ top: $("count").getBoundingClientRect().top + window.scrollY - 20 }); });

  function saveUrl() {
    const p = new URLSearchParams();
    if (state.member) p.set("politiker", state.member);
    if (state.ticker) p.set("ticker", state.ticker);
    const q = $("q").value.trim(); if (q) p.set("q", q);
    if ($("period").value !== "90") p.set("zeitraum", $("period").value);
    history.replaceState(null, "", p.toString() ? "?" + p : location.pathname);
  }
  function loadUrl() {
    const p = new URLSearchParams(location.search);
    state.member = p.get("politiker") || "";
    state.ticker = p.get("ticker") || "";
    if (p.get("q")) $("q").value = p.get("q");
    if (p.get("zeitraum")) $("period").value = p.get("zeitraum");
  }

  fetch("data/trades.json", { cache: "no-cache" })
    .then((r) => { if (!r.ok) throw new Error(r.status); return r.json(); })
    .then((d) => {
      for (const t of d.trades) {
        t._search = `${t.member} ${t.ticker} ${t.asset}`.toLowerCase();
        t._delay = days(t.date, t.filed);
        if (t._delay != null && t._delay < 0) t._delay = null;
      }
      state.all = d.trades;
      const up = new Date(d.updated);
      $("updated").textContent = `Zuletzt aktualisiert am ${up.toLocaleDateString("de-DE")} um ${up.toLocaleTimeString("de-DE", { hour: "2-digit", minute: "2-digit" })} Uhr`;
      renderPaper(d.filings || []);
      loadUrl();
      apply();
    })
    .catch((e) => { $("updated").textContent = "Daten konnten nicht geladen werden (" + e.message + ")"; });
})();
