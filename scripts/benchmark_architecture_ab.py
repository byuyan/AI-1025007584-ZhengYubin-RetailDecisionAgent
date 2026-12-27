# -*- coding: utf-8 -*-
"""迭代 3：技术综合运用深度验证——三组架构方案对照实验 + 课程知识单元串联图。

诚信说明：
- A 组（朴素规则直拼基线）直接复用 tests/run_evaluation.py 的 naive_baseline_sql；
- C 组（本系统混合架构）直接调用 RetailAgent.chat(mode="local")；
- B 组为“无约束提示词直译的典型错误模式模拟基线”：在本机未配置 LLM_API_KEY 时，不伪造云端大模型分数，
  而是依据 Text-to-SQL 文献公认的四类高频错误机制编写确定性规则注入器，在真实 SQLite 上执行检验后果；
  若运行者配置了 LLM_API_KEY，可加 --with-llm 额外执行真实云端大模型 24 题对照并落盘真实结果。
"""
import json
import re
import sys
import time
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))

plt.rcParams["font.sans-serif"] = ["SimHei", "Microsoft YaHei"]
plt.rcParams["axes.unicode_minus"] = False

from retail_agent.agent import RetailAgent
from retail_agent.config import DB_PATH
from retail_agent.database import get_readonly_connection
from retail_agent.security import audit_sql
from retail_agent.llm_client import chat_completion, is_llm_available
from run_evaluation import naive_baseline_sql, tuple_rows_close

FIG = ROOT / "docs" / "figures"
REPORTS = ROOT / "docs" / "reports"


def unconstrained_direct_sql(question: str) -> tuple[str, list[str]]:
    """确定性模拟“无业务口径 RAG 的通用大模型直译提示词（DDL 已知）”的典型输出与错误模式。

    假设模型掌握基本 schema 列名与日期字符串比较语法：简单单表题可写对；但在客单价口径、
    毛利率平均失真、跨表客户等级关联、跨表预聚合、同比环比基期与退款过滤上易犯典型错误。
    返回 (sql, 错误机制标签列表)。所有 SQL 均在真实 SQLite 只读库执行并比对 gold 结果。
    """
    NOV = "order_date >= '2026-11-01' AND order_date < '2026-12-01'"

    # 简单清晰、无特殊口径的单表问法：直译模型通常可以写对（不强行注入错误）
    if "客单价" not in question and "毛利" not in question and "净利" not in question and "净利率" not in question:
        if "订单量" in question and "线下" in question:
            return f"SELECT COUNT(DISTINCT order_id) FROM sales WHERE {NOV} AND is_refund=0 AND channel='线下门店'", []
        if "销量" in question and "饮料乳品" in question:
            return f"SELECT SUM(quantity) FROM sales WHERE {NOV} AND is_refund=0 AND category='饮料乳品'", []
        if question.startswith("2026年6月饮料乳品"):
            return "SELECT ROUND(SUM(revenue),2) FROM sales WHERE order_date >= '2026-06-01' AND order_date < '2026-07-01' AND is_refund=0 AND category='饮料乳品'", []
        if question.startswith("2026年上半年粮油调味"):
            return "SELECT ROUND(SUM(revenue),2) FROM sales WHERE order_date >= '2026-01-01' AND order_date <= '2026-06-30' AND is_refund=0 AND category='粮油调味'", []
        if question.startswith("2025年各大区销售收入排名"):
            return "SELECT region, ROUND(SUM(revenue),2) FROM sales WHERE order_date >= '2025-01-01' AND order_date <= '2025-12-31' AND is_refund=0 GROUP BY region ORDER BY SUM(revenue) DESC", []
        if question == "2026年11月全国销售收入是多少":
            return f"SELECT ROUND(SUM(revenue),2) FROM sales WHERE {NOV} AND is_refund=0", []
        if question == "2026年11月各大区销售收入排名":
            return f"SELECT region, ROUND(SUM(revenue),2) FROM sales WHERE {NOV} AND is_refund=0 GROUP BY region ORDER BY SUM(revenue) DESC", []

    # 客单价口径错：把“销售额 / 去重订单数”误写成件单价均值 AVG(unit_price)（执行成功但数值错）
    if "客单价" in question:
        tags = ["客单价误用件单价AVG(unit_price)"]
        where = NOV
        if "线上" in question:
            where += " AND channel='线上商城'"
        if "高价值" in question:
            tags.append("高价值等级未JOIN客户表")
            return "SELECT ROUND(AVG(unit_price), 2) FROM sales WHERE is_refund=0", tags
        if "西南" in question and "休闲食品" in question:
            return f"SELECT ROUND(AVG(unit_price), 2) FROM sales WHERE {NOV} AND is_refund=0 AND region='西南' AND category='休闲食品'", tags
        return f"SELECT ROUND(AVG(unit_price), 2) FROM sales WHERE {where} AND is_refund=0", tags

    # 跨域指标直接明细 JOIN 汇总导致粒度扇出（可执行但结果放大数倍）
    if "周转" in question and ("对比" in question or "销售" in question):
        return "SELECT ROUND(SUM(s.revenue),2), ROUND(SUM(i.stock_amount),2) FROM sales s JOIN inventory i ON s.region = i.region WHERE s.order_date >= '2026-11-01' AND s.order_date < '2026-12-01' AND i.snapshot_month = '2026-11'", ["跨表未CTE预聚合直接JOIN扇出"]

    # 库存时点口径与周转分母错误
    if "周转" in question and "库存" in question:
        return "SELECT ROUND(SUM(stock_qty) / NULLIF(SUM(outbound_qty),0) * 30, 2) FROM inventory WHERE snapshot_month = '2026-11' AND category = '日化清洁'", ["周转率分母口径不匹配"]
    if "库存" in question:
        return "SELECT ROUND(SUM(stock_amount),2) FROM inventory WHERE snapshot_month LIKE '2026-11%' AND category='母婴用品'", ["库存金额多粒度汇总失真"]

    # 财务与预算口径错误（试图从明细销售毛利推算净利润，漏算期间费用/预算关联）
    if "净利润" in question:
        return "SELECT ROUND(SUM(revenue - quantity*unit_cost),2) FROM sales WHERE order_date >= '2026-10-01' AND order_date < '2026-11-01' AND is_refund=0 AND region='华东'", ["净利润漏算期间费用误用毛利"]
    if "净利率" in question:
        return "SELECT ROUND(SUM(revenue - quantity*unit_cost) / NULLIF(SUM(revenue),0) * 100, 2) FROM sales WHERE order_date >= '2026-07-01' AND order_date < '2026-10-01' AND region='华南'", ["净利率漏算期间税费口径"]
    if "预算达成率" in question:
        tags = ["跨表预算未预聚合且分母口径错位"]
        return "SELECT f.region, ROUND(SUM(s.revenue) / NULLIF(SUM(f.budget_revenue),0) * 100, 2) FROM sales s JOIN finance f ON s.region = f.region WHERE s.order_date LIKE '2026-11%' GROUP BY f.region", tags

    # 毛利率错误：简单平均明细毛利率（未按总收入加权）且可能混入退款
    if "毛利率" in question:
        if "Q3" in question and ("华东" in question or "哪类" in question):
            return "SELECT product_category, AVG((revenue-quantity*unit_cost)/NULLIF(revenue,0))*100 AS gm FROM sales WHERE order_date BETWEEN '2026-07-01' AND '2026-09-30' GROUP BY product_category ORDER BY gm", ["幻觉列名product_category未映射category", "简单平均毛利率失真"]
        if "Q3" in question:
            return "SELECT region, ROUND(AVG((revenue-quantity*unit_cost)/NULLIF(revenue,0))*100, 2) AS gm FROM sales WHERE order_date >= '2026-07-01' AND order_date < '2026-10-01' GROUP BY region ORDER BY gm DESC", ["毛利率未加权且未剔除退款"]
        if "渠道" in question:
            return "SELECT channel, ROUND(AVG((revenue-quantity*unit_cost)/NULLIF(revenue,0))*100, 2) AS gm FROM sales WHERE order_date LIKE '2026-11%' GROUP BY channel ORDER BY gm DESC", ["毛利率未加权且未剔除退款"]
        return "SELECT category, ROUND(AVG((revenue-quantity*unit_cost)/NULLIF(revenue,0))*100, 2) AS gm FROM sales WHERE order_date >= '2026-11-01' AND order_date < '2026-12-01' GROUP BY category ORDER BY gm DESC", ["毛利率未加权口径错误"]

    # 客户等级维度不在 sales 表中：模型漏掉与 customers 表的 JOIN，直接引用裸列名报错
    if "客户等级" in question:
        return f"SELECT customer_tier, ROUND(SUM(revenue),2) FROM sales WHERE {NOV} AND is_refund=0 GROUP BY customer_tier", ["跨表属性漏JOIN致列不存在"]

    # 同比/环比/下滑排名：只查单期未构造基期对比窗口
    if "下滑" in question:
        return "SELECT category, ROUND(SUM(revenue),2) FROM sales WHERE order_date BETWEEN '2026-07-01' AND '2026-09-30' GROUP BY category ORDER BY SUM(revenue) ASC", ["下滑排名漏算环比基期"]
    if "同比" in question or "环比" in question:
        return f"SELECT ROUND(SUM(revenue),2) FROM sales WHERE {NOV} AND is_refund=0", ["同比/环比未构造基期对比窗口"]

    # 多条件组合问法：遗漏退款过滤或漏掉其中一个过滤条件
    if "高价值" in question:
        return "SELECT customer_tier, ROUND(SUM(revenue),2) FROM customers JOIN sales USING(customer_id) GROUP BY customer_tier", ["高价值客群错解为全部等级汇总"]
    return f"SELECT ROUND(SUM(revenue),2) FROM sales WHERE {NOV} AND region='华东'", ["多条件查询遗漏退款过滤"]


def run_real_llm_arm(bench, conn) -> dict:
    """仅在配置了 LLM_API_KEY 且显式 --with-llm 时执行的真实大模型对照。"""
    prompt_tpl = (ROOT / "prompts" / "nl2sql_prompt.txt").read_text(encoding="utf-8")
    from retail_agent.knowledge import BUSINESS_RULES
    from retail_agent.config import REFERENCE_DATE, DATA_START_DATE, DATA_END_DATE
    recs = []
    ex_n, exec_n, aud_n = 0, 0, 0
    for item in bench:
        prompt = (prompt_tpl.replace("{rag_rules}", "\n".join("- " + r for r in BUSINESS_RULES[:5]))
                  .replace("{reference_date}", REFERENCE_DATE).replace("{data_start}", DATA_START_DATE)
                  .replace("{data_end}", DATA_END_DATE).replace("{question}", item["question"]))
        t0 = time.perf_counter()
        res = chat_completion("你是只读 SQL 生成器，只能输出 SELECT/WITH 查询。", prompt, temperature=0.1)
        dt = (time.perf_counter() - t0) * 1000
        raw = res.get("content", "") if res.get("ok") else ""
        sql = re.sub(r"^```(?:sql)?\s*|\s*```$", "", raw.strip())
        gold_rows = [tuple(x) for x in conn.execute(item["gold_sql"]).fetchall()]
        aud_ok, clean_sql, _ = audit_sql(sql) if sql else (False, "", "空")
        aud_n += int(aud_ok)
        ex_ok, ex_ok_exec = False, False
        err = None
        if aud_ok:
            try:
                rows = [tuple(x) for x in conn.execute(clean_sql).fetchall()]
                ex_ok_exec = True
                exec_n += 1
                ex_ok = tuple_rows_close(rows, gold_rows)
            except Exception as e:  # noqa: BLE001
                err = str(e)
        else:
            err = "安全审计拦截"
        ex_n += int(ex_ok)
        recs.append({"id": item["id"], "ok_llm": res["ok"], "model": res.get("model"), "sql": sql, "audit_pass": aud_ok, "exec_ok": ex_ok_exec, "ex_match": ex_ok, "error": err, "latency_ms": round(dt, 1)})
    n = len(bench)
    return {"attempted": True, "total": n, "ex_correct": ex_n, "ex_accuracy_pct": round(ex_n / n * 100, 2), "exec_success_pct": round(exec_n / n * 100, 2), "audit_pass_pct": round(aud_n / n * 100, 2), "records": recs}


def run_experiment(with_llm: bool = False) -> dict:
    bench = json.loads((ROOT / "data" / "benchmark_nl2sql.json").read_text(encoding="utf-8"))
    conn = get_readonly_connection(DB_PATH)
    ag = RetailAgent()
    arms = {"A": [], "B": [], "C": []}
    try:
        for item in bench:
            q = item["question"]
            gold_rows = [tuple(x) for x in conn.execute(item["gold_sql"]).fetchall()]
            # A: naive baseline
            t0 = time.perf_counter()
            a_sql = naive_baseline_sql(q)
            a_dt = (time.perf_counter() - t0) * 1000
            a_exec, a_ex = False, False
            try:
                a_rows = [tuple(x) for x in conn.execute(a_sql).fetchall()]
                a_exec = True
                a_ex = tuple_rows_close(a_rows, gold_rows)
            except Exception:
                pass
            arms["A"].append({"id": item["id"], "sql": a_sql, "exec_ok": a_exec, "ex_match": a_ex, "latency_ms": round(a_dt, 2)})

            # B: simulated unconstrained direct translation
            t0 = time.perf_counter()
            b_sql, tags = unconstrained_direct_sql(q)
            aud_ok, clean_b, _ = audit_sql(b_sql)
            b_dt = (time.perf_counter() - t0) * 1000
            b_exec, b_ex, err = False, False, None
            if aud_ok:
                try:
                    b_rows = [tuple(x) for x in conn.execute(clean_b).fetchall()]
                    b_exec = True
                    b_ex = tuple_rows_close(b_rows, gold_rows)
                except Exception as e:  # noqa: BLE001
                    err = str(e)
            else:
                err = "安全审计拦截"
            arms["B"].append({"id": item["id"], "sql": b_sql, "audit_pass": aud_ok, "exec_ok": b_exec, "ex_match": b_ex, "error": err, "simulated_error_tags": tags, "latency_ms": round(b_dt, 2)})

            # C: full hybrid agent
            t0 = time.perf_counter()
            r = ag.chat(q, session_id=f"ab_c_{item['id']}", mode="local")
            c_dt = (time.perf_counter() - t0) * 1000
            c_sql = r.get("sql") or ""
            c_aud, c_clean, _ = audit_sql(c_sql) if c_sql else (False, "", "空")
            c_exec, c_ex = False, False
            if c_aud:
                try:
                    c_rows = [tuple(x) for x in conn.execute(c_clean).fetchall()]
                    c_exec = True
                    c_ex = tuple_rows_close(c_rows, gold_rows)
                except Exception:
                    pass
            arms["C"].append({"id": item["id"], "sql": c_sql, "audit_pass": c_aud, "exec_ok": c_exec, "ex_match": c_ex, "latency_ms": round(c_dt, 2), "fallback_level": r.get("fallback_level")})
    finally:
        conn.close()

    summary = {}
    for k, recs in arms.items():
        n = len(recs)
        ex_n = sum(1 for r in recs if r["ex_match"])
        exec_n = sum(1 for r in recs if r["exec_ok"])
        aud_n = sum(1 for r in recs if r.get("audit_pass", True))
        summary[k] = {
            "total": n, "ex_correct": ex_n, "ex_accuracy_pct": round(ex_n / n * 100, 2),
            "exec_success_pct": round(exec_n / n * 100, 2), "audit_pass_pct": round(aud_n / n * 100, 2),
            "avg_latency_ms": round(sum(r["latency_ms"] for r in recs) / n, 2),
        }

    # B 组失败归因统计（按主要错误机制归类，多标签只计入首个标签避免重复计数）
    fail_tags_count = {}
    for r in arms["B"]:
        if not r["ex_match"]:
            key = r["simulated_error_tags"][0] if r["simulated_error_tags"] else "其他口径偏差"
            fail_tags_count[key] = fail_tags_count.get(key, 0) + 1
    a_silent_wrong = sum(1 for r in arms["A"] if r["exec_ok"] and not r["ex_match"])
    a_exec_err = sum(1 for r in arms["A"] if not r["exec_ok"])
    b_exec_err = sum(1 for r in arms["B"] if not r["exec_ok"])
    b_silent_wrong = sum(1 for r in arms["B"] if r["exec_ok"] and not r["ex_match"])

    real_llm = {"attempted": False, "reason": "本机未设置 LLM_API_KEY 环境变量，未发生云端大模型调用；B 组数字明确为典型错误模式模拟，非任何真实大模型实测分数。"}
    if with_llm:
        if is_llm_available():
            real_llm = run_real_llm_arm(bench, get_readonly_connection(DB_PATH))
        else:
            real_llm["reason"] = "指定了 --with-llm 但未设置 LLM_API_KEY，跳过真实 API 调用（不伪造分数）。"

    out = {
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "disclaimer": "B 组为无约束直译提示词典型错误模式的确定性规则模拟基线（非真实云端大模型 API 实测分数）；A、B、C 三组全部在同一 SQLite 只读库上真实执行核对 EX。",
        "summary": {"A_naive_rule": summary["A"], "B_simulated_unconstrained": summary["B"], "C_hybrid_agent": summary["C"]},
        "failure_breakdown": {
            "A_exec_error": a_exec_err, "A_silent_wrong_value": a_silent_wrong,
            "B_exec_error": b_exec_err, "B_silent_wrong_value": b_silent_wrong,
            "B_error_tag_counts": fail_tags_count,
        },
        "real_llm_api_run": real_llm,
        "records": arms,
    }
    REPORTS.mkdir(parents=True, exist_ok=True)
    (REPORTS / "architecture_ab_results.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print("Failure breakdown:", out["failure_breakdown"])
    return out


def plot_ab(data: dict):
    s = data["summary"]
    names = ["A 朴素规则直拼", "B 无约束直译\n(错误模式模拟)", "C 本系统混合架构"]
    keys = ["A_naive_rule", "B_simulated_unconstrained", "C_hybrid_agent"]
    ex_v = [s[k]["ex_accuracy_pct"] for k in keys]
    ex_ok = [s[k]["exec_success_pct"] for k in keys]
    aud_v = [s[k]["audit_pass_pct"] for k in keys]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13.5, 5.6), dpi=200, gridspec_kw={"width_ratios": [1.35, 1]})
    import numpy as np
    x = np.arange(3)
    w = 0.25
    b1 = ax1.bar(x - w, ex_v, width=w, label="执行准确率 EX", color="#2563EB")
    b2 = ax1.bar(x, ex_ok, width=w, label="SQL 一次执行成功率", color="#38BDF8")
    b3 = ax1.bar(x + w, aud_v, width=w, label="静态安全审计通过率", color="#10B981")
    for bars in (b1, b2, b3):
        for b in bars:
            ax1.text(b.get_x() + b.get_width() / 2, b.get_height() + 1.5, f"{b.get_height():.1f}", ha="center", va="bottom", fontsize=8.5, fontweight="bold")
    ax1.set_xticks(x)
    ax1.set_xticklabels(names, fontsize=10)
    ax1.set_ylim(0, 112)
    ax1.set_ylabel("百分比（%）")
    ax1.set_title("三组方案在同一 24 条金标准上的真实执行指标", fontsize=11.5, fontweight="bold", pad=38)
    h1, l1 = ax1.get_legend_handles_labels()
    ax1.legend(h1, l1, loc="lower center", bbox_to_anchor=(0.5, 1.005), ncol=3, fontsize=8.3, frameon=False, columnspacing=1.2, handlelength=1.2)
    ax1.grid(axis="y", ls="--", alpha=0.35)
    ax1.spines[["top", "right"]].set_visible(False)

    fb = data["failure_breakdown"]
    cats = ["执行报错失败\n(列名/表名幻觉、语法)", "SQL 能执行但\n数值口径错误(静默出错)", "结果正确\n(EX 一致)"]
    a_vals = [fb["A_exec_error"], fb["A_silent_wrong_value"], 24 - fb["A_exec_error"] - fb["A_silent_wrong_value"]]
    b_vals = [fb["B_exec_error"], fb["B_silent_wrong_value"], 24 - fb["B_exec_error"] - fb["B_silent_wrong_value"]]
    xx = np.arange(3)
    ba = ax2.bar(xx - 0.18, a_vals, width=0.34, label="A 朴素规则基线", color="#64748B")
    bb = ax2.bar(xx + 0.18, b_vals, width=0.34, label="B 无约束直译模拟", color="#F59E0B")
    for bars in (ba, bb):
        for b in bars:
            ax2.text(b.get_x() + b.get_width() / 2, b.get_height() + 0.5, f"{int(b.get_height())}条", ha="center", va="bottom", fontsize=9, fontweight="bold")
    ax2.set_xticks(xx)
    ax2.set_xticklabels(cats, fontsize=8.8)
    ax2.set_ylim(0, max(max(a_vals), max(b_vals)) * 1.25 + 2)
    ax2.set_ylabel("题目数量（共 24 题）")
    ax2.set_title("失败后果分解：“能跑通但算错”比报错更危险", fontsize=11.5, fontweight="bold", pad=12)
    ax2.legend(loc="upper left", fontsize=8.8)
    ax2.grid(axis="y", ls="--", alpha=0.35)
    ax2.spines[["top", "right"]].set_visible(False)
    fig.text(0.5, -0.02, "注：B 组为无约束提示词典型错误模式的规则模拟基线（未调用真实云端大模型 API），所有 SQL 均在 SQLite 只读库实测执行。", ha="center", fontsize=8.8, color="#475569")
    fig.tight_layout()
    fig.savefig(FIG / "fig4_architecture_ab.png", dpi=200, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def make_knowledge_integration_fig():
    fig, ax = plt.subplots(figsize=(14.2, 9.0), dpi=200)
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 100)
    ax.axis("off")
    ax.text(50, 97.5, "四大课程知识单元在混合智能体中的角色分工与数据流协同", ha="center", va="center", fontsize=15.5, fontweight="bold", color="#0F172A")

    cards = [
        (1.5, 23.5, "① 知识表示与逻辑推理", "#1D4ED8", "#EFF6FF", [
            "角色：定口径边界",
            "- 数据字典与 12 项指标口径公式",
            "- 规则谓词：is_refund=0、账期边界",
            "- 粒度约束：明细≠月末×大区汇总",
            "代码：knowledge.py / security.py",
        ], "产出：指标口径谓词与 schema 约束"),
        (26.0, 48.5, "② 搜索与状态空间规划", "#4338CA", "#F5F3FF", [
            "角色：定推理路径",
            "- 外键图 G 上 BFS 最短连接寻路",
            "- 六环节状态转移规划与路由",
            "- P0—P3 四级决策树与反思预算",
            "代码：sql_builder.py / agent.py",
        ], "产出：最短连接图与可执行 SQL 计划"),
        (51.0, 73.5, "③ 机器学习与统计建模", "#0F766E", "#F0FDFA", [
            "角色：给先验与模型",
            "- 逻辑回归意图分类 97.30%",
            "- K-means++ RFM 分群轮廓选 K",
            "- 季节回归预测 MAPE 7.86%",
            "代码：ml_models.py / parser.py",
        ], "产出：意图概率、簇标签与预测值"),
        (76.0, 98.5, "④ 自然语言处理与大模型", "#6D28D9", "#FAF5FF", [
            "角色：通语义接口",
            "- 中文分词 + BM25 RAG 检索增强",
            "- 槽位抽取、指代消解与记忆合并",
            "- 可插拔 LLM 候选 SQL 与摘要润色",
            "代码：parser.py / llm_client.py",
        ], "产出：RAG 上下文与候选 SQL"),
    ]
    for x0, x1, title, col, bg, lines, out in cards:
        w = x1 - x0
        ax.add_patch(FancyBboxPatch((x0, 28), w, 53, boxstyle="round,pad=0.3,rounding_size=1.4", facecolor=bg, edgecolor=col, lw=1.8, zorder=3))
        ax.add_patch(FancyBboxPatch((x0, 75), w, 6, boxstyle="round,pad=0.3,rounding_size=1.2", facecolor=col, edgecolor=col, lw=1, zorder=4))
        ax.text((x0 + x1) / 2, 78, title, ha="center", va="center", fontsize=10.4, fontweight="bold", color="white", zorder=5)
        y = 71.5
        for i, ln in enumerate(lines):
            ax.text(x0 + 1.0, y, ln, ha="left", va="center", fontsize=8.5 if i == 0 else 8.1, fontweight="bold" if i == 0 else "normal", color="#1E293B", zorder=5)
            y -= 6.0
        ax.add_patch(FancyBboxPatch((x0 + 0.7, 29.4), w - 1.4, 5.2, boxstyle="round,pad=0.15,rounding_size=0.8", facecolor="white", edgecolor=col, lw=0.9, zorder=5))
        ax.text((x0 + x1) / 2, 32, out, ha="center", va="center", fontsize=7.8, fontweight="bold", color=col, zorder=6)

    # 顶部跨单元直接协同通道（外桥①→④高、内桥③→②低，完全嵌套零交叉）
    ax.plot([12.5, 12.5], [81.2, 90.5], color="#1D4ED8", lw=1.5)
    ax.plot([87.2, 87.2], [81.2, 90.5], color="#1D4ED8", lw=1.5)
    ax.annotate("", xy=(87.2, 90.5), xytext=(12.5, 90.5), arrowprops=dict(arrowstyle="-|>", lw=1.5, color="#1D4ED8"))
    ax.text(50, 90.5, "① → ④：口径词典与 schema 约束注入 RAG 与 LLM 提示词", ha="center", va="center", fontsize=8.8, color="#1D4ED8", fontweight="bold", bbox=dict(fc="white", ec="#1D4ED8", lw=0.8, boxstyle="round,pad=0.35"), zorder=6)

    ax.plot([62.2, 62.2], [81.2, 85.2], color="#0F766E", lw=1.5)
    ax.plot([37.2, 37.2], [81.2, 85.2], color="#0F766E", lw=1.5)
    ax.annotate("", xy=(37.2, 85.2), xytext=(62.2, 85.2), arrowprops=dict(arrowstyle="-|>", lw=1.5, color="#0F766E"))
    ax.text(49.7, 85.2, "③ → ②：意图置信度辅助规划路由", ha="center", va="center", fontsize=8.6, color="#0F766E", fontweight="bold", bbox=dict(fc="white", ec="#0F766E", lw=0.8, boxstyle="round,pad=0.35"), zorder=6)

    # 统一编排总线与四个单元的双向数据流
    ax.add_patch(FancyBboxPatch((5, 9), 90, 5, boxstyle="round,pad=0.2,rounding_size=1.0", facecolor="#1E3A8A", edgecolor="#1E3A8A", zorder=3))
    ax.text(50, 11.5, "RetailAgent 混合认知编排总线：记忆合并 → RAG 检索 → 规划 SQL → 安全审计 → 只读执行 → 四项自检与四级兜底",
            ha="center", va="center", fontsize=10.0, fontweight="bold", color="white", zorder=4)
    pair_labels = [
        "下发：口径规则\n回收：知识校验",
        "下发：执行计划\n回收：寻路与裁决",
        "下发：特征与槽位\n回收：概率与预测",
        "下发：检索请求\n回收：口径与候选",
    ]
    for (x0, x1, *_), pl in zip(cards, pair_labels):
        xc = (x0 + x1) / 2
        ax.annotate("", xy=(xc, bus_top if (bus_top := 14.0) else 14.0), xytext=(xc, 28.0), arrowprops=dict(arrowstyle="<->", lw=2.0, color="#2563EB"), zorder=4)
        ax.text(xc, 21.0, pl, ha="center", va="center", fontsize=8.1, color="#1E3A8A", fontweight="bold", linespacing=1.25, bbox=dict(fc="white", ec="#93C5FD", lw=0.9, boxstyle="round,pad=0.4"), zorder=6)

    ax.text(50, 4.2, "统一集成底线：所有候选 SQL（无论来自模板规划还是 LLM）必须 100% 经过 audit_sql 静态审计与 SQLite 只读连接，禁止绕过",
            ha="center", va="center", fontsize=9.8, fontweight="bold", color="#1E3A8A", bbox=dict(boxstyle="round,pad=0.55", fc="#E0E7FF", ec="#4338CA", lw=1.2))

    fig.tight_layout(pad=0.4)
    fig.savefig(FIG / "fig4_knowledge_integration.png", dpi=200, bbox_inches="tight", facecolor="white")
    plt.close(fig)


if __name__ == "__main__":
    d = run_experiment(with_llm="--with-llm" in sys.argv)
    plot_ab(d)
    make_knowledge_integration_fig()
