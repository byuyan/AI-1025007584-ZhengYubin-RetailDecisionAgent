"""Word 排版底层工具库（python-docx + OOXML）。"""
import re
from pathlib import Path

from PIL import Image
from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.shared import Cm, Pt, RGBColor


def set_rfonts(rpr_or_run, cn="宋体", en="Times New Roman"):
    if hasattr(rpr_or_run, "_r"):
        rPr = rpr_or_run._r.get_or_add_rPr()
    elif hasattr(rpr_or_run, "get_or_add_rPr"):
        rPr = rpr_or_run.get_or_add_rPr()
    else:
        rPr = rpr_or_run
    rFonts = rPr.find(qn("w:rFonts"))
    if rFonts is None:
        rFonts = OxmlElement("w:rFonts")
        rPr.insert(0, rFonts)
    rFonts.set(qn("w:ascii"), en)
    rFonts.set(qn("w:hAnsi"), en)
    rFonts.set(qn("w:cs"), en)
    rFonts.set(qn("w:eastAsia"), cn)


def fmt_run(run, size=12, bold=False, italic=False, cn="宋体", en="Times New Roman", color=(0, 0, 0)):
    run.font.size = Pt(size)
    run.bold = bold
    run.italic = italic
    run.font.color.rgb = RGBColor(*color)
    set_rfonts(run, cn=cn, en=en)
    return run


class CitationManager:
    def __init__(self, refs_dict):
        self.refs = refs_dict
        self.key_to_num = {}
        self.ordered_keys = []

    def num(self, key):
        if key not in self.key_to_num:
            if key not in self.refs:
                raise KeyError(f"Unknown reference key: {key}")
            self.key_to_num[key] = len(self.ordered_keys) + 1
            self.ordered_keys.append(key)
        return self.key_to_num[key]

    def cite_text(self, keys_csv):
        nums = [self.num(k.strip()) for k in keys_csv.split(",") if k.strip()]
        nums_sorted = sorted(set(nums))
        # 合并连续区间，如 [1-3] 或 [1,4]
        ranges = []
        i = 0
        while i < len(nums_sorted):
            j = i
            while j + 1 < len(nums_sorted) and nums_sorted[j + 1] == nums_sorted[j] + 1:
                j += 1
            if j - i >= 1:
                ranges.append(f"{nums_sorted[i]}-{nums_sorted[j]}")
            else:
                ranges.append(str(nums_sorted[i]))
            i = j + 1
        return "[" + ",".join(ranges) + "]"

    def ordered_entries(self):
        return [(self.key_to_num[k], self.refs[k]) for k in self.ordered_keys]


# 引用来源字典（全部经检索核实真实存在；网络来源附真实超链接）
REFS = {
    "policy117": {
        "text": "财政部, 工业和信息化部. 关于开展中小企业数字化转型城市试点工作的通知: 财建〔2023〕117号[Z/OL]. (2023-06-14)[2026-12-27]. ",
        "url": "https://www.gov.cn/zhengce/zhengceku/202306/content_6886368.htm",
    },
    "caict2024": {
        "text": "中国信息通信研究院. 专精特新中小企业数字化转型研究报告（2024年）[R/OL]. 北京: 中国信息通信研究院, 2025[2026-12-27]. ",
        "url": "https://www.caict.ac.cn/english/research/whitepapers/202503/P020250326492900474177.pdf",
    },
    "caict2023": {
        "text": "中国信息通信研究院. 中小企业数字化转型研究报告（2023年）[R]. 北京: 中国信息通信研究院, 2023.",
        "url": None,
    },
    "shu2024": {
        "text": "舒文韬, 李睿潇, 孙天祥, 等. 大型语言模型：原理、实现与发展[J]. 计算机研究与发展, 2024, 61(2): 351-361. DOI:10.7544/issn1000-1239.202330303.",
        "url": None,
    },
    "lewis2020": {
        "text": "LEWIS P, PEREZ E, PIKTUS A, et al. Retrieval-augmented generation for knowledge-intensive NLP tasks[C]//Advances in Neural Information Processing Systems 33. Red Hook: Curran Associates, 2020: 9459-9474.",
        "url": None,
    },
    "wangshan": {
        "text": "王珊, 萨师煊. 数据库系统概论: 第5版[M]. 北京: 高等教育出版社, 2014.",
        "url": None,
    },
    "russell": {
        "text": "RUSSELL S, NORVIG P. Artificial Intelligence: A Modern Approach[M]. 4th ed. Hoboken: Pearson, 2021.",
        "url": None,
    },
    "zhouzhihua": {
        "text": "周志华. 机器学习[M]. 北京: 清华大学出版社, 2016.",
        "url": None,
    },
    "lihang": {
        "text": "李航. 统计学习方法: 第2版[M]. 北京: 清华大学出版社, 2019.",
        "url": None,
    },
    "yao2023": {
        "text": "YAO S, ZHAO J, YU D, et al. ReAct: Synergizing reasoning and acting in language models[C]//The Eleventh International Conference on Learning Representations (ICLR). Kigali: ICLR, 2023.",
        "url": None,
    },
    "wei2022": {
        "text": "WEI J, WANG X, SCHUURMANS D, et al. Chain-of-thought prompting elicits reasoning in large language models[C]//Advances in Neural Information Processing Systems 35. Red Hook: Curran Associates, 2022: 24824-24837.",
        "url": None,
    },
    "han2012": {
        "text": "HAN J, KAMBER M, PEI J. 数据挖掘：概念与技术[M]. 3版. 范明, 孟小峰, 译. 北京: 机械工业出版社, 2012.",
        "url": None,
    },
    "pipl": {
        "text": "全国人民代表大会常务委员会. 中华人民共和国个人信息保护法[Z]. 2021-08-20通过, 2021-11-01施行.",
        "url": None,
    },
    "gb35273": {
        "text": "国家市场监督管理总局, 中国国家标准化管理委员会. 信息安全技术 个人信息安全规范: GB/T 35273—2020[S]. 北京: 中国标准出版社, 2020.",
        "url": None,
    },
    "gbt7714": {
        "text": "国家市场监督管理总局, 国家标准化管理委员会. 信息与文献 参考文献著录规则: GB/T 7714—2025[S]. 北京: 中国标准出版社, 2025.",
        "url": None,
    },
    "moonshot": {
        "text": "月之暗面. Moonshot AI 开放平台文档[EB/OL]. [2026-12-27]. ",
        "url": "https://platform.moonshot.cn/docs",
    },
    "lei2025spider": {
        "text": "LEI F, CHEN J, YE Y, et al. Spider 2.0: Evaluating language models on real-world enterprise text-to-SQL workflows[C/OL]//Proceedings of the International Conference on Learning Representations (ICLR). 2025[2026-12-27]. ",
        "url": "https://proceedings.iclr.cc/paper_files/paper/2025/file/46c10f6c8ea5aa6f267bcdabcb123f97-Paper-Conference.pdf",
    },
    "li2023bird": {
        "text": "LI J, HUI B, QU G, et al. Can LLM already serve as a database interface? A BIg bench for large-scale database grounded text-to-SQLs[C/OL]//Advances in Neural Information Processing Systems 36. 2023[2026-12-27]. ",
        "url": "https://arxiv.org/abs/2305.03111",
    },
    "birdboard2026": {
        "text": "BIRD-bench 项目组. BIRD Text-to-SQL 官方排行榜[EB/OL]. [2026-12-27]. ",
        "url": "https://bird-bench.github.io/",
    },
}


def add_hyperlink(paragraph, url, text, size=10.5):
    part = paragraph.part
    r_id = part.relate_to(url, RT.HYPERLINK, is_external=True)
    hyperlink = OxmlElement("w:hyperlink")
    hyperlink.set(qn("r:id"), r_id)
    new_run = OxmlElement("w:r")
    rPr = OxmlElement("w:rPr")
    rFonts = OxmlElement("w:rFonts")
    rFonts.set(qn("w:ascii"), "Times New Roman")
    rFonts.set(qn("w:hAnsi"), "Times New Roman")
    rFonts.set(qn("w:eastAsia"), "宋体")
    rPr.append(rFonts)
    color = OxmlElement("w:color")
    color.set(qn("w:val"), "1D4ED8")
    rPr.append(color)
    u = OxmlElement("w:u")
    u.set(qn("w:val"), "single")
    rPr.append(u)
    sz = OxmlElement("w:sz")
    sz.set(qn("w:val"), str(int(size * 2)))
    rPr.append(sz)
    new_run.append(rPr)
    t = OxmlElement("w:t")
    t.text = text
    new_run.append(t)
    hyperlink.append(new_run)
    paragraph._p.append(hyperlink)


class ReportBuilder:
    def __init__(self):
        self.doc = Document()
        self.cite = CitationManager(REFS)
        self.fig_no = 0
        self.tbl_no = 0
        self.eq_no = 0
        self.body_char_log = []  # 收集第1~9章正文字符用于字数估算
        self._setup_page()
        self._setup_styles()

    def _setup_page(self):
        s = self.doc.sections[0]
        s.page_width = Cm(21.0)
        s.page_height = Cm(29.7)
        s.top_margin = Cm(2.5)
        s.bottom_margin = Cm(2.5)
        s.left_margin = Cm(2.5)
        s.right_margin = Cm(2.5)

    def _setup_styles(self):
        doc = self.doc
        normal = doc.styles["Normal"]
        normal.font.size = Pt(12)
        normal.font.name = "Times New Roman"
        normal.font.color.rgb = RGBColor(0, 0, 0)
        set_rfonts(normal.element.get_or_add_rPr(), cn="宋体", en="Times New Roman")
        normal.paragraph_format.line_spacing = 1.5
        normal.paragraph_format.first_line_indent = Cm(0.85)  # 约2字符
        normal.paragraph_format.space_before = Pt(0)
        normal.paragraph_format.space_after = Pt(0)
        normal.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY

        for name, size, before, after in [("Heading 1", 16, 14, 8), ("Heading 2", 14, 11, 5), ("Heading 3", 12, 8, 4)]:
            st = doc.styles[name]
            st.font.size = Pt(size)
            st.font.bold = True
            st.font.color.rgb = RGBColor(0, 0, 0)
            st.font.name = "Times New Roman"
            set_rfonts(st.element.get_or_add_rPr(), cn="黑体", en="Times New Roman")
            st.paragraph_format.first_line_indent = Cm(0)
            st.paragraph_format.left_indent = Cm(0)
            st.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT
            st.paragraph_format.space_before = Pt(before)
            st.paragraph_format.space_after = Pt(after)
            st.paragraph_format.line_spacing = 1.25
            st.paragraph_format.keep_with_next = True
            st.paragraph_format.page_break_before = False

        for sname in ("TOC 1", "TOC 2"):
            try:
                ts = doc.styles[sname]
                ts.font.size = Pt(11 if sname == "TOC 1" else 10.5)
                ts.font.name = "Times New Roman"
                ts.font.color.rgb = RGBColor(0, 0, 0)
                set_rfonts(ts.element.get_or_add_rPr(), cn="黑体" if sname == "TOC 1" else "宋体", en="Times New Roman")
                ts.paragraph_format.line_spacing = 1.0
                ts.paragraph_format.space_after = Pt(3)
            except KeyError:
                pass

    def peek_fig(self):
        return self.fig_no + 1

    def peek_tbl(self):
        return self.tbl_no + 1

    def peek_eq(self):
        return self.eq_no + 1

    def h1(self, text, page_break=True):
        p = self.doc.add_paragraph(style="Heading 1")
        p.paragraph_format.page_break_before = page_break
        r = p.add_run(text)
        fmt_run(r, size=16, bold=True, cn="黑体")
        return p

    def h2(self, text):
        p = self.doc.add_paragraph(style="Heading 2")
        r = p.add_run(text)
        fmt_run(r, size=14, bold=True, cn="黑体")
        return p

    def h3(self, text):
        p = self.doc.add_paragraph(style="Heading 3")
        r = p.add_run(text)
        fmt_run(r, size=12, bold=True, cn="黑体")
        return p

    def _add_formatted_runs(self, p, text, size=12, cn="宋体"):
        # 支持 **加粗**、`代码`、{{cite:key1,key2}}
        pattern = re.compile(r"(\*\*.*?\*\*|`.*?`|\{\{cite:[^}]+\}\})")
        pos = 0
        for m in pattern.finditer(text):
            if m.start() > pos:
                seg = text[pos:m.start()]
                fmt_run(p.add_run(seg), size=size, cn=cn)
            tok = m.group(0)
            if tok.startswith("**"):
                fmt_run(p.add_run(tok[2:-2]), size=size, bold=True, cn=cn)
            elif tok.startswith("`"):
                fmt_run(p.add_run(tok[1:-1]), size=max(size - 1, 9), cn=cn, en="Consolas")
            elif tok.startswith("{{cite:"):
                keys = tok[len("{{cite:"):-2]
                sup = p.add_run(self.cite.cite_text(keys))
                fmt_run(sup, size=size, cn=cn)
                sup.font.superscript = True
            pos = m.end()
        if pos < len(text):
            fmt_run(p.add_run(text[pos:]), size=size, cn=cn)

    def body(self, text, track=True):
        p = self.doc.add_paragraph(style="Normal")
        self._add_formatted_runs(p, text, size=12)
        if track:
            # 粗略去标记后的纯文本字数记录
            clean = re.sub(r"\{\{cite:[^}]+\}\}", "", text).replace("**", "").replace("`", "")
            self.body_char_log.append(clean)
        return p

    def note(self, text):
        p = self.doc.add_paragraph(style="Normal")
        p.paragraph_format.first_line_indent = Cm(0)
        p.paragraph_format.line_spacing = 1.0
        p.paragraph_format.space_after = Pt(6)
        p.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT
        fmt_run(p.add_run(text), size=9, cn="宋体", color=(70, 70, 70))
        return p

    def bullet(self, text):
        # 使用 Word 内置 List Bullet 样式，不手敲圆点符号
        p = self.doc.add_paragraph(style="List Bullet")
        p.paragraph_format.line_spacing = 1.35
        p.paragraph_format.first_line_indent = Cm(0)
        p.paragraph_format.left_indent = Cm(0.85)
        p.paragraph_format.space_after = Pt(2)
        self._add_formatted_runs(p, text, size=12)
        self.body_char_log.append(re.sub(r"\{\{cite:[^}]+\}\}", "", text).replace("**", "").replace("`", ""))
        return p

    def formula(self, parts, note_text=None):
        """parts: list of (text, kind)，kind 为 '' / 'i'(斜体变量) / 'sub' / 'sup' / 'zh'"""
        self.eq_no += 1
        p = self.doc.add_paragraph(style="Normal")
        p.paragraph_format.first_line_indent = Cm(0)
        p.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.line_spacing = 1.5
        p.paragraph_format.space_before = Pt(4)
        p.paragraph_format.space_after = Pt(4)
        p.paragraph_format.keep_with_next = bool(note_text)
        for txt, kind in parts:
            r = p.add_run(txt)
            fmt_run(r, size=12, italic=(kind == "i"), cn="Cambria Math" if kind != "zh" else "宋体", en="Cambria Math")
            if kind == "sub":
                r.font.subscript = True
            elif kind == "sup":
                r.font.superscript = True
        # 右侧公式编号（同一居中段落加全角空格）
        rn = p.add_run("    （" + str(self.eq_no) + "）")
        fmt_run(rn, size=11, cn="宋体")
        if note_text:
            pn = self.doc.add_paragraph(style="Normal")
            pn.paragraph_format.first_line_indent = Cm(0.85)
            pn.paragraph_format.space_after = Pt(6)
            self._add_formatted_runs(pn, note_text, size=10.5)
            self.body_char_log.append(re.sub(r"\{\{cite:[^}]+\}\}", "", note_text))
        return self.eq_no

    @staticmethod
    def _set_cell_shading(cell, hex_color):
        tcPr = cell._tc.get_or_add_tcPr()
        shd = OxmlElement("w:shd")
        shd.set(qn("w:val"), "clear")
        shd.set(qn("w:color"), "auto")
        shd.set(qn("w:fill"), hex_color)
        tcPr.append(shd)

    @staticmethod
    def _set_table_borders(table):
        tblPr = table._tbl.tblPr
        borders = OxmlElement("w:tblBorders")
        for edge, sz in [("top", "12"), ("bottom", "12"), ("left", "0"), ("right", "0"), ("insideH", "4"), ("insideV", "0")]:
            el = OxmlElement(f"w:{edge}")
            if sz == "0":
                el.set(qn("w:val"), "none")
            else:
                el.set(qn("w:val"), "single" if edge in ("top", "bottom") else "single")
                el.set(qn("w:sz"), sz)
                el.set(qn("w:color"), "333333" if edge in ("top", "bottom") else "D0D7DE")
            borders.append(el)
        tblPr.append(borders)

    def table(self, title, headers, rows, widths_cm, aligns=None, font_pt=10, note_text=None, header_bg="F2F2F2"):
        self.tbl_no += 1
        cap = self.doc.add_paragraph(style="Normal")
        cap.paragraph_format.first_line_indent = Cm(0)
        cap.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
        cap.paragraph_format.line_spacing = 1.0
        cap.paragraph_format.space_before = Pt(6)
        cap.paragraph_format.space_after = Pt(4)
        cap.paragraph_format.keep_with_next = True
        fmt_run(cap.add_run(f"表{self.tbl_no}  {title}"), size=10.5, bold=True, cn="黑体")

        t = self.doc.add_table(rows=len(rows) + 1, cols=len(headers))
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        t.autofit = False
        tblPr = t._tbl.tblPr
        layout = OxmlElement("w:tblLayout")
        layout.set(qn("w:type"), "fixed")
        tblPr.append(layout)
        self._set_table_borders(t)

        # 设置 tblGrid 列宽
        tblGrid = t._tbl.tblGrid
        for gc, w in zip(tblGrid.findall(qn("w:gridCol")), widths_cm):
            gc.set(qn("w:w"), str(int(w * 567)))

        if aligns is None:
            aligns = []
            for j, h in enumerate(headers):
                max_len = max([len(str(r[j])) for r in rows[:20]] + [len(h)])
                if max_len <= 10:
                    aligns.append("center")
                else:
                    aligns.append("left")

        for r_idx, row_vals in enumerate([headers] + list(rows)):
            tr = t.rows[r_idx]
            trPr = tr._tr.get_or_add_trPr()
            cant = OxmlElement("w:cantSplit")
            trPr.append(cant)
            if r_idx == 0:
                th = OxmlElement("w:tblHeader")
                trPr.append(th)
            for c_idx, val in enumerate(row_vals):
                cell = tr.cells[c_idx]
                cell.width = Cm(widths_cm[c_idx])
                tcPr = cell._tc.get_or_add_tcPr()
                tcW = tcPr.find(qn("w:tcW"))
                if tcW is None:
                    tcW = OxmlElement("w:tcW")
                    tcPr.append(tcW)
                tcW.set(qn("w:w"), str(int(widths_cm[c_idx] * 567)))
                tcW.set(qn("w:type"), "dxa")
                cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
                # 内边距
                mar = OxmlElement("w:tcMar")
                for side in ("top", "bottom", "left", "right"):
                    el = OxmlElement(f"w:{side}")
                    el.set(qn("w:w"), "60" if side in ("top", "bottom") else "90")
                    el.set(qn("w:type"), "dxa")
                    mar.append(el)
                tcPr.append(mar)
                if r_idx == 0:
                    self._set_cell_shading(cell, header_bg)
                    # 表头下线
                    tcBorders = OxmlElement("w:tcBorders")
                    b = OxmlElement("w:bottom")
                    b.set(qn("w:val"), "single")
                    b.set(qn("w:sz"), "8")
                    b.set(qn("w:color"), "333333")
                    tcBorders.append(b)
                    tcPr.append(tcBorders)
                p = cell.paragraphs[0]
                p.paragraph_format.first_line_indent = Cm(0)
                p.paragraph_format.left_indent = Cm(0)
                p.paragraph_format.right_indent = Cm(0)
                p.paragraph_format.line_spacing = 1.0
                p.paragraph_format.space_before = Pt(0)
                p.paragraph_format.space_after = Pt(0)
                a = aligns[c_idx]
                p.paragraph_format.alignment = {"center": WD_ALIGN_PARAGRAPH.CENTER, "left": WD_ALIGN_PARAGRAPH.LEFT, "right": WD_ALIGN_PARAGRAPH.RIGHT}[a]
                txt = str(val)
                # 表内允许 **加粗** 与简洁上标引用
                self._add_formatted_runs(p, txt, size=font_pt)
                if r_idx == 0:
                    for rr in p.runs:
                        rr.bold = True

        if note_text:
            self.note(note_text)
        else:
            sp = self.doc.add_paragraph(style="Normal")
            sp.paragraph_format.space_after = Pt(4)
            sp.paragraph_format.line_spacing = 1.0
            sp.paragraph_format.first_line_indent = Cm(0)
            fmt_run(sp.add_run(""), size=4)
        self.body_char_log.append("".join(headers) + "".join("".join(str(x) for x in r) for r in rows))
        return self.tbl_no

    def figure(self, img_path, caption, max_w_cm=15.2, max_h_cm=15.5):
        self.fig_no += 1
        img_path = Path(img_path)
        with Image.open(img_path) as im:
            w_px, h_px = im.size
        ratio = w_px / h_px
        w_cm = max_w_cm
        h_cm = w_cm / ratio
        if h_cm > max_h_cm:
            h_cm = max_h_cm
            w_cm = h_cm * ratio

        p = self.doc.add_paragraph(style="Normal")
        p.paragraph_format.first_line_indent = Cm(0)
        p.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_before = Pt(6)
        p.paragraph_format.space_after = Pt(2)
        p.paragraph_format.keep_with_next = True
        p.paragraph_format.line_spacing = 1.0
        run = p.add_run()
        run.add_picture(str(img_path), width=Cm(w_cm), height=Cm(h_cm))

        cap = self.doc.add_paragraph(style="Normal")
        cap.paragraph_format.first_line_indent = Cm(0)
        cap.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
        cap.paragraph_format.line_spacing = 1.0
        cap.paragraph_format.space_before = Pt(2)
        cap.paragraph_format.space_after = Pt(10)
        cap.paragraph_format.keep_with_next = False
        fmt_run(cap.add_run(f"图{self.fig_no}  {caption}"), size=10.5, bold=True, cn="黑体")
        return self.fig_no

    def code(self, code_text, max_lines=None):
        lines = code_text.rstrip().splitlines()
        if max_lines and len(lines) > max_lines:
            lines = lines[:max_lines] + [f"# ……（完整代码见仓库对应文件，共 {len(code_text.splitlines())} 行）……"]
        text = "\n".join(lines)
        p = self.doc.add_paragraph(style="Normal")
        p.alignment = WD_ALIGN_PARAGRAPH.LEFT
        p.paragraph_format.first_line_indent = Cm(0)
        p.paragraph_format.left_indent = Cm(0.3)
        p.paragraph_format.right_indent = Cm(0.3)
        p.paragraph_format.line_spacing = 1.0
        p.paragraph_format.space_before = Pt(4)
        p.paragraph_format.space_after = Pt(8)
        pPr = p._p.get_or_add_pPr()
        shd = OxmlElement("w:shd")
        shd.set(qn("w:fill"), "F5F7FA")
        pPr.append(shd)
        bdr = OxmlElement("w:pBdr")
        for side in ("top", "left", "bottom", "right"):
            el = OxmlElement(f"w:{side}")
            el.set(qn("w:val"), "single")
            el.set(qn("w:sz"), "4")
            el.set(qn("w:color"), "CBD5E1")
            bdr.append(el)
        pPr.append(bdr)
        r = p.add_run(text)
        fmt_run(r, size=8.5, cn="宋体", en="Consolas")
        return p

    def reference_list(self):
        for num, item in self.cite.ordered_entries():
            p = self.doc.add_paragraph(style="Normal")
            p.paragraph_format.first_line_indent = Cm(-0.85)
            p.paragraph_format.left_indent = Cm(0.85)
            p.paragraph_format.line_spacing = 1.15
            p.paragraph_format.space_after = Pt(4)
            p.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT
            fmt_run(p.add_run(f"[{num}] {item['text']}"), size=10.5)
            if item.get("url"):
                add_hyperlink(p, item["url"], item["url"], size=10.5)
