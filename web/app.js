/* RetailDecisionAgent 前端逻辑
 * 双通道：本地 http.server 提供 /api；公网静态页面自动切换 Pyodide (WebAssembly) 内运行同一套 Python 代码与 SQLite 库。
 */
const $ = (id) => document.getElementById(id);
const sessionId = "web-" + Math.random().toString(36).slice(2, 10);
let backendMode = "unknown"; // server | pyodide
let pyodideReady = false;
let metaData = null;
let chartRegistry = [];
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
        try { metaData = await (await fetch("./api/meta")).json(); } catch (e) {}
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
    if (!window.loadPyodide) {
      await new Promise((resolve, reject) => {
        const s = document.createElement("script");
        s.src = "https://cdn.jsdelivr.net/pyodide/v0.26.4/full/pyodide.js";
        s.onload = resolve; s.onerror = reject;
        document.head.appendChild(s);
      });
    }
    const pyodide = await loadPyodide({ indexURL: "https://cdn.jsdelivr.net/pyodide/v0.26.4/full/" });
    await pyodide.loadPackage(["sqlite3", "numpy"]);
    const manifest = await (await fetch("./pyodide_manifest.json")).json();
    // 并发分批拉取源码与数据库文件并写入 WASM 内存文件系统
    const root = "/home/pyodide/retail";
    for (const f of manifest.files) {
      const target = `${root}/${f.target}`;
      const dir = target.substring(0, target.lastIndexOf("/"));
      pyodide.FS.mkdirTree(dir);
      const resp = await fetch("./pyodide_pkg/" + f.url);
      if (!resp.ok) throw new Error("下载依赖文件失败: " + f.url);
      const buf = new Uint8Array(await resp.arrayBuffer());
      pyodide.FS.writeFile(target, buf);
    }
    pyodide.runPython(`
import sys, json
sys.path.insert(0, "/home/pyodide/retail/src")
from retail_agent.agent import RetailAgent
__agent = RetailAgent()
def __web_chat(msg, sid, mode):
    return json.dumps(__agent.chat(msg, session_id=sid, mode=mode), ensure_ascii=False, default=str)
def __web_scenario(kind, params_json, sid):
    return json.dumps(__agent.run_scenario(kind, json.loads(params_json), session_id=sid), ensure_ascii=False, default=str)
def __web_reflection():
    from retail_agent.parser import extract_slots
    spec = extract_slots("2026年11月各品类销售收入排名", __agent.ml_classifier)
    bad = "SELECT product_category, SUM(sales_amount) FROM sales WHERE order_date >= '2026-11-01' AND order_date < '2026-12-01' AND is_refund = 0 GROUP BY product_category ORDER BY 2 DESC"
    r = __agent.execute_and_reflect(spec.to_dict(), bad)
    rows = [{"品类": x.get("category"), "销售收入（元）": x.get("revenue")} for x in r["rows"]]
    ans = ("**故障注入与自我反思修正演示**\\n\\n人为注入两处字段拼写偏差后，智能体在 WASM 沙箱内自动修复：\\n\\n"
           + "\\n".join(f"- 第 {x['round']} 轮反思：{x['trigger']} → {x['action']}" for x in r['reflections'])
           + f"\\n\\n最终返回 {len(rows)} 行真实结果，全程只读、可追溯。")
    return json.dumps({
        "status": "ok" if r["ok"] else "boundary", "answer": ans, "trace": r["trace"], "reflections": r["reflections"],
        "sql": r["final_sql"] or "", "columns": ["品类", "销售收入（元）"], "rows": rows,
        "table_title": "反思修正后的真实查询结果（2026年11月各品类销售收入）",
        "chart": {"type": "bar", "title": "各品类销售收入（反思修正后）", "labels": [x["品类"] for x in rows], "series": [{"name": "销售收入（元）", "data": [x["销售收入（元）"] for x in rows]}]} if rows else {"type": "none"},
        "insights": ["修复结果同样强制走只读安全审计"], "suggestions": ["安全边界不因自动修复而放宽"],
        "caliber": {"metric_name": "销售收入", "formula": "SUM(revenue)", "unit": "元", "caliber": "剔除全额退款", "period": "2026年11月", "source_table": "sales", "source_cn": "销售订单明细表", "filters": ["is_refund=0"], "notes": ["故障注入演示：人为构造字段名笔误"]},
        "followups": [], "elapsed_ms": 12.0, "disclaimer": "AI 生成，仅供参考"
    }, ensure_ascii=False, default=str)
`);
    window.__pyodide = pyodide;
    pyodideReady = true;
    $("engineBadge").textContent = "● 在线智能体已就绪（WASM 内真跑 Python + SQLite）";
    $("engineBadge").className = "badge badge-ok";
  } catch (err) {
    console.error(err);
    $("engineBadge").textContent = "● 在线引擎初始化失败，请查看控制台";
    $("thinking").classList.remove("hidden");
    $("thinkingText").textContent = "在线引擎加载失败：" + err.message + "（可改用本地启动：py -3 src/retail_agent/server.py）";
  }
}

async function callChat(message) {
  const mode = $("modeSelect").value;
  if (backendMode === "server") {
    const r = await fetch("./api/chat", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ message, session_id: sessionId, mode }) });
    if (!r.ok) throw new Error("服务返回错误 " + r.status);
    return await r.json();
  }
  if (!pyodideReady) {
    // 轮询等待 WASM 引擎就绪（最多 90 秒）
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

function appendAgentMsg(r) {
  const id = "c_" + Math.random().toString(36).slice(2, 9);
  const [stCls, stTxt] = statusMeta(r.status);
  let html = `<div class="msg agent"><div class="avatar">睿</div><div class="bubble">`;
  html += `<div class="bubble-head"><span class="st-badge ${stCls}">${stTxt}</span><span class="latency">耗时 ${r.elapsed_ms || 0} ms · 模式 ${r.model_mode === "local" ? "本地确定性引擎" : "大模型协同"}</span></div>`;
  html += renderMd(r.answer);

  if (r.caliber && r.caliber.metric_name) {
    const c = r.caliber;
    html += `<div class="caliber-box"><div class="cb-title">📏 指标口径与数据依据卡</div><div class="caliber-grid">
      <div><b>指标：</b>${esc(c.metric_name)}（单位：${esc(c.unit || "-")}）</div>
      <div><b>来源表：</b>${esc(c.source_cn || "")} ${esc(c.source_table || "")}</div>
      <div class="caliber-full"><b>公式：</b><code>${esc(c.formula || "")}</code></div>
      <div class="caliber-full"><b>统计期间：</b>${esc(c.period || "-")}</div>
      <div class="caliber-full"><b>过滤条件：</b>${esc((c.filters || []).join("；") || "按所选维度汇总")}</div>
      <div class="caliber-full"><b>口径说明：</b>${esc(c.caliber || "")}</div>
    </div></div>`;
  }

  if (r.sql) {
    html += `<div class="sql-box"><div class="sql-head"><span>已执行只读 SQL（通过静态安全审计）</span><button onclick="copyText(\`${esc(r.sql).replace(/`/g, "")}\`)">复制 SQL</button></div><pre>${esc(r.sql)}</pre></div>`;
  }

  if (r.columns && r.columns.length && r.rows && r.rows.length) {
    html += `<div class="table-box"><div class="tb-head"><span>📋 ${esc(r.table_title || "查询结果明细")}（前 ${Math.min(r.rows.length, 50)} 行）</span><button onclick='exportCsv(${id})'>导出 CSV</button></div>`;
    html += `<div class="tbl-scroll"><table class="data-tbl"><thead><tr>${r.columns.map(c => `<th>${esc(c)}</th>`).join("")}</tr></thead><tbody>`;
    r.rows.slice(0, 50).forEach(row => {
      html += `<tr>${r.columns.map(c => {
        const v = row[c];
        const txt = typeof v === "number" ? (Number.isInteger(v) && Math.abs(v) >= 1000 ? v.toLocaleString("zh-CN") : (Math.abs(v) >= 10000 ? v.toLocaleString("zh-CN") : v)) : (v ?? "—");
        return `<td>${esc(txt)}</td>`;
      }).join("")}</tr>`;
    });
    html += `</tbody></table></div></div>`;
  }

  if (r.chart && r.chart.type && r.chart.type !== "none" && ((r.chart.labels && r.chart.labels.length) || (r.chart.points && r.chart.points.length))) {
    html += `<div class="chart-box" id="${id}_chartbox"><div class="chart-tabs"><span>📈 ${esc(r.chart.title || "数据可视化")}</span><div>`;
    if (r.chart.type !== "scatter") {
      html += `<button class="${r.chart.type === "bar" ? "active" : ""}" onclick="redrawChart('${id}', 'bar')">柱状图</button><button class="${r.chart.type === "line" ? "active" : ""}" onclick="redrawChart('${id}', 'line')">折线图</button><button onclick="redrawChart('${id}', 'pie')">饼图</button>`;
    }
    html += `</div></div><canvas id="${id}_cv"></canvas></div>`;
  }

  if (r.insights && r.insights.length) {
    html += `<div class="insight-box"><h5>💡 数据洞察</h5><ul>${r.insights.map(x => `<li>${inlineMd(x)}</li>`).join("")}</ul></div>`;
  }
  if (r.suggestions && r.suggestions.length) {
    html += `<div class="insight-box"><h5>🎯 决策建议（供参考）</h5><ul class="sug-list">${r.suggestions.map(x => `<li>${inlineMd(x)}</li>`).join("")}</ul></div>`;
  }

  if (r.reflections && r.reflections.length) {
    r.reflections.forEach(rf => {
      html += `<div class="refl-card"><b>🔄 第 ${rf.round} 轮反思修正</b>：${esc(rf.action)}<div style="margin-top:5px;color:#475569">触发：${esc(rf.trigger)}</div></div>`;
    });
  }

  if (r.trace && r.trace.length) {
    const openAttr = (r.status !== "ok" || (r.reflections && r.reflections.length)) ? "open" : "";
    html += `<details class="trace" ${openAttr}><summary>🔍 智能体执行轨迹（感知→RAG→规划→工具→只读执行→自检反思，共 ${r.trace.length} 步，点击展开/收起）</summary><div class="trace-body">`;
    r.trace.forEach(t => {
      html += `<div class="trace-step ${esc(t.status)}"><span class="trace-dot"></span><div><b>${esc(t.step)}</b><span class="td">${esc(t.detail)}</span></div></div>`;
    });
    html += `</div></details>`;
  }

  const chips = (r.followups && r.followups.length) ? r.followups : (r.status === "clarify" ? ["2026年11月", "上季度"] : []);
  if (chips.length) {
    html += `<div class="followups">` + chips.map(c => `<button class="chip ${r.status === "clarify" ? "clarify-chip" : ""}" data-fq="${esc(c)}">${esc(c)}</button>`).join("") + `</div>`;
  }

  html += `<div class="disclaimer-line"><span>${esc(r.disclaimer || "AI 生成，仅供参考")}</span><span>只读执行 · 日志已留痕</span></div>`;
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
  if (box) box.querySelectorAll(".chart-tabs button").forEach(b => b.classList.remove("active"));
  drawChartById(id, type);
};

function drawChartById(id, type) {
  const d = window["__data_" + id];
  const cv = $(id + "_cv");
  if (!d || !cv || !d.chart) return;
  const ch = d.chart;
  const dpr = window.devicePixelRatio || 1;
  const W = cv.clientWidth || 700, H = 250;
  cv.width = W * dpr; cv.height = H * dpr;
  const ctx = cv.getContext("2d");
  ctx.scale(dpr, dpr);
  ctx.clearRect(0, 0, W, H);
  ctx.font = "11px Microsoft YaHei, sans-serif";

  if (type === "scatter" || ch.type === "scatter") {
    const pts = ch.points || [];
    const groups = [...new Set(pts.map(p => p.group))];
    const colors = ["#1d4ed8", "#0d9488", "#f59e0b", "#8b5cf6", "#ef4444"];
    const maxX = Math.max(...pts.map(p => p.x), 1), maxY = Math.max(...pts.map(p => p.y), 1);
    const L = 48, R = W - 30, T = 20, B = H - 38;
    ctx.strokeStyle = "#e2e8f0";
    for (let i = 0; i <= 4; i++) {
      const y = B - (B - T) * i / 4;
      ctx.beginPath(); ctx.moveTo(L, y); ctx.lineTo(R, y); ctx.stroke();
      ctx.fillStyle = "#64748b"; ctx.textAlign = "right"; ctx.fillText(Math.round(maxY * i / 4), L - 6, y + 4);
    }
    pts.forEach(p => {
      const x = L + (R - L) * (p.x / maxX) * 0.98;
      const y = B - (B - T) * (p.y / maxY) * 0.92;
      ctx.fillStyle = colors[groups.indexOf(p.group) % colors.length] + "aa";
      ctx.beginPath(); ctx.arc(x, y, 3.5, 0, Math.PI * 2); ctx.fill();
    });
    groups.forEach((g, i) => {
      const lx = L + i * ((R - L) / Math.max(groups.length, 1));
      ctx.fillStyle = colors[i % colors.length];
      ctx.fillRect(lx, H - 16, 9, 9);
      ctx.fillStyle = "#334155"; ctx.textAlign = "left"; ctx.fillText(g, lx + 13, H - 8);
    });
    return;
  }

  const labels = ch.labels || [];
  const series = ch.series || [];
  if (!labels.length || !series.length) return;
  const palette = ["#1d4ed8", "#0d9488", "#f59e0b", "#8b5cf6"];

  if (type === "pie") {
    const data = series[0].data.map(v => Math.abs(Number(v) || 0));
    const sum = data.reduce((a, b) => a + b, 0) || 1;
    const cx = W * 0.32, cy = H / 2, rad = 88;
    let a0 = -Math.PI / 2;
    data.forEach((v, i) => {
      const a1 = a0 + Math.PI * 2 * (v / sum);
      ctx.beginPath(); ctx.moveTo(cx, cy); ctx.arc(cx, cy, rad, a0, a1); ctx.closePath();
      ctx.fillStyle = palette[i % palette.length]; ctx.fill();
      a0 = a1;
    });
    labels.slice(0, 8).forEach((lb, i) => {
      const y = 32 + i * 24;
      ctx.fillStyle = palette[i % palette.length]; ctx.fillRect(W * 0.6, y - 9, 11, 11);
      ctx.fillStyle = "#334155"; ctx.textAlign = "left";
      ctx.fillText(`${lb}（${(data[i] / sum * 100).toFixed(1)}%）`, W * 0.6 + 16, y);
    });
    return;
  }

  const L = 62, R = W - 24, T = 28, B = H - 46;
  const allVals = [];
  series.forEach(s => (s.data || []).forEach(v => { if (v !== null && v !== undefined) allVals.push(Number(v)); }));
  const minV = Math.min(0, ...allVals), maxV = Math.max(...allVals, 1);
  const span = (maxV - minV) || 1;
  const yPos = (v) => B - (B - T) * ((v - minV) / span);
  ctx.strokeStyle = "#e2e8f0"; ctx.fillStyle = "#64748b"; ctx.textAlign = "right";
  for (let i = 0; i <= 4; i++) {
    const val = minV + span * i / 4, y = yPos(val);
    ctx.beginPath(); ctx.moveTo(L, y); ctx.lineTo(R, y); ctx.stroke();
    const lbl = Math.max(Math.abs(minV), Math.abs(maxV)) >= 10000 ? (val / 10000).toFixed(2) + "万" : (Math.max(Math.abs(minV), Math.abs(maxV)) < 100 ? val.toFixed(1) : val.toFixed(0));
    ctx.fillText(lbl, L - 5, y + 4);
  }

  if (type === "line") {
    const step = (R - L) / Math.max(labels.length - 1, 1);
    series.slice(0, 4).forEach((s, si) => {
      ctx.strokeStyle = palette[si % 4]; ctx.lineWidth = 2.2; ctx.setLineDash(si >= 1 ? [5, 4] : []);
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
        ctx.fillStyle = palette[si % 4]; ctx.beginPath(); ctx.arc(L + i * step, yPos(Number(v)), 2.6, 0, Math.PI * 2); ctx.fill();
      });
    });
    ctx.fillStyle = "#64748b"; ctx.textAlign = "center"; ctx.font = "10px Microsoft YaHei";
    const skip = Math.ceil(labels.length / 12);
    labels.forEach((lb, i) => { if (i % skip === 0) ctx.fillText(String(lb).slice(0, 10), L + i * step, B + 16); });
  } else {
    const groupW = (R - L) / Math.max(labels.length, 1);
    const nSer = Math.min(series.length, 3);
    const barW = Math.min(32, (groupW * 0.72) / nSer);
    labels.forEach((lb, li) => {
      for (let si = 0; si < nSer; si++) {
        const v = Number(series[si].data[li] || 0);
        const y0 = yPos(Math.max(0, minV)), y1 = yPos(v);
        ctx.fillStyle = palette[si % 4];
        const top = Math.min(y0, y1), h = Math.max(1, Math.abs(y0 - y1));
        ctx.fillRect(L + li * groupW + (groupW - barW * nSer) / 2 + si * barW, top, barW - 1, h);
      }
      ctx.fillStyle = "#475569"; ctx.textAlign = "center"; ctx.font = "10px Microsoft YaHei";
      const short = String(lb).replace("2026年", "");
      ctx.fillText(short.length > 7 ? short.slice(0, 6) + "…" : short, L + li * groupW + groupW / 2, B + 15, Math.max(groupW - 2, 24));
    });
  }
  series.slice(0, 4).forEach((s, i) => {
    const lx = L + i * 150;
    ctx.fillStyle = palette[i]; ctx.fillRect(lx, 6, 10, 10);
    ctx.fillStyle = "#334155"; ctx.textAlign = "left"; ctx.font = "11px Microsoft YaHei"; ctx.fillText(String(s.name).slice(0, 14), lx + 14, 15);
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
  $("tab-rules").innerHTML = `<div style="margin-bottom:8px;font-weight:700;font-size:12.5px">系统硬性业务与安全规则</div>` + rules + `<div class="rule-item" style="border-left-color:#b91c1c">权限与隐私规则：仅允许 SELECT/WITH 查询四张白名单表；拒绝手机号、身份证、真实姓名等隐私请求；所有写操作一律拒答。</div>`;

  const mi = metaData.ml_info || {};
  $("modelStats").innerHTML = [
    `<b>意图分类模型</b>：TF-IDF + Softmax 回归（${mi.total_samples || 182} 条语料）`,
    `<b>验证集准确率</b>：${((mi.val_accuracy || 0.973) * 100).toFixed(1)}%（关键词基线 ${((mi.keyword_baseline_val_accuracy || 0.8919) * 100).toFixed(1)}%）`,
    `<b>聚类与预测</b>：K-means++（轮廓系数选 K）、季节线性回归 + MAD 异常检测`,
    `<b>数据覆盖</b>：订单 2025-01-01～2026-12-20；财务/库存至 2026-11`,
    `<b>安全模式</b>：mode=ro + PRAGMA query_only=ON`,
  ].map(s => `<div>${s}</div>`).join("");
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
