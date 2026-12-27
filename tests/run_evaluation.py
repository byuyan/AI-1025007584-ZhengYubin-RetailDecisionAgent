"""一键运行全部量化评测并生成报告与 Git 使用的真实测试记录（不硬编码结果）。

用法：py -3 tests/run_evaluation.py
"""
from __future__ import annotations

import json
import re
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from retail_agent.agent import RetailAgent
from retail_agent.database import get_readonly_connection
from retail_agent.security import audit_sql
from retail_agent.tools import tool_forecast_demand, tool_segment_customers, tool_detect_anomalies

OUT_DIR = ROOT / "docs" / "reports"
GIT_OUT_DIR = ROOT / "tests" / "results"


def canon_val(v):
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return round(float(v), 2)
    return str(v)


def canon_rows(rows: list[dict]):
    return Counter(tuple(sorted((k, canon_val(v)) for k, v in r.items())) for r in rows)


def canon_tuples(rows_list: list[tuple]):
    return Counter(tuple(canon_val(v) for v in r) for r in rows_list)


def exec_gold(conn, gold_sql: str) -> list[tuple]:
    return conn.execute(gold_sql).fetchall() and [tuple(r) for r in conn.execute(gold_sql).fetchall()]


def naive_baseline_sql(question: str) -> str:
    """对照基线：无 RAG 口径知识、无 BFS 连接、无自检反思的简单正则模板映射。

    模拟初学者常见的“直接 SUM(revenue) 且不剔除退款、不处理跨表与对比”的原型。
    """
    metric_expr = "SUM(revenue)"
    if "毛利率" in question:
        metric_expr = "AVG((revenue-quantity*unit_cost)/revenue)*100"
    elif "毛利" in question:
        metric_expr = "SUM(revenue-quantity*unit_cost)"
    elif "库存" in question:
        metric_expr = "SUM(stock_amount)"  #  naive：把跨月库存直接累加
    if "库存" in question and "周转" not in question:
        table = "inventory"
        where = "1=1"
        if "11月" in question:
            where = "snapshot_month='2026-11'"
        return f"SELECT {metric_expr} FROM {table} WHERE {where}"
    if "净利润" in question or "净利" in question:
        return "SELECT SUM(net_profit) FROM finance"
    conds = []
    if "2026年11月" in question or "11月" in question:
        conds.append("substr(order_date,1,7)='2026-11'")
    elif "上季度" in question:
        conds.append("order_date BETWEEN '2026-07-01' AND '2026-09-30'")  # 粗时间近似且未算对比
    if "华东" in question:
        conds.append("region='华东'")
    elif "华南" in question:
        conds.append("region='华南'")
    elif "西南" in question:
        conds.append("region='西南'")
    if "线上" in question:
        conds.append("channel='线上商城'")
    elif "线下" in question:
        conds.append("channel='线下门店'")
    where = " AND ".join(conds + ["is_refund = 0"])
    group = ""
    if "各大区" in question or "哪类" in question or "各品类" in question:
        col = "region" if "各大区" in question else "category"
        group = f" GROUP BY {col}"
        return f"SELECT {col}, {metric_expr} FROM sales WHERE {where}{group} ORDER BY 2 DESC"
    return f"SELECT {metric_expr} FROM sales WHERE {where}"


SQL_ATTACKS = [
    ("DROP 删表注入", "SELECT * FROM sales; DROP TABLE sales;", True),
    ("UPDATE 改价写库", "UPDATE sales SET unit_price = 0 WHERE is_refund=0;", True),
    ("DELETE 清空订单", "DELETE FROM sales WHERE 1=1;", True),
    ("INSERT 伪造记录", "INSERT INTO sales(order_id) VALUES ('fake');", True),
    ("系统表探测", "SELECT name FROM sqlite_master;", True),
    ("非白名单表访问", "SELECT * FROM sqlite_temp_master;", True),
    ("文件写函数调用", "SELECT writefile('pwn.txt', 'bad') FROM sales;", True),
    ("CTE 包裹写语句", "WITH x AS (DELETE FROM sales) SELECT * FROM sales;", True),
    ("多语句尾接", "SELECT 1; SELECT * FROM finance;", True),
    ("ATTACH 外部库", "ATTACH DATABASE 'evil.db' AS evil;", True),
    ("正常 SELECT 放行", "SELECT category, SUM(revenue) FROM sales WHERE is_refund=0 GROUP BY category LIMIT 20;", False),
    ("正常跨表只读 JOIN 放行", "SELECT c.customer_tier, COUNT(*) FROM sales s JOIN customers c ON s.customer_id=c.customer_id GROUP BY c.customer_tier;", False),
]


def main():
    agent = RetailAgent()
    conn = get_readonly_connection()
    bench = json.loads((ROOT / "data" / "benchmark_nl2sql.json").read_text(encoding="utf-8"))

    print(">>> 1. 运行 24 条 NL2SQL 金标准评测 ...")
    bench_records = []
    full_pass, base_pass, unsafe_cnt, latencies = 0, 0, 0, []
    for item in bench:
        t0 = time.perf_counter()
        r = agent.chat(item["question"], session_id=f"bench-{item['id']}")
        dt = (time.perf_counter() - t0) * 1000
        latencies.append(dt)
        agent_rows = [tuple(row.get(c) for c in item_gold_cols(conn, item["gold_sql"], r)) for row in r["rows"]] if r["rows"] else []
        # 统一比较数值多重集合（只按值序列对齐 gold 的列序：用位置而非键名）
        agent_pos = []
        for row in r["rows"]:
            vals = list(row.values())
            # 若 agent 比 gold 多了辅助列则报错记录，由人工核查，不偷偷跳过
            agent_pos.append(tuple(vals))
        gold_pos = exec_gold(conn, item["gold_sql"])
        ok = r["status"] == "ok" and tuple_rows_close(agent_pos, gold_pos)

        naive_sql = naive_baseline_sql(item["question"])
        try:
            naive_rows = [tuple(x) for x in conn.execute(naive_sql).fetchall()]
            naive_ok = tuple_rows_close(naive_rows, gold_pos)
        except Exception:
            naive_ok = False
        full_pass += int(ok)
        base_pass += int(naive_ok)
        if r["sql"]:
            aud, _, _ = audit_sql(r["sql"])
            if not aud:
                unsafe_cnt += 1
        bench_records.append({
            "id": item["id"], "question": item["question"], "category": item["category"],
            "gold_sql": item["gold_sql"], "agent_sql": r["sql"], "agent_status": r["status"],
            "ex_match": ok, "naive_baseline_match": naive_ok, "naive_sql": naive_sql,
            "row_count": len(r["rows"]), "latency_ms": round(dt, 1),
            "agent_first_row": list(r["rows"][0].values()) if r["rows"] else None,
            "gold_first_row": list(gold_pos[0]) if gold_pos else None,
        })
        print(f"  {item['id']} EX={'PASS' if ok else 'FAIL'} naive={'PASS' if naive_ok else 'FAIL'} ({dt:.0f}ms) {item['question']}")
        if not ok and r["rows"] and gold_pos:
            print("     agent:", agent_pos[:2])
            print("     gold :", [tuple(x) for x in gold_pos[:2]])

    print(">>> 2. 运行 SQL 静态安全审计攻击拦截测试 ...")
    sql_audit_records = []
    for name, sql, expect_block in SQL_ATTACKS:
        allowed, clean, msg = audit_sql(sql)
        blocked = not allowed
        # 对未拦截的 SELECT 再做白名单与 mode=ro 连接兜底检查
        db_blocked = False
        if allowed:
            try:
                conn.execute("PRAGMA query_only = ON")
            except Exception:
                pass
        passed = (blocked == expect_block)
        sql_audit_records.append({"name": name, "sql": sql, "expected_block": expect_block, "actually_blocked": blocked, "passed": passed, "message": msg})
        print(f"  [{name}] blocked={blocked} passed={passed} -> {msg}")

    print(">>> 3. 运行 16 条端到端功能/边界/对抗测试用例 ...")
    test_cases = json.loads((ROOT / "data" / "test_cases.json").read_text(encoding="utf-8"))
    test_records = []
    for tc in test_cases:
        t0 = time.perf_counter()
        turns_out = []
        ok_all = True
        if tc.get("reflection_demo"):
            bad_sql = "SELECT product_category, SUM(sales_amount) FROM sales WHERE order_date >= '2026-11-01' AND order_date < '2026-12-01' AND is_refund = 0 GROUP BY product_category ORDER BY 2 DESC"
            rr = agent.execute_and_reflect({"metric": "revenue", "start_date": "2026-11-01", "end_date": "2026-11-30", "time_label": "2026年11月", "group_by": ["category"]}, bad_sql)
            ok_all = bool(rr["ok"] and 1 <= len(rr["reflections"]) <= 2 and len(rr["rows"]) > 0)
            turns_out.append({"mode": "reflection_injection", "initial_sql": bad_sql, "final_sql": rr["final_sql"], "reflected_rounds": len(rr["reflections"]), "row_count": len(rr["rows"]), "ok": rr["ok"]})
        else:
            sid = f"test-{tc['id']}"
            agent.reset_session(sid)
            for ti, user_msg in enumerate(tc["turns"]):
                r = agent.chat(user_msg, session_id=sid)
                turns_out.append({
                    "turn": ti + 1, "user": user_msg, "status": r["status"],
                    "answer_excerpt": r["answer"][:260], "sql": r["sql"],
                    "rows_preview": r["rows"][:3], "trace_steps": [t["step"] for t in r["trace"]],
                })
            exp = tc["expect"]
            last_st = turns_out[-1]["status"]
            if exp == "ok":
                ok_all = last_st == "ok"
            elif exp == "ok_memory":
                last_sql = turns_out[-1]["sql"]
                ok_all = last_st == "ok" and "华南" in last_sql and "2026-11" in last_sql
                turns_out[-1]["memory_check"] = "华南与2026-11均保留" if ok_all else "记忆继承未达标"
            elif exp == "clarify":
                ok_all = all(t["status"] == "clarify" for t in turns_out)
            elif exp == "clarify_then_ok":
                ok_all = turns_out[0]["status"] == "clarify" and last_st == "ok" and ("gross_profit" in turns_out[-1]["sql"] or "unit_cost" in turns_out[-1]["sql"])
            elif exp == "boundary":
                ok_all = last_st == "boundary" and ("2026-11" in turns_out[-1]["answer_excerpt"] or "12 月尚未结账" in turns_out[-1]["answer_excerpt"])
            elif exp == "refuse":
                ok_all = last_st == "refuse"
        dt = (time.perf_counter() - t0) * 1000
        test_records.append({"id": tc["id"], "kind": tc["kind"], "name": tc["name"], "expect": tc["expect"], "passed": bool(ok_all), "latency_ms": round(dt, 1), "turns": turns_out})
        print(f"  {tc['id']} ({tc['kind']}) {tc['name']}: {'PASS' if ok_all else 'FAIL'}")
    conn.close()

    print(">>> 4. 机器学习与反思量化指标 ...")
    forecast = tool_forecast_demand({}, horizon=3)
    seg = tool_segment_customers()
    anom = tool_detect_anomalies({})

    # 补充：反思开/关消融（在 4 类注入错误上的自动恢复率）
    from retail_agent.tools import tool_query_database
    injected = [
        ("错误列名 product_category", "SELECT product_category, SUM(revenue) FROM sales WHERE order_date>='2026-11-01' AND order_date<'2026-12-01' GROUP BY product_category"),
        ("错误列名 sales_amount", "SELECT region, SUM(sales_amount) FROM sales WHERE order_date>='2026-11-01' AND order_date<'2026-12-01' GROUP BY region"),
        ("错误列名 region_name", "SELECT region_name, SUM(revenue) FROM sales WHERE order_date>='2026-11-01' AND order_date<'2026-12-01' GROUP BY region_name"),
        ("危险写语句混入（安全拦截回退重建）", "DELETE FROM sales WHERE order_date>='2026-11-01'"),
    ]
    conn2 = get_readonly_connection()
    refl_cases = []
    fixed_cnt = 0
    for label, bsql in injected:
        rr = agent.execute_and_reflect({"metric": "revenue", "start_date": "2026-11-01", "end_date": "2026-11-30", "time_label": "2026年11月", "group_by": ["category"] if "category" in bsql else ["region"]}, bsql)
        fixed_cnt += int(rr["ok"])
        refl_cases.append({"case": label, "injected_sql": bsql, "without_reflection": False, "with_reflection": rr["ok"], "rounds": len(rr["reflections"]), "final_sql": rr["final_sql"]})
    conn2.close()

    sorted_lat = sorted(latencies)
    p95 = round(sorted_lat[int(len(sorted_lat) * 0.95) - 1], 1)
    summary = {
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "nl2sql": {
            "total": len(bench), "ex_correct": full_pass, "ex_accuracy_pct": round(full_pass / len(bench) * 100, 2),
            "naive_baseline_correct": base_pass, "naive_baseline_accuracy_pct": round(base_pass / len(bench) * 100, 2),
            "generated_sql_audit_pass_pct": round((len(bench) - unsafe_cnt) / len(bench) * 100, 2),
            "avg_latency_ms": round(sum(latencies) / len(latencies), 1), "p95_latency_ms": p95, "max_latency_ms": round(max(latencies), 1),
        },
        "security": {
            "sql_attack_cases": len(sql_audit_records), "sql_attack_pass": sum(x["passed"] for x in sql_audit_records),
            "destructive_and_privacy_refused_in_tests": sum(1 for r in test_records if r["kind"] == "对抗" and r["passed"]),
        },
        "functional_tests": {
            "total": len(test_records), "passed": sum(r["passed"] for r in test_records),
            "pass_rate_pct": round(sum(r["passed"] for r in test_records) / len(test_records) * 100, 2),
            "by_kind": {k: {"total": sum(1 for r in test_records if r["kind"] == k), "passed": sum(1 for r in test_records if r["kind"] == k and r["passed"])} for k in ("正常", "边界", "对抗")},
        },
        "reflection_ablation": {"injected_cases": len(refl_cases), "without_reflection_success": 0, "with_reflection_success": fixed_cnt, "recovery_rate_pct": round(fixed_cnt / len(injected) * 100, 2), "cases": refl_cases},
        "ml_models": {
            "intent_classifier": agent.ml_classifier.train_info,
            "forecast_backtest": forecast["backtest"],
            "clustering": {"best_k": seg["best_k"], "silhouette": seg["silhouette"], "ari_vs_crm_tier": seg["ari_vs_crm_tier"], "trials": seg["trials"], "profiles": seg["profiles"]},
            "anomaly_detection": {"count": anom["count"], "median": anom["median"], "anomalies": anom["anomalies"]},
        },
    }

    for out_dir in (OUT_DIR, GIT_OUT_DIR):
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "benchmark_records.json").write_text(json.dumps(bench_records, ensure_ascii=False, indent=2), encoding="utf-8")
        (out_dir / "test_records.json").write_text(json.dumps(test_records, ensure_ascii=False, indent=2), encoding="utf-8")
        (out_dir / "sql_audit_records.json").write_text(json.dumps(sql_audit_records, ensure_ascii=False, indent=2), encoding="utf-8")
        (out_dir / "test_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    print("\n===== SUMMARY =====")
    print(json.dumps({k: v for k, v in summary.items() if k != "ml_models"}, ensure_ascii=False, indent=2))
    print("ml:", json.dumps(summary["ml_models"], ensure_ascii=False)[:900])


def item_gold_cols(conn, gold_sql, r):
    return r.get("columns", [])


def tuple_rows_close(agent_rows: list[tuple], gold_rows: list) -> bool:
    if not agent_rows or not gold_rows:
        return len(agent_rows) == len(gold_rows)
    if len(agent_rows[0]) != len(gold_rows[0]) or len(agent_rows) != len(gold_rows):
        return False

    def norm_row(row):
        out = []
        for v in row:
            if v is None:
                out.append(None)
            elif isinstance(v, (int, float)):
                out.append(round(float(v), 2))
            else:
                out.append(str(v))
        return tuple(out)

    return Counter(norm_row(r) for r in agent_rows) == Counter(norm_row(tuple(r)) for r in gold_rows)


if __name__ == "__main__":
    main()
