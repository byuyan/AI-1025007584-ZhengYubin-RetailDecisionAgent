"""绘制 Skill 技能包三级渐进式披露架构图（供第 4 章报告使用，数据取自真实测试记录）。"""
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch

plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "Noto Sans SC"]
plt.rcParams["axes.unicode_minus"] = False

import sys
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from retail_agent.skills import get_default_registry

OUT = ROOT / "docs" / "figures" / "fig3_skill_progressive.png"
reg = get_default_registry()
l1_chars = len(reg.catalog_prompt())
all_chars = sum(len(p.read_text(encoding="utf-8")) for p in (ROOT / "skills").glob("*/SKILL.md"))
ratio = l1_chars / all_chars

fig, ax = plt.subplots(figsize=(13.6, 7.6), dpi=200)
ax.set_xlim(0, 100)
ax.set_ylim(0, 56)
ax.axis("off")
fig.patch.set_facecolor("#f7f8fc")


def box(x, y, w, h, fc, ec, lw=1.4, radius=0.6):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle=f"round,pad=0.2,rounding_size={radius}",
                                facecolor=fc, edgecolor=ec, linewidth=lw))


def arrow(x1, y1, x2, y2, label=""):
    ax.add_patch(FancyArrowPatch((x1, y1), (x2, y2), arrowstyle="-|>", mutation_scale=16,
                                 linewidth=1.8, color="#4338ca"))
    if label:
        ax.text((x1 + x2) / 2, y1 + 1.25, label, ha="center", va="bottom", fontsize=8.8,
                color="#4338ca", fontweight="bold")


ax.text(50, 53.8, "Agent Skills 标准技能包与三级渐进式披露机制（Progressive Disclosure）",
        ha="center", va="center", fontsize=16, fontweight="bold", color="#1e1b4b")
ax.text(50, 50.9,
        f"运行时唯一真源：仓库 skills/<kebab-name>/SKILL.md（YAML frontmatter + 6 节标准 SOP）  |  L1 目录 {l1_chars:,} 字符仅占全量 {all_chars:,} 字符的 {ratio*100:.1f}%",
        ha="center", va="center", fontsize=10.2, color="#4338ca")

# L1 column
box(1.8, 18.5, 28.5, 29.5, "#ffffff", "#6366f1", 1.6)
box(1.8, 43.2, 28.5, 4.8, "#4f46e5", "#4f46e5", 0)
ax.text(16.05, 45.6, "L1  元数据目录层（常驻 / 轻量）", ha="center", va="center", fontsize=12, fontweight="bold", color="white")
ax.text(16.05, 40.9, "读取内容：仅 frontmatter 中的\nname + description + triggers",
        ha="center", va="center", fontsize=9.5, color="#1f2937")
skills_names = ["nl2sql-attribution", "metric-caliber-qa", "sql-verify-reflection", "chart-insight-report",
                "scenario-simulation", "forecast-anomaly", "customer-segmentation", "security-boundary-guard"]
for i, s in enumerate(skills_names):
    yy = 36.2 - i * 2.05
    ax.text(4.0, yy, "• " + s, ha="left", va="center", fontsize=8.6, family="Consolas", color="#312e81")
ax.text(16.05, 19.6, f"8 个技能 L1 目录合计 {l1_chars:,} 字符",
        ha="center", va="center", fontsize=9, fontweight="bold", color="#4338ca")

# L2 column
box(35.7, 18.5, 28.6, 29.5, "#ffffff", "#7c3aed", 1.6)
box(35.7, 43.2, 28.6, 4.8, "#7c3aed", "#7c3aed", 0)
ax.text(50, 45.6, "L2  技能正文与提示词层（按需）", ha="center", va="center", fontsize=12, fontweight="bold", color="white")
l2_lines = [
    ("加载时机：route() 判定命中后才读取", True),
    ("加载内容：命中的 SKILL.md 完整正文", False),
    ("  ① 适用场景与触发条件", False),
    ("  ② 绑定工具与输入输出契约", False),
    ("  ③ 标准操作流程（SOP）", False),
    ("  ④ 安全与拒答边界红线", False),
    ("  ⑤ 关联 Prompt 模板与自检清单", False),
    ("同时核验 prompts/*.txt 模板存在性", True),
    ("典型场景：主技能 + 协同技能组合激活", True),
]
for i, (txt, bold) in enumerate(l2_lines):
    ax.text(37.6, 40.3 - i * 2.35, txt, ha="left", va="center", fontsize=9.0,
            fontweight="bold" if bold else "normal", color="#4c1d95" if bold else "#1f2937")
ax.text(50, 19.6, "未命中技能正文一个字节都不进上下文", ha="center", va="center", fontsize=9, fontweight="bold", color="#6d28d9")

# L3 column
box(69.6, 18.5, 28.6, 29.5, "#ffffff", "#0d9488", 1.6)
box(69.6, 43.2, 28.6, 4.8, "#0d9488", "#0d9488", 0)
ax.text(84, 45.6, "L3  深层参考资料层（极按需）", ha="center", va="center", fontsize=12, fontweight="bold", color="white")
l3_lines = [
    "仅当 SOP 执行到疑难口径 / 跨表对齐时读取",
    "references/caliber-cheatsheet.md",
    "   （指标计算公式与易混口径速查）",
    "references/cross-table-caliber.md",
    "   （订单 / 支付 / 退款跨表口径对齐规则）",
    "安全沙箱：load_reference() 严格校验路径",
    "4 种 ../ 路径穿越攻击载荷 100% 拦截",
    "读取记录写入 references_loaded 审计字段",
]
for i, txt in enumerate(l3_lines):
    ax.text(71.4, 40.4 - i * 2.42, txt, ha="left", va="center", fontsize=8.7,
            fontweight="bold" if i in (0, 5, 6) else "normal", color="#0f766e" if i in (0, 5, 6) else "#1f2937")
ax.text(84, 19.6, "只给结论需要的那一份参考资料", ha="center", va="center", fontsize=9, fontweight="bold", color="#0f766e")

arrow(30.4, 33.2, 35.5, 33.2, "路由命中\n才加载")
arrow(64.4, 33.2, 69.4, 33.2, "疑难口径\n才读取")

# Bottom strip
box(1.8, 1.4, 96.4, 15.0, "#eef2ff", "#c7d2fe", 1.3)
ax.text(50, 14.2, "三层职责解耦：Skill ≠ Tool ≠ Prompt（协同而非替代）",
        ha="center", va="center", fontsize=11, fontweight="bold", color="#312e81")
for cx, title, sub in [
    (10.5, "Skill（怎么做）", "SKILL.md：领域 SOP、工具契约与边界"),
    (39.0, "Tool（用什么做）", "Python 函数：query_database、simulate_price 等"),
    (68.0, "Prompt（怎么提示）", "prompts/*.txt：LLM 提示词与反思修正模板"),
]:
    box(cx - 0.6, 7.2, 27.2, 5.3, "#ffffff", "#a5b4fc", 1.0, radius=0.4)
    ax.text(cx + 12.7, 10.8, title, ha="center", va="center", fontsize=9.8, fontweight="bold", color="#3730a3")
    ax.text(cx + 12.7, 8.5, sub, ha="center", va="center", fontsize=8.3, color="#374151")

ax.text(50, 4.1,
        "同源执行：本地 Python 与浏览器 WASM（均经 src/retail_agent/skills.py）真实读取 SKILL.md；前端紫色技能徽章 +「技能包 Skills」页签 + trace 三重可视化",
        ha="center", va="center", fontsize=8.9, fontweight="bold", color="#1e3a8a")

fig.tight_layout(pad=0.5)
OUT.parent.mkdir(parents=True, exist_ok=True)
fig.savefig(OUT, dpi=200, facecolor=fig.get_facecolor())
print("Saved:", OUT)
