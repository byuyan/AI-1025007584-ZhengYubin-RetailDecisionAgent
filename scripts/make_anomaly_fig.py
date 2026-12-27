import json
import sys
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
plt.rcParams["font.sans-serif"] = ["Microsoft YaHei"]
plt.rcParams["axes.unicode_minus"] = False

d = json.loads((ROOT / "docs" / "reports" / "anomaly_extra.json").read_text(encoding="utf-8"))
s = d["hygiene_gm_series"]
labels = [x["label"] for x in s]
vals = [x["value"] for x in s]
med = d["hygiene_gm_anomalies"]["median"]

fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(10.5, 6.4), gridspec_kw={"height_ratios": [1.2, 1]})
x = np.arange(len(vals))
cols = ["#dc2626" if v < 30 else "#2563eb" for v in vals]
ax1.plot(x, vals, color="#2563eb", lw=1.8, marker="o", ms=4, zorder=1)
ax1.scatter(x, vals, color=cols, s=45, zorder=2)
ax1.axhline(med, color="#059669", ls="--", label=f"全期中位数 {med:.2f}%")
ax1.annotate("2026-07～09 成本冲击窗口\n毛利率跌至 18.90% / 18.08% / 18.64%\nMAD 稳健Z分数精准命中（robust Z < -140）", xy=(20, 18.08), xytext=(7, 22),
             arrowprops=dict(arrowstyle="->", color="#dc2626", lw=1.5), fontsize=9, color="#b91c1c",
             bbox=dict(boxstyle="round,pad=0.4", fc="#fff1f2", ec="#fca5a5"))
ax1.set_xticks(x); ax1.set_xticklabels(labels, rotation=45, fontsize=8)
ax1.set_ylabel("日化清洁月毛利率（%）")
ax1.set_title("细粒度指标序列的 MAD 异常检测：日化清洁毛利率崩塌被全部检出（同期全国总营收月度序列检出数为 0）")
ax1.legend(loc="lower left"); ax1.grid(ls="--", alpha=0.3)

wk = json.loads((ROOT / "docs" / "reports" / "anomaly_extra.json").read_text(encoding="utf-8"))["weekly_anomalies"]
# 重新读取完整周序列用于展示年末短周
sys_path_src = str(ROOT / "src")
sys.path.insert(0, sys_path_src)
from retail_agent.database import get_readonly_connection
conn = get_readonly_connection()
rows = conn.execute("SELECT strftime('%Y-W%W', order_date) w, COUNT(DISTINCT order_date) days, ROUND(SUM(revenue),2) r FROM sales WHERE is_refund=0 GROUP BY w ORDER BY w").fetchall()
conn.close()
sel = [r for r in rows if r["w"] in ("2025-W50", "2025-W51", "2025-W52", "2026-W00", "2026-W01", "2026-W02")]
xx = np.arange(len(sel))
ax2.bar(xx, [r["r"] / 10000 for r in sel], color=["#94a3b8", "#94a3b8", "#f59e0b", "#f59e0b", "#94a3b8", "#94a3b8"], width=0.55)
for i, r in enumerate(sel):
    ax2.text(i, r["r"] / 10000 + 0.1, f"{r['r']/10000:.2f}万\n({r['days']}天)", ha="center", fontsize=8.5)
ax2.set_xticks(xx); ax2.set_xticklabels([r["w"] for r in sel])
ax2.set_ylabel("周销售收入（万元）"); ax2.set_ylim(0, 7.5)
ax2.set_title("跨年周度检测的边界案例：检出的 2 个“异常低周”实为跨年分组产生的不足 7 天短周（伪异常，需日历完整性复核）")
fig.tight_layout()
out = ROOT / "docs" / "figures" / "fig6_7_anomaly_granularity.png"
fig.savefig(out, dpi=300)
print("saved", out)
