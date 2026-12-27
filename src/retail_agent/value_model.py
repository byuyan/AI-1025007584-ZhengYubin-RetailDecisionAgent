"""中小零售企业人工取数耗时与智能体辅助价值量化模型（第 1 轮优档迭代新增模块）。

设计原则：
- 月营收基数取本样例库 23 个完整月全国财务确认收入的实测中位数（约 20.73 万元），避免凭空设定企业规模；
- 人工耗时与人力时薪明确标注为“可调模型输入参数（假设值）”，不冒充外部行业统计数据；
- 支持输入自定义月营收中位数、各类报表次数与耗时，用于对不同规模企业做敏感性分析。
"""
from __future__ import annotations

import math


# 三类取数负荷情景：全部参数显式列出，便于教师复算核对
LOAD_SCENARIOS = {
    "轻度负荷（单店/小微）": {
        "fixed_reports_per_month": 5,      # 4 次周报汇总 + 1 次月度对账
        "manual_hours_per_report": 1.0,    # 导表、剔除退款、做透视图平均 1.0 小时
        "agent_hours_per_report": 0.15,    # 智能体秒级出表，人工核对口径与结论 0.15 小时（9 分钟）
        "ad_hoc_per_month": 8,             # 每月临时取数次数
        "manual_hours_per_ad_hoc": 0.4,    # 找技术/同事写 SQL 或手动筛选平均 0.4 小时（24 分钟）
        "agent_hours_per_ad_hoc": 0.04,    # 自然语言提问并确认结果 0.04 小时（约 2.4 分钟）
        "hourly_wage_cny": 35.0,           # 输入假设：综合人力小时成本 35 元
    },
    "中度负荷（多品类商贸）": {
        "fixed_reports_per_month": 5,
        "manual_hours_per_report": 1.5,
        "agent_hours_per_report": 0.20,
        "ad_hoc_per_month": 16,
        "manual_hours_per_ad_hoc": 0.5,
        "agent_hours_per_ad_hoc": 0.05,
        "hourly_wage_cny": 45.0,
    },
    "重度负荷（多门店连锁）": {
        "fixed_reports_per_month": 10,     # 多门店分店报表合并
        "manual_hours_per_report": 2.0,
        "agent_hours_per_report": 0.25,
        "ad_hoc_per_month": 30,
        "manual_hours_per_ad_hoc": 0.6,
        "agent_hours_per_ad_hoc": 0.06,
        "hourly_wage_cny": 55.0,
    },
}


def estimate_value(scenario_name: str, params: dict, monthly_revenue_median: float = 207320.41) -> dict:
    m_reports = params["fixed_reports_per_month"]
    ad_hoc = params["ad_hoc_per_month"]
    manual_hours = m_reports * params["manual_hours_per_report"] + ad_hoc * params["manual_hours_per_ad_hoc"]
    agent_hours = m_reports * params["agent_hours_per_report"] + ad_hoc * params["agent_hours_per_ad_hoc"]
    saved_hours = manual_hours - agent_hours
    saving_rate = (saved_hours / manual_hours) if manual_hours > 0 else 0.0
    wage = params["hourly_wage_cny"]
    monthly_cost_saved = saved_hours * wage
    return {
        "scenario": scenario_name,
        "monthly_revenue_median_cny": round(monthly_revenue_median, 2),
        "annual_revenue_est_wan_cny": round(monthly_revenue_median * 12 / 10000, 2),
        "manual_hours_per_month": round(manual_hours, 2),
        "agent_hours_per_month": round(agent_hours, 2),
        "saved_hours_per_month": round(saved_hours, 2),
        "time_saving_rate_pct": round(saving_rate * 100, 2),
        "hourly_wage_assumption_cny": wage,
        "monthly_cost_saved_cny": round(monthly_cost_saved, 2),
        "annual_cost_saved_cny": round(monthly_cost_saved * 12, 2),
        "note": "仅测算取数与制表工时节约；时薪与单次耗时为可调输入假设，非外部统计数据。",
    }


def run_all_scenarios(monthly_revenue_median: float = 207320.41) -> list[dict]:
    return [estimate_value(k, v, monthly_revenue_median) for k, v in LOAD_SCENARIOS.items()]


def compute_median_revenue_from_db(db_path: str) -> float:
    """直接从样例库读取财务确认收入中位数，确保价值测算基数与数据库实测一致。"""
    import sqlite3
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    vals = [r[0] for r in conn.execute("SELECT SUM(revenue_total) FROM finance GROUP BY month").fetchall() if r[0] is not None]
    conn.close()
    vals.sort()
    n = len(vals)
    return vals[n // 2] if n % 2 == 1 else (vals[n // 2 - 1] + vals[n // 2]) / 2
