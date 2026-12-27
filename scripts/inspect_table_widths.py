from docx import Document
from docx.oxml.ns import qn
import fitz

doc = Document(r"C:\Users\zheng\Doubao\chats\2026-12-27\new-chat-1\数字经济2503_1025007584_郑宇彬.docx")
t = doc.tables[9]
print("rows", len(t.rows), "cols", len(t.columns))
grid = t._tbl.tblGrid.findall(qn("w:gridCol"))
print("grid widths cm:", [round(int(g.get(qn('w:w'))) / 567, 2) for g in grid])
print("header row cells:", [(c.text, round(int(c._tc.tcPr.find(qn('w:tcW')).get(qn('w:w'))) / 567, 2)) for c in t.rows[0].cells])
print("row1 cells:", [c.text[:15] for c in t.rows[1].cells])

pdf = fitz.open(r"C:\Users\zheng\Doubao\chats\2026-12-27\new-chat-1\数字经济2503_1025007584_郑宇彬.pdf")
txt = pdf[26].get_text()
print("has 预期状态 in page27:", "预期状态" in txt)
print(txt[:600])
