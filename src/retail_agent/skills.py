"""Agent Skill 技能包注册中心与渐进式披露（Progressive Disclosure）运行时。

区别于普通原子工具（Tool，Python 函数）与静态提示词（Prompt，txt 模板），
本模块实现业界标准 Agent Skills 机制：
- 每个业务技能是一个独立目录 `skills/<skill-name>/`，内含标准 `SKILL.md`；
- `SKILL.md` 顶部为 YAML frontmatter（`name`、`description`、`allowed-tools`、`prompts`、`triggers` 等），
  正文为标准操作流程（SOP）、工具契约、安全红线与自检清单；
- 技能目录还可附带 `references/*.md` 深层参考资料；
- 运行时分三级渐进加载（L1 元数据目录 → L2 命中技能的完整正文 → L3 按需引用附件），
  避免一次性把所有技能说明书塞进模型上下文，并保证本地 Python 与浏览器 Pyodide WASM 环境均可直接读取。
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from .config import PROJECT_ROOT

# 展示优先级：核心业务技能 → 质量/表达 → 决策推演与算法建模 → 横向安全守门
DISPLAY_ORDER = [
    "nl2sql-attribution",
    "metric-caliber-qa",
    "sql-verify-reflection",
    "chart-insight-report",
    "scenario-simulation",
    "forecast-anomaly",
    "customer-segmentation",
    "security-boundary-guard",
]


def _resolve_skills_root(explicit: Path | None = None) -> Path:
    if explicit is not None:
        return Path(explicit)
    env_dir = os.environ.get("RETAIL_SKILLS_DIR")
    candidates = []
    if env_dir:
        candidates.append(Path(env_dir))
    candidates.extend([PROJECT_ROOT / "skills", Path.cwd() / "skills"])
    for c in candidates:
        try:
            if c.is_dir() and any(c.glob("*/SKILL.md")):
                return c
        except OSError:
            continue
    return PROJECT_ROOT / "skills"


def _strip_quotes(val: str) -> str:
    v = val.strip()
    if len(v) >= 2 and v[0] == v[-1] and v[0] in ("'", '"'):
        return v[1:-1]
    return v


def parse_frontmatter(text: str) -> tuple[dict[str, str], str]:
    """纯标准库解析 SKILL.md 的 YAML frontmatter（支持扁平 key: value 标量），返回 (元数据, 正文)。

    不依赖 PyYAML，保证在 Pyodide WASM 无第三方 YAML 包的沙箱中同样可用。
    """
    norm = text.replace("\r\n", "\n")
    if not norm.startswith("---\n"):
        return {}, norm
    end = norm.find("\n---\n", 4)
    if end == -1:
        return {}, norm
    fm_block = norm[4:end]
    body = norm[end + 5:]
    meta: dict[str, str] = {}
    for line in fm_block.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or ":" not in line:
            continue
        key, val = line.split(":", 1)
        meta[key.strip()] = _strip_quotes(val)
    return meta, body


def _split_csv(val: str) -> list[str]:
    return [x.strip() for x in (val or "").split(",") if x.strip()]


@dataclass
class Skill:
    name: str
    title: str
    description: str
    version: str
    allowed_tools: list[str]
    prompts: list[str]
    category: str
    core_function: str
    triggers: list[str]
    path: str  # 相对仓库根目录路径，例如 skills/nl2sql-attribution/SKILL.md
    raw: str  # 完整 SKILL.md 原文
    body: str  # frontmatter 之后的 Markdown 正文
    sections: list[str] = field(default_factory=list)
    references: list[str] = field(default_factory=list)

    @classmethod
    def from_file(cls, md_path: Path, skills_root: Path) -> "Skill":
        raw = md_path.read_text(encoding="utf-8")
        meta, body = parse_frontmatter(raw)
        title = meta.get("name", md_path.parent.name)
        for line in body.splitlines():
            if line.startswith("# "):
                heading = line[2:].strip()
                title = re.sub(r"（[a-z0-9-]+）\s*$", "", heading).strip() or heading
                break
        rel_md = f"skills/{md_path.parent.name}/SKILL.md"
        ref_dir = md_path.parent / "references"
        refs = []
        if ref_dir.is_dir():
            refs = [f"skills/{md_path.parent.name}/references/{p.name}" for p in sorted(ref_dir.glob("*.md"))]
        sections = [ln[3:].strip() for ln in body.splitlines() if ln.startswith("## ")]
        return cls(
            name=meta.get("name", md_path.parent.name),
            title=title,
            description=meta.get("description", ""),
            version=meta.get("version", "1.0.0"),
            allowed_tools=_split_csv(meta.get("allowed-tools", "")),
            prompts=_split_csv(meta.get("prompts", "")),
            category=meta.get("category", "通用技能"),
            core_function=meta.get("core-function", ""),
            triggers=_split_csv(meta.get("triggers", "")),
            path=rel_md,
            raw=raw,
            body=body,
            sections=sections,
            references=refs,
        )

    def metadata_brief(self) -> dict:
        return {
            "name": self.name,
            "title": self.title,
            "description": self.description,
            "category": self.category,
            "core_function": self.core_function,
            "file_path": self.path,
        }


class SkillRegistry:
    """技能包发现、元数据目录构建、按需加载与运行时路由。"""

    def __init__(self, skills_root: Path | None = None):
        self.root = _resolve_skills_root(skills_root)
        self.skills: dict[str, Skill] = {}
        self.discover()

    def discover(self) -> list[Skill]:
        """扫描磁盘上的 skills/*/SKILL.md（L1 发现阶段）。"""
        found: dict[str, Skill] = {}
        if self.root.is_dir():
            for md in sorted(self.root.glob("*/SKILL.md")):
                try:
                    sk = Skill.from_file(md, self.root)
                    if sk.name and sk.description:
                        found[sk.name] = sk
                except OSError:
                    continue
        order = {n: i for i, n in enumerate(DISPLAY_ORDER)}
        ordered = sorted(found.values(), key=lambda s: (order.get(s.name, 999), s.name))
        self.skills = {s.name: s for s in ordered}
        return ordered

    def list_skills(self) -> list[Skill]:
        return list(self.skills.values())

    def catalog_prompt(self) -> str:
        """L1：路由阶段仅向上下文注入各技能的名称与一句话触发描述，而非全文。"""
        lines = ["可用技能包目录（Agent Skills · 渐进式披露 L1 元数据层）："]
        for s in self.skills.values():
            lines.append(f"- {s.name}: {s.description}")
        return "\n".join(lines)

    def load_skill(self, name: str) -> dict:
        """L2：命中路由后加载指定技能的完整 SKILL.md 正文与绑定提示词模板。"""
        if name not in self.skills:
            raise KeyError(f"未注册的技能包: {name}")
        sk = self.skills[name]
        prompt_templates = []
        for p in sk.prompts:
            # 安全约束：只允许加载仓库 prompts/ 下的相对文件，防路径穿越
            if p.startswith("prompts/") and ".." not in p and "/" in p:
                fp = (PROJECT_ROOT / p)
                if fp.is_file():
                    prompt_templates.append({"file": p, "chars": len(fp.read_text(encoding="utf-8"))})
        return {
            "name": sk.name,
            "title": sk.title,
            "loaded_file": sk.path,
            "body_markdown": sk.body,
            "body_chars": len(sk.raw),
            "allowed_tools": list(sk.allowed_tools),
            "prompt_templates": prompt_templates,
            "sop_sections": list(sk.sections),
        }

    def load_reference(self, skill_name: str, rel_path: str) -> dict | None:
        """L3：按需加载技能包内 references/ 下的深层参考文档（严格防目录穿越）。"""
        if skill_name not in self.skills:
            return None
        if not rel_path.startswith("references/") or ".." in rel_path:
            return None
        base_dir = (self.root / skill_name / "references").resolve()
        target = (base_dir / rel_path[len("references/"):]).resolve()
        try:
            target.relative_to(base_dir)
        except ValueError:
            return None
        if not target.is_file():
            return None
        text = target.read_text(encoding="utf-8")
        rel_display = f"skills/{skill_name}/{rel_path}"
        return {"path": rel_display, "chars": len(text), "content": text}

    def catalog_for_api(self) -> list[dict]:
        """供后端 /api/meta 与前端“技能包 Skills”页签展示的完整技能清单（含 SKILL.md 正文供点击查看）。"""
        out = []
        for sk in self.skills.values():
            out.append({
                "name": sk.name,
                "title": sk.title,
                "description": sk.description,
                "version": sk.version,
                "category": sk.category,
                "core_function": sk.core_function,
                "allowed_tools": sk.allowed_tools,
                "prompts": sk.prompts,
                "triggers": sk.triggers,
                "sections": sk.sections,
                "references": sk.references,
                "file_path": sk.path,
                "body_markdown": sk.body,
                "raw_markdown": sk.raw,
                "char_count": len(sk.raw),
            })
        return out

    # ---------------- 运行时技能路由 ----------------
    def route(self, resp: dict) -> dict:
        status = resp.get("status", "ok")
        level = resp.get("fallback_level", "NONE")
        trace = resp.get("trace") or []
        step_names = [t.get("step", "") for t in trace]
        tr_all = " ".join(t.get("step", "") + " " + str(t.get("detail", "")) for t in trace)
        reflections = resp.get("reflections") or []
        question = resp.get("question", "") or ""
        chart_type = (resp.get("chart") or {}).get("type", "none")

        primary = "nl2sql-attribution"
        supporting: list[str] = []
        refs: list[tuple[str, str]] = []
        reason = ""
        state = "completed"

        if status == "refuse" or level == "P0":
            primary = "security-boundary-guard"
            state = "blocked_by_policy"
            reason = "命中入口安全红线（写操作/注入/隐私/非经营范围），由安全守门技能包执行 P0 拦截并阻断后续 SQL 技能链"
        elif status == "clarify" or level == "P1":
            primary = "nl2sql-attribution"
            supporting = ["security-boundary-guard"]
            state = "awaiting_clarification"
            reason = "命中经营问数技能包，但因指标或时间槽位存在歧义按 SOP 挂起，协同守门技能进入 P1 主动澄清分支"
        elif status == "boundary" or level == "P3":
            primary = "security-boundary-guard"
            if question and question not in ("mock",):
                supporting = ["nl2sql-attribution"]
            state = "manual_fallback"
            reason = "触发 P3 边界兜底，由安全守门技能包按“宁停勿错”原则终止自动重试并给出人工复核建议"
        elif any("RAG 口径知识检索" in s for s in step_names):
            primary = "metric-caliber-qa"
            supporting = ["nl2sql-attribution"]
            refs = [("metric-caliber-qa", "references/cross-table-caliber.md")]
            reason = "问题聚焦指标公式与跨表口径差异，主加载口径解释技能包，L3 按需读取口径对照附件，并协同问数技能给出同月实测对比"
        elif reflections and not question:
            # 前端/后端“故障注入与自我反思修正”专项演示入口
            primary = "sql-verify-reflection"
            supporting = ["nl2sql-attribution"]
            state = "completed_after_reflection"
            reason = "故障注入演示触发 P2 反思自愈，主加载 SQL 安全审计与反思自愈技能包，按最大重试预算修正字段幻觉并复核"
        elif question and re.search(r"画.*图|趋势图|柱状图|折线图|可视化对比|图表展示|做成图表", question):
            primary = "chart-insight-report"
            supporting = ["nl2sql-attribution"]
            reason = "用户显式要求图表可视化与洞察呈现，主加载图表选型与洞察表达技能包，协同问数技能包提供底层真实数据"
        elif any("simulate_price" in s or "simulate_replenishment" in s or "情景模拟引擎" in s for s in step_names):
            primary = "scenario-simulation"
            reason = "命中调价或补货敏感性推演任务，按需加载情景模拟技能包并绑定常弹性需求/库存周转工具"
        elif any("forecast_demand" in s for s in step_names) or any("detect_anomalies" in s for s in step_names):
            primary = "forecast-anomaly"
            reason = "命中时间序列预测或 MAD 异常检测任务，加载营收预测与异常检测技能包及其算法契约"
        elif any("segment_customers" in s for s in step_names):
            primary = "customer-segmentation"
            reason = "命中客户价值分群任务，加载客户 RFM 聚类技能包（K-means++ 轮廓系数选 K 与隐私脱敏约束）"
        else:
            primary = "nl2sql-attribution"
            reason = "命中常规经营数值查询/排名/同比环比问数任务，主加载问数与归因技能包"
            if question and re.search(r"下滑|归因|为什么|同比|环比|最快|贡献", question):
                refs = [("nl2sql-attribution", "references/caliber-cheatsheet.md")]
            if reflections or level == "P2" or any("反思" in s for s in step_names):
                supporting.append("sql-verify-reflection")
                state = "completed_after_reflection"
                reason += "；过程中触发 P2 异常，协同加载 SQL 审计与反思自愈技能包完成修复"

        # 图表洞察技能作为通用协同技能：当输出包含真实图形序列时按需协同加载
        if chart_type in ("bar", "line", "scatter") and "chart-insight-report" not in ([primary] + supporting):
            if primary in ("nl2sql-attribution", "forecast-anomaly", "customer-segmentation", "scenario-simulation"):
                supporting.append("chart-insight-report")
                reason += "；存在可视化图形输出，协同加载图表选型与洞察表达技能包"

        active = [primary] + [s for s in supporting if s != primary]
        return {"primary": primary, "active": active, "refs": refs, "reason": reason, "state": state}

    def invoke_for_response(self, resp: dict) -> dict:
        """执行 L1 目录匹配 → L2 正文加载 → L3 引用读取，返回可审计的 Skill 调用记录。"""
        self.discover() if not self.skills else None
        r = self.route(resp)
        active = r["active"]
        loaded_bodies = {n: self.load_skill(n) for n in active if n in self.skills}

        ref_items = []
        for sk_name, rel in r["refs"]:
            item = self.load_reference(sk_name, rel)
            if item is not None:
                ref_items.append({"path": item["path"], "chars": item["chars"]})

        bound_tools: list[str] = []
        prompt_files: list[str] = []
        for n in active:
            sk = self.skills.get(n)
            if not sk:
                continue
            for t in sk.allowed_tools:
                if t not in bound_tools:
                    bound_tools.append(t)
            for p in sk.prompts:
                if p not in prompt_files:
                    prompt_files.append(p)

        l1_chars = len(self.catalog_prompt())
        l2_chars = sum(item["body_chars"] for item in loaded_bodies.values())
        l3_chars = sum(item["chars"] for item in ref_items)
        loaded_total = l1_chars + l2_chars + l3_chars
        all_full_chars = sum(len(sk.raw) for sk in self.skills.values())
        saving_pct = round(max(0.0, (1.0 - loaded_total / max(all_full_chars, 1)) * 100), 1)

        primary = r["primary"]
        p_sk = self.skills.get(primary)
        invocation = {
            "framework": "Agent Skills (SKILL.md) Progressive Disclosure",
            "primary_skill": primary,
            "primary_title": p_sk.title if p_sk else primary,
            "primary_label": f"{p_sk.title}（{primary}）" if p_sk else primary,
            "active_skills": active,
            "active_titles": [self.skills[n].title for n in active if n in self.skills],
            "execution_state": r["state"],
            "loaded_skill_files": [self.skills[n].path for n in active if n in self.skills],
            "references_loaded": [it["path"] for it in ref_items],
            "bound_tools": bound_tools,
            "prompt_templates": prompt_files,
            "sop_sections": list(p_sk.sections) if p_sk else [],
            "route_reason": r["reason"],
            "progressive_disclosure": {
                "level1_catalog_chars": l1_chars,
                "level2_skill_chars": l2_chars,
                "level3_reference_chars": l3_chars,
                "loaded_total_chars": loaded_total,
                "all_skills_full_chars": all_full_chars,
                "context_saving_pct": saving_pct,
                "registered_skills_count": len(self.skills),
            },
        }
        return invocation


_DEFAULT_REGISTRY: SkillRegistry | None = None


def get_default_registry() -> SkillRegistry:
    global _DEFAULT_REGISTRY
    if _DEFAULT_REGISTRY is None:
        _DEFAULT_REGISTRY = SkillRegistry()
    return _DEFAULT_REGISTRY


def enrich_with_skills(resp: dict) -> dict:
    """挂接在统一响应出口（enrich_response）上的 Skill 增强函数：不改动原有状态/数值，只追加 Skill 证据与轨迹。"""
    try:
        inv = get_default_registry().invoke_for_response(resp)
        resp["active_skills"] = inv["active_skills"]
        resp["skill_invocation"] = inv
        pd = inv["progressive_disclosure"]
        active_desc = "、".join(f"{t}" for t in inv["active_titles"]) or inv["primary_skill"]
        extra = f"；另按需读取 {len(inv['references_loaded'])} 份 references 引用资料" if inv["references_loaded"] else ""
        detail = (
            f"主技能「{inv['primary_title']}」（{inv['primary_skill']}），协同/激活技能 {len(inv['active_skills'])} 个：{active_desc}；"
            f"已真实读取 {', '.join(inv['loaded_skill_files'])}{extra}；"
            f"L1+L2+L3 本次加载 {pd['loaded_total_chars']} 字符 vs 全量拼接 {pd['all_skills_full_chars']} 字符（上下文节省 {pd['context_saving_pct']}%）。"
        )
        resp.setdefault("trace", []).append({
            "step": "Skill 技能包路由与渐进式加载",
            "status": "pass",
            "detail": detail,
        })
    except Exception as exc:  # 技能层异常绝不拖垮主业务回答，仅在 trace 留痕
        resp.setdefault("trace", []).append({"step": "Skill 技能包路由", "status": "warn", "detail": f"技能加载跳过：{exc}"})
    return resp
