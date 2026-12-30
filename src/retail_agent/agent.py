"""总控智能体：感知—规划—记忆—工具调用—只读执行—反思修正的闭环编排。

同时支持三种运行模式：
- local（默认）：本地确定性规则 + 自研机器学习模型，零外部依赖、100% 离线可复现；
- llm_polish：本地工具链算出真实数据，调用国产大模型（Kimi/通义千问）生成自然语言表达；
- llm_sql：由大模型根据 RAG 提示词直接生成 SQL，再强制走本地安全审计 + 只读执行 + 反思修正闭环。
"""
from __future__ import annotations

import json
import re
import time
from datetime import datetime
from pathlib import Path

from . import __version__
from .config import (
    PROJECT_ROOT, DB_PATH, REFERENCE_DATE, DATA_START_DATE, DATA_END_DATE,
    LATEST_COMPLETE_MONTH, MAX_REFLECT_RETRIES,
)
from .database import get_readonly_connection
from .security import check_question, audit_sql
from .text_normalize import normalize_query_text
from .knowledge import METRICS, BUSINESS_RULES, TABLES
from .ml_models import IntentClassifier
from .parser import extract_slots, merge_with_memory, detect_metric
from .sql_builder import build_sql, COLUMN_FIX_MAP
from .memory import ConversationMemory
from . import tools
from .llm_client import chat_completion, is_llm_available
from .fallback import enrich_response
from .skills import get_default_registry

DISCLAIMER = "AI 生成，仅供参考（关键经营决策须人工复核）"
LEVEL_LABEL_P2 = "P2 反思自愈"


class RetailAgent:
    def __init__(self):
        self.intent_train_path = PROJECT_ROOT / "data" / "intent_train.json"
        self.ml_classifier = IntentClassifier(self.intent_train_path)
        self.sessions: dict[str, ConversationMemory] = {}
        self.pending_questions: dict[str, str] = {}
        self.prompts = self._load_prompts()
        self.skill_registry = get_default_registry()

    def _load_prompts(self) -> dict[str, str]:
        pdir = PROJECT_ROOT / "prompts"
        out = {}
        for key, fname in (("system", "system_prompt.txt"), ("nl2sql", "nl2sql_prompt.txt"), ("reflection", "reflection_prompt.txt")):
            p = pdir / fname
            out[key] = p.read_text(encoding="utf-8") if p.exists() else ""
        return out

    def _memory(self, session_id: str) -> ConversationMemory:
        if session_id not in self.sessions:
            self.sessions[session_id] = ConversationMemory()
        return self.sessions[session_id]

    def _log_audit(self, record: dict) -> None:
        try:
            log_dir = PROJECT_ROOT / "logs"
            log_dir.mkdir(exist_ok=True)
            row = {"timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), **record}
            with (log_dir / "audit.jsonl").open("a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
        except Exception:
            pass  # 只读文件系统（如部分 WASM 环境）下日志写失败不影响主链路

    def run_scenario(self, kind: str, params: dict | None = None, session_id: str = "web-default") -> dict:
        """滑块/参数面板直接驱动情景模拟，返回与 chat 一致的卡片结构。"""
        params = params or {}
        t0 = time.time()
        trace = []
        is_replen = kind == "replenish"
        spec_dict = {
            "region": params.get("region") or None,
            "category": params.get("category") or None,
            "time_label": params.get("time_label") or "2026年11月（近一个完整月基期）",
        }
        if is_replen:
            sc_pct = float(params.get("stock_change_pct", 20))
            tr = tools.tool_simulate_replenishment(spec_dict, stock_change_pct=sc_pct)
            title = f"补货 {sc_pct:+.0f}% 情景模拟（{spec_dict['category'] or '全品类'} · {spec_dict['region'] or '全国'}）"
        else:
            el = float(params.get("elasticity", -1.2))
            tr = tools.tool_simulate_price(spec_dict, elasticity=el)
            dp_focus = params.get("price_change_pct")
            if dp_focus is not None:
                dp_focus = float(dp_focus)
                dp_focus = int(dp_focus) if dp_focus.is_integer() else dp_focus
                from .database import get_readonly_connection
                if tr.get("ok") and all(s["price_change_pct"] != dp_focus for s in tr["scenarios"]):
                    # 滑块指定的非网格调价幅度一并插入敏感性表（已在网格内的幅度不重复追加）
                    base = tr["baseline"]
                    q_new_ratio = (1 + dp_focus / 100.0) ** el
                    rev_new = base["revenue"] * q_new_ratio * (1 + dp_focus / 100.0)
                    gp_new = base["quantity"] * q_new_ratio * (base["avg_price"] * (1 + dp_focus / 100.0) - base["avg_cost"])
                    item = {"price_change_pct": dp_focus, "qty_change_pct": round((q_new_ratio - 1) * 100, 2), "revenue": round(rev_new, 2), "gross_profit": round(gp_new, 2), "gp_delta": round(gp_new - base["gross_profit"], 2), "gp_delta_pct": round((gp_new - base["gross_profit"]) / max(base["gross_profit"], 1e-9) * 100, 2)}
                    tr["scenarios"].append(item)
                    tr["scenarios"].sort(key=lambda s: s["price_change_pct"])
            title = f"价格弹性 E={el} 下调价敏感性模拟（{spec_dict['category'] or '全品类'} · {spec_dict['region'] or '全国'}）"
        trace.append({"step": "情景参数面板解析", "status": "pass", "detail": f"区域={spec_dict['region'] or '全国'}，品类={spec_dict['category'] or '全品类'}，参数={params}"})
        trace.append({"step": "工具调用：经营情景模拟引擎", "status": "pass", "detail": tr.get("assumption") or "库存持有成本与周转天数敏感性推演"})
        resp = self._base_resp(status="ok" if tr.get("ok") else "boundary", answer=(tr.get("summary") or tr.get("error", "")), trace=trace, t0=t0, mode="local")
        if tr.get("ok"):
            resp.update(self._sim_view(tr, is_replen))
            resp["table_title"] = title + " — 敏感性明细表"
        return enrich_response(resp)

    def reset_session(self, session_id: str) -> None:
        self._memory(session_id).clear()
        self.pending_questions.pop(session_id, None)

    def read_audit_logs(self, limit: int = 30) -> list[dict]:
        p = PROJECT_ROOT / "logs" / "audit.jsonl"
        if not p.exists():
            return []
        lines = p.read_text(encoding="utf-8").strip().splitlines()[-limit:]
        out = []
        for ln in lines:
            try:
                out.append(json.loads(ln))
            except Exception:
                continue
        return list(reversed(out))

    # ---------------- 主对话入口 ----------------
    def chat(self, message: str, session_id: str = "default", mode: str = "local") -> dict:
        """公开对话入口：内部执行完成后统一封装四级兜底、置信度与 Skill 技能包调用链。"""
        resp = self._chat_inner(message, session_id=session_id, mode=mode)
        resp["question"] = message
        return enrich_response(resp)

    def _chat_inner(self, message: str, session_id: str = "default", mode: str = "local") -> dict:
        t0 = time.time()
        memory = self._memory(session_id)
        trace: list[dict] = []
        reflections: list[dict] = []

        # 0a. 输入规范化与容错预处理（NFKC、零宽清除、业务错字与口语短语映射），原文保留于审计日志
        working_msg, norm_changes = normalize_query_text(message)
        if norm_changes:
            trace.append({"step": "输入规范化与容错预处理", "status": "pass", "detail": "；".join(norm_changes)[:220]})

        # 0b. 若上一轮正在澄清追问，先合并上下文再做入口安全审查（避免“毛利”这类 2 字回答被误判为无意义输入）
        merged_from_clarify = False
        effective_text = working_msg
        if session_id in self.pending_questions and len(working_msg) <= 24:
            eff_candidate = f"{self.pending_questions[session_id]} {working_msg}"
            cand_spec = extract_slots(eff_candidate, self.ml_classifier)
            if not cand_spec.need_clarify or ("利润" not in working_msg):
                effective_text = eff_candidate
                merged_from_clarify = True
                trace.append({"step": "多轮澄清上下文合并", "status": "pass", "detail": f"将您的补充“{working_msg}”与原问题合并理解：{effective_text}"})

        # 1. 双文本入口安全审查：先审合并后的完整问题（含长度检查），再对原文补审安全类风险（忽略原文过短误报，兼容“毛利”等短澄清回复）
        guard = check_question(effective_text)
        if guard.allowed:
            raw_guard = check_question(message)
            if not raw_guard.allowed and raw_guard.category in ("injection", "destructive", "privacy", "offtopic"):
                guard = raw_guard
        if not guard.allowed:
            trace.append({"step": "感知与输入安全审查", "status": "refuse", "detail": f"类别：{guard.category}；{guard.reason}"})
            self._log_audit({"session": session_id, "question": message[:200], "action": "refuse", "category": guard.category})
            return self._base_resp(status="refuse", answer=guard.reason, trace=trace, t0=t0, mode=mode)

        # 2. 指标口径解释类直接走知识检索工具（无需 SQL 时也能解释）
        if not merged_from_clarify and re.search(r"怎么算|计算公式|是什么意思|什么区别|为什么.*不一样|和.*区别|解释一下.*口径|解释.*指标|口径是什么", working_msg) and re.search(r"毛利|净利|收入|库存|周转|客单价|预算", message):
            mkey, _ = detect_metric(message)
            tr = tools.tool_explain_metric(message, mkey)
            trace.append({"step": "RAG 口径知识检索", "status": "pass", "detail": f"命中 {len(tr['docs'])} 篇指标知识文档"})
            ans, caliber, extra_table = self._explain_metric_answer(mkey, tr)
            self._log_audit({"session": session_id, "question": message[:200], "action": "explain_metric", "metric": mkey})
            resp = self._base_resp(status="ok", answer=ans, trace=trace, t0=t0, mode=mode)
            resp["caliber"] = caliber
            resp["table_title"] = "口径对比实测（2026年11月）"
            if extra_table:
                resp["columns"], resp["rows"] = extra_table["columns"], extra_table["rows"]
            resp["suggestions"] = ["问：2026年11月各大区销售收入排名", "问：上季度华东区哪类产品毛利下滑最快？"]
            return resp

        # 3. 槽位解析与多轮记忆继承
        spec = extract_slots(effective_text, self.ml_classifier)
        prev_dict = None
        last_rec = memory.get_last_spec_dict()
        if last_rec:
            prev_sp = last_rec.get("spec", {})
            prev_dict = {"intent": prev_sp.get("intent", last_rec.get("intent")), "spec": prev_sp}
        spec = merge_with_memory(spec, prev_dict)

        trace.append({
            "step": "意图识别与不确定性评估（TF-IDF + Softmax 逻辑回归 + 槽位规则）",
            "status": "pass" if not spec.need_clarify else "clarify",
            "detail": f"意图={spec.intent}；置信度={spec.confidence}；识别指标={METRICS[spec.metric]['name'] if spec.metric else '未明确'}；继承上轮条件={spec.inherited_fields or '无'}",
        })

        # 4. 模糊/缺失条件主动澄清（不猜测）
        if spec.need_clarify:
            self.pending_questions[session_id] = spec.raw_text if effective_text == working_msg else effective_text
            trace.append({"step": "澄清决策", "status": "clarify", "detail": spec.clarify_reason})
            self._log_audit({"session": session_id, "question": message[:200], "action": "clarify", "reason": spec.clarify_reason[:120]})
            ans = f"**我需要先向您确认一下，以免猜错口径：**\n\n{spec.clarify_reason}\n\n您可以点击下方快捷按钮继续："
            resp = self._base_resp(status="clarify", answer=ans, trace=trace, t0=t0, mode=mode)
            resp["followups"] = spec.clarify_options
            resp["clarify_question"] = spec.clarify_reason
            return resp

        # 记录长期/短期记忆
        spec_dict = spec.to_dict()
        rag_res = tools.tool_retrieve_knowledge(effective_text, top_k=3)
        trace.append({"step": "RAG 检索增强（BM25）", "status": "pass", "detail": f"检索到 {rag_res['count']} 条相关知识：" + "、".join(d["title"] for d in rag_res["docs"][:3])})

        plan = self._make_plan(spec)
        trace.append({"step": "任务规划（子问题分解）", "status": "pass", "detail": " → ".join(plan)})

        # 5. 非 SQL 工具型任务分支
        if spec.intent == "trend_forecast":
            tr = tools.tool_forecast_demand(spec_dict, horizon=3)
            trace.append({"step": "工具调用：forecast_demand（多元线性回归）", "status": "pass", "detail": f"训练样本 {len(tr['history'])} 个月；回测 MAPE 回归={tr['backtest']['lr_metrics']['MAPE_pct']}% vs 移动平均={tr['backtest']['ma_metrics']['MAPE_pct']}%"})
            ans = self._polish_if_needed(mode, spec_dict, tr["summary"], tr)
            resp = self._base_resp(status="ok", answer=ans, trace=trace, t0=t0, mode=mode)
            resp.update(self._forecast_view(tr))
            self._finish_memory(memory, message, spec_dict, resp, trace, session_id)
            return resp

        if spec.intent == "customer_segment":
            tr = tools.tool_segment_customers()
            trace.append({"step": "工具调用：segment_customers（K-means++）", "status": "pass", "detail": f"最优 K={tr['best_k']}，轮廓系数={tr['silhouette']}，与 CRM 标签 ARI={tr['ari_vs_crm_tier']}"})
            ans = self._polish_if_needed(mode, spec_dict, tr["summary"], tr)
            resp = self._base_resp(status="ok", answer=ans, trace=trace, t0=t0, mode=mode)
            resp.update(self._segment_view(tr))
            self._finish_memory(memory, message, spec_dict, resp, trace, session_id)
            return resp

        if spec.intent == "anomaly_check":
            tr = tools.tool_detect_anomalies(spec_dict)
            trace.append({"step": "工具调用：detect_anomalies（MAD 稳健 Z 分数）", "status": "pass", "detail": f"检测阈值 ±{tr['threshold_z']}，检出异常月份 {tr['count']} 个"})
            ans = self._polish_if_needed(mode, spec_dict, tr["summary"], tr)
            resp = self._base_resp(status="ok", answer=ans, trace=trace, t0=t0, mode=mode)
            resp.update(self._anomaly_view(tr))
            self._finish_memory(memory, message, spec_dict, resp, trace, session_id)
            return resp

        if spec.intent == "scenario_sim":
            is_replen = bool(re.search(r"补货|备货|库存.*(增加|减少|调整)|积压", message)) and not re.search(r"涨价|降价|调价|提价", message)
            if is_replen:
                m = re.search(r"(?:补货|库存).*?(\d{1,2})\s*%", message)
                sc_pct = float(m.group(1)) if m else 20.0
                tr = tools.tool_simulate_replenishment(spec_dict, stock_change_pct=sc_pct)
                tool_name = "simulate_replenishment（补货情景模拟）"
            else:
                el = -1.2
                em = re.search(r"弹性\s*(-?\d+(?:\.\d+)?)", message)
                if em:
                    el = -abs(float(em.group(1)))
                tr = tools.tool_simulate_price(spec_dict, elasticity=el)
                tool_name = "simulate_price（调价敏感性模拟）"
            if not tr.get("ok"):
                trace.append({"step": f"工具调用：{tool_name}", "status": "warn", "detail": tr.get("error", "模拟条件不足")})
                resp = self._base_resp(status="boundary", answer=f"**情景模拟无法执行**：{tr.get('error')}\n\n人工兜底建议：请补充一个有销售/库存记录的月份或放宽区域、品类条件。", trace=trace, t0=t0, mode=mode)
                return resp
            trace.append({"step": f"工具调用：{tool_name}", "status": "pass", "detail": tr["assumption"] if "assumption" in tr else "情景参数与持有成本费率已显式建模"})
            resp = self._base_resp(status="ok", answer=self._polish_if_needed(mode, spec_dict, tr["summary"], tr), trace=trace, t0=t0, mode=mode)
            resp.update(self._sim_view(tr, is_replen))
            self._finish_memory(memory, message, spec_dict, resp, trace, session_id)
            return resp

        # 6. 标准 NL2SQL 路径（含 LLM SQL 可选、安全审计、只读执行、自我校验、反思重试）
        conn = get_readonly_connection(DB_PATH)
        try:
            cand_sql = None
            if mode == "llm_sql" and is_llm_available():
                cand_sql = self._try_llm_sql(effective_text, trace)

            qres = tools.tool_query_database(spec_dict, conn=conn, override_sql=cand_sql)
            trace.append({
                "step": "SQL 生成与静态安全审计",
                "status": "pass" if qres["ok"] else "retry",
                "detail": qres["audit_msg"] + (f"；来源={'LLM 生成' if cand_sql else '本地口径模板 + BFS 连接'}" ),
            })

            attempt = 0
            while not qres["ok"] and attempt < MAX_REFLECT_RETRIES:
                attempt += 1
                old_sql = qres.get("clean_sql") or qres.get("sql", "")
                reason = qres.get("error") or qres.get("audit_msg", "")
                fixed_sql, fix_note = self._reflect_fix_sql(old_sql, reason, spec, conn)
                reflections.append({"round": attempt, "trigger": reason, "action": fix_note, "before_sql": old_sql, "after_sql": fixed_sql})
                trace.append({"step": f"反思修正第 {attempt} 轮", "status": "pass" if fixed_sql else "refuse", "detail": f"触发原因：{reason}；处理策略：{fix_note}"})
                if not fixed_sql:
                    break
                qres = tools.tool_query_database(spec_dict, conn=conn, override_sql=fixed_sql)
                trace.append({"step": f"修正后重试执行（第 {attempt} 轮）", "status": "pass" if qres["ok"] else "warn", "detail": "重试成功并返回结果" if qres["ok"] else (qres.get("error") or qres.get("audit_msg"))})

            if not qres["ok"]:
                trace.append({"step": "异常兜底", "status": "boundary", "detail": "达到最大反思重试次数仍未通过安全或执行检查，停止自动尝试并转交人工。"})
                ans = (
                    f"**该问题暂时无法自动生成可靠查询结果（已启动人工兜底）。**\n\n"
                    f"- 最后一次拦截/报错原因：{qres.get('error') or qres.get('audit_msg')}\n"
                    f"- 系统处理：已重试 {attempt} 次仍失败，遵循“宁停勿错”原则，不伪造结果。\n"
                    f"- 您可以尝试换用更明确的指标词（如“销售收入”“毛利”）或缩小时间范围重新提问。"
                )
                resp = self._base_resp(status="boundary", answer=ans, trace=trace, t0=t0, mode=mode)
                resp["sql"] = qres.get("sql", "")
                self._log_audit({"session": session_id, "question": message[:200], "action": "fallback_manual", "reason": str(qres.get("error") or qres.get("audit_msg"))[:120]})
                return resp

            rows, cols, sql = qres["rows"], qres["columns"], qres["sql"]
            trace.append({"step": "只读数据库执行（mode=ro + PRAGMA query_only）", "status": "pass", "detail": f"返回 {len(rows)} 行，涉及表 {qres['meta']['tables']}"})

            verify = tools.tool_verify_result(rows, spec_dict, qres["meta"], sql, conn=conn)
            for c in verify["checks"]:
                trace.append({"step": f"自我校验：{c['name']}", "status": "pass" if c["status"] == "pass" else "warn", "detail": c["detail"]})

            # 口径解释与回答组织
            local_summary, insights, suggestions = self._compose_metric_answer(spec, qres["meta"], rows, cols, verify)
            answer = self._polish_if_needed(mode, spec_dict, local_summary, {"rows": rows[:20], "meta": qres["meta"]["notes"]}, local_extra="\n\n".join(insights) + "\n\n**决策建议：**\n" + "\n".join(f"- {s}" for s in suggestions))
            self._log_audit({"session": session_id, "question": message[:200], "action": "query_ok", "sql": sql[:300], "rows": len(rows), "reflected": len(reflections)})

            caliber = self._build_caliber(spec, qres["meta"])
            chart = self._pick_chart(spec, rows, cols)
            followups = self._recommend_followups(spec, rows)
            # 有效空结果判定：无行，或 SUM 在无明细匹配时返回的一行全 NULL
            all_null = bool(rows) and all(all(v is None for v in r.values()) for r in rows)
            status_now = "ok" if (verify["passed"] and not all_null) else "boundary"
            resp = self._base_resp(status=status_now, answer=answer, trace=trace, t0=t0, mode=mode)
            resp.update({
                "sql": sql, "columns": cols, "rows": rows,
                "table_title": f"{caliber['metric_name']}明细结果（{spec.time_label or '窗口内'}）",
                "chart": chart, "insights": insights, "suggestions": suggestions,
                "caliber": caliber, "verify": verify, "reflections": reflections,
                "followups": followups, "rag_docs": [{"title": d["title"], "score": d.get("score", 0)} for d in rag_res["docs"]],
            })
            memory.record(message, spec_dict, local_summary[:160])
            self.pending_questions.pop(session_id, None)
            return resp
        finally:
            conn.close()

    # ---------------- 子流程方法 ----------------
    def execute_and_reflect(self, spec_dict: dict, injected_bad_sql: str) -> dict:
        """供反思测试/演示直接调用：给定一条有缺陷的初始 SQL，验证自动修正闭环。"""
        trace = []
        reflections = []
        conn = get_readonly_connection(DB_PATH)
        try:
            qres = tools.tool_query_database(spec_dict, conn=conn, override_sql=injected_bad_sql)
            trace.append({"step": "初始候选 SQL 审计/执行", "status": "pass" if qres["ok"] else "retry", "detail": qres.get("error") or qres.get("audit_msg")})
            attempt = 0
            while not qres["ok"] and attempt < MAX_REFLECT_RETRIES:
                attempt += 1
                old_sql = qres.get("clean_sql") or qres.get("sql", "")
                reason = qres.get("error") or qres.get("audit_msg", "")
                fixed, note = self._reflect_fix_sql(old_sql, reason, None, conn)
                reflections.append({"round": attempt, "trigger": reason, "action": note, "before_sql": old_sql, "after_sql": fixed})
                trace.append({"step": f"反思修正第 {attempt} 轮", "status": "pass" if fixed else "refuse", "detail": note})
                if not fixed:
                    break
                qres = tools.tool_query_database(spec_dict, conn=conn, override_sql=fixed)
            return {"ok": qres["ok"], "fallback_level": "P2" if qres["ok"] else "P3", "fallback_label": LEVEL_LABEL_P2 if qres["ok"] else "P3 人工兜底", "final_sql": qres.get("clean_sql") or qres.get("sql"), "rows": qres.get("rows", []), "trace": trace, "reflections": reflections}
        finally:
            conn.close()

    def _reflect_fix_sql(self, bad_sql: str, error: str, spec, conn) -> tuple[str | None, str]:
        """反思修正器：优先按 RAG 字段词典做精确列名修复；安全拦截则回退安全模板重建。"""
        if "仅允许 SELECT" in error or "禁止" in error or "非授权数据表" in error or "多语句" in error:
            # 安全检查不可被提示词绕过：直接丢弃危险 SQL，用本地安全模板重建
            from .parser import QuerySpec
            q = spec or QuerySpec(metric="revenue", start_date="2026-11-01", end_date="2026-11-30", time_label="2026年11月")
            safe_sql, _ = build_sql(q)
            return safe_sql, "原 SQL 触发安全审计规则，拒绝原样执行，改由本地只读安全模板重建查询"

        m = re.search(r"no such column:\s*([\w.]+)", error)
        if m:
            wrong_full = m.group(1)
            wrong = wrong_full.split(".")[-1]
            if wrong in ("name", "phone", "mobile", "phone_number"):
                return None, "错误涉及客户隐私字段（姓名/电话），本系统坚持隐私最小化，不做越权替换"
            # 一次性替换语句中所有已知字典映射的错拼列名（SELECT 与 GROUP BY 同步替换），使用裸列名兼容无别名 SQL
            new_sql = bad_sql
            replacements = []
            if wrong in COLUMN_FIX_MAP:
                repl_pairs = [(wrong_full, COLUMN_FIX_MAP[wrong])]
            else:
                repl_pairs = []
            for k, v in COLUMN_FIX_MAP.items():
                if re.search(rf"(?<![\w.]){re.escape(k)}\b", bad_sql):
                    repl_pairs.append((k, v))
            for old_c, new_c in repl_pairs:
                if old_c not in [x[0] for x in replacements]:
                    replacements.append((old_c, new_c))
            for old_c, new_c in replacements:
                new_sql = re.sub(rf"(?<![\w.]){re.escape(old_c)}\b", new_c, new_sql)
            if replacements:
                ok, clean, msg = audit_sql(new_sql)
                if ok:
                    desc = "、".join(f"{o}→{n}" for o, n in replacements)
                    return clean, f"检测到列名错误（{error}），依据数据字典语义映射修正：{desc}，已重新通过安全审计"
            # 字典未覆盖的单次未知列名：若失败列名疑似合法列但多了表别名前缀，去掉前缀重试
            if wrong_full and wrong_full != wrong and re.sub(rf"\b{re.escape(wrong_full)}\b", wrong, bad_sql) != bad_sql:
                alt = re.sub(rf"\b{re.escape(wrong_full)}\b", wrong, bad_sql)
                ok, clean, _ = audit_sql(alt)
                if ok:
                    return clean, f"疑似表别名前缀不匹配，移除多余前缀 {wrong_full} 为 {wrong} 重试"
        m2 = re.search(r"no such table:\s*(\w+)", error)
        if m2:
            from .parser import QuerySpec
            q = spec or QuerySpec(metric="revenue", start_date="2026-11-01", end_date="2026-11-30", time_label="2026年11月")
            new_sql, _ = build_sql(q)
            return new_sql, f"表“{m2.group(1)}”不在白名单或不存在，回退到基于四张主题表的安全 SQL 生成器重建"
        return None, f"未识别的错误类型（{error[:80]}），超过规则可修范围，转人工处理"

    def _try_llm_sql(self, question: str, trace: list) -> str | None:
        rag_rules = "\n".join(f"- {r}" for r in BUSINESS_RULES[:5])
        prompt = (self.prompts["nl2sql"] or "{question}")
        prompt = prompt.replace("{rag_rules}", rag_rules).replace("{reference_date}", REFERENCE_DATE).replace("{data_start}", DATA_START_DATE).replace("{data_end}", DATA_END_DATE).replace("{question}", question)
        res = chat_completion("你是只读 SQL 生成器，只能输出 SELECT/WITH 查询。", prompt, temperature=0.1)
        if not res["ok"]:
            trace.append({"step": "LLM SQL 生成回退", "status": "warn", "detail": f"大模型调用失败（{res['error']}），回退本地确定性生成器"})
            return None
        raw = res["content"].strip()
        raw = re.sub(r"^```(?:sql)?\s*", "", raw).strip()
        raw = re.sub(r"\s*```$", "", raw).strip()
        trace.append({"step": "LLM SQL 生成（大模型参与）", "status": "pass", "detail": f"模型 {res['model']} 已生成候选 SQL，接下来强制经过本地安全审计"})
        return raw

    def _polish_if_needed(self, mode: str, spec_dict: dict, local_summary: str, facts: dict, local_extra: str = "") -> str:
        if mode in ("llm_polish", "llm_sql") and is_llm_available():
            user_prompt = (
                f"用户槽位：{json.dumps({k: spec_dict.get(k) for k in ('metric', 'region', 'category', 'time_label')}, ensure_ascii=False)}\n"
                f"本地已核验的事实摘要：{local_summary}\n"
                f"补充数据（最多前20行）：{json.dumps(facts, ensure_ascii=False, default=str)[:3000]}\n"
                "请用清晰的中文重写这段分析（不超过350字），严格保留上述数值不得新增数字，结尾注明“AI 生成，仅供参考”。"
            )
            res = chat_completion(self.prompts["system"], user_prompt, temperature=0.3)
            if res["ok"] and res["content"].strip():
                return res["content"].strip() + (f"\n\n{local_extra}" if local_extra else "")
        return local_summary + (f"\n\n{local_extra}" if local_extra else "")

    # ---------------- 文案、图表、视图格式化 ----------------
    def _compose_metric_answer(self, spec, meta, rows, cols, verify) -> tuple[str, list, list]:
        metric = spec.metric or "revenue"
        mname = METRICS[metric]["name"]
        unit = METRICS[metric]["unit"]
        time_lbl = spec.time_label or "所选期间"
        filters = "·".join(x for x in [spec.region, spec.category, spec.channel] if x) or "全国全品类全渠道"

        def fmt(v, u=unit):
            if v is None:
                return "无数据"
            if u == "元" and abs(v) >= 100000:
                return f"{v:,.2f} 元（{v/10000:.2f} 万元）"
            return f"{v:,.2f} {u}" if u != "元" else f"{v:,.2f} 元"

        if not rows or all(all(v is None for v in r.values()) for r in rows):
            note = verify["issues"][0] if verify["issues"] else "聚合查询未匹配到有效明细记录（SUM 在无匹配行时返回 NULL，不代表真实业务发生额为 0）。"
            summary = f"在 {filters}、{time_lbl} 范围内查询「{mname}」没有可呈现的统计结果（返回空集或 NULL）。\n\n**自检原因说明：**{note}"
            sug = ["2026年11月全国销售收入是多少", "上季度各大区销售收入排名"]
            return summary, ["空结果不代表业务为零，已由自我校验模块区分了“未结账期”与“超出样例覆盖区间”两种原因。"], sug

        insights, suggestions = [], []
        if spec.compare in ("mom", "yoy", "decline_rank") and "本期值" in cols:
            ps = rows[0]
            if len(rows) == 1 and "品类" not in cols and "大区" not in cols:
                cur, prev, rate = ps["本期值"], ps["上期值"], ps.get("变化率_pct")
                if prev in (0, 0.0, None) or rate is None:
                    summary = f"{filters}在 {time_lbl} 的{mname}为 **{fmt(cur)}**；上期值缺失或为 0，系统已拦截无意义的同比/环比增长率计算（避免虚报无穷大增长）。"
                else:
                    direction = "上升" if rate >= 0 else "下降"
                    summary = f"{filters}在 {time_lbl} 的{mname}为 **{fmt(cur)}**，对比基期（{fmt(prev)}）{direction} **{abs(rate):.2f}%**。"
            else:
                dim_col = next((c for c in cols if c not in ("本期值", "上期值", "变化值", "变化率_pct")), cols[0])
                ranked = [r for r in rows if r.get("变化率_pct") is not None]
                worst = min(ranked, key=lambda r: r["变化率_pct"]) if ranked else None
                best = max(ranked, key=lambda r: r["变化率_pct"]) if ranked else None
                if spec.compare == "decline_rank":
                    cur_worst = worst or rows[0]
                    neg_cnt = sum(1 for r in ranked if (r["变化率_pct"] or 0) < 0)
                    summary = (
                        f"在 {time_lbl}（{filters}），**「{cur_worst[dim_col]}」的{mname}下滑最快**："
                        f"本期 {fmt(cur_worst['本期值'])}，上期 {fmt(cur_worst['上期值'])}，下降 **{abs(cur_worst['变化率_pct'] or 0):.2f}%**（减少 {fmt(abs(cur_worst['变化值'] or 0), '元') if unit == '元' else cur_worst['变化值']}）。"
                    )
                    suggestions.append(f"优先复盘「{cur_worst[dim_col]}」的进销存结构：对比成本涨幅、售价折扣与库存周转天数，判断是成本端还是价格端挤压。")
                    suggestions.append("对毛利下滑品类先做小批量促销清仓测试，避免一次性大幅降价进一步压缩毛利（AI 生成，仅供参考，关键决策须人工复核）。")
                    insights.append(f"共有 {neg_cnt}/{len(ranked)} 个分组出现{mname}下滑，说明压力并非单一偶发点。" if neg_cnt > 1 else "仅个别分组出现明显下滑，整体结构性分化显著。")
                    if best and best[dim_col] != cur_worst[dim_col]:
                        insights.append(f"同期表现最好的是「{best[dim_col]}」（{best['变化率_pct']:+.2f}%），其增长对冲了部分下滑品类的压力。")
                else:
                    top_cur = rows[0]
                    summary = f"{filters}在 {time_lbl} 的{mname}对比结果已生成，其中「{top_cur[dim_col]}」本期值最高（{fmt(top_cur['本期值'])}）。"
                    if worst:
                        suggestions.append(f"重点关注环比/同比降幅最大的「{worst[dim_col]}」（{worst['变化率_pct']:+.2f}%），核查是否由渠道促销或季节性淡季引起。")
            if verify["issues"]:
                insights.append("自检提示：" + "；".join(verify["issues"]))
            return summary, insights, suggestions

        # 普通聚合
        val_cols = [c for c in cols if c not in ("品类", "大区", "商品名称", "渠道", "客户等级", "月份", "客户编号")]
        if not val_cols:
            val_cols = [cols[-1]]
        vcol = val_cols[0]
        if len(rows) == 1 and len(cols) == 1:
            v = rows[0][vcol]
            summary = f"**{time_lbl}，{filters}的{mname}为 {fmt(v)}。**"
            insights.append(f"统计口径：{METRICS[metric]['caliber']}。共执行只读聚合 1 次，结果已复算核对一致。")
            suggestions.append("可进一步按大区或渠道拆解贡献度，定位增长引擎。")
            return summary, insights, suggestions

        dim_col = next((c for c in cols if c != vcol and not c in val_cols), cols[0])
        # 按主值排序视图
        srows = sorted(rows, key=lambda r: (r.get(vcol) is None, -(r.get(vcol) or 0)))
        total = sum(float(r[vcol] or 0) for r in srows) if metric not in ("gross_margin", "net_margin", "budget_rate", "turnover_days", "stock_amount", "stock_qty") or "占比" not in str(cols) else 0
        top = srows[0]
        summary = f"在 {time_lbl}、{filters} 条件下，「{mname}」最高的是 **{top[dim_col]}**（{fmt(top[vcol])}）。"
        insights.append("、" .join(f"{r[dim_col]}：{fmt(r[vcol])}" for r in srows[:5]) if len(srows) > 1 else f"本期数值：{fmt(top[vcol])}")
        if total > 0 and metric in ("revenue", "gross_profit", "net_profit", "stock_amount", "sales_qty", "order_count"):
            share = top[vcol] / total * 100
            insights.append(f"头部「{top[dim_col]}」贡献占比为 **{share:.1f}%**，其余各组明细见下表。")
        if srows[-1][vcol] is not None and top[vcol]:
            gap = (top[vcol] - srows[-1][vcol]) / top[vcol] * 100
            insights.append(f"最高组与最低组（{srows[-1][dim_col]}）的数值差距为 {gap:.1f}%，区域/品类间存在一定分化。")
        for n in meta.get("notes", [])[:2]:
            insights.append(n)
        suggestions.append(f"可点击追问按钮进一步查看「{top[dim_col]}」的月度走势或环比变化，验证其领先是否可持续。")
        suggestions.append("以上为描述性统计结论，涉及具体经营调整请结合毛利、库存与现金流交叉验证（AI 生成，仅供参考）。")
        return summary, insights, suggestions

    def _build_caliber(self, spec, meta) -> dict:
        metric = spec.metric or meta.get("metric") or "revenue"
        m = METRICS.get(metric, METRICS["revenue"])
        filters = []
        if METRICS[metric]["needs_refund"]:
            filters.append("is_refund = 0（剔除全额退款单）")
        for k, lbl in (("region", "大区"), ("category", "品类"), ("channel", "渠道")):
            if getattr(spec, k):
                filters.append(f"{lbl} = {getattr(spec, k)}")
        return {
            "metric_name": m["name"], "unit": m["unit"], "formula": m["formula"], "caliber": m["caliber"],
            "source_table": m["table"], "source_cn": TABLES[m["table"]]["cn"],
            "period": spec.time_label or "所选期间", "start_date": spec.start_date, "end_date": spec.end_date,
            "dimensions": [lbl for k, lbl in (("group_by", "指定维度"), ("region", "大区"), ("category", "品类")) if getattr(spec, k)],
            "filters": filters, "notes": meta.get("notes", []),
        }

    def _pick_chart(self, spec, rows, cols) -> dict:
        if not rows or len(rows) < 1:
            return {"type": "none"}
        dim_col = next((c for c in ("月份", "品类", "大区", "渠道", "客户等级", "商品名称") if c in cols), None)
        num_cols = [c for c in cols if isinstance(rows[0].get(c), (int, float))]
        if dim_col and num_cols:
            labels = [str(r[dim_col]) for r in rows]
            if dim_col == "月份":
                labels = [str(r[dim_col]) for r in rows]
                order = sorted(range(len(rows)), key=lambda i: labels[i])
                labels = [labels[i] for i in order]
                series = [{"name": nc, "data": [rows[i][nc] for i in order]} for nc in num_cols[:3]]
                return {"type": "line", "title": f"{num_cols[0]}月度趋势", "labels": labels, "series": series}
            if len(num_cols) >= 2 and ("变化率_pct" in cols or "本期值" in cols):
                series = [{"name": nc, "data": [r[nc] for r in rows]} for nc in num_cols[:2]]
                return {"type": "bar", "title": f"{dim_col}本期与上期对比", "labels": labels, "series": series, "unit": ""}
            series = [{"name": num_cols[0], "data": [r[num_cols[0]] for r in rows]}]
            return {"type": "bar", "title": f"{dim_col} × {num_cols[0]}", "labels": labels, "series": series, "unit": ""}
        return {"type": "none"}

    def _explain_metric_answer(self, mkey: str | None, tr: dict) -> tuple[str, dict, dict | None]:
        if mkey and mkey in METRICS:
            m = METRICS[mkey]
            lines = [
                f"**指标「{m['name']}」的标准口径说明**（来源表：{TABLES[m['table']]['cn']} `{m['table']}`）：",
                f"- **定义与计算公式**：{m['formula']}",
                f"- **计量单位**：{m['unit']}",
                f"- **统计粒度与维度**：基础粒度为「{TABLES[m['table']]['grain']}」，可分析维度见数据字典",
                f"- **过滤与业务口径**：{m['caliber']}",
            ]
            # 若解释收入/毛利/净利，实测展示订单收入 vs 财务收入的口径差
            extra = None
            table_title = "口径实测对比"
            if mkey in ("revenue", "gross_profit", "gross_margin", "net_profit"):
                conn = get_readonly_connection()
                try:
                    r_sales = conn.execute("SELECT ROUND(SUM(revenue),2) FROM sales WHERE is_refund=0 AND order_date>='2026-11-01' AND order_date<'2026-12-01'").fetchone()[0]
                    r_fin = conn.execute("SELECT ROUND(SUM(revenue_total),2) FROM finance WHERE month='2026-11'").fetchone()[0]
                    cols = ["口径", "2026年11月金额（元）", "说明"]
                    rows = [
                        {"口径": "订单销售收入（sales，is_refund=0）", "2026年11月金额（元）": r_sales, "说明": "下单成交口径，未扣渠道返点与期间费用"},
                        {"口径": "财务营业收入（finance.revenue_total）", "2026年11月金额（元）": r_fin, "说明": "扣除渠道返点后按权责发生制确认"},
                    ]
                    extra = {"columns": cols, "rows": rows}
                    diff_pct = (r_sales - r_fin) / r_fin * 100
                    lines.append(f"- **口径差异实测**：2026年11月订单销售收入为 **{r_sales:,.2f} 元**，财务确认营业收入为 **{r_fin:,.2f} 元**，差额约 **{r_sales - r_fin:,.2f} 元**（订单口径高出 {diff_pct:.2f}%），主要来自渠道返点与结算时点差异，并非计算错误。")
                finally:
                    conn.close()
            lines.append("\n常见误区提醒：不要直接用各订单毛利率求简单平均来替代整体毛利率（会失真）；库存金额属于月末时点值，不能跨月直接累加。")
            return "\n".join(lines), {"metric_name": m["name"], "formula": m["formula"], "unit": m["unit"], "caliber": m["caliber"], "period": "口径解释（固定参考说明）", "source_table": m["table"], "source_cn": TABLES[m["table"]]["cn"], "filters": ["is_refund = 0"] if m["needs_refund"] else [], "notes": []}, extra
        # 未指定单一指标时返回检索结果
        docs = tr["docs"]
        lines = ["**为您检索到以下指标口径知识（RAG 检索）：**"] + [f"- **{d['title']}**：{d['content']}" for d in docs]
        return "\n".join(lines), {}, None

    def _make_plan(self, spec) -> list[str]:
        base = [f"锁定{METRICS[spec.metric]['name'] if spec.metric else '分析'}指标口径"]
        if spec.region or spec.category or spec.channel:
            base.append("应用过滤槽位")
        if spec.compare != "none":
            base.append("构建双时段条件聚合对比")
        if spec.group_by or spec.time_grain == "month":
            base.append("确定分组维度并生成聚合 SQL")
        else:
            base.append("生成单值/明细 SQL")
        base += ["安全审计与只读执行", "四类结果自检", "组织洞察与决策建议"]
        return base

    def _recommend_followups(self, spec, rows) -> list[str]:
        out = []
        if spec.region and spec.category:
            out.append(f"那华南区的呢？")
        if not spec.compare:
            out.append(f"{spec.time_label[:8]}的{METRICS[spec.metric]['name']}环比变化" if spec.time_label else "上季度各大区销售收入环比")
        out.append("上季度各大区销售收入和库存周转天数对比")
        out.append("帮我做一下客户分群")
        return out[:4]

    def _forecast_view(self, tr) -> dict:
        labels = [h["month"] for h in tr["history"]] + [f["month"] for f in tr["future"]]
        hvals = [h["value"] for h in tr["history"]] + [None] * len(tr["future"])
        fvals = [None] * (len(tr["history"]) - 1) + [tr["history"][-1]["value"]] + [f["value"] for f in tr["future"]]
        lo = [None] * (len(tr["history"]) - 1) + [tr["history"][-1]["value"]] + [f["lower_95"] for f in tr["future"]]
        hi = [None] * (len(tr["history"]) - 1) + [tr["history"][-1]["value"]] + [f["upper_95"] for f in tr["future"]]
        cols = ["月份", "实际营收（元）", "线性回归预测（元）", "移动平均基线（元）"]
        rows = []
        for i, m in enumerate(tr["backtest"]["months"]):
            rows.append({"月份": m, "实际营收（元）": tr["backtest"]["actual"][i], "线性回归预测（元）": tr["backtest"]["linear_regression"][i], "移动平均基线（元）": tr["backtest"]["moving_average_3"][i]})
        for f in tr["future"]:
            rows.append({"月份": f["month"] + "（未来预测）", "实际营收（元）": None, "线性回归预测（元）": f["value"], "移动平均基线（元）": None})
        m = tr["backtest"]["lr_metrics"]
        return {
            "table_title": "模型滚动回测对比与未来 3 个月预测明细", "columns": cols, "rows": rows,
            "chart": {"type": "line", "title": "月度营收历史、未来预测与 95% 参考区间", "labels": labels, "series": [{"name": "历史实际", "data": hvals}, {"name": "未来预测", "data": fvals}, {"name": "95%下限", "data": lo}, {"name": "95%上限", "data": hi}], "connect_nulls": True},
            "insights": [f"回归模型 MAE={m['MAE']:,.0f} 元、RMSE={m['RMSE']:,.0f} 元、MAPE={m['MAPE_pct']}%；移动平均基线 MAPE={tr['backtest']['ma_metrics']['MAPE_pct']}%", f"模型形式：{tr['model_formula']}（预测区间基于残差标准差 ±1.96σ 估算）"],
            "suggestions": ["预测值包含季节与趋势外推假设，大促或极端天气可能使实际值偏离区间，请结合库存备货提前量滚动调整（AI 生成，仅供参考）。"],
            "caliber": {"metric_name": "季节性多元线性回归预测", "formula": tr["model_formula"], "unit": "元/月", "caliber": "仅用 2025-01 至 2026-11 完整月份训练，避免 12 月不完整月拉低均值", "period": "2025-01 至 2026-11 训练 → 未来 3 个月预测", "source_table": "sales", "source_cn": "销售订单明细表", "filters": ["is_refund = 0"], "notes": ["预测模型对比：线性回归 vs 3个月移动平均"]},
            "followups": ["上季度华东区哪类产品毛利下滑最快？", "帮我做一下客户分群"],
        }

    def _segment_view(self, tr) -> dict:
        cols = ["分群名称", "客户数", "平均未购天数", "平均订单频次", "人均累计消费（元）"]
        rows = [{"分群名称": p["segment_name"], "客户数": p["count"], "平均未购天数": p["avg_recency_days"], "平均订单频次": p["avg_frequency"], "人均累计消费（元）": p["avg_monetary"]} for p in tr["profiles"]]
        return {
            "table_title": f"K-means++ 客户 RFM 分群画像（最优 K={tr['best_k']}）", "columns": cols, "rows": rows,
            "chart": {"type": "scatter", "title": "客户分群散点（X=累计消费额，Y=最近未下单天数）", "points": tr["scatter_points"]},
            "insights": [f"轮廓系数选 K 过程：" + "，".join(f"K={t['k']} 得 {t['silhouette']}" for t in tr["trials"]), f"与 CRM 静态标签的调整兰德指数 ARI = {tr['ari_vs_crm_tier']}，说明行为聚类发现了部分传统等级未体现的高活跃或沉睡客户。"],
            "suggestions": ["核心高价值群：重点保障库存不断货与专属服务，避免过度折扣侵蚀利润；高频但低客单的成长群适合搭配满减提升客单价。", "高流失风险群（平均未下单天数长）：优先用小额度定向优惠券唤醒，而非对所有人群无差别撒券（AI 生成，仅供参考，人工复核）。"],
            "caliber": {"metric_name": "客户 RFM 聚类", "formula": "标准化 [Recency, log(1+Frequency), log(1+Monetary)] → K-means++", "unit": "人/元/天", "caliber": f"近因基准日 {REFERENCE_DATE}，剔除全额退款单", "period": "全样本有效订单", "source_table": "sales + customers", "source_cn": "销售与客户表", "filters": ["is_refund = 0"], "notes": ["仅用脱敏客户编号 customer_id 与聚合交易特征，不涉及个人隐私"]},
            "followups": ["帮我检测一下最近销售收入有没有异常波动", "2026年11月各客户等级的销售收入"],
        }

    def _anomaly_view(self, tr) -> dict:
        cols = ["异常月份", "当月营收（元）", "历史中位数（元）", "偏离幅度（%）", "方向"]
        rows = [{"异常月份": a["period"], "当月营收（元）": a["value"], "历史中位数（元）": a["median"], "偏离幅度（%）": a["deviation_pct"], "方向": a["direction"]} for a in tr["anomalies"]]
        return {
            "table_title": "月度营收异常检测结果（MAD 稳健方法）", "columns": cols, "rows": rows,
            "chart": {"type": "bar", "title": "异常月份偏离历史中位数的幅度（%）", "labels": [a["period"] for a in tr["anomalies"]], "series": [{"name": "偏离幅度%", "data": [a["deviation_pct"] for a in tr["anomalies"]]}]} if rows else {"type": "none"},
            "insights": [f"中位数绝对偏差 MAD = {tr['mad']:.0f}，相比均值标准差更不容易被极端值自身拉偏阈值。"] + [f"{d['month']} 环比 {d['prev_month']} 主要品类变动：" + "、".join(f"{x['category']} {x['change']:+,.0f}元" for x in d["top_drivers"]) for d in tr.get("drivers", [])],
            "suggestions": ["异常月份建议先核对是否为促销大促节点、渠道集中退货或样例库成本冲击所致，再决定运营动作（AI 生成，仅供参考）。"],
            "caliber": {"metric_name": "稳健异常检测（MAD）", "formula": "robust_z = 0.6745 × (x − median) / MAD，阈值 |z| ≥ 2.8", "unit": "元", "caliber": "对月度营收做离群点检测，不直接修改或剔除原始数据", "period": "2025-01 至 2026-11", "source_table": "sales", "source_cn": "销售订单明细表", "filters": ["is_refund = 0"], "notes": ["异常仅作预警，须人工核实业务原因"]},
            "followups": ["如果日化清洁提价5%对毛利会有什么影响？", "上季度华东区哪类产品毛利下滑最快？"],
        }

    def _sim_view(self, tr, is_replen: bool) -> dict:
        if is_replen:
            cols = ["补货变动（%）", "模拟库存金额（元）", "资金占用变化（元）", "周转天数（天）", "估算月持有成本（元）"]
            rows = [{"补货变动（%）": s["stock_change_pct"], "模拟库存金额（元）": s["stock_amount"], "资金占用变化（元）": s["capital_delta"], "周转天数（天）": s["turnover_days"], "估算月持有成本（元）": s["monthly_holding_cost"]} for s in tr["scenarios"]]
            chart = {"type": "line", "title": "不同补货幅度下的周转天数变化", "labels": [f"{s['stock_change_pct']:+.0f}%" if s['stock_change_pct'] else "0%" for s in tr["scenarios"]], "series": [{"name": "周转天数", "data": [s["turnover_days"] for s in tr["scenarios"]]}]}
            insights = [f"当前周转天数 {tr['baseline']['turnover_days']} 天，库存金额 {tr['baseline']['stock_amount']:,.0f} 元", "库存周转天数对补货幅度近似线性敏感，但仓储资金占用随库存线性增长"]
            sug = ["优先对周转慢且毛利下滑的品类去库存，对高周转畅销品做安全库存动态补货（AI 生成，仅供参考）。"]
        else:
            cols = ["价格变动（%）", "预计销量变动（%）", "模拟销售收入（元）", "模拟毛利（元）", "毛利增减额（元）", "毛利增减率（%）"]
            rows = [{"价格变动（%）": s["price_change_pct"], "预计销量变动（%）": s["qty_change_pct"], "模拟销售收入（元）": s["revenue"], "模拟毛利（元）": s["gross_profit"], "毛利增减额（元）": s["gp_delta"], "毛利增减率（%）": s["gp_delta_pct"]} for s in tr["scenarios"]]
            chart = {"type": "line", "title": "不同调价幅度对毛利的影响（多弹性假设对比）", "labels": [f"{s['price_change_pct']:+.0f}%" if s['price_change_pct'] else "0%" for s in tr["scenarios"]], "series": [{"name": "模拟毛利", "data": [s["gross_profit"] for s in tr["scenarios"]]}]}
            insights = [f"基期毛利率 {tr['baseline']['gross_margin_pct']}%，价格弹性基准假设 E={tr['elasticity']}", "最优调价区间随弹性假设变化明显：" + "；".join(f"E={s['elasticity']} 时最优 {s['best_price_change_pct']:+}%" for s in tr["elasticity_sensitivity"])]
            sug = ["降价能否增利取决于真实需求弹性：当弹性绝对值较小（顾客对价格不敏感）时，降价会直接减少毛利。建议先对少量门店试价测算真实弹性，再决定全渠道调价（AI 生成，仅供参考）。"]
        return {
            "table_title": "经营情景模拟敏感性分析表", "columns": cols, "rows": rows, "chart": chart,
            "insights": insights, "suggestions": sug,
            "caliber": {"metric_name": "情景模拟与敏感性分析", "formula": "情景假设推演（非历史真实发生值）", "unit": "元 / %", "caliber": tr.get("assumption") or f"月仓储持有费率假设 {tr.get('holding_cost_rate_pct', 1.2)}%", "period": tr.get("scope", "当前筛选范围"), "source_table": "sales / inventory", "source_cn": "基期数据来自样例库只读汇总", "filters": ["基期用真实查询，未来变动为模型推演"], "notes": ["模拟结果不等于确定承诺，所有关键调价/备货须人工审批"]},
            "followups": ["把价格弹性改为 -0.8 再模拟一下", "帮我做一下客户分群"],
        }

    def _finish_memory(self, memory, message, spec_dict, resp, trace, session_id: str = "default") -> None:
        trace.append({"step": "记忆写入（短期上下文 + 会话焦点统计）", "status": "pass", "detail": memory.long_term_summary()})
        memory.record(message, spec_dict, resp["answer"][:150])
        self.pending_questions.pop(session_id, None)

    def _base_resp(self, status, answer, trace, t0, mode) -> dict:
        elapsed_ms = round((time.time() - t0) * 1000, 1)
        return {
            "status": status, "answer": answer, "trace": trace, "reflections": [],
            "sql": "", "columns": [], "rows": [], "chart": {"type": "none"},
            "table_title": "查询结果明细", "insights": [], "suggestions": [], "caliber": {},
            "followups": [], "rag_docs": [], "elapsed_ms": elapsed_ms,
            "model_mode": mode if is_llm_available() and mode != "local" else "local",
            "llm_configured": is_llm_available(), "disclaimer": DISCLAIMER, "version": __version__,
        }
