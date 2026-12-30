"""四级异常兜底决策策略（P0 阻断 / P1 澄清 / P2 反思自愈 / P3 人工兜底）与证据链封装。

设计目标：
- 把原本散落在 agent.py 各分支的异常处理逻辑显式归纳为统一的分级策略，便于审计、测试与前端展示；
- 每次响应附带：
  - fallback_level：NONE（正常无需兜底）/ P0 / P1 / P2 / P3；
  - confidence：面向用户展示的结果置信度（基于槽位置信度与自检通过情况透明折算）；
  - evidence：结构化证据链（指标口径来源、SQL 安全审计结论、结果自检项、数据表与行数、反思修正记录）。
"""
from __future__ import annotations

import re

LEVEL_META = {
    "NONE": {"label": "常规执行", "badge": "无异常兜底", "action_policy": "正常完成意图识别、RAG 口径约束、SQL 规划与结果自检。"},
    "P0": {"label": "P0 安全阻断", "badge": "拒绝执行", "action_policy": "立即终止，不生成也不执行 SQL，写入审计日志；禁止通过反思重试绕过安全红线。"},
    "P1": {"label": "P1 主动澄清", "badge": "挂起追问", "action_policy": "挂起 SQL 规划，向用户给出可选澄清候选；补全后与历史槽位合并再重新进入决策链。"},
    "P2": {"label": "P2 反思自愈", "badge": "自动修正", "action_policy": "在最大重试预算（默认 2 轮）内定位报错根因：列名幻觉走词典映射，安全拦截走只读模板重建，修复后必须重新过安全审计。"},
    "P3": {"label": "P3 人工兜底", "badge": "转人工复核", "action_policy": "遵循“宁停勿错”原则停止自动重试，明确告知未结账期/空集/超范围原因并给出可执行替代查询建议，绝不编造数字。"},
}


def classify_fallback_level(resp: dict) -> str:
    """根据响应状态与轨迹确定性判定四级兜底等级。"""
    st = resp.get("status")
    if st == "refuse":
        return "P0"
    if st == "clarify":
        return "P1"
    if resp.get("reflections"):
        return "P2" if st == "ok" else "P3"
    if st == "boundary":
        return "P3"
    return "NONE"


def compute_confidence(resp: dict, level: str) -> tuple[float | None, str]:
    """计算结果置信度（0~1）并返回口径说明，规则透明可复算。"""
    if level == "P0":
        return None, "安全规则确定性拦截，不输出业务数值"
    trace_text = " ".join(t.get("detail", "") for t in resp.get("trace", []))
    m = re.search(r"置信度=([\d.]+)", trace_text)
    slot_conf = float(m.group(1)) if m else None
    if level == "P1":
        c = slot_conf if slot_conf is not None else 0.30
        return round(c, 2), f"槽位解析置信度 {c*100:.0f}% 低于触发阈值（或命中歧义规则），故挂起追问"
    verify = resp.get("verify") or {}
    checks = verify.get("checks") or []
    pass_n = sum(1 for c in checks if c.get("status") == "pass")
    if level == "P3":
        base = 0.55 if slot_conf is None else slot_conf * 0.65
        return round(min(base, 0.62), 2), f"未通过完整有效性自检（通过 {pass_n}/{len(checks) or 4} 项），结果按边界处理、不作确定性结论"
    base = slot_conf if slot_conf is not None else 0.90
    if checks:
        bonus = 0.06 * (pass_n / len(checks))
    else:
        bonus = 0.05  # 非 SQL 工具或口径解释类经规则引擎计算
    penalty = 0.03 * len(resp.get("reflections", []))
    c = max(0.50, min(0.98, base + bonus - penalty))
    if level == "P2":
        return round(c, 2), f"槽位置信度 {base*100:.0f}% + 自检通过加成 - 自愈修正修正项，综合置信度 {c*100:.0f}%"
    return round(c, 2), f"槽位置信度 {base*100:.0f}% + 自检通过加成，综合结果置信度 {c*100:.0f}%"


def build_evidence(resp: dict, level: str) -> list[dict]:
    """构造前端可直接渲染的证据链条目。"""
    ev: list[dict] = []
    cal = resp.get("caliber") or {}
    if cal.get("metric_name"):
        ev.append({
            "kind": "口径依据",
            "title": f"{cal['metric_name']} · 来源 {cal.get('source_cn', '')}",
            "detail": f"公式 {cal.get('formula', '-')}；统计期间 {cal.get('period', '-')}；过滤 {('；'.join(cal.get('filters', [])) or '默认汇总')}",
        })
    for d in (resp.get("rag_docs") or [])[:3]:
        ev.append({
            "kind": "RAG 检索",
            "title": str(d.get("title", "业务知识文档")),
            "detail": f"BM25 相关度得分 {d.get('score', 0)}",
        })
    sql = resp.get("sql") or ""
    if sql:
        aud_ok = True
        for t in resp.get("trace", []):
            if "SQL 生成与静态安全审计" in t.get("step", ""):
                aud_ok = t.get("status") == "pass"
        ev.append({
            "kind": "SQL 安全",
            "title": "通过只读静态审计" if aud_ok else "SQL 触发审计拦截",
            "detail": f"涉及表白名单约束，查询模式：{'多步查询/CTE' if 'WITH' in sql.upper() else 'SELECT 单语句'}",
        })
        rows_n = len(resp.get("rows") or [])
        ev.append({
            "kind": "数据执行",
            "title": f"SQLite mode=ro 只读返回 {rows_n} 行",
            "detail": f"PRAGMA query_only=ON 连接执行，返回明细前 50 行已结构化呈现",
        })
    verify = resp.get("verify") or {}
    for c in verify.get("checks") or []:
        ev.append({
            "kind": "结果自检" if c.get("status") == "pass" else "自检告警",
            "title": c.get("name", "自检项"),
            "detail": c.get("detail", ""),
        })
    for rf in resp.get("reflections") or []:
        ev.append({
            "kind": "反思记录",
            "title": f"第 {rf.get('round')} 轮反思修正",
            "detail": rf.get("action", ""),
        })
    if level == "P0":
        ev.append({"kind": "安全拦截", "title": "入口语义安全审查拒绝", "detail": "命中注入/写操作/隐私越权规则，SQL 生成器未启动"})
    if not ev:
        ev.append({"kind": "系统策略", "title": LEVEL_META[level]["label"], "detail": LEVEL_META[level]["action_policy"]})
    return ev


def enrich_response(resp: dict) -> dict:
    """原地补充统一四级兜底、置信度与证据链字段（返回原 dict 以便链式使用）。"""
    level = classify_fallback_level(resp)
    conf, conf_note = compute_confidence(resp, level)
    meta = LEVEL_META[level]
    resp["fallback_level"] = level
    resp["fallback_label"] = meta["label"]
    resp["fallback_policy"] = meta["action_policy"]
    resp["confidence"] = conf
    resp["confidence_note"] = conf_note
    resp["evidence"] = build_evidence(resp, level)
    # 统一响应出口挂载 Agent Skill 路由与渐进式加载证据（不改变原有 status/数值/兜底等级）
    from .skills import enrich_with_skills
    return enrich_with_skills(resp)
