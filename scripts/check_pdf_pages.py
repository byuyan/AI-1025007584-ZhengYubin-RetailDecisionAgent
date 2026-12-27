import re
import sys
from pathlib import Path
import fitz

rb = Path(r"C:\Users\zheng\Doubao\chats\2026-12-27\new-chat-1\RetailDecisionAgent\report_build")
keys = set()
for f in rb.glob("chapters_*.py"):
    for m in re.findall(r"\{\{cite:([^}]+)\}\}", f.read_text(encoding="utf-8")):
        keys.update(k.strip() for k in m.split(","))
sys.path.insert(0, str(rb))
from docx_helpers import REFS

print("used refs count:", len(keys), sorted(keys))
print("missing refs:", sorted(set(REFS.keys()) - keys))

doc = fitz.open(r"C:\Users\zheng\Doubao\chats\2026-12-27\new-chat-1\数字经济2503_1025007584_郑宇彬.pdf")
out = rb.parent / "docs" / "reports" / "page_check"
out.mkdir(parents=True, exist_ok=True)
targets = {"cover": 1, "toc": 2, "body1": 4}
for i, p in enumerate(doc):
    t = p.get_text()
    if "4.1.2 BM25" in t:
        targets["eq"] = i + 1
    if "T01" in t and "16 条端到端测试用例" in t and "test_tbl" not in targets:
        targets["test_tbl"] = i + 1
    if "系统首页与三栏工作台全景" in t and "scr" not in targets:
        targets["scr"] = i + 1
    if t.strip().startswith("10 参考文献"):
        targets["refs"] = i + 1
    if "F.1 使用的 AI 工具及用途" in t:
        targets["aif"] = i + 1
for k, pg in targets.items():
    doc[pg - 1].get_pixmap(dpi=110).save(str(out / (k + ".png")))
print("rendered targets:", targets)
