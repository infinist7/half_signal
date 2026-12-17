"use strict";

const PERIOD_LABEL = { ath: "역사상 최고점", "10y": "최근 10년 최고점", "5y": "최근 5년 최고점" };
const SCALE_MAX = 0.8; // bar scale: 0% .. -80%
const SPARK_W = 140, SPARK_H = 34;

let DATA = null;
let period = "ath";
let sortKey = "dd", sortAsc = true;

const $ = (s, el = document) => el.querySelector(s);
const pct = (x, d = 1) => (x * 100).toFixed(d) + "%";
const num = (x) => x.toLocaleString("en-US", { maximumFractionDigits: x >= 1000 ? 0 : 2 });
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
const shortDate = (d) => d ? d.slice(2).replace(/-/g, ".") : "";

async function init() {
  const res = await fetch("data.json", { cache: "no-store" });
  DATA = await res.json();
  const h = location.hash.slice(1);
  if (PERIOD_LABEL[h]) period = h;
  document.querySelectorAll(".seg button").forEach((b) => b.addEventListener("click", () => setPeriod(b.dataset.period)));
  document.querySelectorAll("th[data-sort]").forEach((th) => th.addEventListener("click", () => {
    const k = th.dataset.sort;
    if (sortKey === k) sortAsc = !sortAsc; else { sortKey = k; sortAsc = k !== "close" ? true : false; if (k === "name") sortAsc = true; }
    renderTable();
  }));
  window.addEventListener("hashchange", () => { const h2 = location.hash.slice(1); if (PERIOD_LABEL[h2]) setPeriod(h2, false); });
  render();
}

function setPeriod(p, push = true) {
  period = p;
  if (push) history.replaceState(null, "", "#" + p);
  render();
}

function render() {
  document.querySelectorAll(".seg button").forEach((b) => b.setAttribute("aria-checked", String(b.dataset.period === period)));
  renderAnswer();
  renderTable();
  renderFoot();
}

const ok = (it) => it.periods && it.periods[period];
const P = (it) => it.periods[period];

function renderAnswer() {
  const items = DATA.items.filter(ok);
  const hits = items.filter((it) => P(it).level === "hit").sort((a, b) => P(a).dd_low - P(b).dd_low);
  const nears = items.filter((it) => P(it).level === "near").sort((a, b) => P(a).dd_close - P(b).dd_close);
  const el = $("#answer");
  el.classList.toggle("yes", hits.length > 0);
  const a = hits.length ? `예 — ${hits.length}개 지수가 -50%에 닿았습니다` : "아니오 — -50%에 닿은 지수가 없습니다";
  const names = hits.map((it) => `${esc(it.name_ko)} ${pct(P(it).dd_low)}`).join(" · ");
  const nearTxt = nears.length
    ? `-40% 접근 ${nears.length}개<br>${nears.map((it) => `${esc(it.name_ko)} ${pct(P(it).dd_close)}`).join(" · ")}`
    : "-40% 접근 지수 없음";
  el.innerHTML = `
    <div class="hero" aria-hidden="true">${hits.length}</div>
    <div>
      <div class="a">${a}</div>
      ${names ? `<div class="names">${names}</div>` : ""}
    </div>
    <div class="near">${nearTxt}</div>`;
}

function sortVal(it) {
  if (!ok(it)) return Infinity;
  switch (sortKey) {
    case "name": return it.name_ko;
    case "close": return it.close;
    case "ddlow": return P(it).dd_low;
    default: return P(it).dd_close;
  }
}

function renderTable() {
  const rows = [...DATA.items].sort((a, b) => {
    if (!ok(a) !== !ok(b)) return ok(a) ? -1 : 1;
    const va = sortVal(a), vb = sortVal(b);
    const c = typeof va === "string" ? va.localeCompare(vb, "ko") : va - vb;
    return sortAsc ? c : -c;
  });
  document.querySelectorAll("th[data-sort]").forEach((th) => {
    th.querySelector(".arrow")?.remove();
    if (th.dataset.sort === sortKey) (th.querySelector(".lbl") || th).insertAdjacentHTML("beforeend", `<span class="arrow">${sortAsc ? "▲" : "▼"}</span>`);
  });
  const tb = $("#tbl tbody");
  tb.innerHTML = rows.map(rowHtml).join("");
  tb.querySelectorAll("tr[data-id]").forEach((tr) => bindRow(tr, DATA.items.find((i) => i.id === tr.dataset.id)));
}

function ddBar(p) {
  const w = Math.min(-p.dd_close, SCALE_MAX) / SCALE_MAX * 100;
  const lw = Math.min(-p.dd_low, SCALE_MAX) / SCALE_MAX * 100;
  const clipped = -p.dd_close > SCALE_MAX ? " ›" : "";
  return `<div class="ddbar">
    <div class="track">
      <i class="ref r40" style="left:${0.4 / SCALE_MAX * 100}%"></i>
      <i class="ref r50" style="left:${0.5 / SCALE_MAX * 100}%"></i>
      <div class="fill ${p.level}" style="width:${Math.max(w, 0.6)}%"></div>
      <i class="lowmark" style="left:${lw}%"></i>
    </div>
    <span class="val">${pct(p.dd_close)}${clipped}</span>
  </div>`;
}

function spark(it) {
  const s = it.spark_ath_dd || [];
  if (s.length < 2) return "";
  const lo = -SCALE_MAX;
  const x = (i) => (i / (s.length - 1)) * SPARK_W;
  const y = (v) => (Math.max(v, lo) / lo) * SPARK_H; // 0 at top, -80% at bottom
  const d = s.map(([, v], i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join("");
  const last = s[s.length - 1];
  return `<svg width="${SPARK_W}" height="${SPARK_H}" viewBox="0 0 ${SPARK_W} ${SPARK_H}" role="img"
      aria-label="${esc(it.name_ko)} 최근 1년 역사상 고점 대비 하락률, 최근 ${pct(last[1])}">
    <line class="ref" x1="0" x2="${SPARK_W}" y1="0" y2="0"></line>
    <line class="ref-hit" x1="0" x2="${SPARK_W}" y1="${y(-0.5)}" y2="${y(-0.5)}"></line>
    <path class="spark-line" d="${d}"></path>
    <circle class="spark-dot" cx="${x(s.length - 1)}" cy="${y(last[1])}" r="3.5"></circle>
    <line class="xhair" x1="0" x2="0" y1="0" y2="${SPARK_H}" stroke="currentColor" stroke-width="1" visibility="hidden"></line>
    <rect class="hit-area" x="-4" y="-4" width="${SPARK_W + 8}" height="${SPARK_H + 8}"></rect>
  </svg>`;
}

function badge(p) {
  if (p.level === "hit") return `<span class="badge hit"><span class="ic" aria-hidden="true">!</span>도달</span>`;
  if (p.level === "near") return `<span class="badge near"><span class="ic" aria-hidden="true">↓</span>접근</span>`;
  return `<span class="badge normal">정상</span>`;
}

function rowHtml(it) {
  const name = `<td class="c-name name"><b>${esc(it.name_ko)}</b><span class="cc">${esc(it.country)}</span>
      ${it.history_note ? `<br><span class="note">이력 ${esc(it.history_start?.slice(0, 4))}~</span>` : ""}</td>`;
  if (!ok(it)) {
    return `<tr class="dim">${name}<td colspan="6" class="muted">데이터 없음 — ${esc(it.error || "")}</td></tr>`;
  }
  const p = P(it);
  const stale = it.stale ? ` <span title="최신 데이터 아님">⏸</span>` : "";
  return `<tr data-id="${esc(it.id)}" class="lvl-${p.level}${it.stale ? " dim" : ""}">
    ${name}
    <td class="c-close num">${num(it.close)}${stale}<small>${shortDate(it.asof)}</small></td>
    <td class="c-peak num">${num(p.peak)}<small>${shortDate(p.peak_date)}</small></td>
    <td class="c-dd">${ddBar(p)}</td>
    <td class="c-ddlow num">${pct(p.dd_low)}</td>
    <td class="c-spark">${spark(it)}</td>
    <td class="c-status">${badge(p)}</td>
  </tr>`;
}

/* ---------- tooltips ---------- */
const tip = () => $("#tip");
function showTip(html, ev) {
  const t = tip();
  t.innerHTML = html;
  t.hidden = false;
  const pad = 14, r = t.getBoundingClientRect();
  let left = ev.clientX + pad, top = ev.clientY + pad;
  if (left + r.width > innerWidth - 8) left = ev.clientX - r.width - pad;
  if (top + r.height > innerHeight - 8) top = ev.clientY - r.height - pad;
  t.style.left = left + "px";
  t.style.top = top + "px";
}
const hideTip = () => { tip().hidden = true; };

function rowTip(it) {
  const p = P(it);
  return `<b>${esc(it.name_ko)}</b> · ${esc(it.name)}<br>
    <div class="row"><span>기준</span><span>${PERIOD_LABEL[period]}</span></div>
    <div class="row"><span>고점 (고가)</span><span>${num(p.peak)} · ${p.peak_date}</span></div>
    <div class="row"><span>종가 / 하락률</span><span>${num(it.close)} · ${pct(p.dd_close)}</span></div>
    <div class="row"><span>저가 / 하락률</span><span>${num(it.low)} · ${pct(p.dd_low)}</span></div>
    
    <div class="row"><span>데이터</span><span>${esc(it.source || "캐시")} · ${it.history_start?.slice(0, 4)}~</span></div>
    ${it.history_note ? `<div>${esc(it.history_note)}</div>` : ""}`;
}

function bindRow(tr, it) {
  const dd = tr.querySelector(".c-dd");
  dd.addEventListener("mousemove", (e) => showTip(rowTip(it), e));
  dd.addEventListener("mouseleave", hideTip);
  const svg = tr.querySelector(".c-spark svg");
  if (!svg) return;
  const s = it.spark_ath_dd, xh = svg.querySelector(".xhair");
  svg.addEventListener("mousemove", (e) => {
    const b = svg.getBoundingClientRect();
    const i = Math.max(0, Math.min(s.length - 1, Math.round(((e.clientX - b.left) / b.width) * (s.length - 1))));
    const xx = (i / (s.length - 1)) * SPARK_W;
    xh.setAttribute("x1", xx); xh.setAttribute("x2", xx); xh.setAttribute("visibility", "visible");
    showTip(`<b>${esc(it.name_ko)}</b> · 주간 종가<div class="row"><span>${s[i][0]}</span><span>${pct(s[i][1])}</span></div>
      <div class="muted">역사상 고점 대비</div>`, e);
  });
  svg.addEventListener("mouseleave", () => { xh.setAttribute("visibility", "hidden"); hideTip(); });
}

function renderFoot() {
  const g = new Date(DATA.generated_at);
  const kst = g.toLocaleString("ko-KR", { timeZone: "Asia/Seoul", dateStyle: "medium", timeStyle: "short" });
  const notes = DATA.items.filter((i) => i.history_note).map((i) => `${esc(i.name_ko)}: ${esc(i.history_note)}`);
  const bad = DATA.items.filter((i) => i.error || i.stale).map((i) => `${esc(i.name_ko)}${i.error ? " (" + esc(i.error) + ")" : " (최신 데이터 아님)"}`);
  $("#foot").innerHTML = `
    <p>갱신: ${kst} KST · 고점 = 기간 내 장중 고가 최댓값 · 하락률 = 당일 종가(또는 저가) / 고점 − 1</p>
    ${notes.length ? `<p>이력 제한: ${notes.join(" · ")}</p>` : ""}
    ${bad.length ? `<p>⚠ ${bad.join(" · ")}</p>` : ""}`;
}

init().catch((e) => {
  $("#answer").textContent = "데이터를 불러오지 못했습니다: " + e;
});
