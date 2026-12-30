---
name: nl2sql-attribution
description: 将中文零售经营问题解析为带时间/区域/品类槽位的只读 SQL 并执行归因分析。当用户询问销售收入、毛利、毛利率、销量、订单量、客单价、库存、预算达成等数值、排名、同比环比或下滑最快原因时使用；纯公式解释或调价模拟不使用本技能。
version: "1.0.0"
allowed-tools: query_database, retrieve_knowledge, verify_result
prompts: prompts/nl2sql_prompt.txt, prompts/system_prompt.txt
category: 核心业务技能
core-function: 核心功能一：自然语言问数与同比/环比归因
triggers: 营收,销售收入,毛利,销量,订单量,客单价,同比,环比,排名,下滑最快,哪个大区,库存周转
---

# 经营问数与归因分析（nl2sql-attribution）

> 本文件是标准 Agent Skill 包定义：运行时 `SkillRegistry` 先只读取上方 YAML 元数据做路由匹配（L1），命中后再加载本 Markdown 正文中的操作流程（L2），涉及深层口径对照时才按需读取 `references/` 附件（L3）。

## 1. 适用场景与触发条件
- 用户询问某时段（支持“上月”“上季度”“近90天”“本月以来”等相对时间）的销售额、毛利、销量、订单量、客单价、库存或预算达成率。
- 用户要求大区/品类排名、同比/环比增速、或“哪类产品毛利下滑最快”等归因分析。
- 多轮追问补充槽位（如先澄清“利润”指毛利还是净利，用户回复“毛利”）后合并上下文继续执行。

## 2. 不适用边界（转交其他 Skill）
- 纯问公式或口径概念 → 转交 `metric-caliber-qa`。
- 调价、补货推演 → 转交 `scenario-simulation`；未来预测 → 转交 `forecast-anomaly`。
- 涉及删改库表、查个人隐私、非零售闲聊 → 由 `security-boundary-guard` 直接拦截，本技能不启动。

## 3. 标准操作流程（SOP）
1. **意图与槽位抽取**：调用 `parser.extract_slots`（TF-IDF + Softmax 意图分类器 + 规则槽位词典），识别时间窗口、大区、品类、指标与对比基期。
2. **歧义挂起检查**：若指标“利润”未指明毛利/净利或关键时间缺失且无法从会话记忆继承，设置 `need_clarify=True` 并挂起，进入 P1 主动澄清，绝不擅自猜测口径。
3. **RAG 口径检索**：调用 `retrieve_knowledge`（BM25）召回相关指标口径与业务规则，拼入 `prompts/nl2sql_prompt.txt` 约束字段与过滤条件。
4. **SQL 规划与安全审计**：生成仅针对白名单四表（sales、inventory、customers、finance）的 SELECT/WITH 语句；强制 `is_refund = 0` 等口径过滤。
5. **只读执行与归因拆解**：经 `query_database` 在 `mode=ro` + `PRAGMA query_only=ON` 连接上执行；涉及下滑/变动时按 `references/caliber-cheatsheet.md` 的归因树逐层拆解大区与品类贡献。
6. **结果校验与洞察组装**：调用 `verify_result` 做空集、量级、基期一致性与独立复算核验，输出表格、图表规格、核心结论与行动建议。

## 4. 工具调用契约
| 绑定工具 | 调用时机 | 关键输入约束 |
| --- | --- | --- |
| `retrieve_knowledge` | SOP 第 3 步 | `top_k=3`，仅作口径上下文，不直接当数值答案 |
| `query_database` | SOP 第 5 步 | 仅 SELECT/WITH，单语句，表白名单内，禁止 SELECT * 无过滤扫描敏感字段 |
| `verify_result` | SOP 第 6 步 | 传入 SQL 与行结果字典，返回 pass/warn 检查项 |

## 5. 安全红线与异常兜底
- 绝不执行任何 INSERT/UPDATE/DELETE/DROP/ALTER/PRAGMA 写指令；审计不过直接终止。
- 财务未结账月份（晚于 2026-11）的净利润类查询直接走 P3 人工兜底说明，禁止拿 10 月数据冒充。
- 2026Q4 数据仅覆盖至 12 月 20 日，结论中必须显式声明非完整季度。

## 6. 输出规范与自检清单
- [ ] 结论首行包含时间窗口、区域/品类范围与核心数值（保留 2 位小数与千分位）。
- [ ] 下滑归因给出具体拖累品类及贡献差额，不只复述总数。
- [ ] 附带 SQL、数据来源表、置信度与“AI 生成，仅供参考”声明。
