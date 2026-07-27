const SVG_NS = "http://www.w3.org/2000/svg";
const PILOT_THRESHOLD = 70;

function svgEl(tag, attrs) {
  const el = document.createElementNS(SVG_NS, tag);
  for (const [k, v] of Object.entries(attrs || {})) el.setAttribute(k, v);
  return el;
}

function humanize(niche) {
  return niche.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
}

function labelFor(n) {
  return `${humanize(n.niche)} (${n.geo})`;
}

function fmt(n) {
  return Number(n).toFixed(1);
}

// --- tooltip -----------------------------------------------------------

const tooltip = document.createElement("div");
tooltip.className = "tooltip";
document.body.appendChild(tooltip);

function showTooltip(evt, titleText, rows) {
  tooltip.textContent = "";
  const title = document.createElement("div");
  title.className = "tt-title";
  title.textContent = titleText;
  tooltip.appendChild(title);
  for (const [label, value] of rows) {
    const row = document.createElement("div");
    row.className = "tt-row";
    const l = document.createElement("span");
    l.textContent = label;
    const v = document.createElement("strong");
    v.textContent = value;
    row.appendChild(l);
    row.appendChild(v);
    tooltip.appendChild(row);
  }
  tooltip.classList.add("visible");
  moveTooltip(evt);
}

function moveTooltip(evt) {
  const x = evt.clientX ?? evt.target.getBoundingClientRect().right;
  const y = evt.clientY ?? evt.target.getBoundingClientRect().top;
  tooltip.style.left = Math.min(x + 14, window.innerWidth - 260) + "px";
  tooltip.style.top = Math.max(y - 10, 8) + "px";
}

function hideTooltip() {
  tooltip.classList.remove("visible");
}

// --- niche score bar chart ----------------------------------------------

const CHART_MAX_ROWS = 12;

function renderNicheChart(allNiches) {
  const container = document.getElementById("niche-chart");
  container.textContent = "";

  if (!allNiches.length) {
    container.innerHTML = '<p class="empty">No niche_analyzer run yet.</p>';
    return;
  }

  const niches = allNiches.slice(0, CHART_MAX_ROWS);
  const labelWidth = 210;
  const barAreaWidth = 300;
  const rowHeight = 32;
  const barHeight = 22;
  const topMargin = 28;
  const bottomMargin = 8;
  const rightPad = 46;
  const width = labelWidth + barAreaWidth + rightPad;
  const height = topMargin + niches.length * rowHeight + bottomMargin;

  if (allNiches.length > CHART_MAX_ROWS) {
    const note = document.createElement("p");
    note.className = "empty";
    note.style.marginTop = "0";
    note.textContent = `Showing top ${CHART_MAX_ROWS} of ${allNiches.length} (niche × country) combinations — full ranking in the table below.`;
    container.appendChild(note);
  }

  const svg = svgEl("svg", {
    viewBox: `0 0 ${width} ${height}`,
    width: "100%",
    height: String(height),
    role: "img",
    "aria-label": "Niche total score by candidate and country",
  });

  const thresholdX = labelWidth + (PILOT_THRESHOLD / 100) * barAreaWidth;
  svg.appendChild(
    svgEl("line", {
      class: "threshold-line",
      x1: thresholdX,
      x2: thresholdX,
      y1: topMargin - 10,
      y2: height - bottomMargin,
    })
  );
  const thresholdLabel = svgEl("text", {
    class: "threshold-label",
    x: thresholdX,
    y: topMargin - 14,
    "text-anchor": "middle",
  });
  thresholdLabel.textContent = `Pilot threshold (${PILOT_THRESHOLD})`;
  svg.appendChild(thresholdLabel);

  niches.forEach((n, i) => {
    const y = topMargin + i * rowHeight;
    const midY = y + barHeight / 2;
    const barW = Math.max((n.total_score / 100) * barAreaWidth, 2);
    const x0 = labelWidth;
    const x1 = x0 + barW;
    const r = Math.min(4, barW);

    const g = svgEl("g", { class: "bar-row", tabindex: "0" });

    const label = svgEl("text", { class: "bar-label", x: x0 - 10, y: midY });
    label.textContent = labelFor(n);
    g.appendChild(label);

    const d = `M${x0},${y} L${x1 - r},${y} Q${x1},${y} ${x1},${y + r} L${x1},${y + barHeight - r} Q${x1},${y + barHeight} ${x1 - r},${y + barHeight} L${x0},${y + barHeight} Z`;
    const bar = svgEl("path", {
      class: `bar ${n.total_score >= PILOT_THRESHOLD ? "good" : "default"}`,
      d,
    });
    g.appendChild(bar);

    const value = svgEl("text", { class: "bar-value", x: x1 + 8, y: midY });
    value.textContent = fmt(n.total_score);
    g.appendChild(value);

    const tooltipRows = [
      ["Demand", fmt(n.demand_score)],
      ["Competition weakness", fmt(n.competition_score)],
      ["RPM / geo value", fmt(n.rpm_score)],
      ["Producibility", fmt(n.producibility_score)],
      ["Policy risk (inverted)", fmt(n.policy_risk_score)],
      ["Multilingual scale", fmt(n.multilingual_score)],
    ];
    const onShow = (evt) => showTooltip(evt, `${labelFor(n)} — ${fmt(n.total_score)}`, tooltipRows);
    g.addEventListener("mouseenter", onShow);
    g.addEventListener("mousemove", moveTooltip);
    g.addEventListener("mouseleave", hideTooltip);
    g.addEventListener("focus", (evt) => onShow(evt));
    g.addEventListener("blur", hideTooltip);

    svg.appendChild(g);
  });

  container.appendChild(svg);
}

function renderNicheTable(niches) {
  const container = document.getElementById("niche-table");
  if (!niches.length) {
    container.innerHTML = '<p class="empty">No niche_analyzer run yet.</p>';
    return;
  }
  const cols = [
    ["niche", "Niche", false],
    ["geo", "Country", false],
    ["total_score", "Total", true],
    ["demand_score", "Demand", true],
    ["competition_score", "Competition", true],
    ["rpm_score", "RPM", true],
    ["producibility_score", "Producibility", true],
    ["policy_risk_score", "Policy risk", true],
    ["multilingual_score", "Multilingual", true],
  ];
  const table = document.createElement("table");
  const thead = document.createElement("thead");
  const headRow = document.createElement("tr");
  for (const [, label, numeric] of cols) {
    const th = document.createElement("th");
    if (numeric) th.className = "num";
    th.textContent = label;
    headRow.appendChild(th);
  }
  const pilotTh = document.createElement("th");
  pilotTh.textContent = "Pilot?";
  headRow.appendChild(pilotTh);
  thead.appendChild(headRow);
  table.appendChild(thead);

  const tbody = document.createElement("tbody");
  for (const n of niches) {
    const tr = document.createElement("tr");
    for (const [key, , numeric] of cols) {
      const td = document.createElement("td");
      if (numeric) td.className = "num";
      if (key === "niche") td.textContent = humanize(n[key]);
      else if (key === "geo") td.textContent = n[key];
      else td.textContent = fmt(n[key]);
      tr.appendChild(td);
    }
    const pilotTd = document.createElement("td");
    const pill = document.createElement("span");
    const eligible = n.total_score >= PILOT_THRESHOLD;
    pill.className = `pill ${eligible ? "good" : "muted"}`;
    pill.textContent = eligible ? "Eligible" : "Not yet";
    pilotTd.appendChild(pill);
    tr.appendChild(pilotTd);
    tbody.appendChild(tr);
  }
  table.appendChild(tbody);
  container.textContent = "";
  container.appendChild(table);
}

function renderTrendsTable(trends) {
  const container = document.getElementById("trends-table");
  if (!trends.length) {
    container.innerHTML = '<p class="empty">No trend data collected this week.</p>';
    return;
  }
  const table = document.createElement("table");
  const thead = document.createElement("thead");
  thead.innerHTML = "";
  const headRow = document.createElement("tr");
  for (const label of ["Source", "Category", "Keyword", "Metric", "Value"]) {
    const th = document.createElement("th");
    if (label === "Value") th.className = "num";
    th.textContent = label;
    headRow.appendChild(th);
  }
  thead.appendChild(headRow);
  table.appendChild(thead);

  const tbody = document.createElement("tbody");
  for (const t of trends) {
    const tr = document.createElement("tr");
    const cells = [t.source, t.category ? humanize(t.category) : "—", t.keyword, t.metric_type];
    cells.forEach((text, idx) => {
      const td = document.createElement("td");
      if (idx === 2) td.className = "wrap";
      td.textContent = text;
      tr.appendChild(td);
    });
    const valueTd = document.createElement("td");
    valueTd.className = "num";
    valueTd.textContent = fmt(t.value);
    tr.appendChild(valueTd);
    tbody.appendChild(tr);
  }
  table.appendChild(tbody);
  container.textContent = "";
  container.appendChild(table);
}

function renderPolicyTable(items) {
  const container = document.getElementById("policy-table");
  if (!items.length) {
    container.innerHTML = '<p class="empty">No new platform/policy updates this week.</p>';
    return;
  }
  const relevanceLabel = { high: "🔴 Yüksek", medium: "🟡 Orta", low: "⚪ Düşük" };
  const table = document.createElement("table");
  const tbody = document.createElement("tbody");
  for (const p of items) {
    const tr = document.createElement("tr");

    const sourceTd = document.createElement("td");
    sourceTd.textContent = p.source;
    tr.appendChild(sourceTd);

    const titleTd = document.createElement("td");
    titleTd.className = "wrap";
    const a = document.createElement("a");
    a.className = "link";
    a.href = p.url;
    a.target = "_blank";
    a.rel = "noopener noreferrer";
    a.textContent = p.title;
    titleTd.appendChild(a);
    if (p.ai_summary) {
      const summary = document.createElement("div");
      summary.className = "policy-summary";
      summary.textContent = p.ai_summary;
      titleTd.appendChild(summary);
    }
    tr.appendChild(titleTd);

    const relevanceTd = document.createElement("td");
    relevanceTd.textContent = p.relevance ? relevanceLabel[p.relevance] || p.relevance : "—";
    tr.appendChild(relevanceTd);

    tbody.appendChild(tr);
  }
  table.appendChild(tbody);
  container.textContent = "";
  container.appendChild(table);
}

async function loadDashboard() {
  const [niches, trendData, policyData] = await Promise.all([
    fetch("/api/niches").then((r) => r.json()),
    fetch("/api/trends").then((r) => r.json()),
    fetch("/api/policy-updates").then((r) => r.json()),
  ]);

  renderNicheChart(niches);
  renderNicheTable(niches);
  renderTrendsTable(trendData);
  renderPolicyTable(policyData);
}

loadDashboard();
