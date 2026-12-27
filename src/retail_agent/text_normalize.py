"""用户输入规范化与容错预处理层（迭代 5 新增）。

设计原则：
1. 只做确定性、可解释、可审计的字符与短语级规范化，不做黑盒替换；
2. 绝不洗白或删除安全敏感词（如 删除/忽略/密码/DROP），安全审查在 agent 中对原文和规范化文本双跑；
3. 所有修改点记录到 changes 列表，写入执行轨迹供用户与审计员查看。
"""
from __future__ import annotations

import re
import unicodedata

# 仅收录明确无歧义的高频业务错字（严格限定上下文长度 2-4 字）
TYPO_MAP: dict[str, str] = {
    "华动": "华东",
    "华难": "华南",
    "化北": "华北",
    "西难": "西南",
    "华仲": "华中",
    "净力润": "净利润",
    "净俐润": "净利润",
    "毛力": "毛利",
    "库村": "库存",
    "库寸": "库存",
    "销受": "销售",
    "日化清节": "日化清洁",
    "客单介": "客单价",
    "客单假": "客单价",
    "营受": "营收",
    "毛利绿": "毛利率",
}

# 口语句式到规范指标/比较短语的确定性映射（按键长降序替换避免子串先替）
PHRASE_MAP: dict[str, str] = {
    "卖货收了多少钱": "销售收入",
    "收了多少货款": "销售收入",
    "毛利缩得最厉害": "毛利下降最多",
    "缩得最厉害": "下降最多",
    "缩得最猛": "下降最多",
    "缩水最快": "下降最多",
    "跌得最猛": "下降最多",
    "销售排行": "销售额排名",
    "客单贵不贵": "客单价高不高",
}

ZERO_WIDTH_RE = re.compile(r"[\u200b\u200c\u200d\ufeff\u2060]")
CN_NUM = {"一": "1", "二": "2", "三": "3", "四": "4", "五": "5", "六": "6", "七": "7", "八": "8", "九": "9", "十": "10"}


def normalize_query_text(text: str) -> tuple[str, list[str]]:
    """返回 (规范化后文本, 变更说明列表)。原文不做修改，由调用方保留用于审计。"""
    original = text or ""
    t = original
    changes: list[str] = []

    # 1. 清除零宽不可见字符（复制粘贴、输入法干扰或对抗插入常见）
    if ZERO_WIDTH_RE.search(t):
        t = ZERO_WIDTH_RE.sub("", t)
        changes.append("已清除零宽不可见字符")

    # 2. Unicode NFKC 全角半角统一（全角数字、全角连字符、全角标点）
    nfkc = unicodedata.normalize("NFKC", t)
    if nfkc != t:
        changes.append("全角字符统一为半角（NFKC）")
        t = nfkc

    # 3. 压缩相邻数字之间的空格（如“2 0 2 6”→“2026”）
    t2 = re.sub(r"(?<=\d)\s+(?=\d)", "", t)
    if t2 != t:
        t = t2
        changes.append("合并被空格分隔的连续数字")

    # 4. 中文口语季度“今年三季度”→“今年第三季度”（并处理“去年”年份显式化）
    q_new = re.sub(r"(?<![第\d一二三四])([一二三四])(?:个)?季度", r"第\1季度", t)
    if q_new != t:
        changes.append("口语季度表述规范化为“第X季度”")
        t = q_new
    if "去年" in t and re.search(r"去年第[一二三四1-4]季度", t):
        t = t.replace("去年第", "2025年第")
        changes.append("结合参考日期将“去年”季度锚定为 2025 年")

    # 5. 中文数字 Top-N“前三”→“前3”
    def _cn_top(m: re.Match) -> str:
        return "前" + CN_NUM[m.group(1)]

    t3 = re.sub(r"前([一二三四五六七八九十])(?=(?:名|个|款|位)?(?:$|[，,。？！?!；;]))", _cn_top, t)
    if t3 != t:
        changes.append("中文数量词转换为阿拉伯数字 Top-N")
        t = t3

    # 6. 口语短语规范化（按长度降序）
    for src in sorted(PHRASE_MAP.keys(), key=len, reverse=True):
        if src in t:
            t = t.replace(src, PHRASE_MAP[src])
            changes.append(f"口语短语规范：{src}→{PHRASE_MAP[src]}")

    # 7. 客单价口语省略（如“客单贵不贵”已在短语层处理，此处兜底“客单多少/客单咋样”）
    t4 = re.sub(r"客单(?=多少|咋|怎么|水平)", "客单价", t)
    if t4 != t:
        t = t4
        changes.append("口语省略词补全：客单→客单价")

    # 8. 高频业务错字确定性纠错
    for wrong in sorted(TYPO_MAP.keys(), key=len, reverse=True):
        if wrong in t:
            right = TYPO_MAP[wrong]
            t = t.replace(wrong, right)
            changes.append(f"错字容错：{wrong}→{right}")

    return t, changes
