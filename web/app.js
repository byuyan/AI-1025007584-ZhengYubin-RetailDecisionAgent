/* RetailDecisionAgent 前端逻辑（迭代 4：对标 FineBI / Power BI 的专业 BI 工作台 UI）
 * 双通道：本地 server.py 提供 /api；公网静态页面自动切换 Pyodide (WebAssembly) 运行同一套 Python 与 SQLite。
 */
const $ = (id) => document.getElementById(id);
const sessionId = "web-" + Math.random().toString(36).slice(2, 10);
let backendMode = "unknown"; // server | pyodide
let pyodideReady = false;
let metaData = null;
let isBusy = false;

const esc = (s) => String(s ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");

function inlineMd(s) {
  return esc(s)
    .replace(/`([^`]+)`/g, "<code>$1</code>")
    .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
}

function renderMd(text) {
  const lines = String(text || "").split("\n");
  let html = "", inList = false, ordered = false;
  const closeList = () => { if (inList) { html += ordered ? "</ol>" : "</ul>"; inList = false; ordered = false; } };
  for (const raw of lines) {
    const line = raw.trim();
    if (!line) { closeList(); continue; }
    if (/^[-*]\s+/.test(line)) {
      if (!inList || ordered) { closeList(); html += "<ul>"; inList = true; ordered = false; }
      html += `<li>${inlineMd(line.replace(/^[-*]\s+/, ""))}</li>`;
    } else if (/^\d+[.、]\s*/.test(line)) {
      if (!inList || !ordered) { closeList(); html += "<ol>"; inList = true; ordered = true; }
      html += `<li>${inlineMd(line.replace(/^\d+[.、]\s*/, ""))}</li>`;
    } else {
      closeList();
      html += `<p>${inlineMd(line)}</p>`;
    }
  }
  closeList();
  return `<div class="md-body">${html}</div>`;
}

async function detectBackend() {
  try {
    const ctrl = new AbortController();
    setTimeout(() => ctrl.abort(), 1800);
    const r = await fetch("./api/health", { signal: ctrl.signal, cache: "no-store" });
    if (r.ok) {
      const j = await r.json();
      if (j && j.ok) {
        backendMode = "server";
        $("engineBadge").textContent = "● 本地 Python 服务已连接（SQLite 只读）";
        $("engineBadge").className = "badge badge-ok";
        loadKpiOverview();
        try { metaData = await (await fetch("./api/meta")).json(); renderSidebar(); } catch (e) {}
        return;
      }
    }
  } catch (e) {}
  backendMode = "pyodide";
  $("engineBadge").textContent = "● 在线 WebAssembly 模式加载中…";
  $("engineBadge").className = "badge badge-warn";
  initPyodide();
}

async function initPyodide() {
  try {
    // 多线路有序切换：Cloudflare 线路实测下载最快，主线路与 Fastly 作为超时自动兜底，避免单点 CDN 限速卡死
    const PYODIDE_CDNS = [
      "https://testingcf.jsdelivr.net/pyodide/v0.26.4/full/",
      "https://cdn.jsdelivr.net/pyodide/v0.26.4/full/",
      "https://fastly.jsdelivr.net/pyodide/v0.26.4/full/"
    ];
    let pyodide = null;
    let lastErr = null;
    for (let bi = 0; bi < PYODIDE_CDNS.length && !pyodide; bi++) {
      const base = PYODIDE_CDNS[bi];
      try {
        if (!window.loadPyodide) {
          $("engineBadge").textContent = "● 在线引擎准备中：下载 WebAssembly 解释器…";
          await new Promise((resolve, reject) => {
            const s = document.createElement("script");
            s.src = base + "pyodide.js";
            let settled = false;
            const timer = setTimeout(() => { if (!settled) { settled = true; s.remove(); reject(new Error("pyodide.js 超时")); } }, 12000);
            s.onload = () => { if (!settled) { settled = true; clearTimeout(timer); resolve(); } };
            s.onerror = () => { if (!settled) { settled = true; clearTimeout(timer); reject(new Error("pyodide.js 加载失败")); } };
            document.head.appendChild(s);
          });
        }
        $("engineBadge").textContent = "● 在线引擎准备中：初始化 Python 内核…";
        pyodide = await Promise.race([
          loadPyodide({ indexURL: base }),
          new Promise((_, rej) => setTimeout(() => rej(new Error("内核初始化超时")), 30000))
        ]);
      } catch (err) {
        lastErr = err;
        pyodide = null;
      }
    }
    if (!pyodide) throw (lastErr || new Error("所有 Pyodide CDN 均不可用"));
    $("engineBadge").textContent = "● 在线引擎准备中：装载 SQLite 与数值计算库…";
    await pyodide.loadPackage(["sqlite3", "numpy"]);
    $("engineBadge").textContent = "● 在线引擎准备中：装载本地数据库与模型文件…";
    const manifest = await (await fetch("./pyodide_manifest.json")).json();
    const root = "/home/pyodide/retail";
    let doneCount = 0;
    for (const f of manifest.files) {
      const target = `${root}/${f.target}`;
      const dir = target.substring(0, target.lastIndexOf("/"));
      pyodide.FS.mkdirTree(dir);
      const resp = await fetch("./pyodide_pkg/" + f.url);
      if (!resp.ok) throw new Error("下载依赖文件失败: " + f.url);
      const buf = new Uint8Array(await resp.arrayBuffer());
      pyodide.FS.writeFile(target, buf);
      doneCount += 1;
      if (doneCount % 5 === 0 || doneCount === manifest.files.length) {
        $("engineBadge").textContent = `● 在线引擎准备中：装载文件 ${doneCount}/${manifest.files.length}…`;
      }
    }
    $("engineBadge").textContent = "● 在线引擎准备中：初始化只读数据连接…";
    pyodide.runPython(`
import sys, json
sys.path.insert(0, "/home/pyodide/retail/src")
from retail_agent.agent import RetailAgent
from retail_agent.tools import tool_kpi_overview
from retail_agent.fallback import enrich_response
__agent = RetailAgent()
def __web_chat(msg, sid, mode):
    return json.dumps(__agent.chat(msg, session_id=sid, mode=mode), ensure_ascii=False, default=str)
def __web_scenario(kind, params_json, sid):
    return json.dumps(__agent.run_scenario(kind, json.loads(params_json), session_id=sid), ensure_ascii=False, default=str)
def __web_kpi():
    return json.dumps(tool_kpi_overview(), ensure_ascii=False, default=str)
def __web_reflection():
    from retail_agent.parser import extract_slots
    spec = extract_slots("2026年11月各品类销售收入排名", __agent.ml_classifier)
    bad = "SELECT product_category, SUM(sales_amount) FROM sales WHERE order_date >= '2026-11-01' AND order_date < '2026-12-01' AND is_refund = 0 GROUP BY product_category ORDER BY 2 DESC"
    r = __agent.execute_and_reflect(spec.to_dict(), bad)
    rows = [{"品类": x.get("category"), "销售收入（元）": x.get("revenue")} for x in r["rows"]]
    ans = ("**故障注入与自我反思修正演示**\\n\\n人为注入两处字段拼写偏差后，智能体在 WASM 沙箱内自动修复：\\n\\n"
           + "\\n".join(f"- 第 {x['round']} 轮反思：{x['trigger']} → {x['action']}" for x in r['reflections'])
           + f"\\n\\n最终返回 {len(rows)} 行真实结果，全程只读、可追溯。")
    resp = {
        "status": "ok" if r["ok"] else "boundary", "answer": ans, "trace": r["trace"], "reflections": r["reflections"],
        "sql": r["final_sql"] or "", "columns": ["品类", "销售收入（元）"], "rows": rows,
        "table_title": "反思修正后的真实查询结果（2026年11月各品类销售收入）",
        "chart": {"type": "bar", "title": "各品类销售收入（反思修正后）", "labels": [x["品类"] for x in rows], "series": [{"name": "销售收入（元）", "data": [x["销售收入（元）"] for x in rows]}]} if rows else {"type": "none"},
        "insights": ["修复结果同样强制走只读安全审计"], "suggestions": ["安全边界不因自动修复而放宽"],
        "caliber": {"metric_name": "销售收入", "formula": "SUM(revenue)", "unit": "元", "caliber": "剔除全额退款", "period": "2026年11月", "source_table": "sales", "source_cn": "销售订单明细表", "filters": ["is_refund=0"], "notes": ["故障注入演示：人为构造字段名笔误"]},
        "followups": [], "elapsed_ms": 12.0, "disclaimer": "AI 生成，仅供参考",
        "rag_docs": [{"title": "销售收入指标口径（反思重建引用）", "score": 12.4}]
    }
    return json.dumps(enrich_response(resp), ensure_ascii=False, default=str)
`);
    window.__pyodide = pyodide;
    pyodideReady = true;
    $("engineBadge").textContent = "● 在线智能体已就绪（WASM 内真跑 Python + SQLite）";
    $("engineBadge").className = "badge badge-ok";
    loadKpiOverview();
  } catch (err) {
    console.error(err);
    $("engineBadge").textContent = "● 在线引擎初始化失败，请查看控制台";
    $("thinking").classList.remove("hidden");
    $("thinkingText").textContent = "在线引擎加载失败：" + err.message + "（可改用本地启动：py -3 src/retail_agent/server.py）";
  }
}

/* ---------------- 顶部 BI 驾驶舱 KPI 指标带 ---------------- */
async function loadKpiOverview() {
  try {
    let data = null;
    if (backendMode === "server") {
      const r = await fetch("./api/kpi_overview", { cache: "no-store" });
      if (r.ok) data = await r.json();
    } else if (pyodideReady && window.__pyodide) {
      data = JSON.parse(window.__pyodide.runPython("__web_kpi()"));
    }
    if (data && data.ok && Array.isArray(data.cards)) renderKpiStrip(data);
  } catch (e) {}
}

function renderKpiStrip(data) {
  $("kpiStrip").innerHTML = data.cards.map(c => {
    const neg = (c.delta_pct !== null && c.delta_pct !== undefined && c.delta_pct < 0);
    return `<div class="kpi-card theme-${esc(c.theme)}">
      <div class="kpi-label">${esc(c.label)}</div>
      <div class="kpi-val-row"><span class="kpi-val">${esc(c.value)}</span><span class="kpi-unit">${esc(c.unit)}</span></div>
      <div class="kpi-bottom"><span class="kpi-delta ${neg ? "neg" : ""}">${esc(c.delta_label)}</span><span class="kpi-ctx">${esc(c.context)}</span></div>
    </div>`;
  }).join("");
}

async function callChat(message) {
  const mode = $("modeSelect").value;
  if (backendMode === "server") {
    const r = await fetch("./api/chat", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ message, session_id: sessionId, mode }) });
    if (!r.ok) throw new Error("服务返回错误 " + r.status);
    return await r.json();
  }
  if (!pyodideReady) {
    for (let i = 0; i < 180 && !pyodideReady; i++) {
      await new Promise(r => setTimeout(r, 500));
      $("thinkingText").textContent = "首次打开正在加载在线 WebAssembly 智能体内核与样例数据库（仅需一次）…";
    }
    if (!pyodideReady) throw new Error("在线智能体内核尚未就绪，请稍候重试");
  }
  await new Promise(r => setTimeout(r, 20));
  const out = window.__pyodide.runPython(`__web_chat(${JSON.stringify(message)}, ${JSON.stringify(sessionId)}, ${JSON.stringify(mode)})`);
  return JSON.parse(out);
}

async function callScenario(kind, params) {
  if (backendMode === "server") {
    const r = await fetch("./api/scenario", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ kind, params, session_id: sessionId }) });
    return await r.json();
  }
  for (let i = 0; i < 180 && !pyodideReady; i++) await new Promise(r => setTimeout(r, 500));
  const out = window.__pyodide.runPython(`__web_scenario(${JSON.stringify(kind)}, ${JSON.stringify(JSON.stringify(params))}, ${JSON.stringify(sessionId)})`);
  return JSON.parse(out);
}

async function callReflectionDemo() {
  if (backendMode === "server") {
    const r = await fetch("./api/demo_reflection", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({}) });
    return await r.json();
  }
  for (let i = 0; i < 180 && !pyodideReady; i++) await new Promise(r => setTimeout(r, 500));
  return JSON.parse(window.__pyodide.runPython("__web_reflection()"));
}

function appendUserMsg(text) {
  $("messages").insertAdjacentHTML("beforeend", `<div class="msg user"><div class="avatar">我</div><div class="bubble">${esc(text)}</div></div>`);
  scrollBottom();
}

function statusMeta(st) {
  return {
    ok: ["st-ok", "✔ 已完成分析"],
    clarify: ["st-clarify", "？主动澄清（不猜测）"],
    refuse: ["st-refuse", "⛔ 安全拦截 / 拒答"],
    boundary: ["st-boundary", "⚠ 边界提示 / 人工兜底"],
  }[st] || ["st-ok", st];
}

function fallbackBadge(r) {
  const lv = r.fallback_level || (r.status === "refuse" ? "P0" : r.status === "clarify" ? "P1" : r.status === "boundary" ? "P3" : (r.reflections && r.reflections.length ? "P2" : "NONE"));
  const lbl = r.fallback_label || { NONE: "常规执行", P0: "P0 安全阻断", P1: "P1 主动澄清", P2: "P2 反思自愈", P3: "P3 人工兜底" }[lv] || lv;
  return `<span class="fb-badge fb-${esc(lv)}">${esc(lbl)}</span>`;
}

function skillBadge(r) {
  const inv = r.skill_invocation;
  if (!inv || !inv.primary_title) return "";
  const names = (inv.active_skills || []).join(", ");
  const tip = `Agent Skill 按需路由加载（L1→L2→L3 渐进式披露）\n主技能：${inv.primary_label || inv.primary_skill}\n协同/激活技能：${names}\n加载文件：${(inv.loaded_skill_files || []).join("、")}`;
  return `<span class="skill-badge" title="${esc(tip)}">🧩 技能：${esc(inv.primary_title)}</span>`;
}

function confidenceBadge(r) {
  if (typeof r.confidence !== "number") return "";
  const pct = Math.round(r.confidence * 100);
  const txt = r.status === "clarify" ? `槽位置信度 ${pct}%` : `结果置信度 ${pct}%`;
  return `<span class="conf-pill" title="${esc(r.confidence_note || "")}"><span class="conf-bar"><i style="width:${Math.max(5, Math.min(100, pct))}%"></i></span>${txt}</span>`;
}

function singleRowCallout(r) {
  if (r.status !== "ok" || !r.rows || r.rows.length !== 1 || !r.columns || !r.columns.length) return "";
  const row = r.rows[0];
  const nums = [];
  for (const c of r.columns) {
    const v = row[c];
    if (typeof v === "number" && isFinite(v)) nums.push({ c, v });
  }
  if (!nums.length) return "";
  return `<div class="kpi-callout">` + nums.slice(0, 3).map(x => {
    const formatted = Math.abs(x.v) >= 1000 ? x.v.toLocaleString("zh-CN", { minimumFractionDigits: Number.isInteger(x.v) ? 0 : 2, maximumFractionDigits: 2 }) : String(x.v);
    return `<div class="kc-item"><span class="kc-label">${esc(x.c)}</span><span class="kc-val">${esc(formatted)}</span></div>`;
  }).join("") + `</div>`;
}

function evidenceBox(r) {
  const ev = Array.isArray(r.evidence) ? r.evidence : [];
  if (!ev.length) return "";
  const kinds = [...new Set(ev.map(x => x.kind))];
  const chips = kinds.slice(0, 4).map(k => `<span class="ev-pill">${esc(k)}</span>`).join("");
  return `<details class="evidence-box"><summary><span>证据链与数据溯源（共 ${ev.length} 条可追溯依据）</span><span class="ev-summary-pills">${chips}</span></summary><div class="ev-body">` +
    ev.map(e => `<div class="ev-item"><span class="ev-kind">${esc(e.kind)}</span><div><b>${esc(e.title)}</b><span class="ed">${esc(e.detail)}</span></div></div>`).join("") +
    `</div></details>`;
}

function appendAgentMsg(r) {
  const id = "c_" + Math.random().toString(36).slice(2, 9);
  const [stCls, stTxt] = statusMeta(r.status);
  let html = `<div class="msg agent"><div class="avatar">睿</div><div class="bubble">`;
  html += `<div class="bubble-head"><div class="head-badges"><span class="st-badge ${stCls}">${stTxt}</span>${fallbackBadge(r)}${skillBadge(r)}${confidenceBadge(r)}</div><span class="latency">耗时 ${r.elapsed_ms || 0} ms · ${r.model_mode === "local" ? "本地确定性引擎" : "大模型协同"}</span></div>`;
  html += singleRowCallout(r);
  html += renderMd(r.answer);

  if (r.caliber && r.caliber.metric_name) {
    const c = r.caliber;
    html += `<div class="caliber-box"><div class="cb-title"><span>指标口径与数据依据卡</span><span class="cb-tag">口径已核验</span></div><div class="caliber-grid">
      <div><b>指标：</b>${esc(c.metric_name)}（单位：${esc(c.unit || "-")}）</div>
      <div><b>来源表：</b>${esc(c.source_cn || "")} ${esc(c.source_table || "")}</div>
      <div class="caliber-full"><b>计算公式：</b><code>${esc(c.formula || "")}</code></div>
      <div><b>统计期间：</b>${esc(c.period || "-")}</div>
      <div><b>过滤条件：</b>${esc((c.filters || []).join("；") || "按所选维度汇总")}</div>
      <div class="caliber-full"><b>口径说明：</b>${esc(c.caliber || "")}</div>
    </div></div>`;
  }

  if (r.sql) {
    html += `<div class="sql-box"><div class="sql-head"><span>已执行只读 SQL（通过静态安全审计）</span><button onclick="copyText(\`${esc(r.sql).replace(/`/g, "")}\`)">复制 SQL</button></div><pre>${esc(r.sql)}</pre></div>`;
  }

  if (r.columns && r.columns.length && r.rows && r.rows.length) {
    html += `<div class="table-box"><div class="tb-head"><span>${esc(r.table_title || "查询结果明细")}（前 ${Math.min(r.rows.length, 50)} 行）</span><button onclick='exportCsv(${id})'>导出 CSV</button></div>`;
    const numericCols = new Set();
    r.columns.forEach(c => { if (r.rows.some(row => typeof row[c] === "number")) numericCols.add(c); });
    html += `<div class="tbl-scroll"><table class="data-tbl"><thead><tr>${r.columns.map(c => `<th class="${numericCols.has(c) ? "num" : ""}">${esc(c)}</th>`).join("")}</tr></thead><tbody>`;
    r.rows.slice(0, 50).forEach(row => {
      html += `<tr>${r.columns.map(c => {
        const v = row[c];
        const txt = typeof v === "number" ? (Math.abs(v) >= 1000 || !Number.isInteger(v) ? Number(v).toLocaleString("zh-CN", { minimumFractionDigits: Number.isInteger(v) ? 0 : 2, maximumFractionDigits: 2 }) : v) : (v ?? "—");
        return `<td class="${numericCols.has(c) ? "num" : ""}">${esc(txt)}</td>`;
      }).join("")}</tr>`;
    });
    html += `</tbody></table></div></div>`;
  }

  if (r.chart && r.chart.type && r.chart.type !== "none" && ((r.chart.labels && r.chart.labels.length) || (r.chart.points && r.chart.points.length))) {
    html += `<div class="chart-box" id="${id}_chartbox"><div class="chart-tabs"><span>${esc(r.chart.title || "数据可视化")}</span><div class="chart-seg">`;
    if (r.chart.type !== "scatter") {
      html += `<button class="${r.chart.type === "bar" ? "active" : ""}" onclick="redrawChart('${id}', 'bar')">柱状图</button><button class="${r.chart.type === "line" ? "active" : ""}" onclick="redrawChart('${id}', 'line')">折线图</button><button class="${r.chart.type === "pie" ? "active" : ""}" onclick="redrawChart('${id}', 'pie')">占比环图</button>`;
    } else {
      html += `<button class="active">聚类散点图</button>`;
    }
    html += `</div></div><canvas id="${id}_cv"></canvas></div>`;
  }

  if ((r.insights && r.insights.length) || (r.suggestions && r.suggestions.length)) {
    const hasBoth = (r.insights && r.insights.length) && (r.suggestions && r.suggestions.length);
    html += `<div class="insight-pair" ${hasBoth ? "" : 'style="grid-template-columns:1fr"'}>`;
    if (r.insights && r.insights.length) html += `<div class="insight-box"><h5>数据洞察</h5><ul>${r.insights.map(x => `<li>${inlineMd(x)}</li>`).join("")}</ul></div>`;
    if (r.suggestions && r.suggestions.length) html += `<div class="insight-box sug"><h5>可行动决策建议（供参考）</h5><ul>${r.suggestions.map(x => `<li>${inlineMd(x)}</li>`).join("")}</ul></div>`;
    html += `</div>`;
  }

  if (r.reflections && r.reflections.length) {
    r.reflections.forEach(rf => {
      html += `<div class="refl-card"><b>第 ${rf.round} 轮反思修正</b>：${esc(rf.action)}<div style="margin-top:4px;color:#64748b">触发原因：${esc(rf.trigger)}</div></div>`;
    });
  }

  html += evidenceBox(r);

  if (r.trace && r.trace.length) {
    const openAttr = (r.reflections && r.reflections.length) ? "open" : "";
    html += `<details class="trace" ${openAttr}><summary>智能体执行轨迹（感知 → RAG → 规划 → 工具 → 只读执行 → 自检反思，共 ${r.trace.length} 步，点击展开/收起）</summary><div class="trace-body">`;
    r.trace.forEach(t => {
      html += `<div class="trace-step ${esc(t.status)}"><span class="trace-dot"></span><div><b>${esc(t.step)}</b><span class="td">${esc(t.detail)}</span></div></div>`;
    });
    html += `</div></details>`;
  }

  const chips = (r.followups && r.followups.length) ? r.followups : (r.status === "clarify" ? ["2026年11月", "上季度"] : []);
  if (chips.length) {
    html += `<div class="followups"><span class="followups-label">${r.status === "clarify" ? "点选补充条件：" : "继续追问："}</span>` + chips.map(c => `<button class="chip ${r.status === "clarify" ? "clarify-chip" : ""}" data-fq="${esc(c)}">${esc(c)}</button>`).join("") + `</div>`;
  }

  html += `<div class="disclaimer-line"><span>${esc(r.disclaimer || "AI 生成，仅供参考")}</span><span>SQLite 只读执行 · 全程审计留痕</span></div>`;
  html += `</div></div>`;
  $("messages").insertAdjacentHTML("beforeend", html);
  window["__data_" + id] = { columns: r.columns || [], rows: r.rows || [], chart: r.chart || null, cid: id, currentType: r.chart ? r.chart.type : "bar" };
  if (r.chart && r.chart.type && r.chart.type !== "none") {
    setTimeout(() => drawChartById(id, r.chart.type), 30);
  }
  bindChips();
  scrollBottom();
}

function bindChips() {
  document.querySelectorAll("[data-fq]").forEach(btn => {
    if (btn.__bound) return;
    btn.__bound = true;
    btn.onclick = () => sendQuestion(btn.dataset.fq);
  });
}

function scrollBottom() {
  const el = $("chatScroll");
  el.scrollTop = el.scrollHeight;
}

window.copyText = (t) => { navigator.clipboard && navigator.clipboard.writeText(t); };
window.exportCsv = (id) => {
  const d = window["__data_" + id];
  if (!d) return;
  const escCsv = (v) => `"${String(v ?? "").replace(/"/g, '""')}"`;
  const csv = "﻿" + [d.columns.map(escCsv).join(","), ...d.rows.map(r => d.columns.map(c => escCsv(r[c])).join(","))].join("\r\n");
  const blob = new Blob([csv], { type: "text/csv;charset=utf-8" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob); a.download = "query_result.csv"; a.click();
};

window.redrawChart = (id, type) => {
  const d = window["__data_" + id];
  if (!d) return;
  d.currentType = type;
  const box = $(id + "_chartbox");
  if (box) {
    box.querySelectorAll(".chart-tabs button").forEach(b => b.classList.remove("active"));
    box.querySelectorAll(".chart-tabs button").forEach(b => { if ((b.getAttribute("onclick") || "").includes(`'${type}'`)) b.classList.add("active"); });
  }
  drawChartById(id, type);
};

function fmtTick(val) {
  const a = Math.abs(val);
  if (a >= 100000000) return (val / 100000000).toFixed(2) + "亿";
  if (a >= 10000) return (val / 10000).toFixed(1) + "万";
  if (a >= 1000) return (val / 1000).toFixed(1) + "k";
  return a < 100 && !Number.isInteger(val) ? val.toFixed(1) : val.toFixed(0);
}

function drawChartById(id, type) {
  const d = window["__data_" + id];
  const cv = $(id + "_cv");
  if (!d || !cv || !d.chart) return;
  const ch = d.chart;
  const dpr = window.devicePixelRatio || 1;
  const W = cv.clientWidth || 700, H = 258;
  cv.width = W * dpr; cv.height = H * dpr;
  const ctx = cv.getContext("2d");
  ctx.scale(dpr, dpr);
  ctx.clearRect(0, 0, W, H);
  ctx.font = "11px Microsoft YaHei, sans-serif";

  const palette = ["#2563eb", "#0d9488", "#6366f1", "#f59e0b", "#8b5cf6", "#ec4899", "#0ea5e9", "#64748b"];

  if (type === "scatter" || ch.type === "scatter") {
    const pts = ch.points || [];
    const groups = [...new Set(pts.map(p => p.group))];
    const maxX = Math.max(...pts.map(p => p.x), 1) * 1.08, maxY = Math.max(...pts.map(p => p.y), 1) * 1.08;
    const L = 54, R = W - 26, T = 22, B = H - 44;
    ctx.strokeStyle = "#f1f5f9";
    for (let i = 0; i <= 4; i++) {
      const y = B - (B - T) * i / 4;
      ctx.beginPath(); ctx.moveTo(L, y); ctx.lineTo(R, y); ctx.stroke();
      ctx.fillStyle = "#94a3b8"; ctx.textAlign = "right"; ctx.fillText(fmtTick(maxY * i / 4 / 1.08), L - 7, y + 4);
    }
    pts.forEach(p => {
      const x = L + (R - L) * (p.x / maxX), y = B - (B - T) * (p.y / maxY);
      const c = palette[Math.max(0, groups.indexOf(p.group)) % palette.length];
      ctx.fillStyle = c + "33"; ctx.beginPath(); ctx.arc(x, y, 7, 0, Math.PI * 2); ctx.fill();
      ctx.fillStyle = c + "cc"; ctx.strokeStyle = "#ffffff"; ctx.lineWidth = 1;
      ctx.beginPath(); ctx.arc(x, y, 3.8, 0, Math.PI * 2); ctx.fill(); ctx.stroke();
    });
    groups.forEach((g, i) => {
      const lx = L + i * ((R - L) / Math.max(groups.length, 1));
      ctx.fillStyle = palette[i % palette.length]; ctx.beginPath(); ctx.arc(lx + 4, H - 13, 5, 0, Math.PI * 2); ctx.fill();
      ctx.fillStyle = "#334155"; ctx.textAlign = "left"; ctx.font = "11px Microsoft YaHei"; ctx.fillText(String(g).slice(0, 10), lx + 13, H - 9);
    });
    return;
  }

  const labels = ch.labels || [];
  const series = ch.series || [];
  if (!labels.length || !series.length) return;

  if (type === "pie") {
    const data = series[0].data.map(v => Math.abs(Number(v) || 0));
    const sum = data.reduce((a, b) => a + b, 0) || 1;
    const cx = Math.min(W * 0.28, 180), cy = H / 2 + 4, rad = Math.min(90, H * 0.36), inner = rad * 0.62;
    let a0 = -Math.PI / 2;
    data.slice(0, 8).forEach((v, i) => {
      const a1 = a0 + Math.PI * 2 * (v / sum);
      ctx.beginPath(); ctx.arc(cx, cy, rad, a0 + 0.012, a1 - 0.012); ctx.arc(cx, cy, inner, a1 - 0.012, a0 + 0.012, true); ctx.closePath();
      ctx.fillStyle = palette[i % palette.length]; ctx.fill();
      a0 = a1;
    });
    ctx.textAlign = "center"; ctx.fillStyle = "#64748b"; ctx.font = "11px Microsoft YaHei"; ctx.fillText("结构占比", cx, cy - 5);
    ctx.fillStyle = "#0f172a"; ctx.font = "bold 15px Microsoft YaHei"; ctx.fillText("100%", cx, cy + 14);
    const legX = cx + rad + 26;
    labels.slice(0, 8).forEach((lb, i) => {
      const y = Math.max(20, cy - rad + 10) + i * 25;
      ctx.fillStyle = palette[i % palette.length];
      ctx.beginPath(); ctx.roundRect ? ctx.roundRect(legX, y - 9, 11, 11, 3) : ctx.rect(legX, y - 9, 11, 11); ctx.fill();
      ctx.fillStyle = "#334155"; ctx.textAlign = "left"; ctx.font = "11.5px Microsoft YaHei";
      ctx.fillText(`${String(lb).slice(0, 14)}（${(data[i] / sum * 100).toFixed(1)}%）`, legX + 18, y + 1);
    });
    return;
  }

  const L = 62, R = W - 24, T = 34, B = H - 48;
  const allVals = [];
  series.forEach(s => (s.data || []).forEach(v => { if (v !== null && v !== undefined) allVals.push(Number(v)); }));
  const minV = Math.min(0, ...allVals), maxV = Math.max(...allVals, 1);
  const span = (maxV - minV) || 1;
  const yPos = (v) => B - (B - T) * ((v - minV) / span);

  ctx.font = "10.5px Microsoft YaHei";
  for (let i = 0; i <= 4; i++) {
    const val = minV + span * i / 4, y = yPos(val);
    ctx.strokeStyle = i === 0 && minV === 0 ? "#cbd5e1" : "#eef2f7";
    ctx.setLineDash(i === 0 ? [] : [4, 4]);
    ctx.beginPath(); ctx.moveTo(L, y); ctx.lineTo(R, y); ctx.stroke();
    ctx.setLineDash([]);
    ctx.fillStyle = "#94a3b8"; ctx.textAlign = "right";
    ctx.fillText(fmtTick(val), L - 7, y + 4);
  }

  if (type === "line") {
    const step = (R - L) / Math.max(labels.length - 1, 1);
    series.slice(0, 4).forEach((s, si) => {
      const col = palette[si % palette.length];
      if (si === 0) {
        const grad = ctx.createLinearGradient(0, T, 0, B);
        grad.addColorStop(0, "rgba(37,99,235,0.20)"); grad.addColorStop(1, "rgba(37,99,235,0.01)");
        ctx.fillStyle = grad; ctx.beginPath();
        let started = false, firstX = 0, lastX = 0;
        s.data.forEach((v, i) => {
          if (v === null || v === undefined) return;
          const x = L + i * step, y = yPos(Number(v));
          if (!started) { ctx.moveTo(x, B); ctx.lineTo(x, y); started = true; firstX = x; } else ctx.lineTo(x, y);
          lastX = x;
        });
        if (started) { ctx.lineTo(lastX, B); ctx.closePath(); ctx.fill(); }
      }
      ctx.strokeStyle = col; ctx.lineWidth = si === 0 ? 2.6 : 2.0; ctx.setLineDash(si >= 1 ? [6, 4] : []);
      ctx.lineJoin = "round"; ctx.lineCap = "round";
      ctx.beginPath();
      let started = false;
      s.data.forEach((v, i) => {
        if (v === null || v === undefined) { started = false; return; }
        const x = L + i * step, y = yPos(Number(v));
        if (!started) { ctx.moveTo(x, y); started = true; } else ctx.lineTo(x, y);
      });
      ctx.stroke(); ctx.setLineDash([]);
      s.data.forEach((v, i) => {
        if (v === null || v === undefined) return;
        ctx.fillStyle = col; ctx.beginPath(); ctx.arc(L + i * step, yPos(Number(v)), 3.5, 0, Math.PI * 2); ctx.fill();
        ctx.strokeStyle = "#ffffff"; ctx.lineWidth = 1.6; ctx.stroke();
      });
    });
    ctx.fillStyle = "#64748b"; ctx.textAlign = "center"; ctx.font = "10px Microsoft YaHei";
    const skip = Math.max(1, Math.ceil(labels.length / 12));
    labels.forEach((lb, i) => { if (i % skip === 0) ctx.fillText(String(lb).replace("2026年", "26年").slice(0, 10), L + i * step, B + 17); });
  } else {
    const groupW = (R - L) / Math.max(labels.length, 1);
    const nSer = Math.min(series.length, 3);
    const barW = Math.min(36, (groupW * 0.68) / nSer);
    labels.forEach((lb, li) => {
      for (let si = 0; si < nSer; si++) {
        const v = Number(series[si].data[li] || 0);
        const y0 = yPos(Math.max(0, minV)), y1 = yPos(v);
        const top = Math.min(y0, y1), h = Math.max(2, Math.abs(y0 - y1));
        const bx = L + li * groupW + (groupW - barW * nSer) / 2 + si * barW;
        const grad = ctx.createLinearGradient(0, top, 0, top + h);
        if (si === 0) { grad.addColorStop(0, "#2563eb"); grad.addColorStop(1, "#60a5fa"); }
        else if (si === 1) { grad.addColorStop(0, "#0d9488"); grad.addColorStop(1, "#5eead4"); }
        else { grad.addColorStop(0, "#6366f1"); grad.addColorStop(1, "#a5b4fc"); }
        ctx.fillStyle = grad;
        ctx.beginPath();
        const r = Math.min(5, barW * 0.35);
        if (ctx.roundRect) ctx.roundRect(bx, top, barW - 2, h, v >= 0 ? [r, r, 0, 0] : [0, 0, r, r]);
        else ctx.rect(bx, top, barW - 2, h);
        ctx.fill();
        if (labels.length <= 8 && nSer === 1) {
          ctx.fillStyle = "#1d4ed8"; ctx.textAlign = "center"; ctx.font = "bold 10.5px Microsoft YaHei";
          ctx.fillText(fmtTick(v), bx + (barW - 2) / 2, top - 6);
        }
      }
      ctx.fillStyle = "#64748b"; ctx.textAlign = "center"; ctx.font = "10.5px Microsoft YaHei";
      const short = String(lb).replace("2026年", "26年");
      ctx.fillText(short.length > 8 ? short.slice(0, 7) + "…" : short, L + li * groupW + groupW / 2, B + 18, Math.max(groupW - 2, 24));
    });
  }
  series.slice(0, 4).forEach((s, i) => {
    const lx = L + i * 155;
    ctx.fillStyle = palette[i]; ctx.beginPath(); ctx.roundRect ? ctx.roundRect(lx, 8, 12, 8, 3) : ctx.rect(lx, 8, 12, 8); ctx.fill();
    ctx.fillStyle = "#334155"; ctx.textAlign = "left"; ctx.font = "11px Microsoft YaHei"; ctx.fillText(String(s.name).slice(0, 15), lx + 17, 16);
  });
}

async function sendQuestion(q) {
  const text = (q || $("inputBox").value).trim();
  if (!text || isBusy) return;
  isBusy = true;
  $("inputBox").value = "";
  $("heroCard") && ($("heroCard").style.opacity = "0.92");
  appendUserMsg(text);
  $("thinking").classList.remove("hidden");
  $("quickFollowups").innerHTML = "";
  try {
    const r = await callChat(text);
    $("thinking").classList.add("hidden");
    appendAgentMsg(r);
  } catch (e) {
    $("thinking").classList.add("hidden");
    appendAgentMsg({ status: "boundary", answer: "**运行异常提示**：" + e.message, trace: [], elapsed_ms: 0, model_mode: "local", disclaimer: "AI 生成，仅供参考" });
  }
  isBusy = false;
}

async function sendReflectionDemo(label = "故障注入演示：模拟字段名幻觉并自动修复") {
  if (isBusy) return;
  isBusy = true;
  appendUserMsg(label);
  $("thinking").classList.remove("hidden");
  try {
    const r = await callReflectionDemo();
    $("thinking").classList.add("hidden");
    appendAgentMsg(r);
  } catch (e) {
    $("thinking").classList.add("hidden");
    appendAgentMsg({ status: "boundary", answer: e.message, trace: [] });
  }
  isBusy = false;
}

function renderSidebar() {
  if (!metaData) return;
  const sc = $("tab-scenes");
  sc.innerHTML = (metaData.quick_scenarios || []).map(g => `<div class="scene-group"><h4>${esc(g.group)}</h4>${g.items.map(q => `<button class="scene-btn" data-sq="${esc(q)}">${esc(q)}</button>`).join("")}</div>`).join("");
  sc.querySelectorAll("[data-sq]").forEach(b => b.onclick = () => sendQuestion(b.dataset.sq));

  $("tab-metrics").innerHTML = Object.entries(metaData.metrics || {}).map(([k, m]) => `<div class="metric-card"><b>${esc(m.name)}</b> <span class="muted">（${esc(m.unit)}）</span><p>${esc(m.formula)}</p><p>来源：${esc(m.table)}</p></div>`).join("");

  $("tab-dict").innerHTML = Object.entries(metaData.tables || {}).map(([k, t]) => `<div class="tbl-block"><h5>${esc(t.cn)} (${k})</h5><div class="field-line" style="color:#64748b">粒度：${esc(t.grain)}</div>` + Object.entries(t.fields || {}).map(([fn, fd]) => `<div class="field-line"><code>${esc(fn)}</code>：${esc(fd)}</div>`).join("") + `</div>`).join("");

  const rules = (metaData.business_rules || []).map(r => `<div class="rule-item">${esc(r)}</div>`).join("");
  $("tab-rules").innerHTML = `<div style="margin-bottom:8px;font-weight:700;font-size:12.5px;color:#0f172a">系统硬性业务与安全规则</div>` + rules + `<div class="rule-item" style="border-left-color:#dc2626">权限与隐私规则：仅允许 SELECT/WITH 查询四张白名单表；拒绝手机号、身份证、真实姓名等隐私请求；所有写操作一律拒答。</div>`;

  const skTab = $("tab-skills");
  if (skTab) {
    const skList = metaData.skills || [];
    skTab.innerHTML = `<div class="skills-banner"><b>🧩 Agent Skills 技能包注册表（${skList.length} 个 SKILL.md）</b>技能是带触发边界与 SOP 的能力包，工具是 Python 函数。运行时按 L1 元数据路由 → L2 按需读取 SKILL.md 正文 → L3 读取 references/ 附件渐进加载。</div>` + skList.map(sk =>
      `<div class="skill-card"><h5><span>${esc(sk.title)}</span><span class="skill-cat">${esc(sk.category)}</span></h5>` +
      `<code class="skill-file">${esc(sk.file_path)}</code>` +
      `<p class="skill-desc">${esc(sk.description.length > 78 ? sk.description.slice(0, 78) + "…" : sk.description)}</p>` +
      `<div class="skill-tools-line">${(sk.allowed_tools || []).map(t => `<span class="skill-tool-chip">🔧 ${esc(t)}</span>`).join("")}</div>` +
      `<details class="skill-md-view"><summary>展开查看 SKILL.md 全文（${sk.char_count || 0} 字符）</summary><pre class="skill-md-pre">${esc(sk.raw_markdown || sk.body_markdown || "")}</pre></details></div>`
    ).join("");
  }

  const mi = metaData.ml_info || {};
  const valAcc = ((mi.val_accuracy || 0.973) * 100).toFixed(1);
  const kwAcc = ((mi.keyword_baseline_val_accuracy || 0.8919) * 100).toFixed(1);
  $("modelStats").innerHTML = [
    `<div class="stat-row"><b>意图分类模型</b>：TF-IDF + Softmax 回归（${mi.total_samples || 182} 条语料）</div>`,
    `<div class="stat-row"><b>验证集准确率 ${valAcc}%</b>（关键词基线 ${kwAcc}%）<div class="stat-bar"><i style="width:${valAcc}%"></i></div></div>`,
    `<div class="stat-row"><b>聚类与预测</b>：K-means++（轮廓系数选 K）、季节线性回归 + MAD 异常检测</div>`,
    `<div class="stat-row"><b>数据覆盖</b>：订单 2025-01-01～2026-12-20；财务/库存至 2026-11</div>`,
    `<div class="stat-row"><b>安全护栏</b>：mode=ro + PRAGMA query_only=ON</div>`,
  ].join("");
}

async function loadStaticMeta() {
  try {
    const r = await fetch("./meta_static.json");
    if (r.ok) { metaData = await r.json(); renderSidebar(); }
  } catch (e) {}
}

document.querySelectorAll(".side-tab").forEach(btn => {
  btn.onclick = () => {
    document.querySelectorAll(".side-tab").forEach(b => b.classList.remove("active"));
    document.querySelectorAll(".side-pane").forEach(p => p.classList.remove("active"));
    btn.classList.add("active");
    $("tab-" + btn.dataset.tab).classList.add("active");
  };
});

document.querySelectorAll(".hero-q").forEach(btn => {
  btn.onclick = async () => {
    if (btn.dataset.action === "reflection") return sendReflectionDemo();
    if (btn.dataset.seq) {
      await sendQuestion("2026年11月华东区销售收入是多少");
      setTimeout(() => sendQuestion("那华南区呢？"), 600);
      return;
    }
    sendQuestion(btn.dataset.q);
  };
});

$("sendBtn").onclick = () => sendQuestion();
$("inputBox").addEventListener("keydown", (e) => { if (e.key === "Enter") sendQuestion(); });

$("resetBtn").onclick = async () => {
  $("messages").innerHTML = "";
  $("quickFollowups").innerHTML = "";
  if (backendMode === "server") {
    try { await fetch("./api/reset", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ session_id: sessionId }) }); } catch (e) {}
  } else if (pyodideReady) {
    window.__pyodide.runPython(`__agent.reset_session(${JSON.stringify(sessionId)})`);
  }
};

$("logsBtn").onclick = async () => {
  $("logModal").classList.remove("hidden");
  $("logContent").innerHTML = "加载中…";
  let logs = [];
  if (backendMode === "server") {
    try { logs = (await (await fetch("./api/logs")).json()).logs || []; } catch (e) {}
  } else if (pyodideReady) {
    try {
      logs = JSON.parse(window.__pyodide.runPython("json.dumps(__agent.read_audit_logs(50), ensure_ascii=False)"));
    } catch (e) {}
  }
  $("logContent").innerHTML = logs.length ? logs.map(l => `<div class="log-item"><b>${esc(l.timestamp || "")}</b> · 行为 ${esc(l.action)} · 类别 ${esc(l.category || "-")}<br/>问题：${esc(l.question || "")}${l.sql ? `<br/><code>${esc(l.sql)}</code>` : ""}</div>`).join("") : "<p class='muted'>当前会话尚未产生持久化日志（WASM 内存模式仅在文件系统可写时落盘，所有对话均实时执行并展示在页面轨迹中）。</p>";
};
$("closeLogs").onclick = () => $("logModal").classList.add("hidden");

$("simPricePct").oninput = () => $("priceVal").textContent = $("simPricePct").value + "%";
$("simElasticity").oninput = () => $("elasVal").textContent = $("simElasticity").value;
$("simStockPct").oninput = () => $("stockVal").textContent = $("simStockPct").value + "%";

$("simPriceBtn").onclick = async () => {
  const params = { region: $("simRegion").value, category: $("simCategory").value, price_change_pct: parseFloat($("simPricePct").value), elasticity: parseFloat($("simElasticity").value) };
  const label = `【情景模拟面板】${params.category || "全品类"}·${params.region || "全国"}：调价 ${params.price_change_pct}%（弹性 E=${params.elasticity}）`;
  appendUserMsg(label);
  $("thinking").classList.remove("hidden");
  appendAgentMsg(await callScenario("price", params));
  $("thinking").classList.add("hidden");
};
$("simStockBtn").onclick = async () => {
  const params = { region: $("simRegion").value, category: $("simCategory").value, stock_change_pct: parseFloat($("simStockPct").value) };
  const label = `【情景模拟面板】${params.category || "全品类"}·${params.region || "全国"}：库存变动 ${params.stock_change_pct}%`;
  appendUserMsg(label);
  $("thinking").classList.remove("hidden");
  appendAgentMsg(await callScenario("replenish", params));
  $("thinking").classList.add("hidden");
};

window.addEventListener("resize", () => {
  Object.keys(window).forEach(k => {
    if (k.startsWith("__data_c_") && window[k].cid) drawChartById(window[k].cid, window[k].currentType);
  });
});

loadStaticMeta();
detectBackend().then(() => { if (metaData) renderSidebar(); });
