---
name: forecast-anomaly
description: 利用带季节虚拟变量的线性回归预测未来 3 个月营收并对比移动平均基线误差，或用中位数绝对偏差（MAD）识别历史月度营收异常月份。当用户询问未来营收预测、下季度走势、异常波动月份时使用。
version: "1.0.0"
allowed-tools: forecast_demand, detect_anomalies
prompts: prompts/system_prompt.txt
category: 算法建模技能
core-function: 扩展建模能力：季节线性回归预测与 MAD 异常检测
triggers: 预测,未来三个月,未来营收,走势预测,异常月份,异常波动,MAD
---

# 营收趋势预测与稳健异常检测（forecast-anomaly）

> 本文件是标准 Agent Skill 包定义：运行时 `SkillRegistry` 先只读取上方 YAML 元数据做路由匹配（L1），命中后再加载本 Markdown 正文中的操作流程（L2），涉及深层口径对照时才按需读取 `references/` 附件（L3）。

## 1. 适用场景与触发条件
- 用户问“未来三个月营收预测”“接下来一个季度销售走势如何”。
- 用户问“今年哪个月营收波动最异常”“有没有销售异常暴跌的月份”。

## 2. 不适用边界
- 单纯问某月历史实际营收 → `nl2sql-attribution`。
- 客户个体聚类 → `customer-segmentation`。

## 3. 标准操作流程（SOP）
1. **序列提取**：从 `sales` 表按月聚合有效销售收入（`is_refund = 0`），剔除或单独标注未结束的当月（2026-12 仅至 20 日）。
2. **预测分支**：调用 `forecast_demand`，构建趋势项 t、趋势平方项或季节周期项（sin/cos 或月份虚拟变量）的多元线性回归（最小二乘闭式解 `numpy.linalg.lstsq`），输出未来 3 个月点预测与 95% 残差参考区间。
3. **基线对比**：计算滚动 3 个月移动平均基线的 MAE / RMSE / MAPE，如实报告本模型相对朴素基线的优劣（不隐瞒基线更准的情况）。
4. **异常检测分支**：调用 `detect_anomalies`，以月度序列中位数 `median` 与中位数绝对偏差 `MAD` 计算稳健 Z 分数 `0.6745 × (x - median) / MAD`，超过阈值（默认 |Z| > 3.5）判为异常。
5. **异常归因**：对检出的异常月份按大区/品类拆解差额，给出可能诱因（大促节点、季节性淡季、缺货断货）供业务核实。

## 4. 工具调用契约
- `forecast_demand(spec_dict)`：返回 `history`、`forecast`、`baseline_metrics`（MAE/RMSE/MAPE）与模型公式说明。
- `detect_anomalies(spec_dict)`：返回 `threshold_z`、异常月份列表与偏离百分比。

## 5. 安全红线与异常兜底
- 历史有效月度样本不足 6 个月时拒绝拟合季节模型并给出数据不足说明。
- 预测区间必须标注“统计参考区间，非保证区间”。

## 6. 输出规范与自检清单
- [ ] 预测值与历史值在图表中区分清晰，横轴标签连续。
- [ ] 报告 MAE/MAPE 等误差指标时不省略基线对比。
