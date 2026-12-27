import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from retail_agent.ml_models import IntentClassifier
from retail_agent.parser import extract_slots
from retail_agent.sql_builder import build_sql
from retail_agent.security import audit_sql, check_question
from retail_agent.database import get_readonly_connection

ml = IntentClassifier(ROOT / "data" / "intent_train.json")
print("ML train_info:", ml.train_info)

qs = [
    "上季度华东区哪类产品毛利下滑最快？",
    "2026年11月各大区销售收入排名",
    "2026年11月日化清洁库存周转天数",
    "2026年Q3各大区净利润和净利率",
    "2026年11月各客户等级的销售收入",
    "上季度各大区销售收入和库存周转天数对比",
    "2026年11月华东区毛利率环比变化",
    "2026年11月销售收入每月趋势",
    "2025年各大区销售收入同比2024年变化",
]
conn = get_readonly_connection()
for q in qs:
    spec = extract_slots(q, ml)
    print("=" * 80)
    print("Q:", q, "| clarify:", spec.need_clarify, "| metric:", spec.metric, "| intent:", spec.intent)
    if spec.need_clarify:
        print("clarify:", spec.clarify_reason)
        continue
    sql, meta = build_sql(spec)
    ok, clean, msg = audit_sql(sql)
    print("AUDIT:", ok, msg)
    print("SQL:", clean)
    try:
        cur = conn.execute(clean)
        rows = cur.fetchmany(6)
        print("COLS:", [d[0] for d in cur.description])
        for r in rows:
            print(dict(r))
    except Exception as e:
        print("EXEC ERROR:", e)
