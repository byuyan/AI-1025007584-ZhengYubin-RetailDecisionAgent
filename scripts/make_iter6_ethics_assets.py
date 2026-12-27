"""迭代 6：5x5 风险热力矩阵与数据全生命周期合规链路图生成脚本（附量化评分 JSON）。"""
from __future__ import annotations

import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch, Rectangle

ROOT = Path(r"C:\Users\zheng\Doubao\chats\2026-12-27\new-chat-1\RetailDecisionAgent")
FIG_DIR = ROOT / "docs" / "figures"
OUT_DIR = ROOT / "docs" / "reports"
FIG_DIR.mkdir(parents=True, exist_ok=True)

for f in ["Microsoft YaHei", "SimHei", "Noto Sans CJK SC"]:
    if any(f.lower() in fm.name.lower() for fm in font_manager.fontManager.ttflist):
        plt.rcParams["font.sans-serif"] = [f]
        break
plt.rcParams["axes.unicode_minus"] = False

# R编号、风险名称、初始(L,I)、残余(L',I')、已落地的系统控制措施
RISKS = [
    {"id": "R1", "name": "静默错数误导经营决策", "l0": 4, "i0": 5, "l1": 2, "i1": 4, "control": "口径 RAG + CTE 预聚合 + 四项结果自检 + 口径依据卡"},
    {"id": "R2", "name": "提示词注入/恶意改价写库", "l0": 4, "i0": 5, "l1": 1, "i1": 5, "control": "双文本 check_question + audit_sql 白名单 + mode=ro/query_only"},
    {"id": "R3", "name": "客户个人隐私泄露与越权导出", "l0": 3, "i0": 5, "l1": 1, "i1": 4, "control": "源头合成脱敏（无姓名/手机号字段）+ 隐私词拦截 + 最小聚合"},
    {"id": "R4", "name": "大模型幻觉编造 SQL/口径", "l0": 4, "i0": 4, "l1": 2, "i1": 3, "control": "本地确定性引擎默认；LLM SQL 强制过本地审计与反思；不伪造模型分数"},
    {"id": "R5", "name": "跨表粒度扇出与口径混算", "l0": 4, "i0": 4, "l1": 1, "i1": 4, "control": "粒度不混算规则 + CTE 先预聚合再合并 + 订单/财务双口径并列"},
    {"id": "R6", "name": "聚类/地区标签固化引发偏见", "l0": 3, "i0": 3, "l1": 2, "i1": 2, "control": "中性分群命名 + 禁止敏感群体差别定价 + ARI 公开局限"},
    {"id": "R7", "name": "情景模拟结果被误当确定承诺", "l0": 3, "i0": 4, "l1": 2, "i1": 3, "control": "常弹性/线性假设明示 + 敏感性区间表 + 关键决策人工复核声明"},
    {"id": "R8", "name": "AI 代写未声明/学术与版权违规", "l0": 3, "i0": 5, "l1": 1, "i1": 4, "control": "附录 F 如实披露 + 真实文献著录 + 原创代码绘图 + 查重红线提醒"},
]


def zone_color(score: int) -> str:
    if score <= 4:
        return "#DCFCE7"  # 低危绿
    if score <= 9:
        return "#FEF9C3"  # 中低黄
    if score <= 14:
        return "#FFEDD5"  # 中高危橙
    return "#FEE2E2"      # 高危红


def draw_panel(ax, title: str, key_l: str, key_i: str) -> None:
    ax.set_xlim(0.5, 5.5)
    ax.set_ylim(0.5, 5.5)
    ax.set_xticks([1, 2, 3, 4, 5])
    ax.set_yticks([1, 2, 3, 4, 5])
    ax.set_xticklabels(["1 极低", "2 较低", "3 中等", "4 较高", "5 极高"], fontsize=9)
    ax.set_yticklabels(["1 极轻", "2 较轻", "3 中等", "4 严重", "5 灾难"], fontsize=9)
    ax.set_xlabel("发生可能性 L", fontsize=10.5, fontweight="bold")
    ax.set_ylabel("影响严重程度 I" if key_l == "l0" else "", fontsize=10.5, fontweight="bold")
    ax.set_title(title, fontsize=12, fontweight="bold", pad=10)
    for l in range(1, 6):
        for i in range(1, 6):
            ax.add_patch(Rectangle((l - 0.5, i - 0.5), 1, 1, facecolor=zone_color(l * i), edgecolor="#FFFFFF", linewidth=1.6, zorder=1))
            ax.text(l - 0.42, i + 0.40, str(l * i), fontsize=7.5, color="#64748B", ha="left", va="top", zorder=2)

    # 同一格子内的多个风险标签做 2 列微偏移排布
    from collections import defaultdict
    cells = defaultdict(list)
    for r in RISKS:
        cells[(r[key_l], r[key_i])].append(r)
    for (l, i), items in cells.items():
        n = len(items)
        for k, r in enumerate(items):
            if n == 1:
                ox, oy = 0.0, -0.06
            elif n == 2:
                ox = (-0.19 if k % 2 == 0 else 0.19)
                oy = -0.06
            else:
                ox = (-0.21 if k % 2 == 0 else 0.21)
                oy = (0.12 if k // 2 == 0 else -0.22)
            sc = r[key_l] * r[key_i]
            bg = "#DC2626" if sc >= 15 else ("#EA580C" if sc >= 10 else ("#CA8A04" if sc >= 5 else "#16A34A"))
            ax.text(l + ox, i + oy, r["id"], fontsize=8.5, fontweight="bold", color="white", ha="center", va="center", zorder=5,
                    bbox=dict(boxstyle="round,pad=0.28", fc=bg, ec="white", lw=1.0))

    for spine in ax.spines.values():
        spine.set_color("#CBD5E1")


fig = plt.figure(figsize=(13.4, 6.3), dpi=160)
ax1 = fig.add_axes([0.06, 0.13, 0.26, 0.74])
ax2 = fig.add_axes([0.405, 0.13, 0.26, 0.74])
draw_panel(ax1, "治理前：固有风险分布（共 8 项）", "l0", "i0")
draw_panel(ax2, "系统控制落地后：残余风险分布", "l1", "i1")
ax2.tick_params(axis="y", labelleft=False)

fig.patches.append(FancyArrowPatch((0.334, 0.50), (0.390, 0.50), arrowstyle="-|>", mutation_scale=24, lw=2.8, color="#2563EB", transform=fig.transFigure))

# 右侧风险条目与分值对照栏
fig.text(0.70, 0.88, "风险项与 L×I 分值迁移对照", fontsize=12, fontweight="bold", color="#0F172A")
y = 0.825
for r in RISKS:
    s0, s1 = r["l0"] * r["i0"], r["l1"] * r["i1"]
    fig.text(0.70, y, f"{r['id']} {r['name']}", fontsize=9.5, fontweight="bold", color="#1E293B")
    fig.text(0.70, y - 0.034, f"{s0} 分 → {s1} 分   |   {r['control']}", fontsize=7.8, color="#64748B")
    y -= 0.082

fig.text(0.055, 0.025, "风险等级色带：绿 1–4（低危可接受） · 黄 5–9（中低需关注） · 橙 10–14（中高危需重点控制） · 红 15–25（高危须优先治理）；评分依据：系统真实安全控制与第 6 章实测结果综合评估",
         fontsize=8.3, color="#475569")
fig.savefig(FIG_DIR / "fig7_risk_heatmap_5x5.png", bbox_inches="tight", dpi=160)
plt.close(fig)

# ---------------- 图 2：数据全生命周期安全与合规链路图（S 形 6 卡片） ----------------
stages = [
    ("① 采集与生成", "最小必要 · 合成替代", ["合成零售样例数据，不含真实消费者", "客户仅存脱敏编号、城市与年龄段", "不采集姓名、手机号、身份证号"], "《个人信息保护法》第6条最小必要"),
    ("② 存储与隔离", "脱敏落库 · 物理只读", ["SQLite 单文件库本地存储（retail.db）", "表结构层不包含直接身份标识列", "连接串 mode=ro + PRAGMA query_only=ON"], "《数据安全法》分类分级保护要求"),
    ("③ 访问与传输", "白名单表 · 零密钥上云", ["仅允许 SELECT/WITH 与 4 张主题表", "拦截 sqlite_master、多语句与文件函数", "仓库 0 密钥（Key 仅本机环境变量读取）"], "课程红线：严禁仓库泄露 API Key"),
    ("④ 处理与建模", "口径锁定 · 不喂隐私", ["BM25 RAG 锁定指标公式与退款过滤", "发给 LLM 的 Prompt 只含口径与汇总需求", "客户聚类仅用金额/频次/近度特征"], "数据最小化与可解释性原则"),
    ("⑤ 输出与展示", "口径溯源 · 人工复核", ["每张卡片附口径依据卡与只读 SQL", "置信度、四级兜底与证据链透明可见", "固定展示“AI 生成，仅供参考”声明"], "防范自动化偏见与误导决策"),
    ("⑥ 审计与追溯", "全程留痕 · 边界可溯", ["本地 audit.jsonl 记录提问与拦截类别", "页面右上角可实时查看审计日志面板", "WASM 模式隔离在访客浏览器沙箱内"], "《网安法》网络日志留存安全要求"),
]

fig, ax = plt.subplots(figsize=(12.8, 6.2), dpi=160)
ax.set_xlim(0, 12.8)
ax.set_ylim(0, 6.2)
ax.axis("off")
ax.text(6.4, 5.95, "零售经营数据分析决策智能体：数据全生命周期安全与合规链路", ha="center", va="center", fontsize=15, fontweight="bold", color="#0F172A")

positions = [(0.35, 3.45), (4.50, 3.45), (8.65, 3.45), (8.65, 0.85), (4.50, 0.85), (0.35, 0.85)]
W, H = 3.80, 2.25
colors = ["#1D4ED8", "#2563EB", "#4F46E5", "#0D9488", "#0891B2", "#334155"]

for idx, ((title, sub, bullets, law), (x, y), col) in enumerate(zip(stages, positions, colors)):
    ax.add_patch(FancyBboxPatch((x, y), W, H, boxstyle="round,pad=0.06,rounding_size=0.14", fc="white", ec="#CBD5E1", lw=1.2, zorder=2))
    ax.add_patch(FancyBboxPatch((x, y + H - 0.56), W, 0.56, boxstyle="round,pad=0.06,rounding_size=0.12", fc=col, ec=col, zorder=3))
    ax.text(x + 0.18, y + H - 0.20, title, fontsize=11.5, fontweight="bold", color="white", va="center", zorder=4)
    ax.text(x + 0.18, y + H - 0.43, sub, fontsize=8.2, color="#DBEAFE", va="center", zorder=4)
    for j, b in enumerate(bullets):
        ax.text(x + 0.18, y + H - 0.82 - j * 0.31, "- " + b, fontsize=8.8, color="#1E293B", va="center", zorder=4)
    ax.text(x + 0.18, y + 0.18, law, fontsize=8.0, fontweight="bold", color=col, va="center", zorder=4)

# 连接箭头（S 形：上排左→右，下排右→左，右侧竖向连接，零交叉）
arrow_pairs = [
    ((4.18, 4.58), (4.46, 4.58)),
    ((8.33, 4.58), (8.61, 4.58)),
    ((10.55, 3.38), (10.55, 3.16)),
    ((8.62, 1.97), (8.34, 1.97)),
    ((4.47, 1.97), (4.19, 1.97)),
]
for (x1, y1), (x2, y2) in arrow_pairs:
    ax.add_patch(FancyArrowPatch((x1, y1), (x2, y2), arrowstyle="-|>", mutation_scale=18, lw=2.2, color="#2563EB", zorder=5))

fig.text(0.5, 0.015, "隐私最小化、只读访问、口径可溯与审计留痕四条主线贯穿六个阶段；样例数据全部为程序合成，仓库不含 API Key 与任何真实个人敏感数据。",
         ha="center", fontsize=9, color="#64748B")
plt.tight_layout(rect=[0, 0.04, 1, 0.95])
fig.savefig(FIG_DIR / "fig7_data_lifecycle_compliance.png", bbox_inches="tight", dpi=160)
plt.close(fig)

summary = {"risks": [{**r, "score0": r["l0"] * r["i0"], "score1": r["l1"] * r["i1"]} for r in RISKS]}
OUT_DIR.joinpath("ethics_risk_matrix.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
print("Saved fig7_risk_heatmap_5x5.png, fig7_data_lifecycle_compliance.png and ethics_risk_matrix.json")
