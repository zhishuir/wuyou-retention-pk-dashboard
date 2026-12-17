const DATA_URL = "./data/report-data.json";
const PK_DATA_URL = "./data/pk-data.json";

const state = {
  days: [],
  retentionUpdatedAt: "",
  retentionRosterVersions: [],
  pk: null,
  mode: "retention",
  scope: "day",
  period: "",
  personalRows: [],
};

const VS_GROUPS = ["左娜组", "晶晶组", "冯艳丽组", "韩晶晶组"];
const VS_GROUP_LABELS = { "左娜组": "冯艳丽组", "晶晶组": "韩晶晶组", "冯艳丽组": "冯艳丽组", "韩晶晶组": "韩晶晶组" };

const byId = (id) => document.getElementById(id);
const formatNumber = (value, digits = 0) => Number(value || 0).toFixed(digits);
const formatScore = (value) => {
  const number = Number(value || 0);
  return Number.isInteger(number) ? String(number) : number.toFixed(1);
};
const scoreClass = (value) => value > 0 ? "positive" : value < 0 ? "negative" : "";
const escapeHtml = (value) => String(value ?? "").replace(/[&<>'"]/g, (char) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", "'": "&#39;", '"': "&quot;" }[char]));

const RETENTION_KPI_HTML = `
  <article class="kpi-card positive"><span>挽留成功加分</span><strong id="kpi-plus">—</strong><small>累计次数</small></article>
  <article class="kpi-card negative"><span>挽留失败扣分</span><strong id="kpi-failure">—</strong><small>累计次数</small></article>
  <article class="kpi-card warning"><span>质检考核扣分</span><strong id="kpi-qc">—</strong><small>累计次数</small></article>
  <article class="kpi-card total"><span>合计积分</span><strong id="kpi-total">—</strong><small id="kpi-days">统计天数 —</small></article>`;

const PK_KPI_HTML = `
  <article class="kpi-card positive"><span>累计加分</span><strong id="pk-kpi-plus">—</strong><small>销售品积分</small></article>
  <article class="kpi-card negative"><span>累计扣分</span><strong id="pk-kpi-deduct">—</strong><small id="pk-kpi-deduct-note">销售品扣减</small></article>
  <article class="kpi-card total"><span>净积分</span><strong id="pk-kpi-net">—</strong><small id="pk-kpi-days">累计净分</small></article>
  <article class="kpi-card warning"><span>参赛人数</span><strong id="pk-kpi-people">—</strong><small>人</small></article>
  <article class="kpi-card warning"><span>营销件数</span><strong id="pk-kpi-count">—</strong><small>件</small></article>`;

const RETENTION_METHOD_HTML = `<span>计分口径</span><strong>挽留成功 +1</strong><strong>挽留失败 −1</strong><strong>质检考核 −1</strong>`;
const PK_METHOD_HTML = `<span>计分口径</span><strong>加分按项目</strong><strong>4类销售品每件扣 0.5 分</strong>`;

const RETENTION_THEADS = {
  personal: `<tr><th>位次</th><th>姓名</th><th>大组</th><th>小组</th><th>成功</th><th>失败</th><th>质检</th><th>积分</th></tr>`,
  small: `<tr><th>位次</th><th>大组</th><th>小组</th><th>人数</th><th>成功</th><th>失败</th><th>质检</th><th>总分</th><th>人均分</th></tr>`,
  big: `<tr><th>位次</th><th>大组</th><th>人数</th><th>成功</th><th>失败</th><th>质检</th><th>总分</th><th>人均分</th></tr>`,
};

const PK_THEADS = {
  personal: `<tr><th>位次</th><th>姓名</th><th>大组</th><th>小组</th><th>件数</th><th>扣分</th><th>净积分</th></tr>`,
  small: `<tr><th>位次</th><th>大组</th><th>小组</th><th>人数</th><th>件数</th><th>扣分</th><th>净积分</th><th>人均积分</th></tr>`,
  big: `<tr><th>位次</th><th>大组</th><th>人数</th><th>件数</th><th>扣分</th><th>净积分</th><th>人均积分</th></tr>`,
};

function dateParts(dateString) {
  const [year, month, day] = dateString.split("-").map(Number);
  return new Date(year, month - 1, day, 12, 0, 0);
}

function weekKey(dateString) {
  const date = dateParts(dateString);
  const day = date.getDay() || 7;
  date.setDate(date.getDate() - day + 1);
  const start = new Date(date);
  const end = new Date(date);
  end.setDate(end.getDate() + 6);
  const iso = (value) => `${value.getFullYear()}-${String(value.getMonth() + 1).padStart(2, "0")}-${String(value.getDate()).padStart(2, "0")}`;
  return `${iso(start)}~${iso(end)}`;
}

function monthKey(dateString) {
  return dateString.slice(0, 7);
}

function compareRows(a, b, metric = "score") {
  return (b[metric] - a[metric]) || (b.plus - a.plus) || (a.failure - b.failure) || (a.qc - b.qc) || String(a.name).localeCompare(String(b.name), "zh-CN");
}

function availablePeriods(scope) {
  const values = state.days.map((item) => scope === "day" ? item.date : scope === "week" ? weekKey(item.date) : monthKey(item.date));
  return [...new Set(values)].sort().reverse();
}

function periodLabel(scope, period) {
  if (!period) return "暂无数据";
  if (scope === "day") {
    const [year, month, day] = period.split("-");
    return `${year}年${Number(month)}月${Number(day)}日`;
  }
  if (scope === "week") {
    const [start, end] = period.split("~");
    return `${start.replaceAll("-", ".")} — ${end.replaceAll("-", ".")}`;
  }
  const [year, month] = period.split("-");
  return `${year}年${Number(month)}月`;
}

function matchingDays() {
  return state.days.filter((item) => {
    if (state.scope === "day") return item.date === state.period;
    if (state.scope === "week") return weekKey(item.date) === state.period;
    return monthKey(item.date) === state.period;
  });
}

function periodDays(days, versions) {
  if (!days.length || !versions?.length) return days;
  const lastDate = days.map((day) => day.date).sort().at(-1);
  const version = versions.filter((v) => v.effectiveFrom <= lastDate)
    .sort((a, b) => a.effectiveFrom.localeCompare(b.effectiveFrom)).at(-1);
  if (!version?.effectiveFrom || days.every((day) => day.date >= version.effectiveFrom)) return days;
  const roster = new Map(version.roster.map((person) => [person.name, person]));
  const excluded = new Set(version.excluded || []);
  return days.map((day) => ({ ...day, personal: (day.personal || [])
    .filter((person) => !excluded.has(person.name))
    .map((person) => roster.has(person.name)
      ? { ...person, ...roster.get(person.name), matched: true }
      : { ...person, bigGroup: "待确认班组", smallGroup: "待确认小组", matched: false }) }));
}

function aggregateReport(days) {
  days = periodDays(days, state.retentionRosterVersions);
  const people = new Map();
  for (const day of days) {
    for (const row of day.personal || []) {
      if (VS_GROUPS.includes(row.bigGroup)) continue;
      if (!people.has(row.name)) {
        people.set(row.name, {
          name: row.name,
          bigGroup: row.bigGroup || "待确认班组",
          smallGroup: row.smallGroup || "待确认小组",
          matched: row.matched !== false && row.bigGroup !== "待确认班组",
          plus: 0,
          failure: 0,
          qc: 0,
          score: 0,
        });
      }
      const target = people.get(row.name);
      target.bigGroup = row.bigGroup || target.bigGroup;
      target.smallGroup = row.smallGroup || target.smallGroup;
      target.matched = row.matched !== false && target.bigGroup !== "待确认班组";
      target.plus += Number(row.plus || 0);
      target.failure += Number(row.failure || 0);
      target.qc += Number(row.qc || 0);
      target.score += Number(row.score ?? (row.plus || 0) - (row.failure || 0) - (row.qc || 0));
    }
  }

  const personal = [...people.values()].sort(compareRows).map((row, index) => ({ ...row, rank: index + 1 }));
  const matched = personal.filter((row) => row.matched);

  const aggregateGroup = (field) => {
    const groups = new Map();
    for (const row of matched) {
      const name = row[field];
      if (!groups.has(name)) {
        groups.set(name, { name, bigGroup: row.bigGroup, members: new Set(), plus: 0, failure: 0, qc: 0, score: 0 });
      }
      const target = groups.get(name);
      target.members.add(row.name);
      target.plus += row.plus;
      target.failure += row.failure;
      target.qc += row.qc;
      target.score += row.score;
    }
    return [...groups.values()]
      .map((row) => ({ ...row, headcount: row.members.size, average: row.members.size ? row.score / row.members.size : 0 }))
      .sort((a, b) => compareRows(a, b, "average"))
      .map((row, index) => ({ ...row, rank: index + 1 }));
  };

  return {
    personal,
    smallGroups: aggregateGroup("smallGroup"),
    bigGroups: aggregateGroup("bigGroup"),
    plus: personal.reduce((sum, row) => sum + row.plus, 0),
    failure: personal.reduce((sum, row) => sum + row.failure, 0),
    qc: personal.reduce((sum, row) => sum + row.qc, 0),
    total: personal.reduce((sum, row) => sum + row.score, 0),
    unmatched: personal.filter((row) => !row.matched),
  };
}

function aggregatePkGroups(rows, field) {
  const matched = rows.filter((row) => row.matched && row.bigGroup !== "待确认班组");
  const groups = new Map();
  for (const row of matched) {
    const name = row[field];
    if (!groups.has(name)) {
      groups.set(name, { name, bigGroup: row.bigGroup, members: new Set(), score: 0, count: 0, deduct: 0 });
    }
    const target = groups.get(name);
    target.members.add(row.name);
    target.score += Number(row.score || 0);
    target.count += Number(row.count || 0);
    target.deduct += Number(row.deduct || 0);
  }
  return [...groups.values()]
    .map((row) => ({ ...row, headcount: row.members.size, average: row.members.size ? row.score / row.members.size : 0 }))
    .sort((a, b) => compareRows(a, b, "average"))
    .map((row, index) => ({ ...row, rank: index + 1 }));
}

function renderRankList(elementId, rows, kind, bottom = false) {
  const element = byId(elementId);
  const selected = bottom ? [...rows].slice(-3).reverse() : rows.slice(0, 3);
  element.innerHTML = selected.map((row, index) => {
    const name = kind === "personal" ? row.name : row.name;
    const context = kind === "personal" ? `${row.bigGroup} · ${row.smallGroup}` : kind === "small" ? `${row.bigGroup} · ${row.headcount}人` : `${row.headcount}人`;
    const metric = kind === "personal" ? row.score : row.average;
    return `<li>
      <span class="rank-number">${row.rank}</span>
      <span class="rank-name">${escapeHtml(name)}</span>
      <span class="rank-context">${escapeHtml(context)}</span>
      <span class="rank-score ${scoreClass(metric)}">${kind === "personal" ? formatScore(metric) : formatNumber(metric, 2)}</span>
    </li>`;
  }).join("");
}

function rowClass(index, length) {
  if (index < 3) return "rank-top";
  if (index >= length - 3) return "rank-bottom";
  return "";
}

function renderPersonalTable(rows, query = "") {
  const normalized = query.trim().toLocaleLowerCase("zh-CN");
  const filtered = normalized ? rows.filter((row) => `${row.name} ${row.bigGroup} ${row.smallGroup}`.toLocaleLowerCase("zh-CN").includes(normalized)) : rows;
  byId("personal-table").innerHTML = filtered.map((row) => {
    const originalIndex = rows.indexOf(row);
    return `<tr class="${rowClass(originalIndex, rows.length)}">
      <td>${row.rank}</td><td><strong>${escapeHtml(row.name)}</strong></td>
      <td>${row.matched ? escapeHtml(row.bigGroup) : '<span class="pending-label">待确认</span>'}</td>
      <td>${row.matched ? escapeHtml(row.smallGroup) : '<span class="pending-label">待确认</span>'}</td>
      <td class="numeric">${row.plus}</td><td class="numeric">${row.failure}</td><td class="numeric">${row.qc}</td>
      <td class="numeric"><span class="score-pill ${scoreClass(row.score)}">${row.score}</span></td>
    </tr>`;
  }).join("");
}

function renderPkPersonalTable(rows, query = "") {
  const normalized = query.trim().toLocaleLowerCase("zh-CN");
  const filtered = normalized ? rows.filter((row) => `${row.name} ${row.bigGroup} ${row.smallGroup}`.toLocaleLowerCase("zh-CN").includes(normalized)) : rows;
  byId("personal-table").innerHTML = filtered.map((row) => {
    const originalIndex = rows.indexOf(row);
    return `<tr class="${rowClass(originalIndex, rows.length)}">
      <td>${row.rank}</td><td><strong>${escapeHtml(row.name)}</strong></td>
      <td>${row.matched ? escapeHtml(row.bigGroup) : '<span class="pending-label">待确认</span>'}</td>
      <td>${row.matched ? escapeHtml(row.smallGroup) : '<span class="pending-label">待确认</span>'}</td>
      <td class="numeric">${formatNumber(row.count, 0)}</td>
      <td class="numeric">${row.deduct ? `<span class="score-pill negative">−${formatScore(row.deduct)}</span>` : "—"}</td>
      <td class="numeric"><span class="score-pill ${scoreClass(row.score)}">${formatScore(row.score)}</span></td>
    </tr>`;
  }).join("");
}

function renderPkProductTable(rows, projectScores) {
  const counts = new Map();
  for (const project of projectScores || []) {
    if (project && project.name) counts.set(project.name, 0);
  }
  for (const person of rows) {
    for (const [project, count] of Object.entries(person.detail || {})) {
      counts.set(project, (counts.get(project) || 0) + Number(count || 0));
    }
  }
  const products = [...counts.entries()]
    .map(([name, count]) => ({ name, count }))
    .sort((a, b) => b.count - a.count || a.name.localeCompare(b.name, "zh-CN"));
  const total = products.reduce((sum, product) => sum + product.count, 0);
  byId("pk-products-total").textContent = `合计 ${total} 件 · ${products.length} 个销售品`;
  byId("pk-products-table").innerHTML = products.map((product, index) => `<tr class="${rowClass(index, products.length)}">
    <td>${index + 1}</td><td><strong>${escapeHtml(product.name)}</strong></td>
    <td class="numeric"><span class="score-pill positive">${formatNumber(product.count, 0)}</span></td>
    <td class="numeric">${total ? `${formatNumber(product.count / total * 100, 1)}%` : "0.0%"}</td>
  </tr>`).join("");
}

function renderGroupTable(elementId, rows, kind) {
  byId(elementId).innerHTML = rows.map((row, index) => `<tr class="${rowClass(index, rows.length)}">
    <td>${row.rank}</td>
    ${kind === "small" ? `<td>${escapeHtml(row.bigGroup)}</td><td><strong>${escapeHtml(row.name)}</strong></td>` : `<td><strong>${escapeHtml(row.name)}</strong></td>`}
    <td class="numeric">${row.headcount}</td><td class="numeric">${row.plus}</td><td class="numeric">${row.failure}</td><td class="numeric">${row.qc}</td>
    <td class="numeric">${row.score}</td><td class="numeric"><span class="score-pill ${scoreClass(row.average)}">${formatNumber(row.average, 2)}</span></td>
  </tr>`).join("");
}

function renderPkGroupTable(elementId, rows, kind) {
  byId(elementId).innerHTML = rows.map((row, index) => `<tr class="${rowClass(index, rows.length)}">
    <td>${row.rank}</td>
    ${kind === "small" ? `<td>${escapeHtml(row.bigGroup)}</td><td><strong>${escapeHtml(row.name)}</strong></td>` : `<td><strong>${escapeHtml(row.name)}</strong></td>`}
    <td class="numeric">${row.headcount}</td>
    <td class="numeric">${formatNumber(row.count, 0)}</td>
    <td class="numeric">${row.deduct ? `<span class="score-pill negative">−${formatScore(row.deduct)}</span>` : "—"}</td>
    <td class="numeric">${formatScore(row.score)}</td>
    <td class="numeric"><span class="score-pill ${scoreClass(row.average)}">${formatNumber(row.average, 2)}</span></td>
  </tr>`).join("");
}

function refreshPeriodPicker() {
  const picker = byId("period-picker");
  const periods = availablePeriods(state.scope);
  if (!periods.includes(state.period)) state.period = periods[0] || "";
  picker.innerHTML = periods.map((period) => `<option value="${escapeHtml(period)}" ${period === state.period ? "selected" : ""}>${escapeHtml(periodLabel(state.scope, period))}</option>`).join("");
  picker.disabled = periods.length === 0;
}

function renderRetention() {
  byId("scope-tabs").hidden = false;
  byId("period-select").hidden = false;
  byId("image-button").hidden = false;
  byId("pk-legend").hidden = true;
  byId("pk-products-section").hidden = true;
  byId("vs-headtohead").hidden = true;
  byId("scope-tab-all").hidden = true;
  if (state.scope === "all") state.scope = "day";
  byId("kpi-grid").innerHTML = RETENTION_KPI_HTML;
  byId("kpi-grid").classList.remove("is-pk");
  byId("method-note").innerHTML = RETENTION_METHOD_HTML;
  byId("personal-thead").innerHTML = RETENTION_THEADS.personal;
  byId("small-thead").innerHTML = RETENTION_THEADS.small;
  byId("big-thead").innerHTML = RETENTION_THEADS.big;
  byId("personal-desc").textContent = "按个人累计积分排序";
  byId("small-desc").textContent = "小组累计积分 ÷ 名单人数";
  byId("big-desc").textContent = "大组累计积分 ÷ 名单人数";
  byId("data-status").innerHTML = state.days.length ? "<i></i>已更新" : "<i></i>暂无数据";
  byId("updated-at").textContent = state.retentionUpdatedAt ? `更新时间 ${state.retentionUpdatedAt}` : "";

  refreshPeriodPicker();
  const days = matchingDays();
  const hasData = days.length > 0;
  document.querySelectorAll(".rank-section, .kpi-grid, .report-heading").forEach((element) => { element.hidden = !hasData; });
  byId("pk-products-section").hidden = true;
  byId("empty-state").hidden = hasData;
  byId("unmatched-panel").hidden = true;
  if (!hasData) {
    byId("empty-state").innerHTML = "<strong>暂无可展示的报表数据</strong><p>请将当天数据文件加入数据目录并重新发布。</p>";
    return;
  }

  const report = aggregateReport(days);
  state.personalRows = report.personal;
  const labels = { day: "降档低签挽留日报", week: "降档低签挽留周报", month: "降档低签挽留月报" };
  byId("scope-label").textContent = labels[state.scope];
  byId("report-title").textContent = `${periodLabel(state.scope, state.period)}考核排名通报`;
  byId("kpi-plus").textContent = report.plus;
  byId("kpi-failure").textContent = report.failure;
  byId("kpi-qc").textContent = report.qc;
  byId("kpi-total").textContent = report.total;
  byId("kpi-days").textContent = `统计天数 ${days.length}`;
  const imageLabel = { day: "日报", week: "周报", month: "月报" }[state.scope];
  byId("image-button").disabled = !state.period;
  byId("image-button").textContent = `下载${imageLabel}图片`;
  byId("image-button").title = `下载当前${imageLabel}PNG图片`;

  renderRankList("personal-top", report.personal, "personal");
  renderRankList("personal-bottom", report.personal, "personal", true);
  renderRankList("small-top", report.smallGroups, "small");
  renderRankList("small-bottom", report.smallGroups, "small", true);
  renderRankList("big-top", report.bigGroups, "big");
  renderRankList("big-bottom", report.bigGroups, "big", true);
  renderPersonalTable(report.personal, byId("person-search").value);
  renderGroupTable("small-table", report.smallGroups, "small");
  renderGroupTable("big-table", report.bigGroups, "big");

  byId("unmatched-panel").hidden = report.unmatched.length === 0;
  byId("unmatched-count").textContent = `${report.unmatched.length}人`;
  byId("unmatched-names").textContent = report.unmatched.map((row) => row.name).join("、");
}

function pkAvailablePeriods(scope) {
  const days = state.pk && Array.isArray(state.pk.days) ? state.pk.days : [];
  const values = days.map((item) => scope === "day" ? item.date : scope === "week" ? weekKey(item.date) : monthKey(item.date));
  return [...new Set(values)].sort().reverse();
}

function pkAggregatePersonal(days) {
  days = periodDays(days, state.pk?.rosterVersions);
  const people = new Map();
  for (const day of days) {
    for (const row of day.personal || []) {
      if (!people.has(row.name)) {
        people.set(row.name, {
          name: row.name,
          bigGroup: row.bigGroup || "待确认班组",
          smallGroup: row.smallGroup || "待确认小组",
          matched: row.matched !== false && (row.bigGroup || "待确认班组") !== "待确认班组",
          score: 0,
          count: 0,
          detail: {},
        });
      }
      const target = people.get(row.name);
      target.bigGroup = row.bigGroup || target.bigGroup;
      target.smallGroup = row.smallGroup || target.smallGroup;
      target.matched = row.matched !== false && target.bigGroup !== "待确认班组";
      target.score += Number(row.score || 0);
      target.count += Number(row.count ?? Object.values(row.detail || {}).reduce((sum, count) => sum + Number(count || 0), 0));
      for (const [project, count] of Object.entries(row.detail || {})) {
        target.detail[project] = (target.detail[project] || 0) + Number(count || 0);
      }
    }
  }
  return [...people.values()].sort(compareRows).map((row, index) => ({ ...row, rank: index + 1 }));
}

function pkDeductionTotals(month) {
  const months = (state.pk && state.pk.deductions && state.pk.deductions.months) || {};
  const totals = new Map();
  for (const [key, entry] of Object.entries(months)) {
    if (month && key !== month) continue;
    for (const person of entry.personal || []) {
      if (!totals.has(person.name)) totals.set(person.name, { points: 0, count: 0, detail: {} });
      const target = totals.get(person.name);
      target.points += Number(person.points || 0);
      target.count += Number(person.count || 0);
      for (const [project, count] of Object.entries(person.detail || {})) {
        target.detail[project] = (target.detail[project] || 0) + Number(count || 0);
      }
    }
  }
  return totals;
}

function applyPkDeductions(rows, month) {
  const totals = pkDeductionTotals(month);
  return rows
    .map((row) => {
      const hit = totals.get(row.name);
      const deduct = hit ? Number(hit.points.toFixed(2)) : Number(row.deduct || 0);
      return {
        ...row,
        deduct,
        deductCount: hit ? hit.count : Number(row.deductCount || 0),
        deductDetail: hit ? hit.detail : (row.deductDetail || {}),
        score: Number((Number(row.score || 0) - (hit ? deduct : 0)).toFixed(2)),
      };
    })
    .sort((a, b) => (b.score - a.score) || String(a.name).localeCompare(String(b.name), "zh-CN"))
    .map((row, index) => ({ ...row, rank: index + 1 }));
}

function renderPk() {
  byId("scope-tabs").hidden = false;
  byId("period-select").hidden = false;
  byId("vs-headtohead").hidden = true;
  byId("kpi-grid").innerHTML = PK_KPI_HTML;
  byId("kpi-grid").classList.add("is-pk");
  byId("method-note").innerHTML = PK_METHOD_HTML;
  byId("personal-thead").innerHTML = PK_THEADS.personal;
  byId("small-thead").innerHTML = PK_THEADS.small;
  byId("big-thead").innerHTML = PK_THEADS.big;
  byId("personal-desc").textContent = "按累计积分排序";
  byId("small-desc").textContent = "小组累计积分 ÷ 参赛人数";
  byId("big-desc").textContent = "大组累计积分 ÷ 参赛人数";

  byId("scope-tab-all").hidden = false;
  if (!["day", "week", "month", "all"].includes(state.scope)) state.scope = "all";
  document.querySelectorAll(".scope-tab").forEach((item) => {
    item.classList.toggle("is-active", item.dataset.scope === state.scope);
    item.setAttribute("aria-selected", String(item.dataset.scope === state.scope));
  });

  const days = state.pk && Array.isArray(state.pk.days) ? state.pk.days : [];
  let personal;
  if (state.scope === "all") {
    personal = (state.pk && Array.isArray(state.pk.personal) ? state.pk.personal : []).map((row, index) => ({
      ...row,
      count: Number(row.count ?? Object.values(row.detail || {}).reduce((sum, count) => sum + Number(count || 0), 0)),
      rank: index + 1,
    }));
  } else {
    const periods = pkAvailablePeriods(state.scope);
    if (!periods.includes(state.period)) state.period = periods[0] || "";
    const matching = days.filter((day) => {
      if (state.scope === "day") return day.date === state.period;
      if (state.scope === "week") return weekKey(day.date) === state.period;
      return monthKey(day.date) === state.period;
    });
    personal = pkAggregatePersonal(matching);
  }

  // 扣分只作用于赛季累计和月榜（扣分表按月汇总，没有到天）。
  const deductMonth = state.scope === "all" ? null : state.scope === "month" ? state.period : "none";
  personal = applyPkDeductions(personal, deductMonth);

  const picker = byId("period-picker");
  if (state.scope === "all") {
    picker.disabled = true;
    picker.innerHTML = `<option value="all">全部累计</option>`;
  } else {
    const periods = pkAvailablePeriods(state.scope);
    picker.disabled = periods.length === 0;
    picker.innerHTML = periods.map((period) => `<option value="${escapeHtml(period)}" ${period === state.period ? "selected" : ""}>${escapeHtml(periodLabel(state.scope, period))}</option>`).join("");
  }

  const hasData = personal.length > 0;
  document.querySelectorAll(".rank-section, .kpi-grid, .report-heading").forEach((element) => { element.hidden = !hasData; });
  byId("pk-legend").hidden = !hasData;
  byId("empty-state").hidden = hasData;
  byId("unmatched-panel").hidden = true;
  if (!hasData) {
    byId("data-status").innerHTML = "<i></i>暂无数据";
    byId("updated-at").textContent = "";
    byId("empty-state").innerHTML = "<strong>暂无营销PK赛数据</strong><p>请业务侧按「营销PK赛模板」填写后放入「待发布PK」文件夹，再运行更新脚本。</p>";
    return;
  }

  state.personalRows = personal;
  byId("data-status").innerHTML = "<i></i>已更新";
  byId("updated-at").textContent = state.pk.updatedAt ? `更新时间 ${state.pk.updatedAt}` : "";
  byId("scope-label").textContent = "营销PK赛";
  byId("report-title").textContent = state.scope === "all"
    ? "营销PK赛赛季累计排名通报"
    : `${periodLabel(state.scope, state.period)}营销PK赛排名通报`;

  const canDownload = ["day", "month"].includes(state.scope) && !!state.period;
  byId("image-button").hidden = false;
  byId("image-button").textContent = state.scope === "month" ? "下载PK月报图片" : "下载PK日报图片";
  byId("image-button").disabled = !canDownload;
  byId("image-button").title = canDownload ? `下载${state.period}的营销PK赛PNG图片` : "周报和累计暂无PNG图片";

  const netTotal = personal.reduce((sum, row) => sum + Number(row.score || 0), 0);
  const deductTotal = personal.reduce((sum, row) => sum + Number(row.deduct || 0), 0);
  const grossTotal = personal.reduce((sum, row) => sum + Number(row.score || 0) + Number(row.deduct || 0), 0);
  const totalCount = personal.reduce((sum, row) => sum + Number(row.count || 0), 0);
  byId("pk-kpi-plus").textContent = formatScore(grossTotal);
  byId("pk-kpi-deduct").textContent = deductTotal ? `−${formatScore(deductTotal)}` : "0";
  byId("pk-kpi-net").textContent = formatScore(netTotal);
  byId("pk-kpi-people").textContent = personal.length;
  byId("pk-kpi-count").textContent = totalCount;
  byId("pk-kpi-days").textContent = state.scope === "all" ? "赛季累计" : periodLabel(state.scope, state.period);
  const deductNote = byId("pk-kpi-deduct-note");
  if (deductNote) {
    deductNote.textContent = state.scope === "day" || state.scope === "week"
      ? "扣分按月计入"
      : "4类销售品每件0.5分";
  }

  const smallGroups = aggregatePkGroups(personal, "smallGroup");
  const bigGroups = aggregatePkGroups(personal, "bigGroup");

  renderRankList("personal-top", personal, "personal");
  renderRankList("personal-bottom", personal, "personal", true);
  renderRankList("small-top", smallGroups, "small");
  renderRankList("small-bottom", smallGroups, "small", true);
  renderRankList("big-top", bigGroups, "big");
  renderRankList("big-bottom", bigGroups, "big", true);
  renderPkPersonalTable(personal, byId("person-search").value);
  renderPkGroupTable("small-table", smallGroups, "small");
  renderPkGroupTable("big-table", bigGroups, "big");

  const unmatched = personal.filter((row) => !row.matched);
  byId("unmatched-panel").hidden = unmatched.length === 0;
  byId("unmatched-count").textContent = `${unmatched.length}人`;
  byId("unmatched-names").textContent = unmatched.map((row) => row.name).join("、");

  byId("pk-legend-grid").innerHTML = (state.pk.projectScores || []).map((project) => `<span class="legend-item"><strong>${escapeHtml(project.name)}</strong><em>+${Number(project.score)}分</em></span>`).join("");
  byId("pk-products-desc").textContent = state.scope === "all"
    ? "按赛季累计数据汇总各销售品办理数量"
    : `按${periodLabel(state.scope, state.period)}汇总各销售品办理数量`;
  renderPkProductTable(personal, state.pk.projectScores || []);
}

function aggregateRetentionGroups(rows, field) {
  const groups = new Map();
  for (const row of rows) {
    if (row.bigGroup === "待确认班组") continue;
    const key = row.bigGroup + "|" + row[field];
    if (!groups.has(key)) {
      groups.set(key, { name: row[field], bigGroup: row.bigGroup, members: new Set(), plus: 0, failure: 0, qc: 0, score: 0 });
    }
    const target = groups.get(key);
    target.members.add(row.name);
    target.plus += Number(row.plus || 0);
    target.failure += Number(row.failure || 0);
    target.qc += Number(row.qc || 0);
    target.score += Number(row.score || 0);
  }
  return [...groups.values()]
    .map((row) => ({ ...row, headcount: row.members.size, average: row.members.size ? row.score / row.members.size : 0 }))
    .sort((a, b) => compareRows(a, b, "average"))
    .map((row, index) => ({ ...row, rank: index + 1 }));
}

function vsAvailablePeriods(scope) {
  const values = state.days.map((item) => scope === "day" ? item.date : scope === "week" ? weekKey(item.date) : monthKey(item.date));
  return [...new Set(values)].sort().reverse();
}

function aggregateVsPersonal(days) {
  days = periodDays(days, state.retentionRosterVersions);
  const people = new Map();
  for (const day of days) {
    for (const row of day.personal || []) {
      if (!VS_GROUPS.includes(row.bigGroup)) continue;
      if (!people.has(row.name)) {
        people.set(row.name, { name: row.name, bigGroup: row.bigGroup, smallGroup: row.smallGroup, matched: true, plus: 0, failure: 0, qc: 0, score: 0 });
      }
      const target = people.get(row.name);
      target.bigGroup = row.bigGroup || target.bigGroup;
      target.smallGroup = row.smallGroup || target.smallGroup;
      target.plus += Number(row.plus || 0);
      target.failure += Number(row.failure || 0);
      target.qc += Number(row.qc || 0);
      target.score += Number(row.score || 0);
    }
  }
  return [...people.values()].sort(compareRows).map((row, index) => ({ ...row, rank: index + 1 }));
}

function renderVs() {
  byId("scope-tabs").hidden = false;
  byId("period-select").hidden = false;
  byId("pk-legend").hidden = true;
  byId("kpi-grid").hidden = true;
  byId("kpi-grid").classList.remove("is-pk");
  byId("small-section").hidden = true;
  byId("big-section").hidden = true;
  byId("method-note").innerHTML = RETENTION_METHOD_HTML;
  byId("personal-thead").innerHTML = RETENTION_THEADS.personal;
  byId("small-thead").innerHTML = RETENTION_THEADS.small;
  byId("data-status").innerHTML = state.days.length ? "<i></i>已更新" : "<i></i>暂无数据";
  byId("updated-at").textContent = state.retentionUpdatedAt ? `更新时间 ${state.retentionUpdatedAt}` : "";

  byId("scope-tab-all").hidden = true;
  if (!["day", "week", "month"].includes(state.scope)) state.scope = "day";
  const periodWord = state.scope === "day" ? "当日" : "周期累计";
  byId("personal-desc").textContent = `按${periodWord}积分排序`;
  byId("small-desc").textContent = `小组${periodWord}积分 ÷ 人数`;
  document.querySelectorAll(".scope-tab").forEach((item) => {
    item.classList.toggle("is-active", item.dataset.scope === state.scope);
    item.setAttribute("aria-selected", String(item.dataset.scope === state.scope));
  });

  const periods = vsAvailablePeriods(state.scope);
  const picker = byId("period-picker");
  if (!periods.includes(state.period)) state.period = periods[0] || "";
  picker.innerHTML = periods.map((period) => `<option value="${escapeHtml(period)}" ${period === state.period ? "selected" : ""}>${escapeHtml(periodLabel(state.scope, period))}</option>`).join("");
  picker.disabled = periods.length === 0;

  let people;
  if (state.scope === "day") {
    const day = state.days.find((item) => item.date === state.period);
    people = day ? (day.personal || []).filter((row) => VS_GROUPS.includes(row.bigGroup)).slice().sort(compareRows).map((row, index) => ({ ...row, rank: index + 1 })) : [];
  } else {
    const days = state.days.filter((item) => {
      if (state.scope === "week") return weekKey(item.date) === state.period;
      return monthKey(item.date) === state.period;
    });
    people = aggregateVsPersonal(days);
  }

  const hasData = people.length > 0;
  byId("empty-state").hidden = hasData;
  byId("report-heading").hidden = !hasData;
  byId("vs-headtohead").hidden = !hasData;
  byId("personal-section").hidden = !hasData;
  byId("small-section").hidden = !hasData;
  byId("unmatched-panel").hidden = true;
  byId("image-button").hidden = !hasData;
  if (!hasData) {
    byId("empty-state").innerHTML = "<strong>暂无可展示的PK数据</strong><p>请先更新挽留考核日报数据。</p>";
    return;
  }

  state.personalRows = people;

  const comparisonGroups = people.some((row) => row.bigGroup === "冯艳丽组")
    ? ["冯艳丽组", "韩晶晶组"] : ["左娜组", "晶晶组"];
  byId("scope-label").textContent = comparisonGroups.map((name) => VS_GROUP_LABELS[name]).join(" vs ");
  const scopeLabel = state.scope === "day" ? "日报" : state.scope === "week" ? "周报" : "月报";
  byId("report-title").textContent = `${periodLabel(state.scope, state.period)}挽留PK${scopeLabel}`;

  const groupStat = (name) => {
    const members = people.filter((row) => row.bigGroup === name);
    const total = members.reduce((sum, row) => sum + Number(row.score || 0), 0);
    return { count: members.length, avg: members.length ? total / members.length : 0 };
  };
  const g1 = groupStat(comparisonGroups[0]);
  const g2 = groupStat(comparisonGroups[1]);
  byId("vs-group1-name").textContent = VS_GROUP_LABELS[comparisonGroups[0]];
  byId("vs-group1-avg").textContent = formatNumber(g1.avg, 2);
  byId("vs-group1-count").textContent = g1.count;
  byId("vs-group2-name").textContent = VS_GROUP_LABELS[comparisonGroups[1]];
  byId("vs-group2-avg").textContent = formatNumber(g2.avg, 2);
  byId("vs-group2-count").textContent = g2.count;
  byId("vs-card-1").classList.toggle("is-winner", g1.avg >= g2.avg);
  byId("vs-card-2").classList.toggle("is-winner", g2.avg >= g1.avg);

  const smallGroups = aggregateRetentionGroups(people, "smallGroup");
  renderRankList("small-top", smallGroups, "small");
  renderRankList("small-bottom", smallGroups, "small", true);
  renderGroupTable("small-table", smallGroups, "small");

  renderRankList("personal-top", people, "personal");
  renderRankList("personal-bottom", people, "personal", true);
  renderPersonalTable(people, byId("person-search").value);

  const canDownload = !!state.period;
  byId("image-button").textContent = `下载PK${scopeLabel}图片`;
  byId("image-button").disabled = !canDownload;
  byId("image-button").title = canDownload ? `下载${state.period}的左娜PK韩晶晶${scopeLabel}图片` : "暂无可下载图片";
}

function render() {
  if (state.mode === "pk") renderPk();
  else if (state.mode === "vs") renderVs();
  else renderRetention();
}

function exportCsv() {
  if (!state.personalRows.length) return;
  const mode = state.mode;
  let header, body, filename;
  if (mode === "pk") {
    header = ["位次", "姓名", "大组", "小组", "件数", "扣分", "净积分"];
    body = state.personalRows.map((row) => [row.rank, row.name, row.bigGroup, row.smallGroup, row.count ?? 0, row.deduct ?? 0, row.score]);
    filename = "营销PK赛-赛季排名.csv";
  } else if (mode === "vs") {
    header = ["位次", "姓名", "大组", "小组", "成功", "失败", "质检", "积分"];
    body = state.personalRows.map((row) => [row.rank, row.name, row.bigGroup, row.smallGroup, row.plus, row.failure, row.qc, row.score]);
    filename = `${state.period}-新媒体PK赛.csv`;
  } else {
    header = ["位次", "姓名", "大组", "小组", "成功", "失败", "质检", "积分"];
    body = state.personalRows.map((row) => [row.rank, row.name, row.bigGroup, row.smallGroup, row.plus, row.failure, row.qc, row.score]);
    filename = `${state.period.replace("~", "_")}-${state.scope}-ranking.csv`;
  }
  const rows = [header, ...body];
  const csv = `\uFEFF${rows.map((row) => row.map((cell) => `"${String(cell).replaceAll('"', '""')}"`).join(",")).join("\r\n")}`;
  const url = URL.createObjectURL(new Blob([csv], { type: "text/csv;charset=utf-8" }));
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  anchor.click();
  URL.revokeObjectURL(url);
}

async function downloadImage() {
  if (state.mode === "vs") {
    if (!state.period) return;
    const prefix = state.scope === "month" ? "vs-month-" : "vs-";
    const url = `./images/reports/${prefix}${state.period}.png`;
    try {
      const response = await fetch(url, { method: "HEAD", cache: "no-store" });
      if (!response.ok) throw new Error("missing");
    } catch {
      alert("该新媒体PK赛图片尚未生成，暂时无法下载。");
      return;
    }
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = `${state.period}_新媒体PK赛${{ day: "日报", week: "周报", month: "月报" }[state.scope]}.png`;
    anchor.click();
    return;
  }
  if (state.mode === "pk") {
    if (!["day", "month"].includes(state.scope) || !state.period) return;
    const period = state.period;
    const url = state.scope === "month"
      ? `./images/reports/pk-month-${period}.png`
      : `./images/reports/pk-${period}.png`;
    try {
      const response = await fetch(url, { method: "HEAD", cache: "no-store" });
      if (!response.ok) throw new Error("missing");
    } catch {
      alert("该营销PK报表图片尚未生成，暂时无法下载。");
      return;
    }
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = `${period}_营销PK赛${state.scope === "month" ? "月报" : "日报"}.png`;
    anchor.click();
    return;
  }
  if (!["day", "week", "month"].includes(state.scope) || !state.period) return;
  const label = { day: "日报", week: "周报", month: "月报" }[state.scope];
  const url = state.scope === "month"
    ? `./images/reports/month-${state.period}.png`
    : `./images/reports/${state.period}.png`;
  try {
    const response = await fetch(url, { method: "HEAD", cache: "no-store" });
    if (!response.ok) throw new Error("missing");
  } catch {
    alert(`该${label}图片尚未生成，暂时无法下载。`);
    return;
  }
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = `${state.period}_降档低签挽留${label}.png`;
  anchor.click();
}

async function loadData() {
  try {
    const response = await fetch(`${DATA_URL}?v=${Date.now()}`, { cache: "no-store" });
    if (!response.ok) throw new Error("data unavailable");
    const payload = await response.json();
    state.days = Array.isArray(payload.days) ? payload.days.sort((a, b) => a.date.localeCompare(b.date)) : [];
    state.retentionUpdatedAt = payload.updatedAt || "";
    state.retentionRosterVersions = payload.rosterVersions || [];
  } catch {
    state.days = [];
    state.retentionUpdatedAt = "";
  }
  try {
    const response = await fetch(`${PK_DATA_URL}?v=${Date.now()}`, { cache: "no-store" });
    if (!response.ok) throw new Error("pk data unavailable");
    state.pk = await response.json();
  } catch {
    state.pk = null;
  }
  render();
}

document.querySelectorAll(".mode-tab").forEach((button) => button.addEventListener("click", () => {
  state.mode = button.dataset.mode;
  document.querySelectorAll(".mode-tab").forEach((item) => {
    const active = item === button;
    item.classList.toggle("is-active", active);
    item.setAttribute("aria-selected", String(active));
  });
  render();
}));

document.querySelectorAll(".scope-tab").forEach((button) => button.addEventListener("click", () => {
  state.scope = button.dataset.scope;
  state.period = "";
  document.querySelectorAll(".scope-tab").forEach((item) => {
    const active = item === button;
    item.classList.toggle("is-active", active);
    item.setAttribute("aria-selected", String(active));
  });
  render();
}));

byId("period-picker").addEventListener("change", (event) => { state.period = event.target.value; render(); });
byId("person-search").addEventListener("input", (event) => {
  const query = event.target.value;
  if (state.mode === "pk") renderPkPersonalTable(state.personalRows, query);
  else renderPersonalTable(state.personalRows, query);
});
byId("print-button").addEventListener("click", () => window.print());
byId("export-button").addEventListener("click", exportCsv);
byId("image-button").addEventListener("click", downloadImage);

loadData();
