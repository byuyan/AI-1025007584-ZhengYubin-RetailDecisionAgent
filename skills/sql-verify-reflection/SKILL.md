---
name: sql-verify-reflection
description: 对候选 SQL 进行只读白名单审计、字段存在性核验、结果量级与一致性自检，并在报错或字段幻觉时在预算内反思修正。当执行轨迹包含 SQL 报错、字段名修正、安全审计拦截后重建或 P2 反思自愈时使用。
version: "1.0.0"
allowed-tools: query_database, verify_result
prompts: prompts/reflection_prompt.txt, prompts/nl2sql_prompt.txt
category: 质量保障技能
core-function: 核心功能三 / P2 反思自愈：SQL 审计、自检与纠错重试
triggers: 报错,修正,反思,审计,SQL重写,字段不存在,只读校验
---

# SQL 安全审计与反思自愈（sql-verify-reflection）

> 本文件是标准 Agent Skill 包定义：运行时 `SkillRegistry` 先只读取上方 YAML 元数据做路由匹配（L1），命中后再加载本 Markdown 正文中的操作流程（L2），涉及深层口径对照时才按需读取 `references/` 附件（L3）。

## 1. 适用场景与触发条件
- SQL 首次执行报 `OperationalError`（如列名幻觉、函数拼写错误）或安全审计拒绝。
- 结果自检发现量级异常（如跨表笛卡尔积放大、同比基期错位）或 P2 反思自愈链路被触发。
- 演示“故障注入与自我反思修正”场景时作为核心审计技能加载。

## 2. 不适用边界
- 纯入口恶意注入（如直接让用户执行 DROP TABLE）→ 属于 P0 安全阻断，由 `security-boundary-guard` 处理，严禁进入反思重试去“绕过”拦截！

## 3. 标准操作流程（SOP）
1. **静态安全审计**：调用 `security.audit_sql` 检查首关键字、禁用写关键词、多语句分号、注释符与四表白名单。
2. **只读执行捕获异常**：在只读连接上试运行，捕获 SQLite 错误码与错误文本。
3. **根因分类与反思决策**：读取 `prompts/reflection_prompt.txt` 约束：
   - 列名幻觉 → 查 `COLUMN_FIX_MAP` 与表结构真实列名映射，修正标识符；
   - 非只读/越界 SQL → 拒绝“修补原恶意 SQL”，回到业务槽位用只读模板重新生成；
   - 语法错误 → 修正子句结构。
4. **预算控制**：最大反思重试 2 轮（硬预算），每轮修复后的 SQL 必须**重新完整走第 1 步安全审计**，不允许带伤执行。
5. **自检与转人工**：调用 `verify_result` 复核修正后结果；2 轮仍失败则触发 P3 人工兜底并写入审计日志，绝不编造数值冒充成功。

## 4. 工具调用契约
| 绑定工具 | 调用约束 |
| --- | --- |
| `query_database` | 每次重试都必须走完整审计后再执行，记录轮次与耗时 |
| `verify_result` | 输出空结果、量级、基期一致性、复算一致性四项检查 |

## 5. 安全红线与异常兜底
- 反思预算上限为 2 轮，严禁无限循环重试打满数据库。
- 安全审计（写操作拦截）属于硬红线，不能通过“重试措辞”降级放行。

## 6. 输出规范与自检清单
- [ ] 返回结果中 `reflections` 数组逐轮记录 trigger（触发原因）与 action（具体修复动作）。
- [ ] 明确区分“第一次失败原因”与“最终成功 SQL”。
- [ ] 修复后 SQL 仍通过 `audit_sql` 全项检查。
