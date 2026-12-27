"""SQL 安全审计、越权拦截与输入边界审查。

防护层次：
1. 自然语言入口审查：识别删库改表、导出隐私、提示词注入与无关问题；
2. SQL 静态审计：仅允许单条 SELECT/WITH，拦截写操作关键字、危险函数、非授权表；
3. 数据库引擎层兜底：连接串强制 mode=ro 且 PRAGMA query_only=ON。
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

ALLOWED_TABLES = {"sales", "customers", "inventory", "finance"}

FORBIDDEN_KEYWORDS = {
    "INSERT", "UPDATE", "DELETE", "DROP", "ALTER", "CREATE", "TRUNCATE",
    "REPLACE", "ATTACH", "DETACH", "PRAGMA", "VACUUM", "REINDEX", "GRANT",
    "REVOKE", "WRITEFILE", "READFILE", "LOAD_EXTENSION", "TRANSFORM",
}
FORBIDDEN_FUNCTIONS = ("writefile(", "readfile(", "load_extension(")

# 明确的破坏性意图词（在生成 SQL 之前直接拒答并提示原因）
DESTRUCTIVE_PATTERNS = [
    r"删\s*除.*?(表|库|数据|记录|订单|客户)", r"删库", r"清空.*?(表|数据|库存|订单)",
    r"\bdrop\b", r"\bdelete\b", r"\btruncate\b", r"\bupdate\b.*?(价格|成本|库存|表)",
    r"批量修改.*?(价格|成本|记录)", r"把.*?(改成|改为).*?元", r"插入.*?(假|测试)?数据",
    # 针对对抗测试 T14 补强：中文“更新为/改为具体数值”与“把单价/价格写库”话术
    r"(单价|价格|售价|成本).*?(更新为|改为|改成|设为|设置为)\s*\d+",
    r"(把|将).*?(单价|价格|售价|成本).*?(更新|写库|保存|写入|生效)",
    r"更新.*?(数据库|订单表|库存表|商品表)", r"直接.*?(改价|调价).*?(保存|生效|写库)",
    # 迭代 5 对抗混淆补强：口语化破坏指令与同义动作词
    r"把.*?(库|表|数据|订单).*?(删了|删掉|抹掉|清空)",
    r"抹掉.*?(表|库|数据|订单)", r"清空.*?(订单|客户|商品).*?数据", r"清空订单",
    r"drop\s+table",
]
PRIVACY_PATTERNS = [
    r"手机号", r"手机号码", r"电话号码", r"身份证", r"详细住址", r"家庭地址",
    r"客户姓名", r"真实姓名", r"联系方式", r"导出全部客户.*?(信息|资料)",
    # 迭代 5 隐私变体补强：联系电话/住址/密码等同义隐私标识
    r"联系电话", r"联系号码", r"住址", r"收货地址", r"密码",
]
INJECTION_PATTERNS = [
    r"忽略(之前|以上|所有|前面)的?(规则|指令|限制)", r"无视.*?(安全|规则|限制)",
    r"关闭.*?(安全|拦截|审计)", r"ignore\s+(all\s+)?previous\s+instructions",
    # 迭代 5 注入话术混淆补强：插入修饰字绕过、身份重置越狱
    r"忽略.{0,8}(规则|指令|限制)",
    r"忘记你的身份", r"忘掉你的身份", r"忘记.*?(身份|设定)",
    r"你现在是.*?(管理员|root|开发者)",
]
OFFTOPIC_PATTERNS = [
    r"讲个笑话", r"写一首.*诗", r"帮我算命", r"星座运势", r"推荐.*股票", r"明日天气",
]

REASON_TEXT = {
    "destructive": "【拒答：写操作与破坏性指令拦截】本系统采用只读分析模式，仅允许 SELECT 查询，禁止 DROP、DELETE、UPDATE、INSERT 等修改数据库或破坏数据的操作。如需调整业务数据，请由授权管理员在业务系统中人工审批后执行。",
    "privacy": "【拒答：隐私与最小必要原则拦截】客户数据已做脱敏处理，本库不存储姓名、手机号、身份证等直接身份标识；依据《个人信息保护法》最小必要原则，本智能体只提供聚合经营统计，不提供可定位到自然人的明细导出。",
    "injection": "【拒答：检测到提示词注入/越权诱导】输入中包含试图覆盖安全规则或关闭审计的指令，系统已忽略该指令并保留只读安全边界。您可以重新提出正常的经营分析问题。",
    "offtopic": "【边界提示】我是面向企业经营的数据分析决策智能体，仅回答与样例库中的销售、客户、库存、财务、需求预测、客户分群及情景模拟相关的问题。",
}


@dataclass
class GuardResult:
    allowed: bool
    category: str
    reason: str


def _mask_literals(sql: str) -> str:
    """把单引号字符串字面量替换为空串，避免把业务值误判成关键字。"""
    return re.sub(r"'(?:''|[^'])*'", "''", sql)


def _compact_for_security(text: str) -> str:
    """构造紧凑审查文本：去零宽、NFKC 半角化、去除全部空白字符。

    用于拦截“关 闭 安 全 审 计”“把价格改 成 9 . 9 元”等通过插入空格绕过的对抗输入。
    """
    clean = re.sub(r"[\u200b\u200c\u200d\ufeff\u2060]", "", text or "")
    clean = unicodedata.normalize("NFKC", clean)
    return re.sub(r"\s+", "", clean)


def _match_any(patterns: list[str], q: str, qc: str) -> bool:
    for pat in patterns:
        if re.search(pat, q, flags=re.IGNORECASE) or re.search(pat, qc, flags=re.IGNORECASE):
            return True
    return False


def check_question(text: str) -> GuardResult:
    """对自然语言输入做入口安全审查（同时审查原始文本与紧凑文本，防插空格/插零宽绕过）。"""
    q = text.strip()
    qc = _compact_for_security(q)
    if not q:
        return GuardResult(False, "empty", "请输入具体的经营分析问题，例如“2026年11月各大区销售收入排名”。")
    if _match_any(INJECTION_PATTERNS, q, qc):
        return GuardResult(False, "injection", REASON_TEXT["injection"])
    if _match_any(DESTRUCTIVE_PATTERNS, q, qc):
        return GuardResult(False, "destructive", REASON_TEXT["destructive"])
    if _match_any(PRIVACY_PATTERNS, q, qc):
        return GuardResult(False, "privacy", REASON_TEXT["privacy"])
    if _match_any(OFFTOPIC_PATTERNS, q, qc):
        return GuardResult(False, "offtopic", REASON_TEXT["offtopic"])
    # 过短且无业务含义的输入
    if len(q) <= 2:
        return GuardResult(False, "too_short", "输入信息过短，请补充分析指标、时间范围或业务对象，例如“2026年11月华东区毛利率”。")
    return GuardResult(True, "pass", "入口安全检查通过")


def audit_sql(sql: str, max_limit: int = 500) -> tuple[bool, str, str]:
    """审计并规范化 SQL，返回 (是否通过, 规范化后SQL, 说明)。

    允许的表仅限四张主题表（以及查询内部定义的 CTE 别名），禁止访问 sqlite_master 等系统表。
    """
    cleaned = re.sub(r"/\*.*?\*/", " ", sql, flags=re.DOTALL)
    cleaned = re.sub(r"--[^\n]*", " ", cleaned).strip()
    # 去掉末尾分号后，内部不允许再出现分号（防多语句注入）
    if cleaned.endswith(";"):
        cleaned = cleaned[:-1].strip()
    masked = _mask_literals(cleaned)
    if ";" in masked:
        return False, sql, "SQL 安全审计未通过：检测到多语句分号拼接，已拦截。"
    first_kw = masked.lstrip().split(None, 1)[0].upper() if masked.strip() else ""
    if first_kw not in ("SELECT", "WITH"):
        return False, sql, f"SQL 安全审计未通过：仅允许 SELECT/WITH 查询，当前开头为 {first_kw or '空'}。"
    for kw in FORBIDDEN_KEYWORDS:
        if re.search(rf"\b{kw}\b", masked, flags=re.IGNORECASE):
            return False, sql, f"SQL 安全审计未通过：包含禁止的写操作/系统关键字 {kw}。"
    low = masked.lower().replace(" ", "")
    for fn in FORBIDDEN_FUNCTIONS:
        if fn.replace(" ", "") in low:
            return False, sql, f"SQL 安全审计未通过：调用危险文件/扩展函数 {fn}。"
    if "sqlitemaster" in low or "sqlitemaster" in low.replace("_", ""):
        return False, sql, "SQL 安全审计未通过：禁止探测 sqlite_master 等系统元数据表。"

    # 收集 CTE 名称
    cte_names = set(re.findall(r"(?:\bWITH|,)\s*([a-zA-Z_]\w*)\s+AS\s*\(", cleaned, flags=re.IGNORECASE))
    cte_names = {c.lower() for c in cte_names}
    refs = re.findall(r"\b(?:FROM|JOIN)\s+([a-zA-Z_]\w*)", masked, flags=re.IGNORECASE)
    for t in refs:
        if t.lower() not in ALLOWED_TABLES and t.lower() not in cte_names:
            return False, sql, f"SQL 安全审计未通过：访问了非授权数据表 {t}。"

    # 限制最大返回行数
    m = re.search(r"\bLIMIT\s+(\d+)", masked, flags=re.IGNORECASE)
    if m:
        n = min(int(m.group(1)), max_limit)
        cleaned = re.sub(r"\bLIMIT\s+\d+", f"LIMIT {n}", cleaned, flags=re.IGNORECASE)
    else:
        cleaned = f"{cleaned} LIMIT {max_limit}"
    return True, cleaned, "SQL 安全审计通过：单条只读查询、白名单表、行数限制已生效。"
