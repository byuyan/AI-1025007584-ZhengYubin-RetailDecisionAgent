"""整理报告写作所需真实数据包（全部源自真实评测输出与源码导出）。"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
R = ROOT / "docs" / "reports"

summary = json.loads((R / "test_summary.json").read_text(encoding="utf-8"))
before_summary = json.loads((R / "test_summary_before_improvement.json").read_text(encoding="utf-8"))
before_records = json.loads((R / "test_records_before_improvement.json").read_text(encoding="utf-8"))
test_records = json.loads((R / "test_records.json").read_text(encoding="utf-8"))
test_cases = json.loads((ROOT / "data" / "test_cases.json").read_text(encoding="utf-8"))
benchmark = json.loads((ROOT / "data" / "benchmark_nl2sql.json").read_text(encoding="utf-8"))
bench_records = json.loads((R / "benchmark_records.json").read_text(encoding="utf-8"))
audit_records = json.loads((R / "sql_audit_records.json").read_text(encoding="utf-8"))
dd = json.loads((ROOT / "data" / "data_dictionary.json").read_text(encoding="utf-8"))
extra_anom = json.loads((R / "anomaly_extra.json").read_text(encoding="utf-8"))

cases_by_id = {c["id"]: c for c in test_cases}
before_by_id = {r["id"]: r for r in before_records}

tr_full = []
for r in test_records:
    c = cases_by_id[r["id"]]
    b = before_by_id.get(r["id"], {})
    turns_summary = []
    for t in r.get("turns", []):
        if isinstance(t, dict):
            # 提取每一轮用户输入和回答摘要
            user_t = t.get("user", t.get("input", ""))
            ans_t = t.get("answer", t.get("response", ""))
            st = t.get("status", "")
            turns_summary.append({"user": user_t, "status": st, "answer": t.get("answer_excerpt", ans_t)[:320], "sql": (t.get("sql") or "")[:260], "rows": t.get("rows_preview", [])[:2]})
        else:
            turns_summary.append({"raw": str(t)[:200]})
    tr_full.append({
        "id": r["id"], "kind": r["kind"], "name": r["name"], "expect": r["expect"],
        "passed": r["passed"], "latency_ms": r["latency_ms"],
        "before_passed": b.get("passed"), "turns_summary": turns_summary,
        "case_spec": {k: v for k, v in c.items() if k not in ("id",)},
    })

bm_full = []
for b, rec in zip(benchmark, bench_records):
    bm_full.append({**b, **{f"rec_{k}": v for k, v in rec.items()}})

pack = {
    "summary": summary,
    "before_summary": before_summary,
    "test_full": tr_full,
    "benchmark_full": bm_full,
    "audit_records": audit_records,
    "data_dictionary": dd,
    "extra_anomaly": extra_anom,
}
out = R / "report_data_pack.json"
out.write_text(json.dumps(pack, ensure_ascii=False, indent=2), encoding="utf-8")
print("saved pack:", out, "size KB:", round(out.stat().st_size / 1024, 1))
# 打印精简信息帮助核对字段
for t in tr_full[:3]:
    print("sample test:", t["id"], t["kind"], t["name"], "expect=", t["expect"], "case_spec keys=", list(t["case_spec"].keys()), "turn0=", t["turns_summary"][:1])
print("sample bench rec keys:", list(bm_full[0].keys()))
print("sample audit keys:", list(audit_records[0].keys()) if isinstance(audit_records, list) and isinstance(audit_records[0], dict) else type(audit_records))
print("dd keys:", list(dd.keys()) if isinstance(dd, dict) else type(dd))
