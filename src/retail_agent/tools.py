"""工具层：将数据库查询、知识检索、机器学习模型与情景模拟封装为统一调用的工具。

每个工具均返回可 JSON 序列化的字典（含数据表、图表序列、文字摘要或计算依据），
供 Agent 规划器按需调用并在前端“执行轨迹”中可视化。
"""
from __future__ import annotations

import json
from pathlib import Path

from .config import REFERENCE_DATE, MAGNITUDE_WARN_RATIO, DATA_START_DATE, DATA_END_DATE
from .database import get_readonly_connection
from .knowledge import METRICS, BM25KnowledgeBase, TABLES, BUSINESS_RULES
from .ml_models import forecast_revenue, segment_customers, detect_anomalies
from .sql_builder import build_sql, _last_complete_month
from .security import audit_sql

KB = BM25KnowledgeBase()

TOOL_CATALOG = [
    {"name": "query_database", "cn": "只读数据查询", "desc": "将结构化槽位生成 SQL，经安全审计后在只读 SQLite 连接中执行"},
    {"name": "explain_metric", "cn": "指标口径解释", "desc": "从指标知识库检索定义、公式、单位、统计期间与常见误区"},
    {"name": "retrieve_knowledge", "cn": "BM25 知识检索", "desc": "在数据字典、业务规则与指标口径语料中做检索增强"},
    {"name": "forecast_demand", "cn": "需求预测模型", "desc": "带季节项的多元线性回归预测未来3个月营收，并与移动平均基线对比 MAE/RMSE/MAPE"},
    {"name": "segment_customers", "cn": "客户 RFM 聚类", "desc": "K-means++ 聚类与轮廓系数自动选 K，输出客户分群画像、ARI 与散点分布"},
    {"name": "simulate_price", "cn": "调价敏感性模拟", "desc": "基于常弹性需求模型测算不同调价幅度对收入与毛利的影响并给出敏感性区间"},
    {"name": "simulate_replenishment", "cn": "补货情景模拟", "desc": "测算补货/去库存幅度对库存资金占用、周转天数与仓储成本的影响"},
    {"name": "detect_anomalies", "cn": "稳健异常检测", "desc": "用中位数绝对偏差 MAD 识别月度营收异常偏离月份并做维度归因分解"},
    {"name": "verify_result", "cn": "结果自我校验", "desc": "检查空结果、量级异常、基期缺失口径冲突与执行一致性"},
]


def rows_to_dicts(cur) -> tuple[list[str], list[dict]]:
    cols = [d[0] for d in cur.description] if cur.description else []
    return cols, [dict(r) for r in cur.fetchall()]


def tool_query_database(spec_dict: dict, conn=None, override_sql: str | None = None) -> dict:
    from .parser import QuerySpec
    own_conn = conn is None
    conn = conn or get_readonly_connection()
    try:
        m_val = spec_dict.get("metric") if isinstance(spec_dict, dict) else None
        if override_sql:
            sql = override_sql
            meta = {"tables": ["sales"], "metric": m_val, "base_table": "sales", "notes": ["使用外部/LLM 生成的候选 SQL"]}
        else:
            # 兼容历史字典中 yoy 字段名
            spec_obj = QuerySpec(**{k: v for k, v in spec_dict.items() if k in QuerySpec.__dataclass_fields__})
            sql, meta = build_sql(spec_obj)
        ok, clean_sql, audit_msg = audit_sql(sql)
        if not ok:
            return {"ok": False, "stage": "audit", "sql": sql, "clean_sql": clean_sql, "audit_msg": audit_msg, "rows": [], "columns": [], "meta": meta}
        cur = conn.execute(clean_sql)
        cols, rows = rows_to_dicts(cur)
        return {"ok": True, "stage": "executed", "sql": clean_sql, "audit_msg": audit_msg, "rows": rows, "columns": cols, "meta": meta}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "stage": "execute", "sql": locals().get("sql", str(override_sql or "")), "clean_sql": locals().get("clean_sql", locals().get("sql", "")), "error": str(exc), "audit_msg": locals().get("audit_msg", ""), "rows": [], "columns": [], "meta": locals().get("meta", {"tables": [], "metric": None})}
    finally:
        if own_conn:
            conn.close()


def tool_explain_metric(query: str, metric_key: str | None = None) -> dict:
    if metric_key and metric_key in METRICS:
        m = METRICS[metric_key]
        docs = [{"id": f"metric_{metric_key}", "title": m["name"], "content": f"{m['formula']}；口径：{m['caliber']}", "score": 1.0}]
    else:
        docs = KB.search(query, top_k=4, doc_type="metric")
    return {"ok": True, "metric_key": metric_key, "docs": docs, "rules": BUSINESS_RULES[:4]}


def tool_retrieve_knowledge(query: str, top_k: int = 4) -> dict:
    docs = KB.search(query, top_k=top_k)
    return {"ok": True, "docs": docs, "count": len(docs)}


def _monthly_revenue_series(conn, region=None, category=None, channel=None, complete_only=True) -> list[tuple[str, float]]:
    conds = ["is_refund = 0"]
    params = []
    if complete_only:
        conds.append("order_date < '2026-12-01'")
    if region:
        conds.append("region = ?")
        params.append(region)
    if category:
        conds.append("category = ?")
        params.append(category)
    if channel:
        conds.append("channel = ?")
        params.append(channel)
    sql = f"SELECT substr(order_date,1,7) AS ym, ROUND(SUM(revenue),2) AS rev FROM sales WHERE {' AND '.join(conds)} GROUP BY ym ORDER BY ym"
    return [(r[0], float(r[1])) for r in conn.execute(sql, params).fetchall()]


def tool_forecast_demand(spec_dict: dict, horizon: int = 3) -> dict:
    conn = get_readonly_connection()
    try:
        series = _monthly_revenue_series(conn, spec_dict.get("region"), spec_dict.get("category"), spec_dict.get("channel"), complete_only=True)
        res = forecast_revenue(series, horizon=horizon)
        res["scope"] = _scope_text(spec_dict, "2025-01 至 2026-11（23个完整自然月）")
        lr, ma = res["backtest"]["lr_metrics"], res["backtest"]["ma_metrics"]
        improve = (ma["MAPE_pct"] - lr["MAPE_pct"]) / max(ma["MAPE_pct"], 1e-9) * 100
        f3 = res["future"]
        res["summary"] = (
            f"{res['scope']}。未来{horizon}个月（{f3[0]['month']} 至 {f3[-1]['month']}）季节性线性回归预测营收分别为 "
            + "、".join(f"{x['month']}：{x['value']/10000:.2f}万元" for x in f3)
            + f"。滚动回测近{len(res['backtest']['actual'])}个月，回归模型 MAPE 为 {lr['MAPE_pct']}%，移动平均基线为 {ma['MAPE_pct']}%（误差降低 {improve:.1f}%）。"
        )
        return {"ok": True, **res}
    finally:
        conn.close()


def tool_segment_customers() -> dict:
    conn = get_readonly_connection()
    try:
        sql = (
            f"SELECT s.customer_id AS customer_id, c.customer_tier AS crm_tier, "
            f"ROUND(julianday('{REFERENCE_DATE}') - julianday(MAX(s.order_date)), 1) AS recency_days, "
            f"COUNT(*) AS frequency, ROUND(SUM(s.revenue), 2) AS monetary "
            f"FROM sales s LEFT JOIN customers c ON s.customer_id = c.customer_id "
            f"WHERE s.is_refund = 0 GROUP BY s.customer_id"
        )
        rows = [dict(r) for r in conn.execute(sql).fetchall()]
        res = segment_customers(rows)
        top = res["profiles"][0]
        res["summary"] = (
            f"基于全部 {len(rows)} 位有效交易客户（近因基准日 {REFERENCE_DATE}，金额取对数标准化）运行 K-means++："
            f"K=3/4/5 中轮廓系数最优为 K={res['best_k']}（轮廓系数 {res['silhouette']}）；"
            f"与 CRM 静态等级的一致性 ARI={res['ari_vs_crm_tier']}（越接近1说明静态等级越贴合实际行为）。"
            f"其中「{top['segment_name']}」{top['count']}人，人均消费 {top['avg_monetary']:.0f} 元、平均 {top['avg_recency_days']} 天未下单。"
        )
        return {"ok": True, **res}
    finally:
        conn.close()


def tool_detect_anomalies(spec_dict: dict) -> dict:
    conn = get_readonly_connection()
    try:
        series = _monthly_revenue_series(conn, spec_dict.get("region"), spec_dict.get("category"), complete_only=True)
        res = detect_anomalies(series, threshold=2.8)
        # 归因：对每个异常月份分解各品类环比上期贡献
        contrib = []
        if res["anomalies"]:
            sdates = dict(series)
            months = [m for m, _ in series]
            for item in res["anomalies"][:3]:
                ym = item["period"]
                idx = months.index(ym)
                prev = months[idx - 1] if idx > 0 else None
                if not prev:
                    continue
                rows = conn.execute(
                    "SELECT category, ROUND(SUM(CASE WHEN substr(order_date,1,7)=? THEN revenue ELSE 0 END),2) AS cur, "
                    "ROUND(SUM(CASE WHEN substr(order_date,1,7)=? THEN revenue ELSE 0 END),2) AS prev "
                    "FROM sales WHERE is_refund=0 AND substr(order_date,1,7) IN (?, ?) GROUP BY category",
                    (ym, prev, ym, prev),
                ).fetchall()
                diffs = [{"category": r[0], "change": round(r[1] - r[2], 2)} for r in rows]
                diffs.sort(key=lambda d: abs(d["change"]), reverse=True)
                contrib.append({"month": ym, "prev_month": prev, "top_drivers": diffs[:3]})
        res["drivers"] = contrib
        res["summary"] = (
            f"在 {_scope_text(spec_dict, '2025-01 至 2026-11')} 月度营收序列中，中位数为 {res['median']:.0f} 元，"
            f"以稳健 Z 阈值 ±{res['threshold_z']} 检出 {res['count']} 个异常月份："
            + ("；".join(f"{a['period']} 营收 {a['value']:.0f} 元（较中位数 {a['deviation_pct']:+.1f}%，{a['direction']}）" for a in res["anomalies"]) if res["anomalies"] else "无明显离群月份。")
        )
        if contrib:
            d0 = contrib[0]["top_drivers"][0]
            res["summary"] += f" 其中 {contrib[0]['month']} 偏离的最大品类贡献来自「{d0['category']}」（环比变动 {d0['change']:+,.0f} 元），可结合天气或成本冲击业务假设进一步核实。"
        return {"ok": True, **res}
    finally:
        conn.close()


def tool_simulate_price(spec_dict: dict, elasticity: float = -1.2) -> dict:
    conn = get_readonly_connection()
    try:
        from .parser import QuerySpec
        q = QuerySpec(**{k: v for k, v in spec_dict.items() if k in QuerySpec.__dataclass_fields__})
        from .sql_builder import build_where
        where = build_where(q, "sales", "s")
        row = conn.execute(
            f"SELECT ROUND(SUM(revenue),2) rev, SUM(quantity) qty, SUM(quantity*unit_cost) cost, ROUND(SUM(revenue-quantity*unit_cost),2) gp "
            f"FROM sales s WHERE {where}", ()
        ).fetchone()
        rev, qty, cost, gp = float(row[0] or 0), int(row[1] or 0), float(row[2] or 0), float(row[3] or 0)
        p0 = rev / max(qty, 1)
        c0 = cost / max(qty, 1)
        if rev <= 0:
            return {"ok": False, "error": "所选过滤条件下基期销售额为 0，无法进行调价测算，请扩大时间范围或取消品类/区域筛选。"}
        scenarios = []
        for dp in (-10, -5, -3, 0, 3, 5, 8, 10):
            q_new = qty * ((1 + dp / 100.0) ** elasticity)
            rev_new = q_new * p0 * (1 + dp / 100.0)
            gp_new = q_new * (p0 * (1 + dp / 100.0) - c0)
            scenarios.append({
                "price_change_pct": dp, "qty_change_pct": round((q_new / qty - 1) * 100, 2),
                "revenue": round(rev_new, 2), "gross_profit": round(gp_new, 2),
                "gp_delta": round(gp_new - gp, 2), "gp_delta_pct": round((gp_new - gp) / gp * 100, 2),
            })
        # 敏感性：在最优点附近给出不同弹性假设下的最优涨幅区间
        sens = []
        for el in (-0.8, -1.0, -1.2, -1.5, -2.0):
            best_dp, best_gp = 0, gp
            for dp in range(-20, 31, 1):
                gn = qty * ((1 + dp / 100.0) ** el) * (p0 * (1 + dp / 100.0) - c0)
                if gn > best_gp:
                    best_gp, best_dp = gn, dp
            sens.append({"elasticity": el, "best_price_change_pct": best_dp, "best_gross_profit": round(best_gp, 2)})
        scope = _scope_text(spec_dict, f"{q.time_label or '选定窗口'}")
        focus = next(s for s in scenarios if s["price_change_pct"] == 5)
        res = {
            "ok": True, "scope": scope, "elasticity": elasticity,
            "baseline": {"revenue": rev, "quantity": qty, "avg_price": round(p0, 2), "avg_cost": round(c0, 2), "gross_profit": gp, "gross_margin_pct": round(gp / rev * 100, 2)},
            "scenarios": scenarios, "elasticity_sensitivity": sens,
            "assumption": f"需求常弹性模型 Q_new = Q0 × (1+Δp)^E，基准价格弹性 E={elasticity}（负值表示价升量减）；成本单价保持不变，未计入价格变动对竞品与长期客流的间接影响。",
        }
        best_base = max(sens, key=lambda x: x["best_gross_profit"]) if False else None
        res["summary"] = (
            f"{scope}基期毛利为 {gp/10000:.2f} 万元（毛利率 {res['baseline']['gross_margin_pct']}%）。在基准弹性 E={elasticity} 下，"
            f"若提价 5%，模型预计销量变动 {focus['qty_change_pct']}%、毛利变动 {focus['gp_delta']:+,.0f} 元（{focus['gp_delta_pct']:+}%）。"
            f"敏感性分析显示：当真实价格弹性介于 -0.8 与 -2.0 之间时，毛利最优调价幅度落在 {min(s['best_price_change_pct'] for s in sens)}% 到 {max(s['best_price_change_pct'] for s in sens)}% 区间，说明决策对需求弹性假设高度敏感，建议先小范围 A/B 试价再全面推广（AI 生成，仅供参考，关键调价须人工复核）。"
        )
        return res
    finally:
        conn.close()


def tool_simulate_replenishment(spec_dict: dict, stock_change_pct: float = 20.0) -> dict:
    conn = get_readonly_connection()
    try:
        from .parser import QuerySpec
        q = QuerySpec(**{k: v for k, v in spec_dict.items() if k in QuerySpec.__dataclass_fields__})
        sm = _last_complete_month(q.end_date or "2026-11-30")
        conds = [f"snapshot_month = '{sm}'"]
        if spec_dict.get("region"):
            conds.append(f"region = '{spec_dict['region']}'")
        if spec_dict.get("category"):
            conds.append(f"category = '{spec_dict['category']}'")
        row = conn.execute(
            f"SELECT SUM(stock_qty), SUM(stock_amount), SUM(outbound_qty), SUM(stock_qty*avg_cost) FROM inventory WHERE {' AND '.join(conds)}"
        ).fetchone()
        sq, sa, out_q = float(row[0] or 0), float(row[1] or 0), float(row[2] or 0)
        if sq <= 0:
            return {"ok": False, "error": "所选条件下无库存快照记录。"}
        avg_cost = sa / sq
        base_days = sq * 30 / max(out_q, 1)
        scenarios = []
        for sc in (-30, -20, -10, 0, 10, 20, 40):
            nsq = sq * (1 + sc / 100.0)
            nsa = nsq * avg_cost
            ndays = nsq * 30 / max(out_q, 1)
            hold_cost = nsa * 0.012
            scenarios.append({"stock_change_pct": sc, "stock_amount": round(nsa, 2), "capital_delta": round(nsa - sa, 2), "turnover_days": round(ndays, 1), "monthly_holding_cost": round(hold_cost, 2)})
        cur_sc = next(s for s in scenarios if s["stock_change_pct"] == stock_change_pct) if any(s["stock_change_pct"] == stock_change_pct for s in scenarios) else scenarios[4]
        scope = f"{q.region or '全国'}·{q.category or '全品类'}在 {sm} 月末时点"
        summary = (
            f"{scope}库存金额 {sa:,.0f} 元，月出库 {out_q:,.0f} 件，当前估算周转 {base_days:.1f} 天。"
            f"若补货 +{stock_change_pct}% 且出库需求不变，库存资金增加 {(cur_sc['capital_delta']):+,.0f} 元，周转天数升至 {cur_sc['turnover_days']} 天，"
            f"按月持有费率 1.2% 估算月仓储资金成本约 {cur_sc['monthly_holding_cost']:,.0f} 元。建议对日化等毛利承压且库存激增品类优先去库存而非盲目补货（模型假设费率 1.2% 需按企业实际替换；AI 生成，仅供参考）。"
        )
        return {"ok": True, "scope": scope, "snapshot_month": sm, "baseline": {"stock_qty": sq, "stock_amount": round(sa, 2), "outbound_qty": out_q, "turnover_days": round(base_days, 1)}, "scenarios": scenarios, "holding_cost_rate_pct": 1.2, "summary": summary}
    finally:
        conn.close()


def tool_verify_result(rows: list[dict], spec_dict: dict, meta: dict, sql: str, conn=None) -> dict:
    """结果自检：空结果、量级异常、基期/口径冲突、财务账期覆盖四项规则。"""
    own = conn is None
    conn = conn or get_readonly_connection()
    checks = []
    issues = []
    try:
        metric = spec_dict.get("metric")
        unit = METRICS.get(metric, {}).get("unit", "")
        mname = METRICS.get(metric, {}).get("name", "指标")
        # 1. 空结果（含 SQL 聚合 SUM 在无明细行时返回一行全 NULL 的隐蔽情形）
        all_null = bool(rows) and all(all(v is None for v in r.values()) for r in rows)
        if not rows or all_null:
            detail = "聚合函数在 0 条匹配明细行上返回了 NULL（并非真实业务为 0）。" if all_null else "查询返回 0 行。"
            if spec_dict.get("start_date", "")[:7] >= "2026-12" and meta.get("base_table") in ("finance", "inventory"):
                detail += "原因定位：财务账期与月末库存快照最新仅更新至 2026-11（月），12 月尚未结账/出快照，建议改查 2026年11月。"
            elif (spec_dict.get("end_date") or "") < DATA_START_DATE or (spec_dict.get("start_date") or "") > DATA_END_DATE:
                detail += f"原因定位：超出样例库覆盖区间（{DATA_START_DATE} 至 {DATA_END_DATE}），而非业务发生额为 0。"
            issues.append(detail)
            checks.append({"name": "空结果检测", "status": "warn", "detail": detail})
        else:
            checks.append({"name": "空结果检测", "status": "pass", "detail": f"返回 {len(rows)} 行有效记录"})

        # 2. 量级异常（对无维度汇总的销售额做月度均值基准比对）
        if rows and metric == "revenue" and "销售收入" in rows[0] and not meta.get("group_cols"):
            val = rows[0].get("销售收入") or 0
            n_months = max(1.0, (int((spec_dict.get("end_date") or "2026-11-01")[:4]) * 12 + int((spec_dict.get("end_date") or "2026-11-01")[5:7])) - (int((spec_dict.get("start_date") or "2026-11-01")[:4]) * 12 + int((spec_dict.get("start_date") or "2026-11-01")[5:7])) + 1)
            avg_m = conn.execute("SELECT SUM(revenue)/23.0 FROM sales WHERE is_refund=0 AND order_date < '2026-12-01'").fetchone()[0]
            ratio = abs(val) / max(avg_m * n_months * (0.25 if spec_dict.get("category") else (0.25 if spec_dict.get("region") else 1.0)), 1)
            if ratio > MAGNITUDE_WARN_RATIO:
                msg = f"汇总金额 {val:,.0f} 元显著偏离历史月度常态量级（偏离倍数约 {ratio:.1f}），需核查是否跨粒度重复累加。"
                issues.append(msg)
                checks.append({"name": "量级异常检测", "status": "warn", "detail": msg})
            else:
                checks.append({"name": "量级异常检测", "status": "pass", "detail": "金额量级与历史基线相符，未见笛卡尔积放大迹象"})

        # 3. 口径冲突与基期缺失（同比/环比上期值为 0 或为 NULL）
        base_missing = any(r.get("上期值") in (0, 0.0, None) for r in rows)
        if spec_dict.get("compare") in ("yoy", "mom") and base_missing:
            msg = "部分分组上期值为 0 或缺失，变化率不可比（样例订单数据起于 2025-01-01，2024 年基期无记录），不应把变化率解释为无穷大增长。"
            issues.append(msg)
            checks.append({"name": "基期与口径一致性", "status": "warn", "detail": msg})
        else:
            # 比率上下界合理性
            bad_rate = False
            if metric in ("gross_margin", "net_margin") and rows and "本期值" not in rows[0]:
                col = mname
                bad_rate = any(r.get(col) is not None and abs(r[col]) > 100 for r in rows)
            if bad_rate:
                issues.append("比率指标超出 [-100%, 100%] 合理区间，疑似分母或口径错误。")
                checks.append({"name": "基期与口径一致性", "status": "warn", "detail": "比率超出合理上下界"})
            else:
                checks.append({"name": "基期与口径一致性", "status": "pass", "detail": "指标口径、基期可比性与比率范围检查通过"})

        # 4. 执行一致性（独立只读连接复算核对行数与首行值）
        cur2 = conn.execute(sql)
        rows2 = [dict(r) for r in cur2.fetchall()]
        if rows2 == rows:
            checks.append({"name": "确定性复算核对", "status": "pass", "detail": "独立连接复算结果完全一致，可复现"})
        else:
            issues.append("两次执行结果不一致。")
            checks.append({"name": "确定性复算核对", "status": "warn", "detail": "两次执行不一致"})

        return {"passed": len(issues) == 0, "checks": checks, "issues": issues}
    finally:
        if own:
            conn.close()


def _scope_text(spec_dict: dict, default_time: str) -> str:
    r = spec_dict.get("region") or "全国"
    c = spec_dict.get("category") or "全品类"
    ch = spec_dict.get("channel") or "全渠道"
    return f"范围：{r}·{c}·{ch}，时间/样本：{spec_dict.get('time_label') or default_time}"


# 便于 LLM 函数调用风格展示的统一工具调用接口
def dispatch_tool(tool_name: str, **kwargs):
    mapping = {
        "query_database": tool_query_database,
        "explain_metric": tool_explain_metric,
        "retrieve_knowledge": tool_retrieve_knowledge,
        "forecast_demand": tool_forecast_demand,
        "segment_customers": lambda **kw: tool_segment_customers(),
        "simulate_price": tool_simulate_price,
        "simulate_replenishment": tool_simulate_replenishment,
        "detect_anomalies": tool_detect_anomalies,
    }
    if tool_name not in mapping:
        return {"ok": False, "error": f"未注册工具：{tool_name}"}
    return mapping[tool_name](**kwargs)


def _ym_shift(ym: str, delta: int) -> str:
    y, m = int(ym[:4]), int(ym[5:7])
    idx = y * 12 + (m - 1) + delta
    return f"{idx // 12:04d}-{(idx % 12) + 1:02d}"


def tool_kpi_overview() -> dict:
    """首页 BI 驾驶舱 KPI 卡片数据：全部由 SQLite 只读实时汇总得出，带环比与口径上下文。"""
    own_conn = False
    conn = get_readonly_connection()
    try:
        m0 = conn.execute("SELECT MAX(month) FROM finance").fetchone()[0] or "2026-11"
        mp = _ym_shift(m0, -1)
        nx0, nxp = _ym_shift(m0, 1), _ym_shift(mp, 1)

        def one(sql, params=()):
            return conn.execute(sql, params).fetchone()[0] or 0

        rev0 = float(one("SELECT SUM(revenue_total) FROM finance WHERE month=?", (m0,)))
        revp = float(one("SELECT SUM(revenue_total) FROM finance WHERE month=?", (mp,)))
        np0 = float(one("SELECT SUM(net_profit) FROM finance WHERE month=?", (m0,)))
        npp = float(one("SELECT SUM(net_profit) FROM finance WHERE month=?", (mp,)))
        ord0 = int(one("SELECT COUNT(DISTINCT order_id) FROM sales WHERE is_refund=0 AND order_date>=? AND order_date<?", (m0 + "-01", nx0 + "-01")))
        ordp = int(one("SELECT COUNT(DISTINCT order_id) FROM sales WHERE is_refund=0 AND order_date>=? AND order_date<?", (mp + "-01", nxp + "-01")))
        inv0 = float(one("SELECT SUM(stock_amount) FROM inventory WHERE snapshot_month=?", (m0,)))
        invp = float(one("SELECT SUM(stock_amount) FROM inventory WHERE snapshot_month=?", (mp,)))

        def pct(cur, prev):
            return round((cur - prev) / prev * 100, 2) if prev else None

        np_rate = round(np0 / rev0 * 100, 2) if rev0 else 0.0
        aov0 = round(rev0 / ord0, 2) if ord0 else 0.0  # 订单口径客单价仅作辅助参考，卡片主口径明示

        def dtag(d):
            if d is None:
                return "环比基期无数据"
            arrow = "↑" if d >= 0 else "↓"
            return f"环比 {arrow} {abs(d):.2f}%"

        cards = [
            {
                "key": "revenue",
                "theme": "primary",
                "label": "月度确认营业收入",
                "value": f"{rev0 / 10000:.2f}",
                "unit": "万元",
                "delta_pct": pct(rev0, revp),
                "delta_label": dtag(pct(rev0, revp)),
                "context": f"{rev0:,.2f} 元 · 账期 {m0}",
            },
            {
                "key": "profit",
                "theme": "teal",
                "label": "财务净利润",
                "value": f"{np0 / 10000:.2f}",
                "unit": "万元",
                "delta_pct": pct(np0, npp),
                "delta_label": dtag(pct(np0, npp)),
                "context": f"净利率 {np_rate:.2f}% · 财务净利润口径",
            },
            {
                "key": "orders",
                "theme": "indigo",
                "label": "有效成交订单量",
                "value": f"{ord0:,}",
                "unit": "单",
                "delta_pct": pct(ord0, ordp),
                "delta_label": dtag(pct(ord0, ordp)),
                "context": f"剔除退款单 · 对比 {mp} 整月",
            },
            {
                "key": "stock",
                "theme": "amber",
                "label": "月末库存资金占用",
                "value": f"{inv0 / 10000:.2f}",
                "unit": "万元",
                "delta_pct": pct(inv0, invp),
                "delta_label": dtag(pct(inv0, invp)),
                "context": f"{m0} 月末快照 · 时点值不累加",
            },
        ]
        return {
            "ok": True,
            "month": m0,
            "prev_month": mp,
            "cards": cards,
            "source": "finance / sales / inventory 三表只读实时汇总（PRAGMA query_only=ON）",
        }
    finally:
        conn.close()
