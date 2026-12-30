# 面向中小零售企业的经营数据分析决策智能体（RetailDecisionAgent）

> **仓库命名对应说明**：按课程要求命名规则（课程号-学号-姓名-项目名），标准中文仓库名为 `AI-1025007584-郑宇彬-零售数据分析决策智能体`。因 GitHub 仓库名不支持中文字符，本远程仓库采用拼音与英文等价命名 `AI-1025007584-ZhengYubin-RetailDecisionAgent`。
> 武汉理工大学 经济学院《人工智能原理与应用》课程结课大作业（选题四：企业数据分析决策智能体）
> 姓名：郑宇彬｜学号：1025007584｜班级：数字经济2503｜指导老师：刘平峰

本项目面向中小零售企业在经营分析中普遍存在的“取数靠人、口径不一、异常难辨、决策拍脑袋”痛点，设计并实现了一个**可真实运行、只读安全、口径可追溯、结果可自我校验**的经营数据分析决策智能体。系统遵循“感知 → 规划 → 记忆 → 工具调用 → 执行 → 反思”闭环，将数据库理论、自然语言处理、机器学习、搜索与规划、大模型与 RAG 等课程知识单元有机串联。

## 一、在线运行入口（无需本地安装）

**公网在线体验地址**：https://4m1vc32qwspfs.doubao.link/app/app_17mrprtnnzp

在线页面通过 **Pyodide（WebAssembly）** 在浏览器内真实加载 Python 3 运行时、NumPy 与只读 SQLite 引擎（`sqlite3`），并加载与本仓库一致的 `src/retail_agent/` 核心代码、`data/retail.db` 数据库以及 **`skills/` 目录下全部 8 个 `SKILL.md` 与 2 份 `references/` 附件**（写入浏览器内存文件系统 MEMFS）。首次加载需拉取运行库与约 9.5 MB 样例库（Pyodide 已配置 Cloudflare / jsDelivr / Fastly 多线路自动切换与 30 秒超时兜底），顶部徽标显示“在线智能体已就绪（WASM 内真跑 Python + SQLite）”即可开始提问；提问后结果卡会显示紫色“🧩 技能”徽章，左侧第 5 个页签“技能包 Skills”可浏览全部 8 份 `SKILL.md` 原文。

## 二、系统架构图

![总体架构图](docs/figures/fig3_1_architecture.png)

![交互与决策流程图](docs/figures/fig3_2_interaction_flow.png)

![Agent Skills 三级渐进式披露机制](docs/figures/fig3_skill_progressive.png)

## 三、核心功能清单

1. **自然语言问数与多轮主动澄清**：支持自然语言指标、时间（含上季度、同比环比等）、大区、品类、渠道、客户等级条件解析；当“利润”等词存在毛利/净利润歧义或时间缺失时，主动发起澄清追问并提供可点击候选按钮，合并上下文后再执行，不盲目猜测。
2. **数据字典与指标口径解释（RAG）**：内置 BM25 检索知识库（4 张表数据字典、12 项指标公式口径、6 条业务规则），解释定义、维度、单位、统计期间与过滤条件，并实测展示订单流水口径收入与财务权责发生制收入之间的返点口径差异。
3. **结果自我校验与反思修正**：覆盖 SQL 执行报错自动修正（列名映射与安全模板回退，预算最多 2 轮）、空结果与聚合全 NULL 识别、量级异常提示、口径与基期检查、聚合结果复算核对；超出账期时明确转人工兜底而不编造结论。
4. **图表自动生成与洞察摘要**：Web 端 Canvas 2D 原生绘制柱状图、折线图、饼图与客户分群散点图（支持切换与 CSV 导出），自动生成同环比、Top-N、贡献度与趋势洞察。
5. **决策建议与情景模拟**：基于需求价格弹性公式进行调价敏感性模拟、基于库存周转模型进行补货模拟，结合预测与客户分层结果输出运营建议，并在每条回答末尾标注“AI 生成，仅供参考（关键经营决策须人工复核）”。
6. **多层安全防护与审计留痕**：入口语义安全审查拦截提示词注入、删改语句、个人隐私导出与无关闲聊；SQL 静态审计只允许单条 `SELECT/WITH`、四张白名单表、禁止文件/系统表函数并自动追加 `LIMIT 500`；SQLite 以 `mode=ro` + `PRAGMA query_only=ON` 只读打开；全程写审计日志。
7. **标准 Agent Skills 技能包路由（8 个 SKILL.md）**：按业界标准 Agent Skills 目录规范组织 8 个业务技能包，每个技能包含 YAML frontmatter（`name`、`description`、`version`、`allowed-tools`、`prompts`、`category`、`core-function`、`triggers`）与 6 节标准 SOP 正文；运行时由 `SkillRegistry` 按三级渐进式披露（Progressive Disclosure）真实读取 `SKILL.md` 文件并注入主/协同技能徽章与执行轨迹。

## 三点五、前沿基准定位与业务价值测算（迭代 1 新增）

- **前沿基准定位（真实文献核查）**：ICLR 2025 Oral 论文 *Spider 2.0* 显示，DAIL-SQL + GPT-4o 在企业级复杂基准上的执行准确率从 Spider 1.0 的 86.6% 暴跌至 **5.68%**，o1-preview 代码智能体框架也仅 **17.0%**（ICLR 正式版口径）；BIRD 官方榜单截至 2026-12 前列方法（带 Oracle 知识）测试集准确率约 **83.62%**，仍低于人类工程师基线 **92.96%**。这从实证上解释了本系统为何采用“口径知识库 + 确定性图搜索规划 + 主动澄清与反思兜底”的混合架构而非纯端到端大模型生成 SQL。图见 `docs/figures/fig2_frontier_benchmark.png`。
- **可复算的业务价值量化模块 `src/retail_agent/value_model.py`**：直接读取 `finance` 表 23 个完整月财务确认收入中位数（实测 **202,759.36 元/月**，年化约 243.31 万元）作为企业规模基数；将单次耗时与时薪明确声明为透明可调输入假设，对轻度/中度/重度三类取数负荷情景测算得到月度取数制表工时节约率分别为 **86.95% / 88.39% / 88.68%**，对应年化直接工时成本节约约 **2,994.60 / 7,398.00 / 22,242.00 元**（结果落盘于 `docs/reports/value_model_results.json`）。

## 三点六、标准 Agent Skills 技能包体系（SKILL.md 专章）

本系统将 **Skill（怎么做：领域 SOP 与工具契约）**、**Tool（用什么做：原子 Python 函数）**、**Prompt（怎么提示大模型：`prompts/*.txt` 文本模板）** 三层明确解耦，按标准 Agent Skills 规范落地，而非仅存放静态说明文档：

| 对比维度 | Skill（技能包） | Tool（原子工具） | Prompt（提示词模板） |
| --- | --- | --- | --- |
| 核心回答 | 这类业务问题“按什么步骤做、守什么边界” | “用哪个确定性计算/查询函数拿到数值” | “给大模型下达什么指令与格式约束” |
| 存储载体 | `skills/<kebab-name>/SKILL.md`（YAML frontmatter + Markdown SOP）+ 可选 `references/*.md` | `src/retail_agent/tools.py` 等模块中的 Python 函数（`TOOL_CATALOG` 注册 10 个） | `prompts/` 下 3 个 `.txt` 文件 |
| 加载方式 | **三级渐进式披露**：L1 只读元数据目录 → L2 命中才读完整正文 → L3 疑难口径才读 references | 由技能 SOP 声明 `allowed-tools`，智能体在执行环节按需调用 | 由 `load_skill()` 校验存在性，在大模型模式下按需注入 |

### 8 个标准 SKILL.md 技能包清单

| 技能目录（`skills/<name>/SKILL.md`） | 中文技能名 | 绑定工具（`allowed-tools`） | 深层引用（L3） |
| --- | --- | --- | --- |
| `nl2sql-attribution` | 经营问数与归因分析 | `query_database`、`retrieve_knowledge`、`verify_result` | `references/caliber-cheatsheet.md` |
| `metric-caliber-qa` | 指标口径解释与跨表差异辨析 | `explain_metric`、`retrieve_knowledge` | `references/cross-table-caliber.md` |
| `sql-verify-reflection` | SQL 安全审计与反思自愈 | `query_database`、`verify_result` | —（SOP 内嵌修复规则） |
| `chart-insight-report` | 图表选型与经营洞察表达 | `retrieve_knowledge` | — |
| `scenario-simulation` | 调价与补货情景模拟 | `simulate_price`、`simulate_replenishment` | — |
| `forecast-anomaly` | 营收趋势预测与稳健异常检测 | `forecast_demand`、`detect_anomalies` | — |
| `customer-segmentation` | 客户 RFM 价值分群 | `segment_customers`、`retrieve_knowledge` | — |
| `security-boundary-guard` | 安全边界审查与拒答守门 | `query_database`、`retrieve_knowledge` | — |

### 运行时真实加载证据（非摆设文件）

- **加载引擎**：新增第 16 个业务模块 `src/retail_agent/skills.py`（纯标准库 `parse_frontmatter`，不依赖 PyYAML，因此浏览器 WASM 内可直接同源执行）。`RetailAgent` 在每次响应后通过 `fallback.enrich_response → skills.enrich_with_skills` 完成技能路由与封装，返回 JSON 附带 `active_skills` 与 `skill_invocation`（主技能、协同技能、已读取的 `SKILL.md` 文件相对路径、加载的 references、绑定工具、SOP 章节与上下文节省百分比），并在 `trace` 追加“Skill 技能包路由与渐进式加载”步骤。
- **渐进式披露省上下文实测**：L1 元数据目录仅 **1,027 字符**，而 8 份 `SKILL.md` 全文合计 **13,504 字符**（L1 仅占 **7.6%**）；单次典型经营问数激活主技能 + 协同技能并加载 1 份 references 共 5,346 字符，较全量拼接节省 **60.4%**。
- **界面三重可见**：① 回答气泡顶部紫色“🧩 技能”胶囊徽章；② 左侧第 5 个页签“技能包 Skills”展示 8 张技能卡、绑定工具标签，并可展开阅读仓库中的 `SKILL.md` 全文；③ 展开执行轨迹可见“已真实读取 skills/xxx/SKILL.md”。
- **公网同源实证**：`scripts/build_static_site.py` 将 8 份 `SKILL.md` 与 2 份 references 一并写入 `pyodide_manifest.json`（共 32 个 WASM 预装载文件），公网在线站在浏览器 WASM 内同样真实读取这些文件并返回带紫色技能徽章的答案（见第 8 章 `ui_15_online_public.png`）。
- **安全与测试**：`load_reference()` 严格拦截 `..` 路径穿越（4 种攻击载荷全部拦截）；`tests/test_skills.py` 实测规范合规 **8/8**、端到端 **19/19** 通过且 **8/8 技能均作为主技能命中**，结果落盘 `docs/reports/skill_tests.json`。

## 四、目录结构

```text
RetailDecisionAgent/
├── data/
│   ├── retail.db                  # 可复现 SQLite 样例库（固定随机种子 20261227，4 张主题表）
│   ├── benchmark_nl2sql.json      # 24 条“问题—正确 SQL/正确结果”金标准标注集
│   ├── test_cases.json            # 16 条测试用例（正常 7 / 边界 5 / 对抗 4）
│   ├── intent_train.json          # 182 条自建意图分类标注语料（5 类）
│   ├── data_dictionary.json       # 数据字典导出
│   ├── metrics_knowledge.json     # 指标口径知识库导出
│   └── kb_documents.json          # BM25 RAG 检索文档集合
├── skills/                        # 标准 Agent Skills 技能包目录（8 个 SKILL.md，运行时真实读取）
│   ├── nl2sql-attribution/
│   │   ├── SKILL.md               # 经营问数与归因分析技能（含 frontmatter 与 6 节 SOP）
│   │   └── references/caliber-cheatsheet.md  # L3 指标口径速查附件
│   ├── metric-caliber-qa/
│   │   ├── SKILL.md               # 指标口径解释与跨表差异辨析技能
│   │   └── references/cross-table-caliber.md # L3 跨表口径对齐附件
│   ├── sql-verify-reflection/SKILL.md      # SQL 安全审计与反思自愈技能
│   ├── chart-insight-report/SKILL.md       # 图表选型与经营洞察表达技能
│   ├── scenario-simulation/SKILL.md        # 调价与补货情景模拟技能
│   ├── forecast-anomaly/SKILL.md           # 营收趋势预测与稳健异常检测技能
│   ├── customer-segmentation/SKILL.md      # 客户 RFM 价值分群技能
│   └── security-boundary-guard/SKILL.md    # 安全边界审查与拒答守门技能
├── src/retail_agent/              # 智能体核心源码（16 个业务模块 + __init__.py 共 17 个 .py 文件）
│   ├── config.py                  # 全局配置与 LLM 环境变量读取（Key 不落库）
│   ├── database.py                # 样例库生成器与只读连接封装
│   ├── security.py                # 输入安全审查与 SQL 静态安全审计
│   ├── knowledge.py               # 数据字典、指标口径、业务规则与 BM25 检索
│   ├── ml_models.py               # TF-IDF+Softmax 意图分类、K-means++、线性回归、MAD 异常检测（纯 NumPy）
│   ├── parser.py                  # 自然语言槽位抽取、置信度与记忆合并
│   ├── sql_builder.py             # BFS 主外键连接路径搜索、跨粒度 CTE 预聚合与 SQL 模板生成
│   ├── memory.py                  # 短期上下文记忆与会话焦点摘要
│   ├── llm_client.py              # 国产大模型接口客户端（urllib 实现，可配置 Kimi 等 OpenAI 兼容接口）
│   ├── tools.py                   # 工具目录与工具调度器（TOOL_CATALOG 注册 10 个原子工具）
│   ├── skills.py                  # 【本轮新增】Skill 技能包注册表、frontmatter 解析、三级加载与路由封装
│   ├── fallback.py                # 四级异常兜底（P0–P3）与响应证据链/技能信息统一封装
│   ├── text_normalize.py          # 输入文本规范化与确定性错字/口语容错
│   ├── value_model.py             # 人工取数工时与业务价值量化测算
│   ├── agent.py                   # RetailAgent 主控闭环、技能注册表挂载、反思修正与编排
│   ├── server.py                  # 基于标准库 http.server 的本地 HTTP API（/api/meta 返回 skills 目录）
│   └── __init__.py
├── prompts/                       # 提示词模板文件（系统提示词、NL2SQL、反思修正）
├── web/                           # 前端三件套（含技能包 Skills 页签与紫色技能徽章，支持本地服务与 Pyodide 双通道）
├── scripts/                       # 数据库/测试集/评测/静态打包/截图/录屏/绘图等可复现脚本
├── tests/
│   ├── run_evaluation.py          # 金标准评测、功能测试、安全测试与消融实验脚本
│   ├── test_skills.py             # 【本轮新增】SKILL.md 规范、渐进式加载、安全沙箱与端到端路由专项测试
│   └── results/                   # 评测结果副本
├── docs/
│   ├── figures/                   # 报告架构图、流程图、ER 图与实验图表
│   ├── screenshots/               # 真实运行界面高清截图（首页与全部主要功能）
│   ├── reports/                   # 评测汇总 JSON、逐条记录、改进前留证、安全审计记录
│   └── 零售经营数据分析决策智能体_演示视频.mp4  # 真实操作演示视频
├── .gitignore
└── README.md
```

## 五、运行与部署说明

### 5.1 环境依赖

- Python 3.10+（测试环境为 Python 3.10.0，Windows 11）
- 核心引擎仅依赖 `numpy`（`pip install numpy`）；Web 服务使用标准库 `http.server`，无需 Flask/FastAPI。
- 可选（用于自动化评测截图/录屏与报告生成）：`playwright`、`matplotlib`、`python-docx`、`PyMuPDF`、`imageio-ffmpeg`。

### 5.2 本地启动

```bash
# 1. 安装核心依赖
pip install numpy

# 2. （可选）用固定种子重新生成样例库
python -c "import sys; sys.path.insert(0, 'src'); from retail_agent.database import build_database; build_database()"

# 3. 启动本地服务（默认监听 127.0.0.1:8765）
python src/retail_agent/server.py --port 8765
```

浏览器打开 `http://127.0.0.1:8765` 即可使用完整本地模式（支持审计日志抽屉、数据字典与故障注入演示按钮）。直接双击打开 `web/index.html` 或静态托管 `online_site/` 时，页面会自动切换为 **Pyodide WASM 在线模式**。

### 5.3 接入国产大模型（可选增强模式）

系统默认使用本地确定性引擎（离线可复现、毫秒级响应）；如需启用大模型 SQL 生成或结论润色，设置环境变量（兼容 OpenAI 格式的国产模型，默认 Kimi/Moonshot）：

```bash
# Windows PowerShell 示例（请使用本人自己的 Key，不要提交到 Git）
$env:LLM_API_KEY = "sk-你的密钥"
$env:LLM_BASE_URL = "https://api.moonshot.cn/v1"
$env:LLM_MODEL = "kimi-k2-0905-preview"
```

然后在页面右上角“运行模式”中选择“大模型润色结论”或“大模型生成 SQL + 本地安全审计”。即使大模型生成 SQL，仍会经过本地静态安全审计与 SQLite 只读保护，且具备模板回退兜底。

### 5.4 运行评测与复现实验

```bash
# 1. 全量回归（24 条 EX、16 条功能、12 条 SQL 审计、反思消融）
python tests/run_evaluation.py

# 2. Skill 技能包专项测试（SKILL.md 规范、三级加载与路径安全、19 条端到端技能路由）
python tests/test_skills.py
```

评测脚本会重新计算 24 条金标准 SQL 执行准确率（EX）并与朴素规则基线对比、执行 16 条正常/边界/对抗测试、12 条 SQL 安全攻击审计、4 类反思故障注入消融，并将结果写入 `docs/reports/` 与 `tests/results/`。`tests/test_skills.py` 额外校验 8 份 `SKILL.md` 的 frontmatter 必备字段与 6 节 SOP 结构、L1/L2/L3 渐进式加载隔离、`../` 路径穿越拦截，并运行 19 条端到端用例验证 8 个技能均被作为主技能命中、覆盖 5 种 `execution_state`，输出 `docs/reports/skill_tests.json`。

## 六、数据来源说明

样例库 `data/retail.db` 全部为**程序仿真生成的脱敏数据**（生成脚本见 `src/retail_agent/database.py`，固定随机种子 `20261227`，完全可复现），不包含任何真实企业商业机密或个人信息：

- 数据时间范围：订单日期 `2025-01-01` 至 `2026-12-20`；月度库存快照与财务账期为 `2025-01` 至 `2026-11`（共 23 个完整月，12 月库存与财务未出账，用于边界测试）。
- 四张主题表规模：`customers` 750 行、`sales` 43,264 行、`inventory` 2,300 行、`finance` 115 行。
- 脱敏设计：客户仅有不可逆编号（如 `C000123`），地域只到地级市/大区，年龄仅保存区间段（如 `25-34`），**不含姓名、手机号、身份证号、详细住址**。
- 埋入的业务规律（用于检验问数与归因是否有效）：日化清洁在 `2026-07-01`～`2026-09-30` 成本上涨约 30%、售价折扣 0.94、备货增加；饮料乳品在 `2026-06` 受促销缺货影响订单减少约 30%；母婴用品自 `2026-07` 起需求增长；销售含 3% 全额退款单；财务收入为扣除渠道返点后的权责发生制口径。

## 七、AI 工具使用声明

本项目在开发过程中使用了国产大模型与 AI 编程助手（豆包/Doubao 等）作为辅助工具，主要用于：需求分析讨论、Python 代码框架生成与调试辅助、测试用例构思、文档结构梳理与排版辅助。所有核心算法（BFS 连接路径、跨粒度 CTE 预聚合、口径模板与反思修正规则、纯 NumPy 机器学习模型等）均经过作者在本地逐模块运行验证与针对性修正；样例数据由固定随机种子程序生成；全部实验指标、测试记录与运行截图均由代码在本机与公网环境真实运行产生，未编造实验结果或参考文献。详细人机分工与核验记录见报告附录“AI 工具使用说明”。

### 迭代 2 新增：四级异常兜底与交互时序显式化
- 新增 `src/retail_agent/fallback.py`：将 P0 安全阻断 / P1 主动澄清 / P2 反思自愈 / P3 人工兜底四级策略独立封装，`chat` 与 `run_scenario` 返回统一注入 `fallback_level`、`confidence`（透明可复算的结果置信度）与 `evidence`（口径、RAG、SQL 审计、自检证据链）字段。
- 修复 `tools.py` 在非标准入参异常路径下的 `meta` 未赋值二次报错隐患。
- 新增四级兜底决策流程图（`docs/figures/fig3_fallback_decision.png`）、UML 交互时序图（`fig3_sequence.png`）与 8 项分级测试记录（`fallback_level_tests.json`，实测 8/8 通过）。

### 迭代 3 新增：多知识单元协同论证与三组架构对照实验
- 新增可复现对照脚本 `scripts/benchmark_architecture_ab.py`（支持 `--with-llm` 在配置 `LLM_API_KEY` 时追加真实大模型实测；未配置 Key 时如实标注 B 组为文献典型错误模式模拟而非伪造 LLM 分数）。
- 实测 24 条金标准：A 朴素规则 EX=12.5%（3/24），B 无约束直译模拟 EX=33.33%（8/24），C 本系统混合架构 EX=100%（24/24）；B 组 16 个失败中 15 个为“SQL 可执行但口径算错”的静默错误。
- 新增课程四大知识单元协同串联图（`fig4_knowledge_integration.png`）与三组对照实验图（`fig4_architecture_ab.png`），报告新增 4.4 节。


### 迭代 4：专业 BI 界面重构与口径区间修复
- 前端 UI 对标 FineBI 蓝紫 KPI 驾驶舱与 Power BI 深靛导航模板全面升级：新增 `/api/kpi_overview` 与 `tool_kpi_overview()`（WASM 同源可用）实时指标带、四级兜底徽章、透明公式置信度进度条、证据链折叠卡、大数字高亮横幅、双栏洞察/建议卡片与渐变圆角柱/环图 Canvas 图表；支持 390px 手机端单列响应式。
- 财务 SQL 时间过滤统一为左闭右开半开区间（消除非完整月边界倒置区间）。
- 回归测试 16/16 通过、金标准 EX 24/24 保持 100%；Pyodide WASM 端实测加载约 22 秒、问答与反思自愈接口均正常。


### 迭代 5：失败分析驱动的输入容错与安全对抗闭环
- 新增 `scripts/perturbation_closed_loop.py`（30 条口语改写/错字噪声/对抗边界扰动集）与 `src/retail_agent/text_normalize.py`（第 16 个核心模块）。
- 改进前代码实测通过率 14/30（46.67%），16 个失败经根因帕累托归类后定向改造：规范化层（NFKC、零宽清除、错字与口语短语映射）、安全审查双形态匹配（原文 + 紧凑去空格文本）与对抗词库扩充。
- 改进后同题复测 30/30（100%）；同步修正 T09 短澄清回复审查顺序后，主回归 16/16、EX 24/24、SQL 审计 12/12、四级兜底测试 8/8 全部保持满分。原始数据见 `docs/reports/perturbation_before.json` 与 `perturbation_after.json`。


### 迭代 6：伦理合规量化强化与 AI 工具使用边界声明
- 新增 `scripts/make_iter6_ethics_assets.py`，程序化绘制 5×5 风险热力矩阵（治理前固有风险 vs 落地控制后残余风险，红高危项由 6 项降为 0 项）与数据全生命周期六阶段合规链路图，评分数据落盘 `docs/reports/ethics_risk_matrix.json`。
- 报告新增 7.6（风险矩阵量化与治理优先级）、7.7（数据全生命周期合规链路与可核查证据）、7.8（AI 工具使用规范与学术诚信边界）三节，与附录 F 互相印证，确保“伦理合规与 AI 使用说明”硬项无缺失（规避该项计 0 并扣 5 分红字规则）。

## 第 7 轮迭代：终版工程收口、UI 细节打磨与交付物全量同步

本轮面向“报告质量与过程展现”维度的优档标准，完成全部交付物一致性收口：

1. **情景模拟细节打磨**：`agent.py` 情景面板分支对滑块值与默认网格重合的场景做去重（消除图表横轴出现两个 `-5%` 标签的问题），整数调价参数显示为整数，0% 刻度去掉多余正号。
2. **可视化图表排版微调**：5×5 风险热力图右侧面板隐藏重复纵轴刻度标签，消除面板间连接箭头与刻度文字视觉接触。
3. **公网在线入口同步更新**：重新构建 `online_site`（含全部 16 个 Python 模块与 9.51 MB 只读 SQLite 库）并复发布至原公网应用，保持公网 WASM 运行代码与 GitHub 仓库源码一致。
4. **界面截图与演示视频重制**：19 张界面实证截图（含公网 `ui_15_online_public.png`）全部基于终版新 UI 重新实拍；演示视频按 1440×900 三栏完整视口重新录制（H.264，含顶部 KPI 指标带与右侧情景模拟控制台，覆盖含主动澄清与拒答在内的 10 类场景）。
5. **报告与提交包定稿**：第 8 章全部截图解读文字按新 UI 徽章（P0–P3 四级兜底、置信度条、证据链折叠卡）与画面逐项核对改写，9.1 自查表并入 30 条扰动测试与四级兜底分级测试结论，附录 A 如实写明提交次数与真实时间跨度，附录 E 视频参数由实测 `video_meta.json` 动态读取。

至此，7 轮迭代全部完成，每轮均为独立真实系统时间 Git 提交并推送至远端 `main` 分支。

## 终版补强：Agent Skills 技能包（SKILL.md）机制全链路落地与公网多源加速

按课程老师强调的“体现 Skill 的存在”，在 7 轮迭代基线之上新增完整的标准技能包层（2026-12-30 提交）：

1. **仓库标准文件**：新建 `skills/` 目录，包含 8 个 kebab-case 技能子目录与标准 `SKILL.md`（标准 YAML frontmatter + 6 节 SOP 正文），其中 2 个核心技能附带 `references/*.md` 深层引用附件，全部由 Git 追踪。
2. **真实代码加载**：新增 `src/retail_agent/skills.py`（业务模块总数达 16 个，含 `__init__.py` 共 17 个 `.py` 文件），实现三级渐进式披露与路径沙箱；`agent.py` 挂载 `self.skill_registry`，`fallback.py` 统一注入 `skill_invocation` 与执行轨迹，`server.py` 的 `/api/meta` 返回技能目录。
3. **前端可视化**：左侧导航新增第 5 个页签“技能包 Skills”（8 张技能卡 + 绑定工具标签 + 可展开阅读 `SKILL.md` 全文），每张结果气泡顶部新增紫色“🧩 技能”徽章（悬浮显示全部激活技能与文件路径）。
4. **测试与回归**：新增 `tests/test_skills.py`（8/8 规范合规、19/19 端到端通过、8/8 技能主命中、路径穿越全拦截）；同步重跑全量回归，24 条 EX 24/24、16 条主测试 16/16、SQL 审计 12/12 零退化。
5. **公网部署与加速修复**：`pyodide_manifest.json` 纳入全部 `SKILL.md` 与 references（共 32 个文件），改用整目录上传确保 `pyodide_pkg/` 下 Python 源码、`SKILL.md` 与提示词全部公网可达；Pyodide CDN 改为 Cloudflare（testingcf.jsdelivr.net）/ jsDelivr / Fastly 三线路自动超时切换，实测公网 WASM 加载正常并返回带技能徽章与 `SKILL.md` 加载轨迹的答案。报告同步新增 4.6 节、8.1 技能包面板截图及附录 B（`SKILL.md` 全文）与附录 C（加载引擎源码），并重录演示视频（片头含技能包页签与原文展开实拍）。

