# -*- coding: utf-8 -*-
"""第1轮迭代：计算业务价值测算、绘制前沿基准图与价值测算图（不执行 git 提交）。"""
import json
import sys
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(r"C:\Users\zheng\Doubao\chats\2026-12-27\new-chat-1\RetailDecisionAgent")
sys.path.insert(0, str(ROOT / "src"))
from retail_agent.value_model import run_all_scenarios, compute_median_revenue_from_db

plt.rcParams["font.sans-serif"] = ["SimHei", "Microsoft YaHei"]
plt.rcParams["axes.unicode_minus"] = False

med = compute_median_revenue_from_db(str(ROOT / "data" / "retail.db"))
results = run_all_scenarios(med)
(ROOT / "docs" / "reports" / "value_model_results.json").write_text(
    json.dumps({"monthly_revenue_median_from_db": round(med, 2), "scenarios": results}, ensure_ascii=False, indent=2),
    encoding="utf-8",
)
for r in results:
    print(r)

# ---------- 图1：国际 Text-to-SQL 基准真实难度断崖（全部引用真实文献数据） ----------
fig, axes = plt.subplots(1, 2, figsize=(11.6, 4.4), dpi=300)

ax = axes[0]
ds_names = ["Spider 1.0\n(传统学术集)", "BIRD\n(大规模真实库)", "Spider 2.0\n(企业级复杂流)"]
gpt4o_ex = [86.6, 57.4, 5.68]
agent_ex = [91.2, 73.0, 17.0]
x = np.arange(len(ds_names))
w = 0.32
b1 = ax.bar(x - w / 2, gpt4o_ex, width=w, color="#94a3b8", label="DAIL-SQL + GPT-4o（提示生成）")
b2 = ax.bar(x + w / 2, agent_ex, width=w, color="#1d4ed8", label="Spider-Agent（代码智能体框架）")
ax.set_xticks(x)
ax.set_xticklabels(ds_names, fontsize=9)
ax.set_ylabel("执行准确率 EX（%）", fontsize=10)
ax.set_ylim(0, 108)
ax.set_title("同一模型在不同难度基准上的准确率断崖", fontsize=10.5, fontweight="bold")
ax.grid(axis="y", linestyle="--", alpha=0.35)
ax.spines["top"].set_visible(False)
ax.spines["right"].set_visible(False)
ax.legend(fontsize=8, loc="upper right")
for bars in (b1, b2):
    for bar in bars:
        h = bar.get_height()
        ax.text(bar.get_x() + bar.get_width() / 2, h + 1.5, f"{h}%", ha="center", va="bottom", fontsize=8)
ax.annotate("企业级复杂场景暴跌", xy=(1.95, 22.0), xytext=(2.05, 42),
            arrowprops=dict(arrowstyle="->", color="#b91c1c", lw=1.3), fontsize=8.5, color="#b91c1c", fontweight="bold", ha="center")

ax2 = axes[1]
top_names = ["人类基线\n(工程师+数据库学生)", "SiriusAI-SQL\n(2026-12-09)", "AskData\n(2026-10-22)", "GrainSQL\n(2026-09-26)", "Agentar-Scale\n(2025-09-25)"]
vals = [92.96, 83.62, 83.40, 82.95, 81.67]
colors = ["#16a34a"] + ["#2563eb"] * 4
y = np.arange(len(top_names))[::-1]
ax2.barh(y, vals, color=colors, height=0.56)
ax2.set_yticks(y)
ax2.set_yticklabels(top_names, fontsize=8.5)
ax2.set_xlim(60, 100)
ax2.set_xlabel("BIRD 官方测试集执行准确率 Test EX（%）", fontsize=9.5)
ax2.set_title("BIRD 榜单头部方法（带 Oracle 知识）对比", fontsize=10.5, fontweight="bold")
ax2.grid(axis="x", linestyle="--", alpha=0.35)
ax2.spines["top"].set_visible(False)
ax2.spines["right"].set_visible(False)
for yi, v in zip(y, vals):
    ax2.text(v + 0.2, yi, f"{v}%", va="center", fontsize=8.5, fontweight="bold")
ax2.text(0.0, -0.25, "注：横轴从 60% 起以放大差异；榜单数据检索截至 2026-12-27", transform=ax2.transAxes, fontsize=7.5, color="#64748b")

plt.tight_layout()
fig.savefig(ROOT / "docs" / "figures" / "fig2_frontier_benchmark.png", bbox_inches="tight", facecolor="white")
plt.close(fig)

# ---------- 图2：三类负荷情景的价值测算 ----------
fig, axes = plt.subplots(1, 2, figsize=(11.2, 4.2), dpi=300)
labels = ["轻度负荷\n(单店小微)", "中度负荷\n(多品类商贸)", "重度负荷\n(多门店连锁)"]
m_h = [r["manual_hours_per_month"] for r in results]
a_h = [r["agent_hours_per_month"] for r in results]
rates = [r["time_saving_rate_pct"] for r in results]
ann_save = [r["annual_cost_saved_cny"] for r in results]

ax = axes[0]
x = np.arange(len(labels))
w = 0.32
b1 = ax.bar(x - w / 2, m_h, width=w, color="#ef4444", alpha=0.85, label="纯人工取数与制表")
b2 = ax.bar(x + w / 2, a_h, width=w, color="#0ea5e9", label="智能体辅助（含人工复核）")
ax.set_xticks(x)
ax.set_xticklabels(labels, fontsize=9)
ax.set_ylabel("月度耗时（小时）", fontsize=10)
ax.set_title("月度经营取数工时对比（实测样例库营收基数）", fontsize=10.5, fontweight="bold")
ax.grid(axis="y", linestyle="--", alpha=0.35)
ax.spines["top"].set_visible(False)
ax.spines["right"].set_visible(False)
ax.legend(fontsize=8.5)
for bar in b1:
    ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 0.4, f"{bar.get_height():.1f}h", ha="center", fontsize=8.5)
for i, bar in enumerate(b2):
    ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 0.4, f"{bar.get_height():.1f}h\n(省{rates[i]:.1f}%)", ha="center", fontsize=8)

ax2 = axes[1]
bars = ax2.bar(labels, ann_save, color=["#3b82f6", "#2563eb", "#1e40af"], width=0.5)
ax2.set_ylabel("年化节约人力工时成本（元）", fontsize=10)
ax2.set_title("按各情景假设时薪折算的年化直接工时节约", fontsize=10.5, fontweight="bold")
ax2.set_ylim(0, max(ann_save) * 1.25)
ax2.grid(axis="y", linestyle="--", alpha=0.35)
ax2.spines["top"].set_visible(False)
ax2.spines["right"].set_visible(False)
for bar in bars:
    ax2.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 60, f"{bar.get_height():,.0f}元", ha="center", fontsize=9.5, fontweight="bold")
ax2.text(0, -0.26, "注：时薪分别为 35 / 45 / 55 元/小时（可调模型输入假设）", transform=ax2.transAxes, fontsize=7.5, color="#64748b")

plt.tight_layout()
fig.savefig(ROOT / "docs" / "figures" / "fig2_value_model.png", bbox_inches="tight", facecolor="white")
plt.close(fig)
print("Figures saved.")
