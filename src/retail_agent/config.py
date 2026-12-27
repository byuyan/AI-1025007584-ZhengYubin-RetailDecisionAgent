"""全局配置模块：路径、业务基准日期、大模型环境变量与自检阈值。"""
from pathlib import Path
import os

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = PROJECT_ROOT / "data"
DB_PATH = DATA_DIR / "retail.db"

# 业务基准日期：固定为作业实验日期，保证“上季度”“最近一个月”等相对时间口径可复现
REFERENCE_DATE = "2026-12-27"
LATEST_COMPLETE_MONTH = "2026-11"
DATA_START_DATE = "2025-01-01"
DATA_END_DATE = "2026-12-20"

# 大模型配置：仅通过环境变量读取，严禁把密钥写进代码或上传到 Git
LLM_BASE_URL = os.environ.get("LLM_BASE_URL", "https://api.moonshot.cn/v1")
LLM_API_KEY = os.environ.get("LLM_API_KEY", "")
LLM_MODEL = os.environ.get("LLM_MODEL", "kimi-k2-0905-preview")
LLM_TIMEOUT = float(os.environ.get("LLM_TIMEOUT", "20"))

# 安全与自检阈值
MAX_LIMIT = 500                 # 单次查询最大返回行数
QUERY_TIMEOUT_SECONDS = 3.0     # 单条 SQL 最长执行时间
MAX_REFLECT_RETRIES = 2         # 自检失败后的最大反思重试次数
MIN_CONFIDENCE_ANSWER = 0.58    # 低于该置信度触发主动澄清而非猜测
MAGNITUDE_WARN_RATIO = 8.0      # 均值量级偏离历史中位数超过该倍数时预警
