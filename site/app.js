/* BLD Peloton - renders site/data/*.json.
 * To add a statistic: write a JSON file in pipeline/run.py (dump(...)),
 * then add an entry to SECTIONS below: {id, title, files, render(d)}. */

const esc = s => String(s == null ? "" : s).replace(/[&<>"']/g,
  c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
const t = cs => {
  if (cs == null) return "-";
  if (cs < 0) return cs === -1 ? "DNF" : "DNS";
  const s = cs / 100;
  return s >= 60 ? Math.floor(s / 60) + ":" + (s % 60).toFixed(2).padStart(5, "0") : s.toFixed(2);
};
const pct = p => p == null ? "-" : (100 * p).toFixed(p < 0.1 ? 1 : 0) + "%";
const wca = id => `<a href="https://www.worldcubeassociation.org/persons/${esc(id)}">${esc(id)}</a>`;
let ME = null;

function table(cols, rows) {
  const head = cols.map(c => `<th>${c[0]}</th>`).join("");
  const body = rows.map(r => `<tr class="${r.person_id === ME ? "me" : ""}">` +
    cols.map(c => `<td>${c[1](r)}</td>`).join("") + "</tr>").join("");
  return `<div class="scroll"><table><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table></div>`;
}

const RANK_COLS = [
  ["#", r => r.rank],
  ["Name", r => `${esc(r.name)} <span class="note">${esc(r.country || "")}</span>`],
  ["Bo5 erw.", r => t(r.metric)],
  ["Vorwoche", r => r.prev_rank == null ? "neu" : r.prev_rank],
  ["Attempts", r => r.n_attempts],
  ["Erfolg", r => pct(r.success_rate)],
  ["Best", r => t(r.best)],
  ["Mo5 best", r => t(r.mean_best5)],
  ["Median ok", r => t(r.median_success)],
  ["Letztes", r => esc(r.last_date)],
];

function line(points, opts) {
  // points: [[label, value]], simple responsive SVG line chart
  const W = 460, H = 180, L = 40, R = 10, T = 10, B = 24;
  const vals = points.map(p => p[1]).filter(v => v != null);
  if (vals.length === 0) return '<p class="note">Noch keine Daten.</p>';
  let lo = opts.min != null ? opts.min : Math.min(...vals), hi = opts.max != null ? opts.max : Math.max(...vals);
  if (hi === lo) { hi += 1; lo -= 1; }
  const x = i => L + (points.length === 1 ? (W - L - R) / 2 : i * (W - L - R) / (points.length - 1));
  let y = v => T + (H - T - B) * (hi - v) / (hi - lo);
  if (opts.invert) y = v => T + (H - T - B) * (v - lo) / (hi - lo);
  const pts = points.map((p, i) => p[1] == null ? null : [x(i), y(p[1])]).filter(Boolean);
  const ticks = [lo, (lo + hi) / 2, hi].map(v =>
    `<line class="ax" x1="${L}" x2="${W - R}" y1="${y(v)}" y2="${y(v)}"/>` +
    `<text x="${L - 4}" y="${y(v) + 4}" text-anchor="end">${opts.fmt(v)}</text>`).join("");
  const lbl = [0, points.length - 1].filter((v, i, a) => a.indexOf(v) === i).map(i =>
    `<text x="${x(i)}" y="${H - 6}" text-anchor="${i === 0 && points.length > 1 ? "start" : "end"}">${esc(points[i][0])}</text>`).join("");
  return `<svg viewBox="0 0 ${W} ${H}" width="100%" role="img" aria-label="${esc(opts.title)}">${ticks}${lbl}` +
    `<polyline class="ln" points="${pts.map(p => p.join(",")).join(" ")}"/>` +
    pts.map(p => `<circle class="dot" cx="${p[0]}" cy="${p[1]}" r="3"/>`).join("") + "</svg>";
}

const SECTIONS = [
  {id: "overview", title: "Ueberblick", files: ["ranking", "worlds"], render: d => {
    const me = d.ranking.me || {}, w = d.worlds, p = w.me || [];
    const cutF = w.cuts[1] ? t(w.cuts[1][1]) : "-";
    const k = (v, l) => `<div class="kpi"><div class="v">${v}</div><div class="l">${l}</div></div>`;
    return `<div class="kpis">${k(me.rank || "-", "Form-Rang")}${k(t(me.metric), "erwarteter Bo5-Single")}` +
      `${k(pct(p[1]), "Finalchance " + esc(w.competition_id))}${k(pct(p[0]), "Chance Runde 2")}` +
      `${k(cutF, "gesch. Final-Cut (R2)")}${k(w.field, "Registrierte 333bf")}</div>`;
  }},
  {id: "me", title: "Meine Position", files: ["ranking"], render: d =>
    table(RANK_COLS, d.ranking.neighbours) },
  {id: "movers", title: "Auf- und Absteiger", files: ["ranking", "meta"], render: d => {
    if (!d.meta.prev_snapshot_date) return '<p class="note">Noch kein Vorwochen-Snapshot.</p>';
    const cols = [RANK_COLS[0], RANK_COLS[1], ["+/-", r => `<span class="${r.delta > 0 ? "up" : "down"}">${r.delta > 0 ? "+" : ""}${r.delta}</span>`],
      RANK_COLS[3], RANK_COLS[2]];
    return `<p class="note">Vergleich mit ${esc(d.meta.prev_snapshot_date)} (Top 200).</p><div class="grid2">` +
      `<div><h3>Aufsteiger</h3>${table(cols, d.ranking.up)}</div><div><h3>Absteiger</h3>${table(cols, d.ranking.down)}</div></div>` +
      `<h3>Neu in den Top 100</h3>` + (d.ranking.new_top.length ? table(RANK_COLS.slice(0, 4), d.ranking.new_top) : '<p class="note">Keine.</p>');
  }},
  {id: "worlds", title: "Finalchance Worlds 2027", files: ["worlds", "history"], render: d => {
    const w = d.worlds, h = d.history;
    const rnd = w.rounds.map(r => `${esc(r.id)}: Bo${r.k}, Limit ${t(r.time_limit)}` +
      (r.level ? `, Top ${r.level} weiter` : "")).join(" &middot; ");
    const cuts = w.cuts.map((c, i) => `R${i + 1}: ${t(c[1])} <span class="note">(80%: ${t(c[0])} - ${t(c[2])})</span>`).join("<br>");
    return `<p class="note">${rnd}. ${w.field} Registrierte, ${w.n_sims} Simulationen, ` +
      `${w.fallback} mit Fallback-Verteilung (zu wenige Attempts). Max. 75% kommen pro Runde weiter.</p>` +
      `<p><b>Geschaetzter Cut</b> (schlechtester qualifizierter Single)<br>${cuts}</p>` +
      `<div class="grid2"><div><h3>Meine Finalchance</h3>` +
      line(h.chance.map(r => [r.snapshot_date, r.p_final]), {min: 0, fmt: pct, title: "Finalchance"}) +
      `</div><div><h3>Mein Form-Rang</h3>` +
      line(h.rank.map(r => [r.snapshot_date, r.rank]), {invert: true, fmt: v => Math.round(v), title: "Form-Rang"}) +
      `</div></div><h3>Feld</h3>` +
      table([["#", r => r.i], ["Name", r => `${esc(r.name)} <span class="note">${esc(r.country || "")}${r.fallback ? " *" : ""}</span>`],
             ["R2", r => pct(r.p_r2)], ["Finale", r => pct(r.p_final)], ["WCA", r => wca(r.person_id)]],
            w.chances.map((r, i) => Object.assign({i: i + 1}, r))) +
      '<p class="note">* wenige Attempts im Fenster: Verteilung mit aehnlich starken Personen gemischt.</p>';
  }},
  {id: "backtest", title: "Backtest Worlds 2025", files: ["worlds"], render: d => {
    const b = d.worlds.backtest;
    return `<p>Modell mit Stand ${esc(b.asof)}, Feld = ${b.registered} Registrierte (angetreten: ${b.competed_r1}). ` +
      `<b>${b.hits_topN} von ${b.finalists}</b> Finalisten waren unter den ${b.finalists} hoechsten Prognosen. ` +
      `Brier-Score ${b.brier} (naive Basis ${b.baseline_brier}, kleiner ist besser).</p>` +
      `<p>Cut R1: simuliert ${t(b.cuts_sim_p10_p50_p90[0][1])}, tatsaechlich ${t(b.cuts_actual[0])} &middot; ` +
      `Cut R2: simuliert ${t(b.cuts_sim_p10_p50_p90[1][1])}, tatsaechlich ${t(b.cuts_actual[1])}</p>` +
      table([["Bereich", r => esc(r.bin)], ["Personen", r => r.n], ["prognostiziert", r => pct(r.predicted)], ["tatsaechlich", r => pct(r.actual)]],
            b.calibration) + '<p class="note">Kalibrierung: Anteil Finalisten je Prognose-Bereich.</p>';
  }},
  {id: "past", title: "Fruehere Worlds", files: ["worlds"], render: d =>
    table([["Worlds", r => esc(r.competition_id)], ["Runden (Teilnehmer / weiter / Cut)", r => r.rounds.map(x =>
      `${esc(x.round)}: ${x.competitors}` + (x.advanced ? ` / ${x.advanced} / ${t(x.cut)}` : "")).join(" &middot; ")]],
      d.worlds.past.slice().reverse()) },
  {id: "ranking", title: "Form-Ranking Top 200", files: ["ranking", "meta"], render: d => {
    const s = d.meta.settings;
    return `<p class="note">Kennzahl: Median des simulierten besten von ${s.ROUND_ATTEMPTS} Attempts ` +
      `(Zeitlimit ${t(s.TIME_LIMIT)}), Fenster ${s.WINDOW_DAYS} Tage, Halbwertszeit ${s.HALF_LIFE_DAYS} Tage, ` +
      `mindestens ${s.MIN_ATTEMPTS} Attempts.</p>` + table(RANK_COLS, d.ranking.top);
  }},
];

$(async function () {
  const need = [...new Set(["meta", ...SECTIONS.flatMap(s => s.files)])];
  const d = {};
  await Promise.all(need.map(f => $.getJSON(`data/${f}.json`).then(x => { d[f] = x; })));
  ME = d.meta.me;
  $("#stand").text(`Datenstand ${d.meta.export_date.slice(0, 10)} (WCA Export ${d.meta.export_version})`);
  $("#asof").text(d.meta.export_date.slice(0, 10));
  for (const s of SECTIONS) {
    $("#nav").append(`<a href="#${s.id}">${esc(s.title)}</a>`);
    let html;
    try { html = s.render(d); } catch (e) { html = `<p class="note">Fehler: ${esc(e.message)}</p>`; }
    $("#main").append(`<section id="${s.id}"><h2>${esc(s.title)}</h2>${html}</section>`);
  }
});
