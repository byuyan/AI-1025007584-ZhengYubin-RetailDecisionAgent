"""基于指标口径模板与 BFS 表连接路径搜索的 SQL 生成器。

核心原则（对应逻辑学与知识表示单元）：
1. 指标公式唯一事实来源是 knowledge.METRICS，不在各模块散落硬编码公式；
2. sales 指标默认加 is_refund = 0；比率类先聚合分子分母再相除；
3. 跨表维度需求（如按“客户等级”统计销售额）通过 BFS 在 Schema 图（节点=表，边=主外键）上搜索最短连接路径；
4. 跨粒度表组合（如同时问销售收入和库存周转天数）采用 CTE 先按公共维度预聚合再 LEFT JOIN，严禁明细表直接连接导致扇出翻倍；
5. 库存时点值跨月窗口只取最后一个有效快照月，环比/同比通过子查询 CASE 分桶计算并支持按变化率排序（如“下滑最快”）。
"""
from __future__ import annotations

from collections import deque
from datetime import date, timedelta

from .knowledge import METRICS, TABLES
from .parser import QuerySpec

# Schema 连接图：边为 (目标表, 连接条件模板)
SCHEMA_EDGES = {
    "sales": [("customers", "s.customer_id = c.customer_id")],
    "customers": [("sales", "c.customer_id = s.customer_id")],
    "inventory": [],
    "finance": [],
}

DIM_TABLE = {
    "category": "sales",          # inventory 也支持 category（下方单独处理）
    "region": "sales",
    "product_name": "sales",
    "channel": "sales",
    "customer_tier": "customers",
}

# 常见字段拼写偏差修复表（供反思重试阶段使用）
COLUMN_FIX_MAP = {
    "sales_amount": "revenue", "gmv": "revenue", "sale_amount": "revenue",
    "product_category": "category", "region_name": "region", "area": "region",
    "profit": "net_profit", "cost": "unit_cost", "price": "unit_price",
    "qty": "quantity", "stock": "stock_qty", "create_date": "order_date",
    "customer_level": "customer_tier",
}


def find_join_path(start_table: str, target_table: str) -> list[tuple[str, str]]:
    """BFS 在 Schema 图搜索从 start_table 到 target_table 的最短连接路径，返回边序列 [(新表, ON条件), ...]。"""
    if start_table == target_table:
        return []
    q = deque([(start_table, [])])
    visited = {start_table}
    while q:
        cur, path = q.popleft()
        for nxt, on_cond in SCHEMA_EDGES.get(cur, []):
            if nxt not in visited:
                if nxt == target_table:
                    return path + [(nxt, on_cond)]
                visited.add(nxt)
                q.append((nxt, path + [(nxt, on_cond)]))
    return []


def _end_exclusive(end_inclusive: str) -> str:
    return (date.fromisoformat(end_inclusive) + timedelta(days=1)).isoformat()


def _last_complete_month(end_iso: str) -> str:
    """给定含当天结束日，返回已完整结束且已有快照的月份（不超过 2026-11）。"""
    y, m, d = int(end_iso[:4]), int(end_iso[5:7]), int(end_iso[8:10])
    if d < 28 or (y == 2026 and m == 12):
        m -= 1
        if m == 0:
            y, m = y - 1, 12
    ym = f"{y:04d}-{m:02d}"
    return min(ym, "2026-11")


def build_where(spec: QuerySpec, base_table: str, alias: str, start_override: str | None = None, end_override: str | None = None) -> str:
    conds: list[str] = []
    s = start_override or spec.start_date
    e = end_override or spec.end_date
    if base_table == "sales":
        if s and e:
            conds.append(f"{alias}.order_date >= '{s}' AND {alias}.order_date < '{_end_exclusive(e)}'")
        conds.append(f"{alias}.is_refund = 0")
        if spec.category and spec.group_by != ["category"] or spec.category:
            conds.append(f"{alias}.category = '{spec.category}'")
        if spec.channel:
            conds.append(f"{alias}.channel = '{spec.channel}'")
        if spec.product_keyword:
            conds.append(f"{alias}.product_name LIKE '%{spec.product_keyword}%'")
    elif base_table == "inventory":
        sm = _last_complete_month(e) if e else "2026-11"
        if spec.time_grain == "month" and s:
            sm_start = s[:7]
            conds.append(f"{alias}.snapshot_month >= '{sm_start}' AND {alias}.snapshot_month <= '{sm}'")
        else:
            conds.append(f"{alias}.snapshot_month = '{sm}'")
        if spec.category:
            conds.append(f"{alias}.category = '{spec.category}'")
        if spec.channel:
            # inventory 无渠道字段，渠道过滤不适用
            pass
    elif base_table == "finance":
        # 采用规范半开区间 [m_start, m_next) 直接按用户所问月份构造，不再把上界回压成账期月造成倒置区间
        m_start = (s or "2026-01-01")[:7]
        m_next = _month_next((e or "2026-11-30")[:7])
        conds.append(f"{alias}.month >= '{m_start}' AND {alias}.month < '{m_next}'")
    else:
        raise ValueError(f"未知基础表 {base_table}")
    if spec.region and base_table != "customers":
        conds.append(f"{alias}.region = '{spec.region}'")
    elif spec.region and base_table == "customers":
        conds.append(f"{alias}.region = '{spec.region}'")
    return " AND ".join(conds) if conds else "1=1"


def _month_next(ym: str) -> str:
    """给定 YYYY-MM 返回下一个月的 YYYY-MM（用于半开区间右端点）。"""
    y, m = int(ym[:4]), int(ym[5:7])
    ny, nm = (y + 1, 1) if m == 12 else (y, m + 1)
    return f"{ny:04d}-{nm:02d}"


def metric_expr(metric_key: str, alias: str, case_period: tuple[str, str, str, str] | None = None) -> str:
    """生成指标 SQL 表达式；若给定 case_period=(s1,e1,s2,e2) 则按时段 CASE 聚合。

    比率与客单价必须保证 CASE 同时作用于分子分母，故基于原模板做 SUM/COUNT 重写。
    """
    m = METRICS[metric_key]
    tpl = m["sql_tpl"].format(a=alias)
    if not case_period:
        return tpl
    s1, e1, s2, e2 = case_period
    if m["table"] == "sales":
        cond1 = f"({alias}.order_date >= '{s1}' AND {alias}.order_date < '{_end_exclusive(e1)}' AND {alias}.is_refund = 0)"
        cond2 = f"({alias}.order_date >= '{s2}' AND {alias}.order_date < '{_end_exclusive(e2)}' AND {alias}.is_refund = 0)"
        if metric_key == "revenue":
            return (f"ROUND(SUM(CASE WHEN {cond1} THEN {alias}.revenue ELSE 0 END), 2)",
                    f"ROUND(SUM(CASE WHEN {cond2} THEN {alias}.revenue ELSE 0 END), 2)")
        if metric_key == "gross_profit":
            return (f"ROUND(SUM(CASE WHEN {cond1} THEN ({alias}.revenue - {alias}.quantity * {alias}.unit_cost) ELSE 0 END), 2)",
                    f"ROUND(SUM(CASE WHEN {cond2} THEN ({alias}.revenue - {alias}.quantity * {alias}.unit_cost) ELSE 0 END), 2)")
        if metric_key == "gross_margin":
            return (
                f"ROUND(SUM(CASE WHEN {cond1} THEN ({alias}.revenue - {alias}.quantity * {alias}.unit_cost) ELSE 0 END) / NULLIF(SUM(CASE WHEN {cond1} THEN {alias}.revenue ELSE 0 END), 0) * 100, 2)",
                f"ROUND(SUM(CASE WHEN {cond2} THEN ({alias}.revenue - {alias}.quantity * {alias}.unit_cost) ELSE 0 END) / NULLIF(SUM(CASE WHEN {cond2} THEN {alias}.revenue ELSE 0 END), 0) * 100, 2)",
            )
        if metric_key == "sales_qty":
            return (f"SUM(CASE WHEN {cond1} THEN {alias}.quantity ELSE 0 END)",
                    f"SUM(CASE WHEN {cond2} THEN {alias}.quantity ELSE 0 END)")
        if metric_key == "order_count":
            return (f"SUM(CASE WHEN {cond1} THEN 1 ELSE 0 END)",
                    f"SUM(CASE WHEN {cond2} THEN 1 ELSE 0 END)")
        if metric_key == "avg_order_value":
            return (
                f"ROUND(SUM(CASE WHEN {cond1} THEN {alias}.revenue ELSE 0 END) / NULLIF(SUM(CASE WHEN {cond1} THEN 1 ELSE 0 END), 0), 2)",
                f"ROUND(SUM(CASE WHEN {cond2} THEN {alias}.revenue ELSE 0 END) / NULLIF(SUM(CASE WHEN {cond2} THEN 1 ELSE 0 END), 0), 2)",
            )
    elif m["table"] == "finance":
        cm1 = f"({alias}.month >= '{s1[:7]}' AND {alias}.month < '{_month_next(e1[:7])}')"
        cm2 = f"({alias}.month >= '{s2[:7]}' AND {alias}.month < '{_month_next(e2[:7])}')"
        if metric_key == "net_profit":
            return (f"ROUND(SUM(CASE WHEN {cm1} THEN {alias}.net_profit ELSE 0 END), 2)",
                    f"ROUND(SUM(CASE WHEN {cm2} THEN {alias}.net_profit ELSE 0 END), 2)")
        if metric_key == "net_margin":
            return (
                f"ROUND(SUM(CASE WHEN {cm1} THEN {alias}.net_profit ELSE 0 END) / NULLIF(SUM(CASE WHEN {cm1} THEN {alias}.revenue_total ELSE 0 END), 0) * 100, 2)",
                f"ROUND(SUM(CASE WHEN {cm2} THEN {alias}.net_profit ELSE 0 END) / NULLIF(SUM(CASE WHEN {cm2} THEN {alias}.revenue_total ELSE 0 END), 0) * 100, 2)",
            )
        if metric_key == "budget_rate":
            return (
                f"ROUND(SUM(CASE WHEN {cm1} THEN {alias}.revenue_total ELSE 0 END) / NULLIF(SUM(CASE WHEN {cm1} THEN {alias}.budget_revenue ELSE 0 END), 0) * 100, 2)",
                f"ROUND(SUM(CASE WHEN {cm2} THEN {alias}.revenue_total ELSE 0 END) / NULLIF(SUM(CASE WHEN {cm2} THEN {alias}.budget_revenue ELSE 0 END), 0) * 100, 2)",
            )
    return (tpl, tpl)


def build_sql(spec: QuerySpec) -> tuple[str, dict]:
    """主入口：返回 (SQL 字符串, 构建元信息：涉及表、连接路径、口径说明等)。"""
    metric_key = spec.metric or "revenue"
    # 跨表组合指标：如“各大区销售收入和库存周转天数”
    cross_extras = [k for k in spec.extra_metrics if METRICS[k]["table"] != METRICS[metric_key]["table"]]
    same_extras = [k for k in spec.extra_metrics if METRICS[k]["table"] == METRICS[metric_key]["table"]]
    if cross_extras:
        return _build_multi_domain_sql(spec, metric_key, cross_extras[0])

    base = METRICS[metric_key]["table"]
    tables_used = {base}
    group_cols: list[tuple[str, str]] = []  # (SQL表达式, 别名)

    # 时间分组优先（无显式维度分组时）
    if spec.time_grain == "month" and not spec.group_by and base == "sales":
        group_cols.append(("substr(s.order_date, 1, 7)", "月份"))
    elif spec.time_grain == "month" and not spec.group_by and base in ("inventory", "finance"):
        col = "snapshot_month" if base == "inventory" else "month"
        group_cols.append((f"i.{col}" if base == "inventory" else f"f.{col}", "月份"))
    else:
        for dim in spec.group_by:
            if dim == "category" and base in ("sales", "inventory"):
                group_cols.append((f"{'s' if base == 'sales' else 'i'}.category", "品类"))
            elif dim == "product_name" and base in ("sales", "inventory"):
                group_cols.append((f"{'s' if base == 'sales' else 'i'}.product_name", "商品名称"))
            elif dim == "region":
                group_cols.append((f"{'s' if base == 'sales' else ('i' if base == 'inventory' else 'f')}.region", "大区"))
            elif dim == "channel" and base == "sales":
                group_cols.append(("s.channel", "渠道"))
            elif dim == "channel" and base == "inventory":
                group_cols.append(("i.region", "大区"))  # inventory 无渠道，降级为大区并说明
            elif dim == "customer_tier":
                group_cols.append(("c.customer_tier", "客户等级"))

    alias = {"sales": "s", "inventory": "i", "finance": "f"}[base]
    joins: list[str] = []
    join_notes: list[str] = []
    need_tables: set[str] = set()
    if any("customer_tier" in d for d in spec.group_by) or spec.customer_tier:
        need_tables.add("customers")
    for target in sorted(need_tables - {base}):
        path = find_join_path(base, target)
        for new_table, on_cond in path:
            joins.append(f"JOIN {new_table} c ON {on_cond}")
            tables_used.add(new_table)
            join_notes.append(f"BFS 找到最短连接路径 {base} → {target}，连接条件：{on_cond}")

    if spec.customer_tier and "c." not in "".join(joins) and base == "sales":
        path = find_join_path("sales", "customers")
        for new_table, on_cond in path:
            joins.append(f"JOIN {new_table} c ON {on_cond}")
            tables_used.add("customers")
            join_notes.append(f"按客户等级过滤触发 BFS 连接：{on_cond}")

    where = build_where(spec, base, alias)
    if spec.customer_tier:
        where += f" AND c.customer_tier = '{spec.customer_tier}'"

    notes = list(join_notes)
    if base == "inventory":
        notes.append("库存为月末时点指标，跨月非趋势查询取窗口内最后一个完整快照月，不跨月累加库存。")
    if base == "finance" and spec.category:
        notes.append("财务表无品类维度，已忽略品类过滤并按大区汇总（避免把品类销量误映射到财务账）。")

    # 无维度分组且无时间分组，但显式问大区排名时兜底
    if not group_cols and (spec.top_n or "排名" in spec.raw_text):
        group_cols.append((f"{alias}.region", "大区"))

    group_sql_cols = ", ".join(expr for expr, _ in group_cols)
    is_compare = spec.compare in ("mom", "yoy", "decline_rank") and (spec.prev_start or spec.yoy_start) and base != "inventory"

    if is_compare:
        if spec.compare in ("yoy",) and spec.yoy_start:
            ps, pe, pl = spec.yoy_start, spec.yoy_end, spec.yoy_label
        else:
            ps, pe, pl = spec.prev_start, spec.prev_end, spec.prev_label
        if base == "sales":
            pair = metric_expr(metric_key, alias, (spec.start_date, spec.end_date, ps, pe))
            cur_expr, prev_expr = pair
            # CASE 条件已包含时间窗，外层 WHERE 需放宽到覆盖两个时段
            w_start = min(spec.start_date, ps)
            w_end = max(spec.end_date, pe)
            where_cmp = build_where(spec, base, alias, w_start, w_end)
            if spec.customer_tier:
                where_cmp += f" AND c.customer_tier = '{spec.customer_tier}'"
        elif base == "finance":
            pair = metric_expr(metric_key, alias, (spec.start_date, spec.end_date, ps, pe))
            cur_expr, prev_expr = pair
            m_lo = min(spec.start_date[:7], ps[:7])
            m_hi = min(max(spec.end_date[:7], pe[:7]), "2026-11")
            where_cmp = f"{alias}.month >= '{m_lo}' AND {alias}.month <= '{m_hi}'"
            if spec.region:
                where_cmp += f" AND {alias}.region = '{spec.region}'"
        else:
            # 库存时点指标不直接算环比变化率，退化为当前时点值
            cur_expr, prev_expr = metric_expr(metric_key, alias), None
            where_cmp = where

        inner_cols = list(group_cols) + [(cur_expr, "本期值"), (prev_expr or "0", "上期值")]
        inner_sql = (
            f"SELECT {', '.join(f'{e} AS [{name}]' for e, name in inner_cols)} "
            f"FROM {base} {alias} {' '.join(joins)} WHERE {where_cmp}"
        )
        if group_cols:
            inner_sql += f" GROUP BY {', '.join(e for e, _ in group_cols)}"
        if metric_key in ("gross_margin", "net_margin", "budget_rate"):
            # 比率无法简单求差值占比，使用百分点变化展示
            outer = (
                f"SELECT *, ROUND(本期值 - 上期值, 2) AS 变化值, "
                f"CASE WHEN 上期值 = 0 THEN NULL ELSE ROUND((本期值 - 上期值) / ABS(上期值) * 100, 2) END AS 变化率_pct "
                f"FROM ({inner_sql})"
            )
        else:
            outer = (
                f"SELECT *, ROUND(本期值 - 上期值, 2) AS 变化值, "
                f"CASE WHEN 上期值 = 0 THEN NULL ELSE ROUND((本期值 - 上期值) / ABS(上期值) * 100, 2) END AS 变化率_pct "
                f"FROM ({inner_sql})"
            )
        if spec.compare == "decline_rank":
            outer += " ORDER BY 变化率_pct ASC, 本期值 DESC"
        else:
            if group_cols and group_cols[0][1] == "月份":
                outer += " ORDER BY 月份"
            else:
                outer += " ORDER BY 本期值 DESC"
        if spec.top_n:
            outer += f" LIMIT {spec.top_n}"
        notes.append(f"对比口径：本期 {spec.time_label} 对比上期 {pl}；下滑最快按变化率_pct 升序排列。")
        return outer, {"tables": sorted(tables_used), "metric": metric_key, "base_table": base, "group_cols": group_cols, "notes": notes, "is_compare": True}

    # 非对比普通聚合
    cur_expr = metric_expr(metric_key, alias)
    select_items = [f"{e} AS [{name}]" for e, name in group_cols] + [f"{cur_expr} AS [{METRICS[metric_key]['name']}]"]
    for k in same_extras:
        select_items.append(f"{metric_expr(k, alias)} AS [{METRICS[k]['name']}]")
    sql = f"SELECT {', '.join(select_items)} FROM {base} {alias} {' '.join(joins)} WHERE {where}"
    if group_cols:
        sql += f" GROUP BY {group_sql_cols}"
        if group_cols[0][1] == "月份":
            sql += " ORDER BY 月份 ASC"
        else:
            sql += f" ORDER BY [{METRICS[metric_key]['name']}] DESC"
    if spec.top_n and group_cols and group_cols[0][1] != "月份":
        sql += f" LIMIT {spec.top_n}"
    return sql, {"tables": sorted(tables_used), "metric": metric_key, "base_table": base, "group_cols": group_cols, "notes": notes, "is_compare": False}


def _build_multi_domain_sql(spec: QuerySpec, m1: str, m2: str) -> tuple[str, dict]:
    """跨粒度多指标联合查询：CTE 预聚合后按公共维度 LEFT JOIN。"""
    t1, t2 = METRICS[m1]["table"], METRICS[m2]["table"]
    common_dims = []
    # 选择公共维度：优先大区（四表均有 region）
    if spec.group_by and spec.group_by[0] in ("category", "product_name", "channel"):
        # category 在 finance 不存在，channel 在 inventory/finance 不存在 -> 退回大区或月度
        if spec.time_grain == "month":
            common_dims = ["month"]
        else:
            common_dims = ["region"]
    elif spec.group_by and spec.group_by[0] == "region":
        common_dims = ["region"]
    else:
        common_dims = ["region"]

    def cte_for(metric_key: str, name: str, a: str) -> str:
        base = METRICS[metric_key]["table"]
        if base == "sales":
            dim_expr = "s.region" if common_dims == ["region"] else "substr(s.order_date,1,7)"
        elif base == "inventory":
            dim_expr = "i.region" if common_dims == ["region"] else "i.snapshot_month"
        else:
            dim_expr = "f.region" if common_dims == ["region"] else "f.month"
        where = build_where(spec, base, a)
        return f"{name} AS (SELECT {dim_expr} AS dim_key, {METRICS[metric_key]['sql_tpl'].format(a=a)} AS val FROM {base} {a} WHERE {where} GROUP BY {dim_expr})"

    key_name = "大区" if common_dims == ["region"] else "月份"
    sql = (
        f"WITH {cte_for(m1, 'q1', 's' if t1 == 'sales' else ('i' if t1 == 'inventory' else 'f'))}, "
        f"{cte_for(m2, 'q2', 's' if t2 == 'sales' else ('i' if t2 == 'inventory' else 'f'))} "
        f"SELECT q1.dim_key AS [{key_name}], q1.val AS [{METRICS[m1]['name']}], q2.val AS [{METRICS[m2]['name']}] "
        f"FROM q1 LEFT JOIN q2 ON q1.dim_key = q2.dim_key ORDER BY q1.val DESC"
    )
    return sql, {
        "tables": sorted({t1, t2}), "metric": m1, "extra_metric": m2, "base_table": t1,
        "group_cols": [("dim_key", key_name)], "is_compare": False,
        "notes": [f"跨粒度指标联合查询：{METRICS[m1]['name']}（{t1}）与 {METRICS[m2]['name']}（{t2}）先分别预聚合到「{key_name}」粒度，再用 CTE LEFT JOIN，避免明细直接 JOIN 扇出翻倍。"],
    }
