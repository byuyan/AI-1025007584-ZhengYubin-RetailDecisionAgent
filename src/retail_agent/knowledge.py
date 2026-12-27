"""数据字典、指标口径知识库与轻量级 BM25 检索增强（RAG）。

RAG 在本系统中承担两个角色：
1. 把指标定义、计算公式、过滤规则、粒度约束等文档检索出来注入模型/解释上下文；
2. 提供别名与口径知识，支持 SQL 自检报错后的语义修正（反思重试）。
"""
from __future__ import annotations

import math
import re
from collections import Counter, defaultdict

TABLES = {
    "sales": {
        "cn": "销售订单明细表",
        "grain": "订单行（每笔订单一条记录）",
        "pk": "order_id",
        "fields": {
            "order_id": "订单编号（主键）",
            "order_date": "下单日期，格式 YYYY-MM-DD",
            "customer_id": "客户编号（外键，关联 customers.customer_id）",
            "product_id": "商品编号",
            "product_name": "商品名称",
            "category": "商品品类（饮料乳品/休闲食品/粮油调味/日化清洁/母婴用品）",
            "region": "订单所属大区（华东/华南/华北/西南/华中）",
            "channel": "销售渠道（线上商城/线下门店/社区团购）",
            "quantity": "购买件数",
            "unit_price": "成交单价（元）",
            "unit_cost": "单位成本（元）",
            "revenue": "订单成交额（元）= quantity × unit_price",
            "is_refund": "是否全额退款（1=已退款，0=有效订单；有效经营口径默认过滤 is_refund=0）",
        },
    },
    "customers": {
        "cn": "客户主数据表",
        "grain": "客户（每位脱敏客户一条记录）",
        "pk": "customer_id",
        "fields": {
            "customer_id": "客户编号（主键）",
            "region": "客户归属大区",
            "city": "客户所在城市（仅到地级市，无具体地址）",
            "customer_tier": "CRM客户等级（高价值/成长型/普通型/沉睡型）",
            "channel": "客户主渠道",
            "signup_date": "注册日期",
            "age_band": "年龄段区间（脱敏区间值）",
        },
    },
    "inventory": {
        "cn": "月末库存快照表",
        "grain": "月度 × 大区 × 单品快照",
        "pk": "(snapshot_month, product_id, region)",
        "fields": {
            "snapshot_month": "快照月份 YYYY-MM",
            "product_id": "商品编号",
            "product_name": "商品名称",
            "category": "商品品类",
            "region": "仓库所属大区",
            "stock_qty": "月末库存件数",
            "avg_cost": "库存平均单位成本（元）",
            "stock_amount": "月末库存金额（元）= stock_qty × avg_cost",
            "inbound_qty": "当月入库件数",
            "outbound_qty": "当月出库件数",
        },
    },
    "finance": {
        "cn": "月度大区财务汇总表",
        "grain": "月度 × 大区",
        "pk": "(month, region)",
        "fields": {
            "month": "会计月份 YYYY-MM",
            "region": "大区",
            "revenue_total": "财务确认营业收入（元，扣除退款与渠道返点后按权责发生制确认）",
            "cost_total": "营业成本（元）",
            "operating_expense": "运营与管理费用（元）",
            "marketing_expense": "营销费用（元）",
            "net_profit": "净利润（元）= revenue_total - cost_total - operating_expense - marketing_expense",
            "budget_revenue": "预算收入目标（元）",
            "cash_inflow": "经营性现金流入（元）",
        },
    },
}

# 指标口径定义：sql_tpl 中的 {a} 为表别名占位符
METRICS = {
    "revenue": {
        "name": "销售收入", "unit": "元", "table": "sales",
        "sql_tpl": "ROUND(SUM({a}.revenue), 2)",
        "formula": "销售收入 = Σ 有效订单成交额（SUM(revenue)）",
        "caliber": "订单口径，默认剔除 is_refund=1 的全额退款单；与财务权责发生制营业收入存在返点/结算口径差",
        "keywords": ["销售收入", "销售额", "营收", "营业额", "流水", "成交额", "收入"],
        "needs_refund": True,
    },
    "gross_profit": {
        "name": "毛利", "unit": "元", "table": "sales",
        "sql_tpl": "ROUND(SUM({a}.revenue - {a}.quantity * {a}.unit_cost), 2)",
        "formula": "毛利 = Σ（订单成交额 − 数量 × 单位成本）",
        "caliber": "订单口径，默认剔除全额退款单；未扣期间费用与税费，不等于财务净利润",
        "keywords": ["毛利", "毛利润"],
        "needs_refund": True,
    },
    "gross_margin": {
        "name": "毛利率", "unit": "%", "table": "sales",
        "sql_tpl": "ROUND(SUM({a}.revenue - {a}.quantity * {a}.unit_cost) / NULLIF(SUM({a}.revenue), 0) * 100, 2)",
        "formula": "毛利率 =（销售收入 − 销售成本）÷ 销售收入 × 100%",
        "caliber": "先汇总分子分母再相除（加权毛利率），不是对各订单毛利率简单平均",
        "keywords": ["毛利率"],
        "needs_refund": True,
    },
    "sales_qty": {
        "name": "销量", "unit": "件", "table": "sales",
        "sql_tpl": "SUM({a}.quantity)",
        "formula": "销量 = Σ 有效订单购买件数（SUM(quantity)）",
        "caliber": "仅统计未全额退款的有效订单件数",
        "keywords": ["销量", "销售量", "件数", "卖了多少件", "出货件数"],
        "needs_refund": True,
    },
    "order_count": {
        "name": "订单量", "unit": "单", "table": "sales",
        "sql_tpl": "COUNT(*)",
        "formula": "订单量 = 有效订单行数 COUNT(*)",
        "caliber": "剔除全额退款单后的订单记录条数",
        "keywords": ["订单量", "订单数", "多少单", "单量", "笔数"],
        "needs_refund": True,
    },
    "avg_order_value": {
        "name": "客单价", "unit": "元/单", "table": "sales",
        "sql_tpl": "ROUND(SUM({a}.revenue) / NULLIF(COUNT(*), 0), 2)",
        "formula": "客单价 = 有效订单销售额 ÷ 有效订单量",
        "caliber": "按订单行均值口径计算",
        "keywords": ["客单价", "平均客单", "单均金额"],
        "needs_refund": True,
    },
    "net_profit": {
        "name": "净利润", "unit": "元", "table": "finance",
        "sql_tpl": "ROUND(SUM({a}.net_profit), 2)",
        "formula": "净利润 = 营业收入 − 营业成本 − 运营费用 − 营销费用",
        "caliber": "财务月度汇总口径（finance 表），已扣渠道返点与期间费用",
        "keywords": ["净利润", "净利"],
        "needs_refund": False,
    },
    "net_margin": {
        "name": "净利率", "unit": "%", "table": "finance",
        "sql_tpl": "ROUND(SUM({a}.net_profit) / NULLIF(SUM({a}.revenue_total), 0) * 100, 2)",
        "formula": "净利率 = 净利润合计 ÷ 财务营业收入合计 × 100%",
        "caliber": "财务口径（finance 表）",
        "keywords": ["净利率"],
        "needs_refund": False,
    },
    "budget_rate": {
        "name": "预算达成率", "unit": "%", "table": "finance",
        "sql_tpl": "ROUND(SUM({a}.revenue_total) / NULLIF(SUM({a}.budget_revenue), 0) * 100, 2)",
        "formula": "预算达成率 = 财务确认营业收入 ÷ 预算收入目标 × 100%",
        "caliber": "财务口径，大于 100% 表示超额完成预算",
        "keywords": ["预算达成率", "达成率", "预算完成"],
        "needs_refund": False,
    },
    "stock_amount": {
        "name": "期末库存金额", "unit": "元", "table": "inventory",
        "sql_tpl": "ROUND(SUM({a}.stock_amount), 2)",
        "formula": "期末库存金额 = Σ（月末库存件数 × 平均成本）",
        "caliber": "时点指标：时间窗未指定单一月份时取窗口内最后一个快照月，严禁跨月直接求和",
        "keywords": ["库存金额", "库存货值", "库存资金"],
        "needs_refund": False,
    },
    "stock_qty": {
        "name": "期末库存量", "unit": "件", "table": "inventory",
        "sql_tpl": "SUM({a}.stock_qty)",
        "formula": "期末库存量 = Σ 月末库存件数",
        "caliber": "时点指标：取窗口内最后一个快照月，跨月求和会重复计算库存",
        "keywords": ["库存量", "库存数量", "库存件数", "还有多少货", "库存多少"],
        "needs_refund": False,
    },
    "turnover_days": {
        "name": "库存周转天数", "unit": "天", "table": "inventory",
        "sql_tpl": "ROUND(SUM({a}.stock_qty) * 30.0 / NULLIF(SUM({a}.outbound_qty), 0), 1)",
        "formula": "库存周转天数 ≈ 期末库存件数 × 30 ÷ 当月出库件数",
        "caliber": "月化近似口径（按每月 30 天折算），仅取单个快照月，不可跨月累加库存",
        "keywords": ["库存周转天数", "周转天数", "周转慢"],
        "needs_refund": False,
    },
}

METRIC_ALIASES = {
    "revenue": ["销售额", "营收", "营业收入", "营业额", "流水", "成交额", "销售收入"],
    "gross_profit": ["毛利额", "毛利润", "毛利"],
    "gross_margin": ["毛利率", "毛利水平", "利润率(毛利)"],
    "sales_qty": ["销量", "销售量", "卖出多少", "卖了多少"],
    "stock_amount": ["库存金额", "库存货值", "压货资金", "库存占用资金"],
    "stock_qty": ["库存", "存货", "库存数量"],
}

REGION_MAP = {
    "华东": ["华东区", "华东地区", "华东大区", "华东"], "华南": ["华南区", "华南地区", "华南大区", "华南"],
    "华北": ["华北区", "华北地区", "华北大区", "华北"], "西南": ["西南区", "西南地区", "西南大区", "西南"],
    "华中": ["华中区", "华中地区", "华中大区", "华中"],
}
CATEGORY_MAP = {
    "饮料乳品": ["饮料乳品", "饮料", "乳品", "牛奶"],
    "休闲食品": ["休闲食品", "零食", "休闲零食"],
    "粮油调味": ["粮油调味", "粮油", "调味品", "大米"],
    "日化清洁": ["日化清洁", "日化", "洗护", "清洁用品"],
    "母婴用品": ["母婴用品", "母婴"],
}
CHANNEL_MAP = {
    "线上商城": ["线上商城", "线上", "电商渠道"],
    "线下门店": ["线下门店", "线下", "门店"],
    "社区团购": ["社区团购", "团购"],
}
TIER_MAP = {
    "高价值": ["高价值客户", "高价值"], "成长型": ["成长型客户", "成长型"],
    "普通型": ["普通客户", "普通型"], "沉睡型": ["沉睡客户", "沉睡型"],
}

BUSINESS_RULES = [
    "有效订单规则：凡涉及销售额、毛利、毛利率、销量、订单量的查询，默认过滤 is_refund = 0。",
    "粒度不混算规则：sales 是订单粒度，inventory 是月度×大区×单品粒度，finance 是月度×大区粒度；跨表对比必须先各自按相同维度预聚合再合并，禁止直接明细 JOIN 造成数据扇出翻倍。",
    "时间半开区间规则：日期字段为 YYYY-MM-DD 字符串，月份过滤使用 order_date >= 'YYYY-MM-01' AND order_date < '下月01日'，季度同理，避免漏算月末当天。",
    "时点库存规则：库存量与库存金额为月末时点值，跨月窗口只能取最后一个月快照或求月均，不能把多个月末库存直接相加。",
    "比率计算规则：毛利率与净利率必须先 SUM 分子和分母再相除，不能对比率列直接 AVG（除非明确说明为简单平均）。",
    "人工复核规则：所有输出仅作经营参考（AI 生成，仅供参考），涉及调价、大规模补货等关键决策须由业务负责人复核确认。",
]


def build_kb_documents() -> list[dict]:
    docs = []
    for mkey, m in METRICS.items():
        text = f"指标：{m['name']}（{mkey}）。公式：{m['formula']}。口径说明：{m['caliber']}。适用表：{m['table']}。常用叫法：{'、'.join(m['keywords'])}。"
        docs.append({"id": f"metric_{mkey}", "type": "metric", "title": f"指标口径-{m['name']}", "text": text, "key": mkey})
    for tkey, t in TABLES.items():
        fields_desc = "；".join(f"{k}({v})" for k, v in t["fields"].items())
        text = f"数据表：{t['cn']}（{tkey}），粒度：{t['grain']}，主键：{t['pk']}。字段：{fields_desc}"
        docs.append({"id": f"table_{tkey}", "type": "schema", "title": f"数据表结构-{tkey}", "text": text, "key": tkey})
    for i, r in enumerate(BUSINESS_RULES, 1):
        docs.append({"id": f"rule_{i}", "type": "rule", "title": f"业务规则{i}", "text": r, "key": f"rule_{i}"})
    return docs


def tokenize(text: str) -> list[str]:
    """中英文混合分词：英文数字按词切分，中文用单字+二字组保留检索粒度。"""
    tokens = []
    for word in re.findall(r"[a-zA-Z_][a-zA-Z0-9_]*|\d+", text.lower()):
        tokens.append(word)
    chars = re.findall(r"[一-龥]", text)
    tokens.extend(chars)
    tokens.extend("".join(pair) for pair in zip(chars, chars[1:]))
    return tokens


class BM25KnowledgeBase:
    """从零实现的 BM25 检索器（不依赖外部向量库，保证离线可复现）。"""

    def __init__(self, docs: list[dict] | None = None):
        self.docs = docs or build_kb_documents()
        self.k1, self.b = 1.5, 0.75
        self.doc_tokens = [tokenize(d["title"] + " " + d["text"]) for d in self.docs]
        self.doc_tf = [Counter(t) for t in self.doc_tokens]
        self.avgdl = sum(len(t) for t in self.doc_tokens) / max(1, len(self.doc_tokens))
        df = defaultdict(int)
        for tokens in self.doc_tokens:
            for w in set(tokens):
                df[w] += 1
        n = len(self.docs)
        self.idf = {w: math.log(1 + (n - freq + 0.5) / (freq + 0.5)) for w, freq in df.items()}

    def search(self, query: str, top_k: int = 4, doc_type: str | None = None) -> list[dict]:
        q_tokens = tokenize(query)
        scored = []
        for i, tf in enumerate(self.doc_tf):
            if doc_type and self.docs[i]["type"] != doc_type:
                continue
            dl = len(self.doc_tokens[i])
            score = 0.0
            for w in q_tokens:
                if w not in tf:
                    continue
                freq = tf[w]
                idf = self.idf.get(w, math.log(1 + len(self.docs)))
                score += idf * (freq * (self.k1 + 1)) / (freq + self.k1 * (1 - self.b + self.b * dl / self.avgdl))
            if score > 0:
                item = dict(self.docs[i])
                item["score"] = round(score, 3)
                scored.append(item)
        scored.sort(key=lambda x: x["score"], reverse=True)
        return scored[:top_k]

    def metric_knowledge(self, metric_key: str) -> dict:
        return METRICS[metric_key]
