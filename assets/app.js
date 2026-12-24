/* Global Psychiatry Compendium — static single-page browser.
   Data: data/compendium.json (built from content/ by scripts/build.py). */
(() => {
  "use strict";

  const REPO = "https://github.com/Themoojuice/international_psych";
  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => [...el.querySelectorAll(s)];
  const main = $("#main");
  const modal = $("#modal");
  const panel = $(".modal-panel", modal);

  let D = null;            // dataset
  let byId = {};
  let currentList = [];    // ids for prev/next in modal
  let bgRoute = "#/";      // page rendered behind the modal
  let navigatedInApp = false;
  let seed = Math.floor(Math.random() * 1e9);

  /* ---------- utils ---------- */
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const norm = (s) => String(s ?? "").normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
  const plain = (md) => String(md ?? "").replace(/<[^>]+>/g, "").replace(/[*_`>#|]/g, "").replace(/\s+/g, " ").trim();
  const flag = (cc) => String.fromCodePoint(...[...cc].map((c) => 127397 + c.charCodeAt(0)));
  const tokensOf = (q) => norm(q).split(/\s+/).filter((t) => t.length > 1 || /\d/.test(t));
  const store = {
    get(k) { try { return localStorage.getItem(k); } catch { return null; } },
    set(k, v) { try { localStorage.setItem(k, v); } catch { /* ignore */ } },
  };

  function post(html) {
    return html
      .replace(/<code>\(recalled\)<\/code>/g, '<span class="recalled" title="Marked in the source as recalled from memory, not retrieved">recalled</span>')
      .replace(/<code>((?:PP|CP|PF)\d+)<\/code>/g, (m, id) => byId[id] ? `<a class="xref" href="#/item/${id}" title="${esc(plain(byId[id].title))}">${id}</a>` : m)
      .replace(/<table>/g, '<div class="table-wrap"><table>').replace(/<\/table>/g, "</table></div>");
  }
  const md = (s) => post(marked.parse(String(s ?? "")));
  const mdi = (s) => post(marked.parseInline(String(s ?? "")));

  function mulberry(a) { return () => { a |= 0; a = (a + 0x6d2b79f5) | 0; let t = Math.imul(a ^ (a >>> 15), 1 | a); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; }; }

  function highlight(root, tokens) {
    if (!tokens.length || !root) return;
    const re = new RegExp("(" + tokens.map((t) => t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|") + ")", "gi");
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    const nodes = [];
    while (walker.nextNode()) nodes.push(walker.currentNode);
    for (const n of nodes) {
      const raw = n.nodeValue;
      const folded = raw.normalize("NFD").replace(/[̀-ͯ]/g, "");
      if (folded.length !== raw.length) continue; // keep it simple for accented text
      if (!re.test(folded)) continue;
      re.lastIndex = 0;
      const frag = document.createDocumentFragment();
      let last = 0, m;
      while ((m = re.exec(folded))) {
        frag.append(raw.slice(last, m.index));
        const mk = document.createElement("mark");
        mk.textContent = raw.slice(m.index, m.index + m[0].length);
        frag.append(mk);
        last = m.index + m[0].length;
      }
      frag.append(raw.slice(last));
      n.replaceWith(frag);
    }
  }

  function toast(msg) {
    const t = document.createElement("div");
    t.className = "toast"; t.textContent = msg;
    document.body.append(t);
    setTimeout(() => t.remove(), 1600);
  }
  async function copy(text) {
    try { await navigator.clipboard.writeText(text); toast("Copied"); }
    catch { toast("Couldn't copy"); }
  }

  /* ---------- labels ---------- */
  const typeLabel = (t) => D.vocab.types[t]?.label ?? t;
  const countryName = (c) => D.vocab.countries[c]?.name ?? c;
  const regionName = (r) => D.vocab.regions[r] ?? r;
  const themeName = (t) => D.vocab.themes[t] ?? t;
  const evName = (e) => D.vocab.evidence[e] ?? e;

  function placeLine(it, max = 3) {
    if (!it.countries.length) return it.regions.map(regionName).join(", ");
    const cs = it.countries.slice(0, max).map((c) => `<span class="flag" aria-hidden="true">${flag(c)}</span>${esc(countryName(c))}`);
    if (it.countries.length > max) cs.push(`+${it.countries.length - max}`);
    return cs.join(", ");
  }

  /* ---------- search index ---------- */
  function buildIndex() {
    for (const it of D.items) {
      it._title = plain(it.title);
      it._snip = plain(it.body);
      it._hay = norm([
        it.id, it._title, it._snip, typeLabel(it.type),
        ...it.countries.map(countryName), ...it.regions.map(regionName),
        ...it.themes.map(themeName), ...it.programs, evName(it.evidence), it.section,
      ].join(" "));
    }
  }

  /* ---------- filters ---------- */
  const FACETS = [
    { key: "type", label: "Type", get: (i) => [i.type], name: typeLabel, style: "chips", open: true },
    { key: "region", label: "Region", get: (i) => i.regions, name: regionName, style: "list", open: true },
    { key: "country", label: "Country", get: (i) => i.countries, name: (c) => `${flag(c)} ${countryName(c)}`, style: "list", search: true },
    { key: "theme", label: "Theme", get: (i) => i.themes, name: themeName, style: "chips", open: true },
    { key: "evidence", label: "Evidence claimed", get: (i) => [i.evidence], name: evName, style: "list", order: () => Object.keys(D.vocab.evidence) },
    { key: "program", label: "Named model / service", get: (i) => i.programs, name: (p) => p, style: "list", search: true },
    { key: "lens", label: "Original section", get: (i) => [i.lens], name: (l) => D.vocab.lenses[l] ?? l, style: "list", order: () => Object.keys(D.vocab.lenses) },
    { key: "prov", label: "Provenance", get: (i) => [i.provenance], name: (p) => p === "contains-recalled" ? "Contains recalled claims" : /^pipeline/.test(p || "") ? "Overnight pipeline (quotes checked)" : p === "handpicked" ? "Hand-picked, checked against abstracts" : "Claimed as retrieved", style: "list" },
    { key: "top10", label: "Highlights", get: (i) => (i.top10 ? ["yes"] : []), name: () => "★ Top 10 only", style: "list" },
  ];

  function parseQuery(qs) {
    const p = new URLSearchParams(qs || "");
    const f = {};
    for (const fc of FACETS) {
      const v = p.get(fc.key);
      if (v) f[fc.key] = v.split(",").filter(Boolean);
    }
    return { f, q: p.get("q") || "", sort: p.get("sort") || "id", view: p.get("view") || store.get("view") || "cards" };
  }
  function toQuery(st) {
    const p = new URLSearchParams();
    if (st.q) p.set("q", st.q);
    for (const [k, v] of Object.entries(st.f)) if (v.length) p.set(k, v.join(","));
    if (st.sort && st.sort !== "id") p.set("sort", st.sort);
    const s = p.toString().replace(/%2C/g, ",");
    return s ? "?" + s : "";
  }

  function matches(it, st, skipKey) {
    for (const fc of FACETS) {
      if (fc.key === skipKey) continue;
      const sel = st.f[fc.key];
      if (sel && sel.length && !fc.get(it).some((v) => sel.includes(v))) return false;
    }
    if (st.q) {
      const toks = tokensOf(st.q);
      if (!toks.every((t) => it._hay.includes(t))) return false;
    }
    return true;
  }

  const TYPE_ORDER = ["practice-point", "pearl", "pitfall"];
  const EV_ORDER = () => Object.keys(D.vocab.evidence);
  function sortItems(list, sort, q) {
    const num = (i) => parseInt(i.id.replace(/\D/g, ""), 10);
    const base = (a, b) => TYPE_ORDER.indexOf(a.type) - TYPE_ORDER.indexOf(b.type) || num(a) - num(b);
    const arr = [...list];
    if (sort === "random") {
      const r = mulberry(seed);
      for (let i = arr.length - 1; i > 0; i--) { const j = Math.floor(r() * (i + 1)); [arr[i], arr[j]] = [arr[j], arr[i]]; }
      return arr;
    }
    if (sort === "region") {
      const ro = Object.keys(D.vocab.regions);
      return arr.sort((a, b) => ro.indexOf(a.regions[0]) - ro.indexOf(b.regions[0]) || base(a, b));
    }
    if (sort === "evidence") {
      const eo = EV_ORDER();
      return arr.sort((a, b) => eo.indexOf(a.evidence) - eo.indexOf(b.evidence) || base(a, b));
    }
    if (sort === "relevance" && q) {
      const toks = tokensOf(q);
      const score = (i) => toks.reduce((s, t) => s + (norm(i._title).includes(t) ? 3 : 0) + (norm(i.programs.join(" ")).includes(t) ? 2 : 0), 0);
      return arr.sort((a, b) => score(b) - score(a) || base(a, b));
    }
    return arr.sort(base);
  }

  /* ---------- cards ---------- */
  function card(it) {
    return `<a class="card t-${it.type}" href="#/item/${it.id}" data-id="${it.id}">
      <div class="card-top"><span class="card-id">${it.id}</span><span class="badge t-${it.type}">${esc(typeLabel(it.type))}</span>${it.top10 ? `<span class="badge star" title="Top 10 core item">★ ${it.top10}</span>` : ""}</div>
      <h3>${mdi(it.title)}</h3>
      <p>${esc(it._snip.replace(/\(recalled\)/g, "").slice(0, 260))}</p>
      <div class="card-foot"><span class="flags">${placeLine(it)}</span><span class="dot"></span><span>${esc(evName(it.evidence))}</span></div>
    </a>`;
  }

  /* ---------- views ---------- */
  function setNav(key) {
    $$(".mainnav a").forEach((a) => a.classList.toggle("active", a.dataset.nav === key));
  }

  function viewHome() {
    setNav("");
    const c = D.meta.counts;
    const countries = new Set(D.items.flatMap((i) => i.countries));
    const regionCounts = {};
    for (const it of D.items) for (const r of it.regions) {
      regionCounts[r] ??= { "practice-point": 0, pearl: 0, pitfall: 0, total: 0, countries: new Set() };
      regionCounts[r][it.type]++; regionCounts[r].total++;
      it.countries.filter((cc) => D.vocab.countries[cc]?.region === r).forEach((cc) => regionCounts[r].countries.add(cc));
    }
    const themeCounts = {};
    D.items.forEach((i) => i.themes.forEach((t) => (themeCounts[t] = (themeCounts[t] || 0) + 1)));
    const top = D.items.filter((i) => i.top10).sort((a, b) => a.top10 - b.top10).slice(0, 4);
    const pick = D.playbook[Math.floor(Math.random() * D.playbook.length)];
    const ph = pick.phrases[0];
    const fp = D.patterns.list[Math.floor(Math.random() * D.patterns.list.length)];
    main.innerHTML = `
      <section class="hero">
        <div>
          <div class="eyebrow">A field guide to psychiatry around the world</div>
          <h1>What other systems know that we don't (yet)</h1>
          <p class="lede">Practice points, pearls and pitfalls from psychiatric services across ${countries.size} countries: Trieste's open doors, Bergen's four-day OCD treatment, Japan's deprescribing caps, Zimbabwe's Friendship Bench, and the pharmacology that travels with them.</p>
          <div class="cta-row">
            <a class="btn primary" href="#/browse">Browse all ${D.items.length}</a>
            <a class="btn" href="#/top10">★ Start with the Top 10</a>
            <button class="btn" data-surprise>Surprise me</button>
          </div>
        </div>
        <div class="stats">
          <a class="stat pp" href="#/browse?type=practice-point"><b>${c["practice-point"] || 0}</b><span>Practice points</span></a>
          <a class="stat cp" href="#/browse?type=pearl"><b>${c.pearl || 0}</b><span>Clinical pearls</span></a>
          <a class="stat pf" href="#/browse?type=pitfall"><b>${c.pitfall || 0}</b><span>Pitfalls</span></a>
        </div>
      </section>

      <div class="section-head"><h2>Weird, good ideas</h2><a href="#/browse?lens=worldwide">All ${D.items.filter((i) => i.lens === "worldwide").length} unusual service models →</a></div>
      <div class="grid">${["LIT-33947496", "SM-ADAMANT", "LIT-38460529"].map((id) => byId[id]).filter(Boolean).map(card).join("")}</div>
      <div class="section-head"><h2>Explore by region</h2><a href="#/atlas">Open the atlas →</a></div>
      <div class="region-grid">
        ${Object.keys(D.vocab.regions).filter((r) => regionCounts[r]).map((r) => {
          const rc = regionCounts[r];
          const w = (k) => ((rc[k] / rc.total) * 100).toFixed(1);
          return `<a class="region-tile" href="#/browse?region=${r}">
            <h3>${esc(regionName(r))}</h3>
            <div class="flags">${[...rc.countries].map((cc) => `<span class="flag" title="${esc(countryName(cc))}">${flag(cc)}</span>`).join("") || "&nbsp;"}</div>
            <div class="tile-meta">${rc.total} items</div>
            <div class="bar" title="${rc["practice-point"]} practice points · ${rc.pearl} pearls · ${rc.pitfall} pitfalls"><i class="pp" style="width:${w("practice-point")}%"></i><i class="cp" style="width:${w("pearl")}%"></i><i class="pf" style="width:${w("pitfall")}%"></i></div>
          </a>`;
        }).join("")}
      </div>

      <div class="section-head"><h2>Explore by theme</h2><a href="#/browse">All filters →</a></div>
      <div class="chip-cloud">
        ${Object.keys(D.vocab.themes).filter((t) => themeCounts[t]).map((t) => `<a class="chip" href="#/browse?theme=${t}">${esc(themeName(t))} <span class="n">${themeCounts[t]}</span></a>`).join("")}
      </div>

      <div class="section-head"><h2>From the Top 10</h2><a href="#/top10">See all ten →</a></div>
      <div class="grid">${top.map(card).join("")}</div>

      <div class="section-head"><h2>How care fails, over and over</h2><a href="#/patterns">All ${D.patterns.list.length} failure patterns →</a></div>
      <a class="pb-entry pattern pattern-teaser" href="#/patterns/${fp.id}">
        <div class="tile-meta">Seen in at least ${fp.reports.length} coroner reports</div>
        <h3>${esc(fp.title)}</h3>
        <div class="pattern-check"><b>Check this on your ward</b>${esc(fp.check)}</div>
      </a>

      <div class="section-head"><h2>A line worth stealing</h2><a href="#/phrasebook">Open the phrasebook →</a></div>
      <div class="pb-entry">
        <div class="eyebrow">${esc(pick.group)}</div>
        <h3>${mdi(pick.name)}</h3>
        <div class="phrase">${ph.label ? `<span class="label">${esc(ph.label)}</span>` : ""}${md(ph.text)}</div>
        <a href="#/phrasebook/${pick.id}">More from this technique →</a>
      </div>`;
    currentList = D.items.map((i) => i.id);
  }

  function viewBrowse(qs) {
    setNav("browse");
    const st = parseQuery(qs);
    $("#q").value = st.q;
    const res = sortItems(D.items.filter((i) => matches(i, st)), st.q && st.sort === "id" ? "relevance" : st.sort, st.q);
    currentList = res.map((i) => i.id);

    const facetHTML = FACETS.map((fc) => {
      const pool = D.items.filter((i) => matches(i, st, fc.key));
      const counts = {};
      pool.forEach((i) => fc.get(i).forEach((v) => (counts[v] = (counts[v] || 0) + 1)));
      const all = {};
      D.items.forEach((i) => fc.get(i).forEach((v) => (all[v] = (all[v] || 0) + 1)));
      let keys = fc.order ? fc.order().filter((k) => all[k]) : Object.keys(all).sort((a, b) => (all[b] - all[a]) || String(fc.name(a)).localeCompare(fc.name(b)));
      if (fc.key === "region") keys = Object.keys(D.vocab.regions).filter((k) => all[k]);
      if (fc.key === "type") keys = TYPE_ORDER;
      const sel = st.f[fc.key] || [];
      const body = fc.style === "chips"
        ? keys.map((k) => `<button class="chip" data-facet="${fc.key}" data-val="${esc(k)}" aria-pressed="${sel.includes(k)}" ${!counts[k] && !sel.includes(k) ? "disabled" : ""}>${esc(fc.name(k))} <span class="n">${counts[k] || 0}</span></button>`).join("")
        : keys.map((k) => `<label class="opt ${!counts[k] && !sel.includes(k) ? "zero" : ""}" data-name="${esc(norm(fc.name(k)))}"><input type="checkbox" data-facet="${fc.key}" data-val="${esc(k)}" ${sel.includes(k) ? "checked" : ""}> <span>${esc(fc.name(k))}</span><span class="n">${counts[k] || 0}</span></label>`).join("");
      const open = fc.open || sel.length ? "open" : "";
      return `<details class="facet" ${open}><summary>${esc(fc.label)}${sel.length ? `<span class="sel-count">${sel.length}</span>` : ""}</summary>
        ${fc.search ? `<input class="facet-filter" placeholder="Filter ${esc(fc.label.toLowerCase())}…" data-filter-for="${fc.key}">` : ""}
        <div class="facet-body ${fc.style === "list" ? "list" : ""}" data-body="${fc.key}">${body}</div></details>`;
    }).join("");

    const active = [];
    if (st.q) active.push(`<button class="active-filter" data-clear="q">“${esc(st.q)}”</button>`);
    for (const fc of FACETS) for (const v of st.f[fc.key] || []) active.push(`<button class="active-filter" data-facet="${fc.key}" data-val="${esc(v)}">${esc(fc.name(v))}</button>`);

    main.innerHTML = `<div class="browse">
      <aside class="filters" id="filters" aria-label="Filters">
        <h1>Browse</h1>
        ${facetHTML}
        <p style="margin-top:14px"><button class="btn filters-btn" data-close-filters>Show ${res.length} results</button></p>
      </aside>
      <section>
        <div class="results-bar">
          <button class="btn filters-btn" data-open-filters>Filters${active.length ? ` (${active.length})` : ""}</button>
          <span class="count">${res.length} ${res.length === 1 ? "item" : "items"}</span>
          ${active.join("")}
          ${active.length ? `<button class="clear-all" data-clear="all">Clear all</button>` : ""}
          <span class="spacer"></span>
          <div class="view-toggle" role="group" aria-label="View">
            <button data-view="cards" aria-pressed="${st.view === "cards"}">Cards</button><button data-view="list" aria-pressed="${st.view === "list"}">List</button>
          </div>
          <label><span class="sr">Sort</span><select id="sort">
            <option value="id">Sort: by number</option>
            <option value="region">Sort: by region</option>
            <option value="evidence">Sort: by evidence type</option>
            <option value="random">Sort: shuffled</option>
          </select></label>
        </div>
        ${res.length ? `<div class="grid ${st.view === "list" ? "compact" : ""}">${res.map(card).join("")}</div>`
          : `<div class="empty">Nothing matches. <button class="clear-all" data-clear="all">Clear filters</button></div>`}
      </section></div>`;
    $("#sort").value = st.sort;
    if (st.q) $$(".card h3, .card p", main).forEach((el) => highlight(el, tokensOf(st.q)));

    const go = (nst, replace) => {
      const h = "#/browse" + toQuery(nst);
      if (replace) { history.replaceState(null, "", h); route(); } else location.hash = h;
    };
    main.onclick = (e) => {
      const b = e.target.closest("button[data-facet]");
      if (b) {
        const k = b.dataset.facet, v = b.dataset.val;
        const cur = new Set(st.f[k] || []);
        cur.has(v) ? cur.delete(v) : cur.add(v);
        st.f[k] = [...cur];
        return go(st);
      }
      const c = e.target.closest("[data-clear]");
      if (c) {
        if (c.dataset.clear === "q") st.q = ""; else { st.f = {}; st.q = ""; }
        return go(st);
      }
      const vw = e.target.closest("[data-view]");
      if (vw) { store.set("view", vw.dataset.view); st.view = vw.dataset.view; return go(st, true); }
      if (e.target.closest("[data-open-filters]")) $("#filters").classList.add("open");
      if (e.target.closest("[data-close-filters]")) $("#filters").classList.remove("open");
    };
    main.onchange = (e) => {
      const i = e.target.closest("input[data-facet]");
      if (i) {
        const k = i.dataset.facet, v = i.dataset.val;
        const cur = new Set(st.f[k] || []);
        i.checked ? cur.add(v) : cur.delete(v);
        st.f[k] = [...cur];
        return go(st);
      }
      if (e.target.id === "sort") { st.sort = e.target.value; if (st.sort === "random") seed = Math.floor(Math.random() * 1e9); go(st, true); }
    };
    main.oninput = (e) => {
      const ff = e.target.closest("[data-filter-for]");
      if (!ff) return;
      const t = norm(ff.value);
      $$(`[data-body="${ff.dataset.filterFor}"] .opt`, main).forEach((o) => (o.style.display = o.dataset.name.includes(t) ? "" : "none"));
    };
  }

  function viewTop10() {
    setNav("top10");
    const list = D.items.filter((i) => i.top10).sort((a, b) => a.top10 - b.top10);
    currentList = list.map((i) => i.id);
    main.innerHTML = `<div class="eyebrow">Ranked by base-rate × catastrophe prevented × clinician control</div>
      <h1>The Top 10</h1>
      <p class="lede">The ten items the original compendium rated most important, with its rationale. A ranking is an argument, not a finding: disagree in the issues.</p>
      <ol class="top10-list">${list.map((i) => `<li data-id="${i.id}" tabindex="0">
        <div class="rank">${i.top10}</div>
        <div><span class="card-id">${i.id}</span> <span class="badge t-${i.type}">${esc(typeLabel(i.type))}</span>
        <h3>${mdi(i.title)}</h3><p>${mdi(i.top10Rationale)}</p></div></li>`).join("")}</ol>`;
    main.onclick = (e) => { const li = e.target.closest("li[data-id]"); if (li && !e.target.closest("a")) location.hash = "#/item/" + li.dataset.id; };
    main.onkeydown = (e) => { const li = e.target.closest("li[data-id]"); if (li && e.key === "Enter") location.hash = "#/item/" + li.dataset.id; };
  }

  function viewAtlas() {
    setNav("atlas");
    const cCount = {};
    D.items.forEach((i) => i.countries.forEach((c) => (cCount[c] = (cCount[c] || 0) + 1)));
    const rCount = {};
    D.items.forEach((i) => i.regions.forEach((r) => (rCount[r] = (rCount[r] || 0) + 1)));
    const byRegion = {};
    Object.keys(cCount).forEach((c) => { const r = D.vocab.countries[c].region; (byRegion[r] ??= []).push(c); });
    currentList = D.items.map((i) => i.id);
    main.innerHTML = `<div class="eyebrow">Atlas</div><h1>Who exports what</h1>
      <p class="lede">The flagship models from each region, the lever that makes them work, and the reality check that usually gets left out of the conference talk.</p>
      <div class="atlas-grid">${D.atlas.map((a) => `<article class="atlas-card">
        <h3>${esc(a.name)}</h3>
        <dl><div><dt>Flagship exports</dt><dd>${mdi(a.flagship)}</dd></div>
        <div><dt>Core lever</dt><dd>${mdi(a.lever)}</dd></div>
        <div><dt>Reality check</dt><dd class="reality">${mdi(a.realityCheck)}</dd></div></dl>
        <div class="chip-cloud">${a.regions.map((r) => `<a class="chip" href="#/browse?region=${r}">${esc(regionName(r))} <span class="n">${rCount[r] || 0}</span></a>`).join("")}</div>
      </article>`).join("")}</div>
      <h2>By country</h2>
      ${Object.keys(D.vocab.regions).filter((r) => byRegion[r]).map((r) => `<h3>${esc(regionName(r))}</h3>
        <div class="country-list">${byRegion[r].sort((a, b) => cCount[b] - cCount[a]).map((c) => `<a href="#/browse?country=${c}"><span class="flag">${flag(c)}</span>${esc(countryName(c))}<span class="n">${cCount[c]}</span></a>`).join("")}</div>`).join("")}
      <p style="margin-top:24px"><a href="#/browse?region=global">${rCount.global || 0} items are global or cross-cutting →</a></p>`;
    main.onclick = null;
  }

  function viewPhrasebook(focusId) {
    setNav("phrasebook");
    const groups = [...new Set(D.playbook.map((p) => p.group))];
    main.innerHTML = `<div class="eyebrow">Phrasebook</div><h1>Verbatim lines from around the world</h1>
      <p class="lede">Every tradition has evolved its own verbal micro-technology for guarded histories, anosognosia stand-offs and coercive moments. Adapt, don't recite.</p>
      <div class="chip-cloud">${groups.map((g, i) => `<a class="chip" href="#/phrasebook" data-jump="g${i}">${esc(g)}</a>`).join("")}</div>
      ${groups.map((g, gi) => `<section class="pb-group" id="g${gi}"><h2>${esc(g)}</h2>
        ${D.playbook.filter((p) => p.group === g).map((p) => {
          const rel = D.items.filter((i) => i.programs.some((pr) => p.programs.includes(pr)));
          return `<article class="pb-entry" id="${p.id}">
            <div class="flags">${p.countries.map((c) => `<span class="flag">${flag(c)}</span>${esc(countryName(c))}`).join(", ") || esc(p.regions.map(regionName).join(", "))}</div>
            <h3>${mdi(p.name)}</h3>
            ${p.strategy ? `<p class="strategy">${mdi(p.strategy)}</p>` : ""}
            ${p.phrases.map((ph, k) => `<div class="phrase">${ph.label ? `<span class="label">${esc(ph.label)}</span>` : ""}${md(ph.text)}<button class="copy" data-copy="${p.id}:${k}">Copy</button></div>`).join("")}
            ${rel.length ? `<div class="pb-links">Related items: ${rel.map((i) => `<a class="xref" href="#/item/${i.id}" title="${esc(i._title)}">${i.id}</a>`).join(" ")}</div>` : ""}
          </article>`;
        }).join("")}</section>`).join("")}`;
    main.onclick = (e) => {
      const cp = e.target.closest("[data-copy]");
      if (cp) { const [id, k] = cp.dataset.copy.split(":"); const ph = D.playbook.find((p) => p.id === id).phrases[k]; return copy(plain(ph.text).replace(/^"|"$/g, "")); }
      const j = e.target.closest("[data-jump]");
      if (j) { e.preventDefault(); document.getElementById(j.dataset.jump)?.scrollIntoView({ behavior: "smooth" }); }
    };
    if (focusId) requestAnimationFrame(() => document.getElementById(focusId)?.scrollIntoView());
  }

  function viewPatterns(focusId) {
    setNav("patterns");
    const P = D.patterns;
    const groups = [...new Set(P.list.map((p) => p.group))];
    const span = P.from === P.to ? P.from : `${P.from} to ${P.to}`;
    const reportUrl = Object.fromEntries(P.list.flatMap((p) => p.reports.map((r) => [r.id, r.url])));
    const quoted = (q) => `${/^[A-Z]/.test(q) ? "" : "…"}${esc(q)}${/[.?!]$/.test(q) ? "" : "…"}`;
    main.innerHTML = `<div class="eyebrow">Failure patterns</div><h1>How care fails, over and over</h1>
      <p class="lede">${P.list.length} ways things went wrong, drawn from ${P.read.toLocaleString("en-AU")} mental health related reports written by coroners in England and Wales (${span}). Each one ends with something to check on your own ward or team.</p>
      <p class="callout verify">These show <b>how</b> services fail, not how often. A coroner writes only when they see a risk of future deaths, there is no count of care that went well, and it is one health system. Report counts are a minimum: Claude did the tagging, from the full text for 2016 to early 2023 and from its own reading notes for later reports, and nobody has checked the tags. ${P.read - P.matched} of the ${P.read.toLocaleString("en-AU")} reports are not tagged to any pattern here; many of those concern prisons, police, housing or ambulances.</p>
      <div class="chip-cloud">${groups.map((g, i) => `<a class="chip" href="#/patterns" data-jump="fp${i}">${esc(g)} <span class="n">${P.list.filter((p) => p.group === g).length}</span></a>`).join("")}</div>
      ${groups.map((g, gi) => `<section class="pb-group" id="fp${gi}"><h2>${esc(g)}</h2>
        ${P.list.filter((p) => p.group === g).map((p) => `<article class="pb-entry pattern" id="${p.id}">
          <div class="tile-meta">Seen in at least ${p.reports.length} reports</div>
          <h3>${esc(p.title)}</h3>
          <p class="pattern-body">${esc(p.body)}</p>
          <div class="pattern-check"><b>Check this on your ward</b>${esc(p.check)}</div>
          <details><summary>In the coroners' words, and the reports</summary>
            ${p.quotes.map((q) => `<blockquote>${quoted(q.text)} <a href="${esc(reportUrl[q.report])}" target="_blank" rel="noopener">${q.report}</a></blockquote>`).join("")}
            <div class="pattern-reports">${p.reports.map((r) => `<a href="${esc(r.url)}" target="_blank" rel="noopener">${r.id}</a>`).join(" ")}</div>
            ${p.reports.some((r) => r.item) ? `<div class="pb-links">Items on this site: ${p.reports.filter((r) => r.item).map((r) => `<a class="xref" href="#/item/${r.item}" title="${esc(byId[r.item]._title)}">${r.item}</a>`).join(" ")}</div>` : ""}
          </details>
        </article>`).join("")}</section>`).join("")}`;
    main.onclick = (e) => {
      const j = e.target.closest("[data-jump]");
      if (j) { e.preventDefault(); document.getElementById(j.dataset.jump)?.scrollIntoView({ behavior: "smooth" }); }
    };
    if (focusId) requestAnimationFrame(() => document.getElementById(focusId)?.scrollIntoView());
  }

  function viewLongList(group) {
    setNav(group);
    const list = D.longform.filter((l) => l.group === group).sort((a, b) => a.order - b.order);
    const meta = {
      "deep-dive": ["Deep dives", "Pharmacology & neurobiology syntheses", "Longer pieces: the high-volume monotherapy matrix, global clozapine utilisation and titration, the muscarinic reality check, an Australian mood-stabiliser benchmark matrix, and a two-level model of bipolar neurobiology."],
      bedside: ["Bedside", "Chips 'n' tips", "Sixty-second exam hacks, pocket pharmacology, grey-zone tie-breakers, ward craft, Queensland medico-legal armour and clinician longevity."],
    }[group];
    main.innerHTML = `<div class="eyebrow">${esc(meta[0])}</div><h1>${esc(meta[1])}</h1><p class="lede">${esc(meta[2])}</p>
      <div class="lf-list">${list.map((l) => `<a class="lf-card" href="#/read/${l.id}"><h3>${esc(l.title)}</h3><p>${esc(plain(l.body).slice(0, 220))}</p></a>`).join("")}</div>`;
    main.onclick = null;
  }

  function viewRead(id) {
    const l = D.longform.find((x) => x.id === id);
    if (!l) return viewNotFound();
    const group = l.group === "deep-dive" ? "deep-dives" : l.group;
    setNav(group);
    const sibs = D.longform.filter((x) => x.group === l.group).sort((a, b) => a.order - b.order);
    main.innerHTML = `<div class="reader">
      <nav class="reader-toc" aria-label="Section pages">${sibs.map((s) => `<a href="#/read/${s.id}" class="${s.id === id ? "active" : ""}">${esc(s.title)}</a>`).join("")}</nav>
      <article><a class="back" href="#/${group}">← ${group === "deep-dives" ? "Deep dives" : group === "bedside" ? "Bedside" : "Back"}</a>
        <h1>${esc(l.title)}</h1><div class="prose">${md(l.body)}</div>
        <p class="callout verify">Unverified synthesis carried over from the original compendium. Check figures against primary sources before relying on them. <a href="${REPO}/edit/main/content/longform/${String(l.order).padStart(2, "0")}-${l.id}.md">Edit on GitHub</a></p>
      </article></div>`;
    main.onclick = null;
    window.scrollTo(0, 0);
  }

  function viewAbout() {
    setNav("about");
    const m = D.longform.find((l) => l.id === "about-method");
    const ev = Object.entries(D.vocab.evidence).map(([k, v]) => `<li><b>${esc(v)}</b> <a href="#/browse?evidence=${k}">(${D.items.filter((i) => i.evidence === k).length})</a></li>`).join("");
    const recalled = D.items.filter((i) => i.provenance === "contains-recalled").length;
    main.innerHTML = `<div class="eyebrow">About</div><h1>How this compendium works</h1>
      <div class="prose">
        <h3>What it is</h3>
        <p>${D.items.length} short items in three types: <b>practice points</b> (things worth doing), <b>pearls</b> (things worth knowing) and <b>pitfalls</b> (things worth not doing), plus a phrasebook, deep dives and bedside tips. Each item is tagged by country, region, theme, the kind of evidence it claims, and any named model or service it describes, so you can slice it any way you like.</p>
        <h3>How much to trust it</h3>
        <p>The original items carry <b>verification: unverified</b>. Overnight pipeline items and hand-picked service models are checked against an abstract or source page, not the full paper; each item says which. The original text was compiled from a mix of literature retrieval and clinical memory; ${recalled} items contain claims explicitly marked <span class="recalled">recalled</span>. Unmarked figures were claimed as retrieved but have not yet been checked against primary sources here. Treat specific numbers, trial names and dates as leads, not facts.</p>
        <p>The <b>evidence claimed</b> tag records what kind of evidence the item itself cites. It is not a GRADE rating, and an item tagged "Randomised trial" is not thereby verified.</p>
        <ul>${ev}</ul>
        <h3>Jurisdiction</h3>
        <p>Default lens is Australian (TGA, PBS, RANZCP, Queensland <i>Mental Health Act 2016</i>). Overseas regulatory, scheduling and funding details are flagged as such; their evidence often travels, their rules don't.</p>
        <h3>Method</h3>
        ${md(m ? m.body : "")}
        <h3>Contributing</h3>
        <p>Each item is a single Markdown file in <a href="${REPO}/tree/main/content/items"><code>content/items/</code></a>. Fix a fact, add a source, or retag it by editing the file on GitHub; the site rebuilds from the files. See the <a href="${REPO}#readme">README</a>.</p>
      </div>`;
    main.onclick = null;
  }

  function viewNotFound() {
    setNav("");
    main.innerHTML = `<h1>Not found</h1><p class="lede">That page or item doesn't exist. <a href="#/browse">Browse everything</a>.</p>`;
  }

  /* ---------- item modal ---------- */
  function openItem(id) {
    const it = byId[id];
    if (!it) { closeModal(true); return viewNotFound(); }
    if (!currentList.includes(id)) currentList = D.items.map((i) => i.id);
    const pos = currentList.indexOf(id);
    const prev = currentList[pos - 1], next = currentList[pos + 1];
    const pb = D.playbook.filter((p) => p.programs.some((pr) => it.programs.includes(pr)));
    const st = parseQuery((bgRoute.split("?")[1]) || "");
    const editUrl = `${REPO}/edit/main/content/items/${it.id}.md`;
    const issueUrl = `${REPO}/issues/new?title=${encodeURIComponent(`${it.id}: `)}&body=${encodeURIComponent(`Item: ${it.id} — ${it._title}\n\nWhat's wrong / source to add:\n`)}`;
    panel.innerHTML = `
      <div class="modal-nav">
        <span class="pos">${pos + 1} of ${currentList.length}</span>
        <button data-go="${prev || ""}" ${prev ? "" : "disabled"} title="Previous (←)">←</button>
        <button data-go="${next || ""}" ${next ? "" : "disabled"} title="Next (→)">→</button>
        <button data-copylink title="Copy link">Link</button>
        <button data-close title="Close (Esc)">Close</button>
      </div>
      <header class="item-head t-${it.type}">
        <div class="card-top"><span class="card-id">${it.id}</span><span class="badge t-${it.type}">${esc(typeLabel(it.type))}</span>${it.top10 ? `<span class="badge star">★ Top 10 #${it.top10}</span>` : ""}<span class="badge warn" title="${esc(D.vocab.verification[it.verification])}">${esc(it.verification)}</span></div>
        <h1 id="modal-title">${mdi(it.title)}</h1>
      </header>
      <div class="prose" id="item-body">${md(it.body)}</div>
      ${it.top10 ? `<div class="callout top10"><b>Why it's in the Top 10 (#${it.top10}).</b> ${mdi(it.top10Rationale)}</div>` : ""}
      <dl class="meta-grid">
        <dt>Where</dt><dd>${it.countries.map((c) => `<a class="chip" href="#/browse?country=${c}">${flag(c)} ${esc(countryName(c))}</a>`).join("")}${it.regions.filter((r) => !it.countries.some((c) => D.vocab.countries[c].region === r)).map((r) => `<a class="chip" href="#/browse?region=${r}">${esc(regionName(r))}</a>`).join("")}</dd>
        <dt>Themes</dt><dd>${it.themes.map((t) => `<a class="chip" href="#/browse?theme=${t}">${esc(themeName(t))}</a>`).join("")}</dd>
        ${it.programs.length ? `<dt>Model / service</dt><dd>${it.programs.map((p) => `<a class="chip" href="#/browse?program=${encodeURIComponent(p)}">${esc(p)}</a>`).join("")}</dd>` : ""}
        <dt>Evidence claimed</dt><dd><a class="chip" href="#/browse?evidence=${it.evidence}">${esc(evName(it.evidence))}</a></dd>
        <dt>Provenance</dt><dd>${it.provenance === "contains-recalled" ? "Contains claims marked <span class=\"recalled\">recalled</span>" : /^pipeline/.test(it.provenance || "") ? "Overnight pipeline: every quote matched the source word for word; the summary is machine-written and was included on review" : it.provenance === "handpicked" ? "Hand-picked by country search and written by Claude; figures and quotes checked against the abstract or source page, not the full paper" : "Figures claimed as retrieved, not yet verified"}</dd>
        <dt>Sources</dt><dd>${it.sources.length ? it.sources.map((s) => /^https?:/.test(s) ? `<a href="${esc(s)}">${esc(s.replace(/^https?:\/\//, "").slice(0, 60))}</a>` : esc(s)).join("<br>") : `<span style="color:var(--muted)">None attached yet. <a href="${issueUrl}">Suggest one</a></span>`}</dd>
        <dt>Original section</dt><dd>${esc(it.section)}</dd>
      </dl>
      ${pb.length ? `<h3>In the phrasebook</h3>${pb.map((p) => `<a class="phrase-link" href="#/phrasebook/${p.id}">${mdi(p.name)} →</a>`).join("")}` : ""}
      ${it.related.length ? `<h3>Related</h3><div class="related">${it.related.map((r) => card(byId[r])).join("")}</div>` : ""}
      <p class="callout verify">Spotted an error or have a source? <a href="${editUrl}">Edit on GitHub</a> or <a href="${issueUrl}">open an issue</a>.</p>`;
    if (st.q) highlight($("#item-body", panel), tokensOf(st.q));
    modal.hidden = false;
    document.body.style.overflow = "hidden";
    panel.scrollTop = 0;
    panel.focus();
    document.title = `${it.id} · ${it._title} · Global Psychiatry Compendium`;
  }

  function closeModal(silent) {
    if (modal.hidden) return;
    modal.hidden = true;
    document.body.style.overflow = "";
    document.title = "Global Psychiatry Compendium";
    if (!silent) {
      if (navigatedInApp && history.length > 1) history.back();
      else location.hash = bgRoute;
    }
  }

  panel.addEventListener("click", (e) => {
    const g = e.target.closest("[data-go]");
    if (g && g.dataset.go) { history.replaceState(null, "", "#/item/" + g.dataset.go); return openItem(g.dataset.go); }
    if (e.target.closest("[data-copylink]")) return copy(location.href);
    if (e.target.closest("[data-close]")) return closeModal();
    const a = e.target.closest('a[href^="#/item/"]');
    if (a) { e.preventDefault(); const id = a.getAttribute("href").slice(7); history.replaceState(null, "", "#/item/" + id); openItem(id); }
  });
  modal.addEventListener("click", (e) => { if (e.target.hasAttribute("data-close") && e.target.classList.contains("modal-backdrop")) closeModal(); });

  /* ---------- router ---------- */
  function renderPage(hash) {
    const [path, qs] = hash.replace(/^#/, "").split("?");
    const parts = path.split("/").filter(Boolean);
    main.onclick = main.onchange = main.oninput = main.onkeydown = null;
    switch (parts[0]) {
      case undefined: return viewHome();
      case "browse": return viewBrowse(qs);
      case "top10": return viewTop10();
      case "atlas": return viewAtlas();
      case "patterns": return viewPatterns(parts[1]);
      case "phrasebook": return viewPhrasebook(parts[1]);
      case "deep-dives": return viewLongList("deep-dive");
      case "bedside": return viewLongList("bedside");
      case "read": return viewRead(parts[1]);
      case "about": return viewAbout();
      default: return viewNotFound();
    }
  }

  let lastRendered = null;
  function route() {
    const hash = location.hash || "#/";
    $("#mainnav").classList.remove("open");
    if (hash.startsWith("#/item/")) {
      if (lastRendered === null) { bgRoute = "#/browse"; renderPage(bgRoute); lastRendered = bgRoute; }
      return openItem(decodeURIComponent(hash.slice(7)));
    }
    closeModal(true);
    if (hash !== lastRendered) {
      const samePage = lastRendered && lastRendered.split("?")[0] === hash.split("?")[0];
      const y = window.scrollY;
      renderPage(hash);
      if (samePage && hash.startsWith("#/browse")) window.scrollTo(0, y);
      else if (!/^#\/(phrasebook|patterns)\//.test(hash)) window.scrollTo(0, 0);
      lastRendered = hash;
      bgRoute = hash;
    }
  }

  function surprise() {
    const it = D.items[Math.floor(Math.random() * D.items.length)];
    currentList = D.items.map((i) => i.id);
    navigatedInApp = true;
    location.hash = "#/item/" + it.id;
  }

  /* ---------- global events ---------- */
  window.addEventListener("hashchange", () => { navigatedInApp = true; route(); });
  document.addEventListener("click", (e) => { if (e.target.closest("[data-surprise], #surprise")) surprise(); });

  let qTimer;
  $("#q").addEventListener("input", (e) => {
    clearTimeout(qTimer);
    qTimer = setTimeout(() => {
      const onBrowse = (location.hash || "").startsWith("#/browse");
      const st = onBrowse ? parseQuery(location.hash.split("?")[1]) : { f: {}, sort: "id" };
      st.q = e.target.value.trim();
      const h = "#/browse" + toQuery(st);
      if (onBrowse) { history.replaceState(null, "", h); route(); } else location.hash = h;
      requestAnimationFrame(() => $("#q").focus());
    }, 140);
  });

  document.addEventListener("keydown", (e) => {
    const typing = /^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement?.tagName);
    if (e.key === "Escape") {
      if (!modal.hidden) return closeModal();
      $("#filters")?.classList.remove("open");
      if (typing) document.activeElement.blur();
      return;
    }
    if (typing || e.metaKey || e.ctrlKey || e.altKey) return;
    if (e.key === "/") { e.preventDefault(); $("#q").focus(); $("#q").select(); }
    else if (e.key === "r") surprise();
    else if (!modal.hidden && (e.key === "ArrowRight" || e.key === "ArrowLeft" || e.key === "j" || e.key === "k")) {
      const btns = $$("[data-go]", panel);
      const target = (e.key === "ArrowRight" || e.key === "j") ? btns[1] : btns[0];
      if (target && target.dataset.go) target.click();
    }
  });

  $("#menu-toggle").addEventListener("click", () => {
    const n = $("#mainnav"); n.classList.toggle("open");
    $("#menu-toggle").setAttribute("aria-expanded", n.classList.contains("open"));
  });

  const savedTheme = store.get("theme");
  if (savedTheme) document.documentElement.dataset.theme = savedTheme;
  $("#theme-toggle").addEventListener("click", () => {
    const cur = document.documentElement.dataset.theme || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
    const nxt = cur === "dark" ? "light" : "dark";
    document.documentElement.dataset.theme = nxt;
    store.set("theme", nxt);
  });

  /* ---------- boot ---------- */
  fetch("data/compendium.json")
    .then((r) => { if (!r.ok) throw new Error(r.status); return r.json(); })
    .then((data) => {
      D = data;
      byId = Object.fromEntries(D.items.map((i) => [i.id, i]));
      marked.setOptions({ gfm: true, breaks: false });
      buildIndex();
      route();
    })
    .catch((err) => {
      main.innerHTML = `<h1>Couldn't load the data</h1><p class="lede">data/compendium.json failed to load (${esc(err.message)}). If you opened index.html straight from disk, serve the folder instead: <code>python3 -m http.server</code>.</p>`;
    });
})();
