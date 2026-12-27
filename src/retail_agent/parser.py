"""自然语言解析与不确定性槽位抽取模块。

输出结构化的 QuerySpec，并显式计算槽位置信度：
- 指标或关键时间窗缺失/歧义时，主动发起澄清而非猜测；
- 支持多轮对话的上下文条件继承（如“那华南区呢？”）；
- 模糊时间词（“最近”“前阵子”）给出候选概率分布供澄清选项参考。
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field, asdict
from datetime import date, timedelta

from .config import REFERENCE_DATE, MIN_CONFIDENCE_ANSWER
from .knowledge import METRICS, REGION_MAP, CATEGORY_MAP, CHANNEL_MAP, TIER_MAP
from .ml_models import IntentClassifier, INTENT_LABELS

REF_DATE = date.fromisoformat(REFERENCE_DATE)  # 2026-12-27（周日，Q4）


@dataclass
class QuerySpec:
    intent: str = "metric_query"          # metric_query / trend_forecast / customer_segment / anomaly_check / scenario_sim
    intent_probs: dict = field(default_factory=dict)
    metric: str | None = None
    extra_metrics: list[str] = field(default_factory=list)
    group_by: list[str] = field(default_factory=list)  # category / region / product_name / channel / customer_tier
    time_grain: str = "none"               # none / month / quarter
    start_date: str | None = None
    end_date: str | None = None            # 含当日 YYYY-MM-DD
    time_label: str = ""
    prev_start: str | None = None
    prev_end: str | None = None
    prev_label: str = ""
    yoy_start: str | None = None
    yoy_end: str | None = None
    yoy_label: str = ""
    compare: str = "none"                  # none / mom / yoy / decline_rank
    top_n: int | None = None
    region: str | None = None
    category: str | None = None
    channel: str | None = None
    customer_tier: str | None = None
    product_keyword: str | None = None
    confidence: float = 0.0
    need_clarify: bool = False
    clarify_reason: str = ""
    clarify_options: list[str] = field(default_factory=list)
    ambiguous_metric_candidates: list[str] = field(default_factory=list)
    inherited_fields: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    raw_text: str = ""

    def to_dict(self):
        return asdict(self)


def _month_bounds(y: int, m: int) -> tuple[str, str]:
    start = date(y, m, 1)
    end = date(y + 1, 1, 1) - timedelta(days=1) if m == 12 else date(y, m + 1, 1) - timedelta(days=1)
    return start.isoformat(), end.isoformat()


def _shift_months(y: int, m: int, delta: int) -> tuple[int, int]:
    total = (y * 12 + (m - 1)) + delta
    return total // 12, total % 12 + 1


def parse_time(text: str) -> dict | None:
    """解析显式或相对时间窗，返回起止日期、标签与上周期/同比周期。"""
    # 1. 显式 YYYY年M月 / YYYY-M
    m = re.search(r"(20\d{2})\s*[年\-/]\s*(\d{1,2})\s*月?", text)
    if m:
        y, mo = int(m.group(1)), int(m.group(2))
        s, e = _month_bounds(y, mo)
        py, pm = _shift_months(y, mo, -1)
        ps, pe = _month_bounds(py, pm)
        ys, ye = _month_bounds(y - 1, mo)
        return {"start": s, "end": e, "label": f"{y}年{mo}月", "prev_start": ps, "prev_end": pe, "prev_label": f"{py}年{pm}月", "yoy_start": ys, "yoy_end": ye, "yoy_label": f"{y-1}年{mo}月"}

    # 2. 季度（带或不带年份）
    qm = re.search(r"(?:(20\d{2})\s*年)?\s*(?:Q([1-4])|第([一二三四1-4])季度)", text, flags=re.IGNORECASE)
    if qm:
        y = int(qm.group(1)) if qm.group(1) else REF_DATE.year
        q_str = qm.group(2) or qm.group(3)
        qmap = {"一": 1, "二": 2, "三": 3, "四": 4}
        q = int(q_str) if q_str.isdigit() else qmap[q_str]
        start_m = (q - 1) * 3 + 1
        end_y, end_m = (y + 1, 1) if q == 4 else (y, start_m + 3)
        s = date(y, start_m, 1).isoformat()
        e_full = (date(end_y, end_m, 1) - timedelta(days=1)).isoformat()
        e = min(e_full, "2026-12-20") if (y, q) == (2026, 4) else e_full
        pq, py = (q - 1, y) if q > 1 else (4, y - 1)
        ps_m = (pq - 1) * 3 + 1
        ps = date(py, ps_m, 1).isoformat()
        pe = (date(py, ps_m + 3, 1) - timedelta(days=1)).isoformat()
        ys_m = start_m
        ys = date(y - 1, ys_m, 1).isoformat()
        ye = (date(y - 1, ys_m + 3, 1) - timedelta(days=1)).isoformat()
        return {"start": s, "end": e, "label": f"{y}年Q{q}" + ("（10月1日至12月20日）" if (y, q) == (2026, 4) else ""), "prev_start": ps, "prev_end": pe, "prev_label": f"{py}年Q{pq}", "yoy_start": ys, "yoy_end": ye, "yoy_label": f"{y-1}年Q{q}"}

    # 3. 上季度 / 本季度（口语）
    if "上季度" in text or "上个季度" in text or "上一季度" in text:
        return {**parse_time("2026年Q3"), "label": "2026年第三季度（上季度）"}
    if "本季度" in text or "这个季度" in text:
        return {**parse_time("2026年Q4"), "label": "2026年第四季度（10月1日至12月20日）"}

    # 4. 月份相对词
    if "上个月" in text or "上月" in text:
        s, e = _month_bounds(2026, 11)
        ps, pe = _month_bounds(2026, 10)
        ys, ye = _month_bounds(2025, 11)
        return {"start": s, "end": e, "label": "2026年11月（上月）", "prev_start": ps, "prev_end": pe, "prev_label": "2026年10月", "yoy_start": ys, "yoy_end": ye, "yoy_label": "2025年11月"}
    if "本月" in text or "这个月" in text:
        return {"start": "2026-12-01", "end": "2026-12-20", "label": "2026年12月1日至20日（本月截至最新数据日）", "prev_start": "2026-11-01", "prev_end": "2026-11-20", "prev_label": "2026年11月1日至20日同期", "yoy_start": "2025-12-01", "yoy_end": "2025-12-20", "yoy_label": "2025年12月1日至20日同期"}

    # 5. 近N个月（取最近 N 个完整自然月，截至 2026-11）
    nm = re.search(r"(?:最近|近)\s*(\d{1,2})\s*(?:个)?月", text)
    if nm:
        n = min(24, max(1, int(nm.group(1))))
        sy, sm = _shift_months(2026, 11, -(n - 1))
        s, _ = _month_bounds(sy, sm)
        _, e = _month_bounds(2026, 11)
        psy, psm = _shift_months(sy, sm, -n)
        ps, _ = _month_bounds(psy, psm)
        _, pe = _month_bounds(2026, 11 - n if n < 12 else 11)
        # 计算前一个等长窗口结束月
        ey, em = _shift_months(2026, 11, -n)
        _, pe = _month_bounds(ey, em)
        return {"start": s, "end": e, "label": f"近{n}个完整月（{sy}年{sm}月至2026年11月）", "prev_start": ps, "prev_end": pe, "prev_label": f"前一个{n}月窗口", "yoy_start": (date(sy-1, sm, 1)).isoformat(), "yoy_end": _month_bounds(2025, 11)[1], "yoy_label": "去年同期窗口"}

    if "最近一个月" in text or "近一个月" in text or "近30天" in text:
        return {"start": "2026-11-21", "end": "2026-12-20", "label": "近30天（2026-11-21至12-20）", "prev_start": "2026-10-22", "prev_end": "2026-11-20", "prev_label": "前30天（10-22至11-20）", "yoy_start": "2025-11-21", "yoy_end": "2025-12-20", "yoy_label": "去年同期30天"}

    # 6. 半年 / 年
    if "上半年" in text:
        y = 2026 if "去年" not in text else 2025
        if "2025" in text: y = 2025
        s, e = f"{y}-01-01", f"{y}-06-30"
        return {"start": s, "end": e, "label": f"{y}年上半年", "prev_start": f"{y-1}-07-01", "prev_end": f"{y-1}-12-31", "prev_label": f"{y-1}年下半年", "yoy_start": f"{y-1}-01-01", "yoy_end": f"{y-1}-06-30", "yoy_label": f"{y-1}年上半年"}
    if "下半年" in text:
        y = 2025 if ("去年" in text or "2025" in text) else 2026
        e = "2026-12-20" if y == 2026 else "2026-12-31"
        return {"start": f"{y}-07-01", "end": e, "label": f"{y}年下半年", "prev_start": f"{y}-01-01", "prev_end": f"{y}-06-30", "prev_label": f"{y}年上半年", "yoy_start": f"{y-1}-07-01", "yoy_end": f"{y-1}-12-31", "yoy_label": f"{y-1}年下半年"}
    if "今年" in text or "2026年" in text:
        return {"start": "2026-01-01", "end": "2026-12-20", "label": "2026年（截至12月20日）", "prev_start": "2025-01-01", "prev_end": "2025-12-20", "prev_label": "2025年同期", "yoy_start": "2025-01-01", "yoy_end": "2025-12-20", "yoy_label": "2025年同期"}
    if "去年" in text or "2025年" in text:
        return {"start": "2025-01-01", "end": "2025-12-31", "label": "2025年（去年）", "prev_start": "2024-01-01", "prev_end": "2024-12-31", "prev_label": "2024年", "yoy_start": "2024-01-01", "yoy_end": "2024-12-31", "yoy_label": "2024年"}

    # 7. 不带年份的 M月（如“11月”）
    sm = re.search(r"(?<!\d)(\d{1,2})\s*月(?!\s*\d)", text)
    if sm and "个月" not in text[sm.start():sm.end()+1]:
        mo = int(sm.group(1))
        if 1 <= mo <= 12:
            y = 2026 if mo <= 12 else 2025
            s, e = _month_bounds(y, mo)
            py, pm = _shift_months(y, mo, -1)
            ps, pe = _month_bounds(py, pm)
            ys, ye = _month_bounds(y - 1, mo)
            return {"start": s, "end": e, "label": f"{y}年{mo}月", "prev_start": ps, "prev_end": pe, "prev_label": f"{py}年{pm}月", "yoy_start": ys, "yoy_end": ye, "yoy_label": f"{y-1}年{mo}月"}
    return None


def detect_metric(text: str) -> tuple[str | None, list[str]]:
    """按“最长/最具体优先”规则识别指标，并返回是否存在歧义候选。"""
    t = text
    if "利润" in t and "毛利" not in t and "净利" not in t and "毛利率" not in t:
        return None, ["gross_profit", "net_profit"]
    # 多指标组合（例如同时问销售收入和库存周转天数）
    order = [
        ("gross_margin", ["毛利率"]),
        ("net_margin", ["净利率"]),
        ("budget_rate", ["预算达成率", "预算完成率", "预算达成", "达成率"]),
        ("turnover_days", ["库存周转天数", "周转天数"]),
        ("stock_amount", ["库存金额", "库存货值", "压货资金", "库存占用资金"]),
        ("stock_qty", ["库存量", "库存数量", "库存多少", "还有多少货"]),
        ("gross_profit", ["毛利额", "毛利润", "毛利"]),
        ("net_profit", ["净利润", "净利"]),
        ("avg_order_value", ["客单价", "单均金额"]),
        ("order_count", ["订单量", "订单数", "多少单", "单量"]),
        ("sales_qty", ["销量", "销售量", "卖了多少件", "出货件数"]),
        ("revenue", ["销售收入", "销售额", "营收", "营业收入", "营业额", "流水", "成交额", "收入"]),
    ]
    candidates = []
    for key, words in order:
        positions = [t.find(w) for w in words if w in t]
        if positions:
            pos = min(positions)
            longest = max(len(w) for w in words if t.find(w) == pos)
            candidates.append((pos, -longest, key))
    candidates.sort(key=lambda x: (x[0], x[1]))
    dedup = []
    for pos, neg_len, key in candidates:
        if key in dedup:
            continue
        if key == "gross_profit" and "gross_margin" in dedup:
            continue
        if key == "net_profit" and "net_margin" in dedup:
            continue
        dedup.append(key)
    if not dedup:
        if re.search(r"卖了多少钱|卖了多少钱|卖了多少元", t):
            return "revenue", []
        return None, []
    return dedup[0], dedup[1:3]


def extract_slots(text: str, ml_classifier: IntentClassifier | None = None) -> QuerySpec:
    spec = QuerySpec(raw_text=text)
    # 1. 意图识别（ML 分类概率 + 强规则复核）
    ml_intent, ml_conf, probs = ml_classifier.predict(text) if ml_classifier else ("metric_query", 1.0, {})
    spec.intent_probs = probs
    if re.search(r"预测|预估|未来.*(销售|营收|收入|趋势)|需求预测|接下来.*(月|季度).*?(多少|走势)", text):
        spec.intent = "trend_forecast"
    elif re.search(r"客户分群|聚类|RFM|客户分层|客户细分|哪些客户群|价值分层", text, flags=re.IGNORECASE):
        spec.intent = "customer_segment"
    elif re.search(r"异常(波动|检测|值|点|月份)|反常|离群|MAD", text, flags=re.IGNORECASE):
        spec.intent = "anomaly_check"
    elif re.search(r"调价|提价|涨价|降价|涨价.*影响|价格敏感|情景模拟|补货模拟|如果.*(涨价|降价|提价)|折扣.*毛利", text):
        spec.intent = "scenario_sim"
    else:
        spec.intent = ml_intent if ml_intent != "metric_query" and ml_conf > 0.80 else "metric_query"
        # 若分类器因含“客户”误判为客户分群，但句中有明确 SQL 指标词则纠正为指标问数
        if re.search(r"销售额|销售收入|毛利率|毛利|客单价|订单量|净利润", text) and spec.intent in ("customer_segment",):
            spec.intent = "metric_query"

    # 2. 指标抽取
    metric, extras = detect_metric(text)
    spec.metric = metric
    spec.extra_metrics = extras
    spec.ambiguous_metric_candidates = ["gross_profit", "net_profit"] if ("利润" in text and "毛利" not in text and "净利" not in text) else []

    # 3. 过滤槽位：区域、品类、渠道、客户等级、商品关键词
    for k, words in REGION_MAP.items():
        if any(w in text for w in words):
            spec.region = k
            break
    for k, words in CATEGORY_MAP.items():
        if any(w in text for w in words):
            spec.category = k
            break
    for k, words in CHANNEL_MAP.items():
        if any(w in text for w in words):
            # “各渠道/哪个渠道”是分组维度，不应把第一个渠道名当过滤条件
            if re.search(r"各渠道|哪个渠道|不同渠道|按渠道|渠道排名", text):
                continue
            spec.channel = k
            break
    for k, words in TIER_MAP.items():
        if any(w in text for w in words):
            spec.customer_tier = k
            break

    # 4. 时间与比较方式
    tinfo = parse_time(text)
    if tinfo:
        spec.start_date, spec.end_date, spec.time_label = tinfo["start"], tinfo["end"], tinfo["label"]
        spec.prev_start, spec.prev_end, spec.prev_label = tinfo["prev_start"], tinfo["prev_end"], tinfo["prev_label"]
        spec.yoy_start, spec.yoy_end, spec.yoy_label = tinfo["yoy_start"], tinfo["yoy_end"], tinfo["yoy_label"]
    if re.search(r"下滑最快|下降最多|跌得最|降幅最大|掉得最快", text):
        spec.compare = "decline_rank"
        if not spec.prev_start and spec.start_date:
            spec.prev_start, spec.prev_end, spec.prev_label = "2026-04-01", "2026-06-30", "上一等长周期"
    elif "同比" in text or "比去年同期" in text:
        spec.compare = "yoy"
    elif "环比" in text or "比上季度" in text or "较上季度" in text or "比上月" in text or "相比上月" in text or "比上个月" in text:
        spec.compare = "mom"

    # 5. 分组维度与时间粒度
    if re.search(r"每日|每天|按天", text):
        spec.time_grain = "day"
    elif re.search(r"每月|月度|逐月|按月|月度趋势", text) or ("趋势" in text and "季度" not in text):
        spec.time_grain = "month"
    elif re.search(r"每季度|按季度", text):
        spec.time_grain = "quarter"

    if re.search(r"哪类|哪些品类|各品类|各类|品类排名|品类对比|产品类别|哪类产品", text):
        spec.group_by = ["category"]
    elif re.search(r"哪款|哪些商品|哪个商品|各商品|单品|商品排名|畅销商品|卖得最好的.*商品|Top\s*\d+.*商品", text, flags=re.IGNORECASE):
        spec.group_by = ["product_name"]
    elif re.search(r"哪个大区|哪些大区|各大区|各区域|区域排名|地区排名|各片区|不同大区", text):
        spec.group_by = ["region"]
    elif re.search(r"各渠道|哪个渠道|不同渠道|按渠道|渠道排名|渠道对比", text):
        spec.group_by = ["channel"]
    elif re.search(r"各客户等级|不同等级客户|客户等级分布", text):
        spec.group_by = ["customer_tier"]

    if not spec.group_by and spec.time_grain in ("month", "quarter", "day"):
        # 时间序列趋势查询按时间分组
        pass

    # 6. Top-N 与排序
    tm = re.search(r"(?:top|前|前\s*)(\d{1,2})\s*(?:名|个|款|位)?", text, flags=re.IGNORECASE)
    if tm:
        spec.top_n = int(tm.group(1))
    elif re.search(r"最高的是哪个|最低的是哪个|最高的是哪|最高的是哪|最快的是哪", text):
        spec.top_n = 1

    # 7. 条件缺失 / 歧义 -> 主动澄清判定
    if spec.intent == "metric_query":
        if spec.ambiguous_metric_candidates:
            spec.need_clarify = True
            spec.clarify_reason = "您提到了“利润”，但样例库区分两种口径：订单口径的“毛利”（未扣期间费用）与财务口径的“净利润”（已扣返点和费用）。为避免算错口径，请确认要查哪一个？"
            spec.clarify_options = ["毛利", "净利润"]
            spec.confidence = 0.31
            return spec
        if spec.metric is None:
            spec.need_clarify = True
            spec.clarify_reason = "问题中还没有明确具体的分析指标（如销售收入、毛利、毛利率或净利润）。为了不靠猜测给数，请补充您最关心的指标。"
            spec.clarify_options = ["销售收入", "毛利", "毛利率", "净利润"]
            spec.confidence = 0.28
            return spec
        if not spec.start_date and spec.metric not in ():
            spec.need_clarify = True
            spec.clarify_reason = f"已识别指标为“{METRICS[spec.metric]['name']}”，但还缺少统计时间范围。请问您想分析哪段时间？"
            spec.clarify_options = ["2026年11月", "上季度（2026年Q3）", "2026年今年以来"]
            spec.confidence = 0.35
            return spec
    # 模糊时间词提示（不阻断有明确时间的回答，仅加不确定性说明）
    if re.search(r"前阵子|最近|近期|一段时间", text) and not spec.need_clarify and "最近一个" not in text and not re.search(r"最近\s*\d+|近\s*\d+", text):
        spec.notes.append("时间表述“最近/近期”存在模糊性，本次按最近一个完整月（2026-11）口径解释，若需其他窗口可直接追问调整。")
        spec.start_date, spec.end_date, spec.time_label = "2026-11-01", "2026-11-30", "2026年11月（模糊时间默认窗口）"
        spec.prev_start, spec.prev_end, spec.prev_label = "2026-10-01", "2026-10-31", "2026年10月"
        spec.yoy_start, spec.yoy_end, spec.yoy_label = "2025-11-01", "2025-11-30", "2025年11月"

    # 8. 综合置信度评估
    score = 0.90
    if ml_classifier and spec.intent != "metric_query":
        score = 0.55 + 0.40 * min(1.0, ml_conf)
    elif not spec.metric and spec.intent == "metric_query":
        score = 0.40
    spec.confidence = round(min(0.98, max(0.30, score)), 2)
    return spec


def merge_with_memory(current: QuerySpec, prev: dict | None) -> QuerySpec:
    """多轮记忆融合：仅对当前轮缺失且非主动排除的过滤条件做继承。"""
    if not prev or current.intent != prev.get("intent", "metric_query"):
        return current
    prev_spec = prev.get("spec", {})
    # 识别“那华南区呢？”等省略主语/指标的短追问：允许绕过澄清拦截先做记忆继承
    is_short_followup = len(current.raw_text) <= 18 and bool(re.search(r"那|呢|换成|改为|改成|呢\？|\?$", current.raw_text))
    if current.need_clarify and not is_short_followup:
        return current
    for attr in ("region", "category", "channel", "customer_tier"):
        if getattr(current, attr) is None and prev_spec.get(attr):
            setattr(current, attr, prev_spec[attr])
            current.inherited_fields.append(attr)
    if current.start_date is None and prev_spec.get("start_date"):
        current.start_date = prev_spec["start_date"]
        current.end_date = prev_spec["end_date"]
        current.time_label = prev_spec["time_label"] + "（沿用上文时间）"
        current.prev_start, current.prev_end, current.prev_label = prev_spec.get("prev_start"), prev_spec.get("prev_end"), prev_spec.get("prev_label", "")
        current.yoy_start = prev_spec.get("yoy_start")
        current.yoy_end = prev_spec.get("yoy_end")
        current.yoy_label = prev_spec.get("yoy_label", "")
        if current.metric and current.intent == "metric_query":
            current.need_clarify = False
    # 处理“那华南区呢？”这类省略主语的追问：原句没写指标但有上文指标
    if current.metric is None and current.intent == "metric_query" and prev_spec.get("metric"):
        if is_short_followup or re.search(r"那|呢|换成|改为|呢\？|\?$", current.raw_text):
            current.metric = prev_spec["metric"]
            if not current.start_date:
                current.start_date, current.end_date, current.time_label = prev_spec.get("start_date"), prev_spec.get("end_date"), prev_spec.get("time_label", "")
            current.prev_start, current.prev_end, current.prev_label = prev_spec.get("prev_start"), prev_spec.get("prev_end"), prev_spec.get("prev_label", "")
            current.yoy_start, current.yoy_end, current.yoy_label = prev_spec.get("yoy_start"), prev_spec.get("yoy_end"), prev_spec.get("yoy_label", "")
            if not current.group_by and prev_spec.get("group_by") and "那" in current.raw_text:
                current.group_by = prev_spec.get("group_by", [])
            current.need_clarify = False
            current.clarify_reason = ""
            current.confidence = 0.88
            if current.metric and current.time_label and current.time_label not in current.inherited_fields:
                current.inherited_fields.append("metric")
    return current
