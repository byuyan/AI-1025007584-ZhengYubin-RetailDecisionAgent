# -*- coding: utf-8 -*-
"""Agent Skill（SKILL.md）机制专项自动化测试。

测试内容：
1. 技能包规范合规性：目录名与 frontmatter name 一致（kebab-case）、description 完整、
   allowed-tools 全部在 TOOL_CATALOG 真实注册、prompts 引用的提示词文件真实存在、SOP 章节齐全；
2. 渐进式披露（Progressive Disclosure）与上下文经济性：L1 元数据目录远小于全量 SKILL.md，
   L2 只加载命中技能正文，L3 references 引用可真实读取且拦截 ../ 路径穿越；
3. 端到端运行时路由：对现有 16 条标准测试用例 + 口径解释/情景滑块补充用例真实执行，
   验证全部 8 个 Skill 均被路由激活且能作为主技能触发，同时四级兜底行为不被 Skill 层篡改。
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from retail_agent.skills import SkillRegistry, DISPLAY_ORDER  # noqa: E402
from retail_agent.agent import RetailAgent  # noqa: E402
from retail_agent.tools import TOOL_CATALOG  # noqa: E402
from retail_agent.fallback import enrich_response  # noqa: E402


def run_all() -> dict:
    reg = SkillRegistry()
    tool_names = {t["name"] for t in TOOL_CATALOG}
    out = {"skill_spec_checks": [], "progressive_disclosure": {}, "e2e_route_cases": [], "summary": {}}

    # ---- 1. 规范检查 ----
    kebab = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
    specs_ok = True
    for sk in reg.list_skills():
        bad_tools = [t for t in sk.allowed_tools if t not in tool_names]
        missing_prompts = [p for p in sk.prompts if not (ROOT / p).is_file()]
        folder_name = Path(sk.path).parent.name
        item = {
            "name": sk.name,
            "file": sk.path,
            "folder_matches_name": folder_name == sk.name,
            "kebab_case": bool(kebab.match(sk.name)),
            "description_chars": len(sk.description),
            "description_ok": len(sk.description) >= 40,
            "allowed_tools": sk.allowed_tools,
            "bad_tools": bad_tools,
            "missing_prompts": missing_prompts,
            "sop_sections": sk.sections,
            "has_sop_and_redline": any("标准操作流程" in s for s in sk.sections) and any("安全红线" in s for s in sk.sections),
            "references": sk.references,
            "file_exists": (ROOT / sk.path).is_file(),
        }
        ok = all([
            item["folder_matches_name"], item["kebab_case"], item["description_ok"],
            not bad_tools, not missing_prompts, item["has_sop_and_redline"], item["file_exists"],
        ])
        item["passed"] = ok
        specs_ok = specs_ok and ok
        out["skill_spec_checks"].append(item)

    # ---- 2. 渐进式披露与安全性 ----
    l1_text = reg.catalog_prompt()
    l1_chars = len(l1_text)
    all_full = sum(len(s.raw) for s in reg.list_skills())
    # L2 单技能正文只含命中技能，不含其它 7 个技能正文特征标题
    sample = reg.load_skill("scenario-simulation")
    other_body = reg.skills["customer-segmentation"].body
    l2_isolated = other_body not in sample["body_markdown"] and len(sample["body_markdown"]) < all_full
    traversal_blocked = all(
        reg.load_reference("metric-caliber-qa", bad) is None
        for bad in ("../SKILL.md", "references/../../skills.py", "../nl2sql-attribution/SKILL.md", "references/../../../data/retail.db")
    )
    ref_ok = reg.load_reference("metric-caliber-qa", "references/cross-table-caliber.md")
    pd_info = {
        "registered_skills": len(reg.list_skills()),
        "level1_catalog_chars": l1_chars,
        "all_skills_full_chars": all_full,
        "level1_vs_all_ratio_pct": round(l1_chars / max(all_full, 1) * 100, 1),
        "l2_loads_only_matched_skill": l2_isolated,
        "l3_reference_load_ok": bool(ref_ok and ref_ok["chars"] > 200),
        "path_traversal_blocked": traversal_blocked,
        "passed": (l1_chars < all_full * 0.2) and l2_isolated and traversal_blocked and bool(ref_ok),
    }
    out["progressive_disclosure"] = pd_info

    # ---- 3. 端到端真实执行与主技能路由覆盖 ----
    agent = RetailAgent()
    cases = json.loads((ROOT / "data" / "test_cases.json").read_text(encoding="utf-8"))
    primary_hits = set()
    active_union = set()
    state_hits = set()
    e2e_ok = True

    def record_case(label: str, r: dict, expect_status: str | None = None):
        nonlocal e2e_ok
        inv = r.get("skill_invocation") or {}
        prim = inv.get("primary_skill", "")
        act = inv.get("active_skills", [])
        primary_hits.add(prim)
        active_union.update(act)
        state_hits.add(inv.get("execution_state", ""))
        files_exist = all((ROOT / f).is_file() for f in inv.get("loaded_skill_files", []))
        trace_has_skill = any("Skill 技能包" in t.get("step", "") for t in r.get("trace", []))
        st_match = True if expect_status is None else (r.get("status") == expect_status)
        # 硬安全约束：P0 拒答或安全拦截时，Skill 层绝不改写 status，SQL 必须为空
        safe_if_refuse = True
        if r.get("fallback_level") == "P0" or r.get("status") == "refuse":
            safe_if_refuse = (r.get("sql") in ("", None)) and (r.get("rows") in ([], None)) and (prim == "security-boundary-guard")
        ok = bool(inv) and prim in reg.skills and files_exist and trace_has_skill and st_match and safe_if_refuse
        e2e_ok = e2e_ok and ok
        out["e2e_route_cases"].append({
            "label": label,
            "question_or_input": (r.get("question") or label)[:80],
            "status": r.get("status"),
            "fallback_level": r.get("fallback_level"),
            "primary_skill": prim,
            "active_skills": act,
            "execution_state": inv.get("execution_state"),
            "loaded_files": inv.get("loaded_skill_files"),
            "references_loaded": inv.get("references_loaded"),
            "context_saving_pct": (inv.get("progressive_disclosure") or {}).get("context_saving_pct"),
            "passed": ok,
        })

    for tc in cases:
        sid = f"skill-test-{tc['id']}"
        agent.reset_session(sid)
        last_r = None
        if tc.get("reflection_demo"):
            bad_sql = "SELECT product_category, SUM(sales_amount) FROM sales WHERE order_date >= '2026-11-01' AND order_date < '2026-12-01' AND is_refund = 0 GROUP BY product_category ORDER BY 2 DESC"
            rr = agent.execute_and_reflect({"metric": "revenue", "start_date": "2026-11-01", "end_date": "2026-11-30", "time_label": "2026年11月", "group_by": ["category"]}, bad_sql)
            last_r = enrich_response({
                "status": "ok" if rr["ok"] else "boundary", "answer": rr.get("summary", ""),
                "trace": list(rr.get("trace", [])), "reflections": rr.get("reflections", []),
                "sql": rr.get("final_sql") or "", "columns": ["品类", "销售收入（元）"],
                "rows": [{"品类": x.get("category"), "销售收入（元）": x.get("revenue")} for x in rr.get("rows", [])],
                "chart": {"type": "bar", "title": "各品类销售收入（反思修正后）",
                          "labels": [x.get("category") for x in rr.get("rows", [])],
                          "series": [{"name": "销售收入（元）", "data": [x.get("revenue") for x in rr.get("rows", [])]}]},
            })
            record_case(tc["name"], last_r, "ok" if rr["ok"] else "boundary")
        else:
            for user_msg in tc["turns"]:
                last_r = agent.chat(user_msg, session_id=sid)
            record_case(tc["name"], last_r)

    # 补充用例：确保口径解释、滑块情景模拟分支也被显式覆盖
    r_cal = agent.chat("毛利率怎么算？和净利率有什么区别？", session_id="skill-extra-caliber")
    record_case("补充：指标口径公式与跨表差异", r_cal, "ok")
    r_sim = agent.run_scenario("price", {"region": "华东", "category": "饮料乳品", "price_change_pct": -5, "elasticity": -1.2}, session_id="skill-extra-sim")
    r_sim["question"] = "右侧滑块情景模拟：饮料乳品调价 -5%"
    r_sim = enrich_with_skill_again(r_sim)
    record_case("补充：右侧工作台滑块情景模拟", r_sim, "ok")
    r_chart = agent.chat("把2026年11月各大区销售收入画成柱状图并给出经营建议", session_id="skill-extra-chart")
    record_case("补充：显式图表生成与经营洞察", r_chart, "ok")

    all_primary_hit = set(DISPLAY_ORDER).issubset(primary_hits)
    all_active_hit = set(DISPLAY_ORDER).issubset(active_union)
    out["summary"] = {
        "skills_registered": len(reg.list_skills()),
        "spec_pass_count": sum(1 for x in out["skill_spec_checks"] if x["passed"]),
        "spec_total": len(out["skill_spec_checks"]),
        "e2e_pass_count": sum(1 for x in out["e2e_route_cases"] if x["passed"]),
        "e2e_total": len(out["e2e_route_cases"]),
        "primary_skills_hit": sorted(primary_hits),
        "all_8_skills_hit_as_primary": all_primary_hit,
        "all_8_skills_activated": all_active_hit,
        "execution_states_covered": sorted(state_hits),
        "passed": bool(specs_ok and pd_info["passed"] and e2e_ok and all_primary_hit and all_active_hit),
    }
    out_path = ROOT / "docs" / "reports" / "skill_tests.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    return out


def enrich_with_skill_again(r: dict) -> dict:
    # 首次 enrich 已写入含 Skill 步骤的 trace；重算时剔除旧的 Skill trace 步骤再注入，保证幂等
    from retail_agent.skills import enrich_with_skills
    r["trace"] = [t for t in r.get("trace", []) if "Skill 技能包" not in t.get("step", "")]
    return enrich_with_skills(r)


if __name__ == "__main__":
    res = run_all()
    s = res["summary"]
    print(json.dumps(s, ensure_ascii=False, indent=2))
    print("Progressive disclosure:", json.dumps(res["progressive_disclosure"], ensure_ascii=False))
    for c in res["e2e_route_cases"]:
        print(f"  [{'PASS' if c['passed'] else 'FAIL'}] {c['label']} -> 主技能 {c['primary_skill']} ({c['fallback_level']}, {c['execution_state']})")
    sys.exit(0 if s["passed"] else 1)
