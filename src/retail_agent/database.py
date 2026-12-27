"""SQLite 样例库构建与只读连接管理。

包含四张主题表：销售 sales、客户 customers、库存 inventory、财务 finance。
所有数据均由固定随机种子的仿真生成器产生（模拟数据，不含任何真实个人信息），
销售表存在退款单、财务表与订单表存在口径差，便于演示“指标口径校验”机制。
"""
from __future__ import annotations

import math
import random
import sqlite3
from datetime import date, timedelta
from pathlib import Path

from .config import DB_PATH, DATA_END_DATE, DATA_START_DATE

REGIONS = ["华东", "华南", "华北", "西南", "华中"]
REGION_WEIGHTS = {"华东": 0.32, "华南": 0.24, "华北": 0.20, "西南": 0.14, "华中": 0.10}
CITIES = {
    "华东": ["上海", "杭州", "南京", "苏州", "宁波", "合肥"],
    "华南": ["广州", "深圳", "佛山", "东莞", "厦门", "福州"],
    "华北": ["北京", "天津", "石家庄", "济南", "青岛", "太原"],
    "西南": ["成都", "重庆", "昆明", "贵阳", "绵阳", "南宁"],
    "华中": ["武汉", "长沙", "郑州", "南昌", "宜昌", "襄阳"],
}
CATEGORIES = {
    "饮料乳品": [
        ("P101", "纯牛奶250ml×12", 48.0, 34.0),
        ("P102", "无糖乌龙茶500ml×15", 65.0, 44.0),
        ("P103", "风味酸奶200g×10", 56.0, 40.0),
        ("P104", "气泡水480ml×12", 42.0, 27.0),
    ],
    "休闲食品": [
        ("P201", "每日坚果30包", 89.0, 61.0),
        ("P202", "薯片组合装", 35.0, 22.0),
        ("P203", "夹心饼干礼盒", 58.0, 36.0),
        ("P204", "麻辣零食大礼包", 76.0, 49.0),
    ],
    "粮油调味": [
        ("P301", "五常大米5kg", 68.0, 49.0),
        ("P302", "非转基因大豆油5L", 79.0, 62.0),
        ("P303", "生抽组合装", 28.0, 19.0),
        ("P304", "高筋小麦粉10kg", 52.0, 38.0),
    ],
    "日化清洁": [
        ("P401", "酵素洗衣液3kg×2", 59.0, 33.0),
        ("P402", "原木抽纸24包", 45.0, 27.0),
        ("P403", "洗洁精1kg×3", 32.0, 20.0),
        ("P404", "牙膏家庭装", 49.0, 29.0),
    ],
    "母婴用品": [
        ("P501", "婴儿纸尿裤L码", 108.0, 78.0),
        ("P502", "婴幼儿湿巾20包", 66.0, 45.0),
        ("P503", "儿童辅食米粉", 88.0, 61.0),
        ("P504", "奶瓶套装", 129.0, 89.0),
    ],
}

SCHEMA_SQL = """
CREATE TABLE customers (
    customer_id TEXT PRIMARY KEY,
    region TEXT NOT NULL,
    city TEXT NOT NULL,
    customer_tier TEXT NOT NULL,
    channel TEXT NOT NULL,
    signup_date TEXT NOT NULL,
    age_band TEXT NOT NULL
);
CREATE TABLE sales (
    order_id TEXT PRIMARY KEY,
    order_date TEXT NOT NULL,
    customer_id TEXT NOT NULL,
    product_id TEXT NOT NULL,
    product_name TEXT NOT NULL,
    category TEXT NOT NULL,
    region TEXT NOT NULL,
    channel TEXT NOT NULL,
    quantity INTEGER NOT NULL,
    unit_price REAL NOT NULL,
    unit_cost REAL NOT NULL,
    revenue REAL NOT NULL,
    is_refund INTEGER NOT NULL DEFAULT 0,
    FOREIGN KEY (customer_id) REFERENCES customers(customer_id)
);
CREATE TABLE inventory (
    snapshot_month TEXT NOT NULL,
    product_id TEXT NOT NULL,
    product_name TEXT NOT NULL,
    category TEXT NOT NULL,
    region TEXT NOT NULL,
    stock_qty INTEGER NOT NULL,
    avg_cost REAL NOT NULL,
    stock_amount REAL NOT NULL,
    inbound_qty INTEGER NOT NULL,
    outbound_qty INTEGER NOT NULL,
    PRIMARY KEY (snapshot_month, product_id, region)
);
CREATE TABLE finance (
    month TEXT NOT NULL,
    region TEXT NOT NULL,
    revenue_total REAL NOT NULL,
    cost_total REAL NOT NULL,
    operating_expense REAL NOT NULL,
    marketing_expense REAL NOT NULL,
    net_profit REAL NOT NULL,
    budget_revenue REAL NOT NULL,
    cash_inflow REAL NOT NULL,
    PRIMARY KEY (month, region)
);
CREATE INDEX idx_sales_date ON sales(order_date);
CREATE INDEX idx_sales_region_date ON sales(region, order_date);
CREATE INDEX idx_sales_cat_date ON sales(category, order_date);
CREATE INDEX idx_inventory_month ON inventory(snapshot_month);
CREATE INDEX idx_finance_month ON finance(month);
"""


def month_range(start_y: int, start_m: int, end_y: int, end_m: int) -> list[str]:
    out = []
    y, m = start_y, start_m
    while (y, m) <= (end_y, end_m):
        out.append(f"{y:04d}-{m:02d}")
        m += 1
        if m > 12:
            y, m = y + 1, 1
    return out


def build_database(db_path: Path | str = DB_PATH, seed: int = 20261227) -> Path:
    """生成完整样例库；若文件已存在则覆盖重建，保证可复现。"""
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if db_path.exists():
        db_path.unlink()
    rng = random.Random(seed)
    conn = sqlite3.connect(str(db_path))
    conn.executescript(SCHEMA_SQL)

    # 1. 客户表：750 名虚拟客户，只保留年龄段、城市、等级等脱敏属性，不存姓名和手机号
    customers = []
    tiers = ["高价值", "成长型", "普通型", "沉睡型"]
    channels = ["线上商城", "线下门店", "社区团购"]
    age_bands = ["18-25", "26-35", "36-45", "46-60", "60以上"]
    for i in range(1, 751):
        region = rng.choices(REGIONS, weights=[REGION_WEIGHTS[r] for r in REGIONS])[0]
        city = rng.choice(CITIES[region])
        tier = rng.choices(tiers, weights=[0.20, 0.30, 0.38, 0.12])[0]
        channel = rng.choice(channels)
        days_ago = rng.randint(30, 1100)
        signup = (date(2026, 12, 20) - timedelta(days=days_ago)).isoformat()
        customers.append((f"C{i:04d}", region, city, tier, channel, signup, rng.choice(age_bands)))
    conn.executemany("INSERT INTO customers VALUES (?,?,?,?,?,?,?)", customers)

    # 2. 销售表：2025-01-01 至 2026-12-20，带有季节性、促销节点、日化成本上涨与约 3% 退款
    start_d = date.fromisoformat(DATA_START_DATE)
    end_d = date.fromisoformat(DATA_END_DATE)
    tier_mult = {"高价值": 2.2, "成长型": 1.4, "普通型": 1.0, "沉睡型": 0.45}
    cat_weights = {"饮料乳品": 0.28, "休闲食品": 0.24, "粮油调味": 0.18, "日化清洁": 0.19, "母婴用品": 0.11}
    sales = []
    order_seq = 1
    d = start_d
    while d <= end_d:
        m = d.month
        # 季节因子：夏季饮料旺、11/12月大促旺、春节粮油旺
        season = 1.0 + 0.12 * math.sin((m - 3) / 12.0 * 2 * math.pi)
        if m in (11, 12):
            season *= 1.28
        if m in (1, 2):
            season *= 1.10
        day_orders = int(rng.gauss(58 * season, 8))
        for _ in range(max(8, day_orders)):
            region = rng.choices(REGIONS, weights=[REGION_WEIGHTS[r] for r in REGIONS])[0]
            pool = [c for c in customers if c[1] == region]
            cust = rng.choice(pool)
            tier = cust[3]
            cat = rng.choices(list(CATEGORIES.keys()), weights=[cat_weights[c] for c in CATEGORIES])[0]
            prod = rng.choice(CATEGORIES[cat])
            pid, pname, base_price, base_cost = prod
            price = round(base_price * rng.uniform(0.95, 1.05), 2)
            cost = base_cost
            qty = max(1, int(rng.gauss(2.2 * tier_mult[tier] ** 0.35, 0.8)))

            # 业务规律注入（用于检验智能体能否真实发现）：
            # (a) 2026年Q3 日化清洁原材料上涨、促销降价，导致华东等区域日化毛利明显下滑
            if cat == "日化清洁" and date(2026, 7, 1) <= d <= date(2026, 9, 30):
                cost *= 1.30
                price *= 0.94
            # (b) 饮料乳品在 2026 年 6 月夏季因梅雨低温销量偏弱
            if cat == "饮料乳品" and d.year == 2026 and d.month == 6:
                if rng.random() < 0.30:
                    continue
            # (c) 母婴用品 2026 下半年稳步增长
            if cat == "母婴用品" and d.year == 2026 and d.month >= 7:
                qty += 1

            if rng.random() < 0.14:
                channel = "线上商城"
            else:
                channel = rng.choices(channels, weights=[0.55, 0.30, 0.15])[0]
            is_refund = 1 if rng.random() < 0.03 else 0
            revenue = round(qty * price, 2)
            sales.append((
                f"SO{order_seq:07d}", d.isoformat(), cust[0], pid, pname, cat, region, channel,
                qty, price, round(cost, 2), revenue, is_refund
            ))
            order_seq += 1
        d += timedelta(days=1)
    conn.executemany("INSERT INTO sales VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", sales)

    # 3. 库存表：月度大区×单品快照，日化在 Q3 出现积压（周转天数上升）
    months = month_range(2025, 1, 2026, 11)
    inv_rows = []
    for ym in months:
        y, mm = int(ym[:4]), int(ym[5:])
        for region in REGIONS:
            for cat, prods in CATEGORIES.items():
                for pid, pname, _, base_cost in prods:
                    base_stock = 320 if region in ("华东", "华南") else 210
                    stock = int(base_stock * rng.uniform(0.82, 1.18))
                    outbound = int(stock * rng.uniform(0.75, 1.25))
                    inbound = outbound + rng.randint(-40, 40)
                    if cat == "日化清洁" and ym in ("2026-07", "2026-08", "2026-09"):
                        stock = int(stock * 1.45)
                        outbound = int(outbound * 0.68)
                    stock_amount = round(stock * base_cost, 2)
                    inv_rows.append((ym, pid, pname, cat, region, stock, base_cost, stock_amount, max(0, inbound), max(1, outbound)))
    conn.executemany("INSERT INTO inventory VALUES (?,?,?,?,?,?,?,?,?,?)", inv_rows)

    # 4. 财务表：月度大区财务确认口径（扣除渠道返点与全额退款，和订单 GMV 存在 2%~4% 口径差）
    fin_rows = []
    cur = conn.cursor()
    for ym in months:
        for region in REGIONS:
            cur.execute(
                "SELECT SUM(revenue), SUM(revenue - quantity*unit_cost) FROM sales "
                "WHERE substr(order_date,1,7)=? AND region=? AND is_refund=0", (ym, region)
            )
            gmv, gp = cur.fetchone()
            gmv = gmv or 0.0
            rebate = 0.032 if ym in ("2025-11", "2026-06", "2026-11") else 0.022
            rev_total = round(gmv * (1 - rebate), 2)
            cost_total = round(rev_total * 0.66, 2)
            opex = round(rev_total * 0.11, 2)
            mkt = round(rev_total * (0.075 if ym in ("2025-11", "2026-06", "2026-11") else 0.055), 2)
            net_profit = round(rev_total - cost_total - opex - mkt, 2)
            budget = round(gmv * 1.04, 2)
            cash_in = round(rev_total * rng.uniform(0.92, 1.05), 2)
            fin_rows.append((ym, region, rev_total, cost_total, opex, mkt, net_profit, budget, cash_in))
    conn.executemany("INSERT INTO finance VALUES (?,?,?,?,?,?,?,?,?)", fin_rows)
    conn.commit()
    conn.close()
    return db_path


def get_readonly_connection(db_path: Path | str = DB_PATH) -> sqlite3.Connection:
    """以 SQLite 只读 URI 模式打开数据库，从数据库引擎层阻断一切写入。"""
    uri = f"file:{Path(db_path).resolve().as_posix()}?mode=ro"
    conn = sqlite3.connect(uri, uri=True, timeout=3.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only = ON;")
    return conn


if __name__ == "__main__":
    p = build_database()
    c = get_readonly_connection(p)
    for t in ("customers", "sales", "inventory", "finance"):
        print(t, c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0])
