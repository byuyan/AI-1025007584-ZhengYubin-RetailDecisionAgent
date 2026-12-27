# -*- coding: utf-8 -*-
"""主装配脚本：生成 Word -> Word COM 刷新目录并导出 PDF -> 输出字数与结构统计。"""
import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.chdir(ROOT)
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "report_build"))

from docx_helpers import ReportBuilder
from chapters_1_4 import build_cover_and_toc_placeholder, build_chapters_1_4
from chapters_5_7 import build_chapters_5_7
from chapters_8_11 import build_chapters_8_11

PARENT_DIR = ROOT.parent
OUT_DOCX = PARENT_DIR / "数字经济2503_1025007584_郑宇彬.docx"
OUT_PDF = PARENT_DIR / "数字经济2503_1025007584_郑宇彬.pdf"

# 确保正文中不出现 Unicode 上下标字符（防 Word 显示方块）
UNICODE_SUB_SUP = re.compile(r"[₀-₉ₐ-ₜ₊₋⁰-⁹⁺⁻ⁿⁱˣᵏˡᵐ]")


def main():
    pack = json.loads((ROOT / "docs" / "reports" / "report_data_pack.json").read_text(encoding="utf-8"))
    rb = ReportBuilder()
    rb.doc.core_properties.title = "面向中小零售企业的经营数据分析决策智能体设计与实现"
    rb.doc.core_properties.author = "郑宇彬"
    rb.doc.core_properties.subject = "人工智能原理与应用课程大作业"

    build_cover_and_toc_placeholder(rb)
    build_chapters_1_4(rb)
    build_chapters_5_7(rb, pack)
    build_chapters_8_11(rb, pack)

    # 扫描全篇段落和表格文本是否含有 Unicode 上下标或异常方块字符
    bad_chars = []
    for p in rb.doc.paragraphs:
        if UNICODE_SUB_SUP.search(p.text):
            bad_chars.append(p.text[:60])
    assert not bad_chars, f"发现Unicode上下标字符: {bad_chars[:3]}"

    # 统计第 1～9 章（1 摘要与关键词 起至 10 参考文献 前）字数
    collecting = False
    body_texts_all = []
    body_prose_only = []
    for p in rb.doc.paragraphs:
        st = p.style.name if p.style else ""
        if st == "Heading 1" and p.text.strip().startswith("1 摘要与关键词"):
            collecting = True
        if st == "Heading 1" and p.text.strip().startswith("10 参考文献"):
            collecting = False
        if collecting:
            body_texts_all.append(p.text)
            # 纯正文段落（排除标题、图表题注、代码块、页眉）
            if st == "Normal" and not p.text.startswith(("图", "表")) and len(p.text) > 20:
                body_prose_only.append(p.text)
    joined_all = "\n".join(body_texts_all)
    joined_prose = "\n".join(body_prose_only)
    cn_all = len(re.findall(r"[\u4e00-\u9fff]", joined_all))
    cn_prose = len(re.findall(r"[\u4e00-\u9fff]", joined_prose))
    word_like_all = len(re.findall(r"[\u4e00-\u9fff]|[A-Za-z0-9]+(?:\.[0-9]+)?", joined_all))

    # 表格文字也在第1~9章中（表格计数另算补充参考）
    tbl_cn = 0
    for t in rb.doc.tables:
        for r in t.rows:
            for c in r.cells:
                tbl_cn += len(re.findall(r"[\u4e00-\u9fff]", c.text))

    rb.doc.save(str(OUT_DOCX))
    print("DOCX saved:", OUT_DOCX)
    print(f"第1~9章段落汉字数（不含表格内文字）: {cn_all} | 其中纯正文自然段汉字数: {cn_prose} | Word字数口径估算(汉字+英文数字词): {word_like_all}")
    print(f"全文表格内汉字合计: {tbl_cn} | 图总数: {rb.fig_no} | 表总数: {rb.tbl_no} | 公式总数: {rb.eq_no} | 引用文献数: {len(rb.cite.ordered_keys)}")

    # Word COM 刷新目录与域并导出 PDF（DispatchEx 独立进程，不影响用户已打开的 Word）
    import win32com.client as win32
    word = win32.DispatchEx("Word.Application")
    word.Visible = False
    word.DisplayAlerts = 0
    try:
        doc = word.Documents.Open(str(OUT_DOCX))
        # 两遍刷新确保目录页码准确
        for _ in range(2):
            doc.Repaginate()
            for i in range(1, doc.TablesOfContents.Count + 1):
                doc.TablesOfContents.Item(i).Update()
            doc.Fields.Update()
        doc.Save()
        doc.ExportAsFixedFormat(str(OUT_PDF), 17)
        pages = doc.ComputeStatistics(2)  # wdStatisticPages = 2
        doc.Close(False)
        print("PDF exported:", OUT_PDF, "pages:", pages)
    finally:
        word.Quit()

    stats = {
        "docx": str(OUT_DOCX), "pdf": str(OUT_PDF),
        "cn_ch1_9_no_tables": cn_all, "cn_prose_strict": cn_prose, "word_like_ch1_9": word_like_all,
        "fig_count": rb.fig_no, "tbl_count": rb.tbl_no, "eq_count": rb.eq_no,
        "ref_count": len(rb.cite.ordered_keys),
    }
    (ROOT / "docs" / "reports" / "report_build_stats.json").write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
