import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from retail_agent.database import get_readonly_connection
from retail_agent.ml_models import detect_anomalies

conn = get_readonly_connection()
# 周度全国销售收入与月度日化清洁毛利率
wk = conn.execute("SELECT strftime('%Y-W%W', order_date) w, SUM(revenue) r FROM sales WHERE is_refund=0 GROUP BY w ORDER BY w").fetchall()
series_wk = [{"label": r["w"], "value": round(r["r"], 2)} for r in wk]
an_wk = detect_anomalies([(x["label"], x["value"]) for x in series_wk])
m = conn.execute("SELECT substr(order_date,1,7) mm, ROUND(SUM(revenue - quantity*unit_cost)/SUM(revenue)*100, 2) gm FROM sales WHERE is_refund=0 AND category='日化清洁' GROUP BY mm ORDER BY mm").fetchall()
series_gm = [{"label": r["mm"], "value": r["gm"]} for r in m]
an_gm = detect_anomalies([(x["label"], x["value"]) for x in series_gm])
conn.close()

out = {"weekly_anomalies": an_wk, "hygiene_gm_series": series_gm, "hygiene_gm_anomalies": an_gm}
(ROOT / "docs" / "reports" / "anomaly_extra.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps(out, ensure_ascii=False, indent=2))

tr = json.loads((ROOT / "docs" / "reports" / "test_records.json").read_text(encoding="utf-8"))
print("test_records keys:", type(tr), list(tr[0].keys()) if isinstance(tr, list) else list(tr.keys()))
bm = json.loads((ROOT / "data" / "benchmark_nl2sql.json").read_text(encoding="utf-8"))
print("benchmark item keys:", list(bm[0].keys()), "count:", len(bm))
