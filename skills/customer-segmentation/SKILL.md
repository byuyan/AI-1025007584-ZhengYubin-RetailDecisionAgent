---
name: customer-segmentation
description: 基于最近一次购买间隔（R）、购买频次（F）、消费金额（M）构建特征，用 K-means++ 与轮廓系数自动选择最优簇数输出客户价值分群与 CRM 标签一致性。当用户询问客户分层、高价值客户、沉睡客户或客户聚类时使用。
version: "1.0.0"
allowed-tools: segment_customers, retrieve_knowledge
prompts: prompts/system_prompt.txt
category: 算法建模技能
core-function: 扩展建模能力：K-means++ 客户价值聚类与画像
triggers: 客户分群,客户分层,RFM,聚类,高价值客户,沉睡客户,客户画像
---

# 客户 RFM 价值分群（customer-segmentation）

> 本文件是标准 Agent Skill 包定义：运行时 `SkillRegistry` 先只读取上方 YAML 元数据做路由匹配（L1），命中后再加载本 Markdown 正文中的操作流程（L2），涉及深层口径对照时才按需读取 `references/` 附件（L3）。

## 1. 适用场景与触发条件
- 用户问“我们的客户怎么分层”“哪些是高价值客户、哪些是沉睡客户”。
- 用户问“用 RFM 模型给客户打个标签”“客户聚类结果和 CRM 会员等级一致吗”。

## 2. 不适用边界
- 仅查某一笔订单明细或客户个人手机号/姓名 → 个人敏感信息受 `security-boundary-guard` 严格拦截。
- 全品类营收预测 → 转交 `forecast-anomaly`。

## 3. 标准操作流程（SOP）
1. **隐私保护声明与字段脱敏**：只使用脱敏后的客户匿名编号 `customer_id`（如 CUST-XXXX），绝不输出真实姓名或联系方式。
2. **RFM 特征计算**：以最新交易截止日为基准计算 R（最近一次消费距今天数）、F（有效订单频次）、M（累计消费金额），剔除全额退款订单。
3. **标准化与 K-means++**：对 RFM 做 Z-score 标准化；用 K-means++ 初始化策略在候选 K=2～6 范围聚类，按轮廓系数（Silhouette）最大原则选最优 K（避免 K 过小混叠价值层级）。
4. **簇画像与标签命名**：计算各簇 R/F/M 质心与样本占比，按“高价值核心客户 / 成长潜力客户 / 一般维持客户 / 沉睡流失预警客户”等业务含义命名（根据质心特征客观命名，不硬套名称）。
5. **外部一致性评估**：输出簇标签与库内 CRM 等级标签的 ARI（调整兰德指数），说明无监督分群与运营人工标签的异同及互补价值。
6. **运营策略建议**：针对高价值簇给出会员权益维系建议，针对高 F 低 M 簇给出交叉销售建议，针对长 R 簇给出唤醒召回建议。

## 4. 工具调用契约
- `segment_customers()`：无参数或全库聚合，返回 `best_k`、`silhouette`、`ari_vs_crm_tier`、`segments` 与散点数据。
- `retrieve_knowledge`：检索客户运营规则辅助撰写差异化策略。

## 5. 安全红线与异常兜底
- 所有图表与表格仅展示聚合画像或匿名 ID，禁止反查未脱敏身份。
- 明确说明 K-means 对初始中心敏感（本项目用 K-means++ 与固定随机种子保证可复现）。

## 6. 输出规范与自检清单
- [ ] 明确给出最优 K 值、轮廓系数和 ARI 三个定量指标。
- [ ] 每个客户群都有一句针对性的差异化运营建议。
