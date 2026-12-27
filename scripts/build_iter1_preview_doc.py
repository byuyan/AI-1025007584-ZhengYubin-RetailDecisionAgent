# -*- coding: utf-8 -*-
"""第1轮独立预览构建：生成到“迭代预览”子目录，绝不覆盖正式交付文件，也不触碰打开的 Word。"""
import json
import os
import sys
from pathlib import Path

ROOT = Path(r"C:\Users\zheng\Doubao\chats\2026-12-27\new-chat-1\RetailDecisionAgent")
os.chdir(ROOT)
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "report_build"))

from docx_helpers import ReportBuilder
from chapters_1_4 import build_cover_and_toc_placeholder, build_chapters_1_4
from chapters_5_7 import build_chapters_5_7
from chapters_8_11 import build_chapters_8_11

PREVIEW_DIR = Path(r"C:\Users\zheng\Doubao\chats\2026-12-27\new-chat-1\迭代预览")
PREVIEW_DIR.mkdir(exist_ok=True)
out_docx = PREVIEW_DIR / "第1轮预览版_数字经济2503_1025007584_郑宇彬.docx"
out_pdf = PREVIEW_DIR / "第1轮预览版_数字经济2503_1025007584_郑宇彬.pdf"

pack = json.loads((ROOT / "docs" / "reports" / "report_data_pack.json").read_text(encoding="utf-8"))
rb = ReportBuilder()
rb.doc.core_properties.title = "面向中小零售企业的经营数据分析决策智能体设计与实现"
rb.doc.core_properties.author = "郑宇彬"
build_cover_and_toc_placeholder(rb)
build_chapters_1_4(rb)
build_chapters_5_7(rb, pack)
build_chapters_8_11(rb, pack)
rb.doc.save(str(out_docx))
print("Saved docx:", out_docx)

import win32com.client as win32
word = win32.DispatchEx("Word.Application")
word.Visible = False
word.DisplayAlerts = 0
try:
    doc = word.Documents.Open(str(out_docx), ReadOnly=False)
    for _ in range(2):
        doc.Fields.Update()
        for toc in doc.TablesOfContents:
            toc.Update()
    doc.Repaginate()
    pages = doc.ComputeStatistics(2)
    doc.Save()
    doc.ExportAsFixedFormat(str(out_pdf), 17)
    doc.Close(False)
    print("PDF exported, pages:", pages)
finally:
    word.Quit()

import fitz
pdf = fitz.open(str(out_pdf))
keywords = [
    "为了把选题依据建立在可核查的前沿实证数据之上",
    "国际主流 Text-to-SQL 基准准确率断崖与 BIRD 官方榜单现状",
    "2.5 目标用户画像与业务价值量化测算",
    "三类取数负荷情景下智能体辅助的业务价值测算",
    "不同取数负荷情景下人工模式与智能体辅助模式工时及成本对比",
    "Spider 2.0: Evaluating language models",
]
hit_pages = set()
for i, page in enumerate(pdf):
    txt = page.get_text()
    for kw in keywords:
        if kw in txt:
            hit_pages.add(i + 1)
            # 同时把下一页也渲出来以防图表跨页断裂
            hit_pages.add(i + 2)

saved = []
for pno in sorted(p for p in hit_pages if 1 <= p <= len(pdf)):
    page = pdf[pno - 1]
    pix = page.get_pixmap(dpi=120)
    fp = PREVIEW_DIR / f"iter1_page_{pno:02d}.png"
    pix.save(str(fp))
    saved.append(str(fp))
print("Rendered preview pages:", saved)
