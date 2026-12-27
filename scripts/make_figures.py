"""生成设计说明书全部论文插图（架构图、流程图、ER图、实验结果图），中文清晰、300dpi。"""
import json
import sys
from collections import Counter
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from retail_agent.tools import tool_forecast_demand, tool_segment_customers
from retail_agent.ml_models import IntentClassifier

plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "Noto Sans SC"]
plt.rcParams["axes.unicode_minus"] = False

FIG = ROOT / "docs" / "figures"
FIG.mkdir(parents=True, exist_ok=True)


def box(ax, x, y, w, h, text, fc="#eff6ff", ec="#2563eb", fontsize=10, weight="normal", text_color="#0f172a"):
    p = FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.012,rounding_size=0.018", facecolor=fc, edgecolor=ec, linewidth=1.4)
    ax.add_patch(p)
    ax.text(x + w / 2, y + h / 2, text, ha="center", va="center", fontsize=fontsize, color=text_color, weight=weight, linespacing=1.35)


def arrow(ax, x1, y1, x2, y2, color="#475569", lw=1.4, style="-|>", ls="-", rad=0.0, label=None, lx=None, ly=None):
    a = FancyArrowPatch((x1, y1), (x2, y2), arrowstyle=style, mutation_scale=13, color=color, linewidth=lw, linestyle=ls, connectionstyle=f"arc3,rad={rad}")
    ax.add_patch(a)
    if label:
        ax.text(lx if lx is not None else (x1 + x2) / 2, ly if ly is not None else (y1 + y2) / 2, label, fontsize=8.5, color=color, ha="center", va="center", bbox=dict(boxstyle="round,pad=0.15", fc="white", ec="none", alpha=0.9))


def make_arch():
    fig, ax = plt.subplots(figsize=(12.5, 8.8))
    ax.set_xlim(0, 1); ax.set_ylim(0, 1); ax.axis("off")
    ax.text(0.48, 0.972, "RetailDecisionAgent 总体系统架构与“感知—规划—记忆—工具—执行—反思”闭环图", ha="center", fontsize=14.5, weight="bold", color="#0f2557")

    # 右侧合规四小卡
    box(ax, 0.865, 0.10, 0.12, 0.85, "", fc="#fffbeb", ec="#f59e0b")
    ax.text(0.925, 0.905, "伦理合规与\n安全保障贯穿层", ha="center", va="center", fontsize=10, weight="bold", color="#92400e")
    for yy, tt in [(0.76, "数据脱敏\n仅保留客户编号"), (0.59, "只读保护\nmode=ro\nquery_only"), (0.42, "越权拦截\n写语句/隐私/注入"), (0.25, "审计留痕\n全链路日志追溯"), (0.11, "输出标注\nAI生成仅供参考")]:
        box(ax, 0.876, yy - 0.04, 0.098, 0.10, tt, fc="#ffffff", ec="#f59e0b", fontsize=8.8)

    layers = [
        (0.86, 0.085, "交互展示层", "Web 对话工作台（本地 HTTP 与在线 Pyodide WASM 双通道）\n结果明细表 · 自动图表 · 口径依据卡 · 审计日志抽屉", "#eef2ff", "#4f46e5"),
        (0.755, 0.085, "① 感知与安全", "输入清洗 · 提示词注入/删库/隐私/无关意图识别拦截\n槽位置信度评估与边界提示", "#fef2f2", "#dc2626"),
        (0.65, 0.085, "② 规划与记忆", "意图分类（TF-IDF + Softmax 逻辑回归）+ 槽位抽取 + 子问题规划\n短期上下文继承（“那华南区呢？”）与长周期焦点摘要", "#f0f9ff", "#0284c7"),
        (0.545, 0.085, "③ 知识 RAG", "BM25 检索增强：4 张表数据字典 + 12 项指标公式口径 + 6 条业务规则\n检索文档同时用于约束 SQL 生成与生成回答口径卡", "#ecfdf5", "#059669"),
        (0.425, 0.10, "④ 工具调用", "SQL 生成器（BFS 主外键路径 + 跨粒度 CTE 预聚合）\n季节线性回归预测 · RFM K-means++ 聚类 · MAD 异常检测 · 情景模拟", "#f0fdfa", "#0d9488"),
        (0.30, 0.10, "⑤ 只读执行", "SQL 静态审计（SELECT/WITH、白名单表、禁写关键字与函数、自动 LIMIT）\nSQLite mode=ro + PRAGMA query_only=ON：sales/customers/inventory/finance", "#f8fafc", "#334155"),
        (0.175, 0.10, "⑥ 反思与自检", "四类自检：空集与全NULL / 量级异常 / 口径冲突与基期缺失 / 复算一致性\n报错触发反思修正（最多 2 轮），超预算宁停勿错转人工兜底", "#fff7ed", "#ea580c"),
        (0.04, 0.10, "结果输出与记忆写回", "生成结论 + 图表 + 口径依据卡 + 决策建议（附不确定性说明与免责声明）\n更新短期对话记忆，追加只读审计日志，进入下一轮感知", "#eef2ff", "#4338ca"),
    ]
    for y, h, title, desc, fc, ec in layers:
        box(ax, 0.06, y, 0.155, h, title, fc=fc, ec=ec, fontsize=10.5, weight="bold", text_color=ec)
        box(ax, 0.225, y, 0.625, h, desc, fc="#ffffff", ec=ec, fontsize=9.5)

    for top_y, bot_y in [(0.86, 0.84), (0.755, 0.735), (0.65, 0.63), (0.545, 0.525), (0.425, 0.40), (0.30, 0.275)]:
        arrow(ax, 0.54, top_y, 0.54, bot_y, color="#334155", lw=1.6)
    arrow(ax, 0.54, 0.175, 0.54, 0.14, color="#334155", lw=1.6)

    # 左侧反思回路箭头（绕开所有文字框）
    arrow(ax, 0.06, 0.225, 0.035, 0.225, color="#ea580c", lw=1.6)
    ax.plot([0.035, 0.035], [0.225, 0.35], color="#ea580c", lw=1.6, ls="--")
    arrow(ax, 0.035, 0.35, 0.06, 0.35, color="#ea580c", lw=1.6)
    ax.text(0.018, 0.288, "修正回路", rotation=90, fontsize=8, color="#c2410c", va="center", ha="center")

    fig.savefig(FIG / "fig3_1_architecture.png", dpi=300, bbox_inches="tight")
    plt.close(fig)


def make_flow():
    fig, ax = plt.subplots(figsize=(10.5, 11))
    ax.set_xlim(0, 1); ax.set_ylim(0, 1); ax.axis("off")
    ax.text(0.5, 0.975, "智能体交互与决策闭环流程图", ha="center", fontsize=16, weight="bold", color="#0f2557")

    box(ax, 0.40, 0.915, 0.20, 0.04, "用户输入自然语言问题", fc="#e0e7ff", ec="#4f46e5", weight="bold")
    box(ax, 0.37, 0.84, 0.26, 0.045, "入口安全审查：注入/删库/隐私/无关?", fc="#fee2e2", ec="#dc2626", weight="bold")
    box(ax, 0.74, 0.84, 0.22, 0.045, "明确拒答并说明规则依据\n记录安全审计日志", fc="#fef2f2", ec="#ef4444")
    box(ax, 0.36, 0.76, 0.28, 0.045, "槽位解析 + ML意图识别 + 记忆继承", fc="#eff6ff", ec="#2563eb")
    box(ax, 0.35, 0.675, 0.30, 0.05, "指标歧义或时间缺失？\n（置信度低于阈值）", fc="#fef3c7", ec="#d97706", weight="bold")
    box(ax, 0.73, 0.675, 0.23, 0.05, "主动发起澄清追问\n（展示候选指标/时间按钮）", fc="#fffbeb", ec="#f59e0b")
    box(ax, 0.34, 0.585, 0.32, 0.05, "任务规划与 RAG 检索（BM25）\n确定指标口径/连接路径/工具序列", fc="#ecfdf5", ec="#059669")
    box(ax, 0.36, 0.50, 0.28, 0.045, "SQL 静态安全审计 + 只读执行", fc="#f0fdfa", ec="#0d9488", weight="bold")
    box(ax, 0.38, 0.415, 0.24, 0.045, "SQL 报错或安全拦截？", fc="#fff7ed", ec="#ea580c")
    box(ax, 0.73, 0.415, 0.24, 0.045, "反思修正（≤2次）\n列名映射/安全模板重建", fc="#f5f3ff", ec="#7c3aed")
    box(ax, 0.73, 0.305, 0.24, 0.05, "超过重试上限：宁停勿错\n转人工兜底并提示改写问题", fc="#fef2f2", ec="#ef4444")
    box(ax, 0.34, 0.30, 0.32, 0.055, "结果自我校验\n（空集/全NULL·量级·口径基期·复算一致）", fc="#f0fdfa", ec="#0d9488")
    box(ax, 0.32, 0.19, 0.36, 0.06, "生成结果：Markdown结论 + 明细表 + 图表\n口径依据卡 + 洞察与情景建议 + 免责声明", fc="#eef2ff", ec="#4f46e5", weight="bold")
    box(ax, 0.35, 0.09, 0.30, 0.05, "写入多轮记忆（供下轮指代继承）\n审计日志留痕 → 等待下一轮提问", fc="#e0e7ff", ec="#4338ca")

    arrow(ax, 0.5, 0.915, 0.5, 0.885)
    arrow(ax, 0.63, 0.8625, 0.74, 0.8625, color="#dc2626", label="拦截", ly=0.875)
    arrow(ax, 0.5, 0.84, 0.5, 0.805, color="#059669", label="通过", lx=0.53)
    arrow(ax, 0.5, 0.76, 0.5, 0.725)
    arrow(ax, 0.65, 0.70, 0.73, 0.70, color="#d97706", label="是", ly=0.715)
    arrow(ax, 0.845, 0.725, 0.845, 0.782, color="#d97706", rad=0)
    arrow(ax, 0.845, 0.782, 0.64, 0.782, color="#d97706", ls="--", label="合并补充回答", lx=0.745, ly=0.794)
    arrow(ax, 0.5, 0.675, 0.5, 0.635, color="#059669", label="否", lx=0.52)
    arrow(ax, 0.5, 0.585, 0.5, 0.545)
    arrow(ax, 0.5, 0.50, 0.5, 0.46)
    arrow(ax, 0.62, 0.4375, 0.73, 0.4375, color="#ea580c", label="是", ly=0.45)
    arrow(ax, 0.85, 0.415, 0.85, 0.355, color="#dc2626", label="仍失败", lx=0.88)
    # 反思成功回路：从反思框左侧绕回只读执行
    arrow(ax, 0.73, 0.43, 0.66, 0.52, color="#7c3aed", ls="--", label="修复成功重执行", lx=0.69, ly=0.5)
    arrow(ax, 0.5, 0.415, 0.5, 0.355, color="#059669", label="否（含自检告警说明）", lx=0.42, ly=0.385)
    arrow(ax, 0.5, 0.30, 0.5, 0.25)
    arrow(ax, 0.5, 0.19, 0.5, 0.14)

    fig.savefig(FIG / "fig3_2_interaction_flow.png", dpi=300, bbox_inches="tight")
    plt.close(fig)


def make_er():
    fig, ax = plt.subplots(figsize=(12, 7.5))
    ax.set_xlim(0, 1); ax.set_ylim(0, 1); ax.axis("off")
    ax.text(0.5, 0.96, "零售样例库概念与逻辑模型（ER / 粒度关系图）", ha="center", fontsize=16, weight="bold", color="#0f2557")

    entities = [
        (0.05, 0.30, "customers（客户主数据）", "粒度：1 行 = 1 位脱敏客户", [("PK  customer_id", "客户编号"), ("region / city", "大区 / 地级市"), ("customer_tier", "CRM等级"), ("channel", "主渠道"), ("signup_date / age_band", "注册日期/年龄段")], "#eff6ff", "#2563eb"),
        (0.53, 0.26, "sales（销售订单明细表，43,264 行）", "粒度：1 行 = 1 笔订单", [("PK  order_id", "订单编号"), ("FK  customer_id", "关联客户表"), ("order_date / product_name", "日期 / 商品名"), ("category / region / channel", "品类/大区/渠道"), ("quantity / unit_price / unit_cost", "数量/单价/成本"), ("revenue / is_refund", "成交额/退款标记")], "#ecfdf5", "#059669"),
        (0.05, 0.05, "inventory（月末库存快照，2,300 行）", "粒度：月份×大区×单品", [("PK  snapshot_month", "快照月 YYYY-MM"), ("PK  product_id + region", "联合主键"), ("category / stock_qty", "品类 / 月末件数"), ("avg_cost / stock_amount", "平均成本 / 库存金额"), ("inbound_qty / outbound_qty", "当月入/出库件数")], "#fffbeb", "#d97706"),
        (0.53, 0.02, "finance（月度财务汇总，115 行）", "粒度：月份×大区", [("PK  month + region", "会计月份 + 大区"), ("revenue_total / cost_total", "财务收入 / 营业成本"), ("operating/marketing_expense", "运营/营销费用"), ("net_profit / budget_revenue", "净利润 / 预算收入"), ("cash_inflow", "经营现金流入")], "#fef2f2", "#dc2626"),
    ]
    # 布局调整避免重叠：上面左 customers，中上 sales，下左 inventory，下右 finance —— 使用紧凑卡片
    ax.clear(); ax.set_xlim(0, 1); ax.set_ylim(0, 1); ax.axis("off")
    ax.text(0.5, 0.965, "零售样例库 ER 与跨粒度约束模型图", ha="center", fontsize=16, weight="bold", color="#0f2557")

    # 四个实体卡片：左上 customers，右上 sales，左下 inventory，右下 finance（sales 跨到 customers 用 FK 箭头）
    cards = [
        (0.05, 0.56, 0.34, 0.34, "customers（客户表，750 行）", "粒度：客户级", ["PK customer_id", "region, city", "customer_tier（CRM等级）", "channel, signup_date", "age_band（年龄段区间）"], "#eff6ff", "#2563eb"),
        (0.56, 0.52, 0.39, 0.38, "sales（订单明细表，43,264 行）", "粒度：订单行级", ["PK order_id", "FK customer_id → customers", "order_date, product_name", "category, region, channel", "quantity, unit_price, unit_cost", "revenue, is_refund（退款标记）"], "#ecfdf5", "#059669"),
        (0.05, 0.08, 0.38, 0.38, "inventory（月末库存快照，2,300 行）", "粒度：月末 × 大区 × 单品", ["PK (snapshot_month, product_id, region)", "category, stock_qty", "avg_cost, stock_amount", "inbound_qty, outbound_qty", "时点值：不可跨月直接 SUM"], "#fffbeb", "#d97706"),
        (0.56, 0.08, 0.39, 0.38, "finance（财务汇总表，115 行）", "粒度：月末 × 大区", ["PK (month, region)", "revenue_total, cost_total", "operating_expense, marketing_expense", "net_profit, budget_revenue", "cash_inflow（权责发生制口径）"], "#fef2f2", "#dc2626"),
    ]
    for x, y, w, h, title, grain, fields, fc, ec in cards:
        p = FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.008,rounding_size=0.012", facecolor="white", edgecolor=ec, linewidth=1.6)
        ax.add_patch(p)
        ax.add_patch(mpatches.Rectangle((x, y + h - 0.055), w, 0.055, facecolor=fc, edgecolor=ec, linewidth=1.2))
        ax.text(x + w / 2, y + h - 0.028, title, ha="center", va="center", fontsize=10.5, weight="bold", color=ec)
        ax.text(x + 0.012, y + h - 0.078, grain, fontsize=9.5, weight="bold", color="#334155")
        for i, f in enumerate(fields):
            ax.text(x + 0.014, y + h - 0.108 - i * 0.04, f, fontsize=9.3, color="#1e293b", family="Microsoft YaHei")

    arrow(ax, 0.56, 0.76, 0.39, 0.76, color="#059669", lw=2, label="N : 1 主外键关联（BFS 可自动路径）", ly=0.785, lx=0.475)
    # 虚线分析关联（需预聚合）
    arrow(ax, 0.24, 0.52, 0.24, 0.46, color="#d97706", ls="--", lw=1.5, label="按月份×大区预聚合对齐", lx=0.26, ly=0.49)
    arrow(ax, 0.75, 0.52, 0.75, 0.46, color="#dc2626", ls="--", lw=1.5, label="按月份×大区预聚合（口径差异）", lx=0.755, ly=0.49)
    arrow(ax, 0.43, 0.27, 0.56, 0.27, color="#7c3aed", ls="--", lw=1.5, label="公共粒度 JOIN（CTE）", ly=0.292, lx=0.495)
    fig.savefig(FIG / "fig3_3_er_model.png", dpi=300, bbox_inches="tight")
    plt.close(fig)


def make_experiments():
    summary = json.loads((ROOT / "docs" / "reports" / "test_summary.json").read_text(encoding="utf-8"))
    before = json.loads((ROOT / "docs" / "reports" / "test_summary_before_improvement.json").read_text(encoding="utf-8"))
    recs = json.loads((ROOT / "docs" / "reports" / "benchmark_records.json").read_text(encoding="utf-8"))

    # Fig 6-1 消融与准确率对比
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11, 4.5))
    bars = ax1.bar(["朴素规则基线\n（无 RAG 口径/自检）", "RetailDecisionAgent\n（完整智能体）"], [summary["nl2sql"]["naive_baseline_accuracy_pct"], summary["nl2sql"]["ex_accuracy_pct"]], width=0.5, color=["#94a3b8", "#1d4ed8"])
    ax1.set_ylim(0, 118); ax1.set_ylabel("执行准确率 EX（%）"); ax1.set_title("24 条“问题—正确 SQL”执行准确率对比")
    for b, v in zip(bars, [summary["nl2sql"]["naive_baseline_accuracy_pct"], summary["nl2sql"]["ex_accuracy_pct"]]):
        ax1.text(b.get_x() + b.get_width() / 2, v + 2, f"{v:.1f}%", ha="center", fontsize=12, weight="bold")
    ax1.grid(axis="y", ls="--", alpha=0.3)

    cats = ["正常 (7条)", "边界 (5条)", "对抗 (4条)", "总计 (16条)"]
    b_pass = [before["functional_tests"]["by_kind"]["正常"]["passed"], before["functional_tests"]["by_kind"]["边界"]["passed"], before["functional_tests"]["by_kind"]["对抗"]["passed"], before["functional_tests"]["passed"]]
    a_pass = [summary["functional_tests"]["by_kind"]["正常"]["passed"], summary["functional_tests"]["by_kind"]["边界"]["passed"], summary["functional_tests"]["by_kind"]["对抗"]["passed"], summary["functional_tests"]["passed"]]
    totals = [7, 5, 4, 16]
    x = np.arange(len(cats))
    ax2.bar(x - 0.18, b_pass, width=0.35, color="#f59e0b", label="首轮测试通过数")
    ax2.bar(x + 0.18, a_pass, width=0.35, color="#10b981", label="改进后通过数")
    for i in range(len(cats)):
        ax2.text(i - 0.18, b_pass[i] + 0.15, f"{b_pass[i]}/{totals[i]}", ha="center", fontsize=9)
        ax2.text(i + 0.18, a_pass[i] + 0.15, f"{a_pass[i]}/{totals[i]}", ha="center", fontsize=9, weight="bold")
    ax2.set_xticks(x); ax2.set_xticklabels(cats); ax2.set_ylim(0, 19); ax2.set_ylabel("通过用例数")
    ax2.set_title("“设计—测试—改进”闭环前后对比")
    ax2.legend(loc="upper left"); ax2.grid(axis="y", ls="--", alpha=0.3)
    fig.tight_layout()
    fig.savefig(FIG / "fig6_1_nl2sql_ablation.png", dpi=300)
    plt.close(fig)

    # Fig 6-2 意图分类混淆矩阵与基线对比（真实重算验证集）
    ml = IntentClassifier(ROOT / "data" / "intent_train.json")
    raw = json.loads((ROOT / "data" / "intent_train.json").read_text(encoding="utf-8"))
    # 复现 train_test 索引切分
    idx = np.random.default_rng(42).permutation(len(raw))
    va = idx[int(len(raw) * 0.8):]
    cm = np.zeros((5, 5), dtype=int)
    kw_correct = 0
    from retail_agent.ml_models import keyword_intent, INTENT_LABELS
    for i in va:
        pred, _, _ = ml.predict(raw[i]["text"])
        pi = INTENT_LABELS.index(pred)
        yi = INTENT_LABELS.index(raw[i]["label"])
        cm[yi, pi] += 1
        if keyword_intent(raw[i]["text"]) == yi:
            kw_correct += 1
    cn_labels = ["问数", "预测", "分群", "异常", "模拟"]
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10.5, 4.3))
    im = ax1.imshow(cm, cmap="Blues")
    for r in range(5):
        for c in range(5):
            ax1.text(c, r, str(cm[r, c]), ha="center", va="center", color="white" if cm[r, c] > cm.max() * 0.5 else "#0f172a", weight="bold")
    ax1.set_xticks(range(5)); ax1.set_xticklabels(cn_labels); ax1.set_yticks(range(5)); ax1.set_yticklabels(cn_labels)
    ax1.set_xlabel("预测意图"); ax1.set_ylabel("真实意图"); ax1.set_title(f"Softmax 逻辑回归验证集混淆矩阵（n={len(va)}）")
    b2 = ax2.bar(["关键词规则基线", "TF-IDF + Softmax 回归"], [kw_correct / len(va) * 100, summary["ml_models"]["intent_classifier"]["val_accuracy"] * 100], width=0.48, color=["#64748b", "#2563eb"])
    ax2.set_ylim(60, 102); ax2.set_ylabel("验证集准确率（%）"); ax2.set_title("意图识别模型消融对比")
    for b in b2:
        ax2.text(b.get_x() + b.get_width() / 2, b.get_height() + 0.6, f"{b.get_height():.2f}%", ha="center", weight="bold")
    ax2.grid(axis="y", ls="--", alpha=0.3)
    fig.tight_layout()
    fig.savefig(FIG / "fig6_2_ml_comparison.png", dpi=300)
    plt.close(fig)

    # Fig 6-3 预测与回测
    f = tool_forecast_demand({}, horizon=3)
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(11, 7.2), gridspec_kw={"height_ratios": [1.4, 1]})
    hist = f["history"]
    xs = np.arange(len(hist))
    ax1.plot(xs, [h["value"] / 10000 for h in hist], marker="o", ms=3.5, color="#1d4ed8", label="历史实际月营收（完整月）")
    fut_x = np.arange(len(hist) - 1, len(hist) + len(f["future"]))
    fut_y = [hist[-1]["value"] / 10000] + [p["value"] / 10000 for p in f["future"]]
    lo = [hist[-1]["value"] / 10000] + [p["lower_95"] / 10000 for p in f["future"]]
    hi = [hist[-1]["value"] / 10000] + [p["upper_95"] / 10000 for p in f["future"]]
    ax1.plot(fut_x, fut_y, marker="s", color="#dc2626", ls="--", label="未来 3 个月线性回归预测")
    ax1.fill_between(fut_x, lo, hi, color="#fca5a5", alpha=0.35, label="95% 参考预测区间（±1.96σ）")
    ax1.axvline(len(hist) - 1, color="#64748b", ls=":", lw=1.2)
    ticks = list(range(0, len(hist), 3)) + [len(hist) + 2]
    tlabels = [hist[i]["month"] for i in range(0, len(hist), 3)] + [f["future"][-1]["month"]]
    ax1.set_xticks(ticks); ax1.set_xticklabels(tlabels, rotation=25)
    ax1.set_ylabel("销售收入（万元）"); ax1.set_title("月度营收历史序列与季节性趋势外推预测（剔除 2026-12 不完整月）")
    ax1.legend(loc="upper left", fontsize=9); ax1.grid(ls="--", alpha=0.3)

    bt = f["backtest"]
    bx = np.arange(len(bt["months"]))
    ax2.plot(bx, np.array(bt["actual"]) / 10000, marker="o", color="#0f172a", lw=2, label="真实营收")
    ax2.plot(bx, np.array(bt["linear_regression"]) / 10000, marker="s", color="#1d4ed8", ls="--", label=f"线性回归（MAPE={bt['lr_metrics']['MAPE_pct']}%）")
    ax2.plot(bx, np.array(bt["moving_average_3"]) / 10000, marker="^", color="#d97706", ls=":", label=f"3个月移动平均（MAPE={bt['ma_metrics']['MAPE_pct']}%）")
    ax2.set_xticks(bx); ax2.set_xticklabels(bt["months"]); ax2.set_ylabel("万元"); ax2.set_title("滚动样本外回测（最后 5 个月不参与训练）")
    ax2.legend(fontsize=8.5); ax2.grid(ls="--", alpha=0.3)
    fig.tight_layout()
    fig.savefig(FIG / "fig6_3_forecast.png", dpi=300)
    plt.close(fig)

    # Fig 6-4 RFM 聚类
    seg = tool_segment_customers()
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11, 4.6), gridspec_kw={"width_ratios": [1.35, 1]})
    pts = seg["scatter_points"]
    colors = {"核心高价值群": "#dc2626", "潜力成长群": "#2563eb", "稳定消费群": "#059669", "低频唤醒群": "#d97706", "高流失风险群": "#64748b"}
    for name in set(p["group"] for p in pts):
        sub = [p for p in pts if p["group"] == name]
        ax1.scatter([p["x"] for p in sub], [p["y"] for p in sub], s=22, alpha=0.75, color=colors.get(name, "#888888"), label=name)
    ax1.set_xlabel("累计消费金额 Monetary（元）"); ax1.set_ylabel("最近未购买天数 Recency（天）")
    ax1.set_title(f"K-means++ 客户分群散点（抽样展示 200/750 人，K={seg['best_k']}）")
    ax1.legend(fontsize=8, loc="upper right"); ax1.grid(ls="--", alpha=0.25)

    names = [p["segment_name"] for p in seg["profiles"]]
    mon = [p["avg_monetary"] for p in seg["profiles"]]
    rec = [p["avg_recency_days"] for p in seg["profiles"]]
    xx = np.arange(len(names))
    ax2.bar(xx - 0.18, mon, width=0.36, color="#1d4ed8", label="人均累计消费（元）")
    ax2_t = ax2.twinx()
    ax2_t.bar(xx + 0.18, rec, width=0.36, color="#f59e0b", label="平均未购天数（天）")
    ax2.set_xticks(xx); ax2.set_xticklabels([n[:4] for n in names], fontsize=9)
    ax2.set_ylabel("人均消费（元）", color="#1d4ed8"); ax2_t.set_ylabel("平均未购天数（天）", color="#b45309")
    ax2.set_title(f"分群画像对比（轮廓系数={seg['silhouette']}）")
    fig.tight_layout()
    fig.savefig(FIG / "fig6_4_rfm_clusters.png", dpi=300)
    plt.close(fig)

    # Fig 6-5 延迟与反思恢复
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10.5, 4.2))
    lat = [r["latency_ms"] for r in recs]
    ax1.bar([r["id"] for r in recs], lat, color="#3b82f6", width=0.65)
    ax1.axhline(summary["nl2sql"]["avg_latency_ms"], color="#dc2626", ls="--", label=f"均值 {summary['nl2sql']['avg_latency_ms']} ms")
    ax1.set_ylabel("单次问数端到端耗时（ms）"); ax1.set_title("24 条标注集单问延迟分布（本地确定性引擎）")
    ax1.tick_params(axis="x", rotation=60, labelsize=7.5); ax1.legend(); ax1.grid(axis="y", ls="--", alpha=0.3)
    rb = ax2.bar(["关闭反思模块", "开启反思修正"], [0, summary["reflection_ablation"]["recovery_rate_pct"]], width=0.48, color=["#94a3b8", "#7c3aed"])
    ax2.set_ylim(0, 115); ax2.set_ylabel("故障自动恢复率（%）"); ax2.set_title("4 类候选 SQL 故障注入的恢复成功率")
    for b, v in zip(rb, [0, summary["reflection_ablation"]["recovery_rate_pct"]]):
        ax2.text(b.get_x() + b.get_width() / 2, v + 2, f"{v:.0f}%", ha="center", weight="bold")
    fig.tight_layout()
    fig.savefig(FIG / "fig6_5_latency_reflection.png", dpi=300)
    plt.close(fig)

    # Fig 6-6 调价情景多弹性敏感性曲线
    fig, ax = plt.subplots(figsize=(9, 4.8))
    from retail_agent.tools import tool_simulate_price
    for el, col in [(-0.8, "#059669"), (-1.2, "#2563eb"), (-2.0, "#dc2626")]:
        r = tool_simulate_price({"category": "日化清洁", "start_date": "2026-07-01", "end_date": "2026-09-30", "time_label": "2026Q3"}, elasticity=el)
        s = r["scenarios"]
        ax.plot([x["price_change_pct"] for x in s], [x["gp_delta"] / 10000 for x in s], marker="o", color=col, label=f"价格弹性 E={el}")
    ax.axhline(0, color="#475569", lw=1)
    ax.axvline(0, color="#475569", ls=":", lw=1)
    ax.set_xlabel("价格调整幅度 Δp（%）"); ax.set_ylabel("毛利相对基期的增减额（万元）")
    ax.set_title("日化清洁（2026Q3 承压窗口）在不同需求弹性假设下的调价毛利敏感性")
    ax.legend(); ax.grid(ls="--", alpha=0.3)
    fig.tight_layout()
    fig.savefig(FIG / "fig6_6_scenario_sensitivity.png", dpi=300)
    plt.close(fig)
    print("all figures generated in", FIG)


if __name__ == "__main__":
    make_arch()
    make_flow()
    make_er()
    make_experiments()
