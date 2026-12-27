# Git 建仓、分批提交与推送操作指南（请务必本人执行）

> 老师要求原文要点：仓库名格式为 `课程号-学号-姓名-项目名`，即 **`AI-1025007584-郑宇彬-零售数据分析决策智能体`**；仓库须包含 README.md（简介、架构图、功能清单、运行与部署说明、数据来源、AI 工具使用声明）、源代码、提示词模板文件、测试用例与测试记录；**自选题备案通过之日起不少于 6 次有效 commit，commit 时间跨度不少于 2 周，须使用本人账号提交；严禁篡改提交时间、严禁代提交（按作弊处理）**。
>
> 本指南严格不触碰任何“伪造日期 / 代提交”红线。目录已由助手执行 `git init`，**未生成任何 commit**，就是为了把提交作者和提交时间 100% 留给郑宇彬本人。

## 第一步：配置你本人的 Git 身份（只需做一次）

在 `RetailDecisionAgent` 文件夹右键“在终端中打开”（或在 PowerShell 中 `cd` 到本目录），执行：

```powershell
git config user.name "你的姓名或Git用户名"
git config user.email "你的学院Git注册邮箱@example.com"
```

## 第二步：向学院 Git 服务器推送属于你的仓库

1. 登录学院指定的 Git 平台（小雅/课程群通知中的地址），新建仓库，仓库名填写：
   `AI-1025007584-郑宇彬-零售数据分析决策智能体`
2. 按平台提示配置 SSH Key（公钥一般在 `C:\Users\你的用户名\.ssh\id_ed25519.pub`，没有可用 `ssh-keygen -t ed25519` 生成）。
3. 拿到你自己的远程仓库地址后，在本目录执行：

```powershell
git remote add origin <你的学院Git仓库地址>
```

## 第三步：在不同真实日期分批做不少于 6 次有效提交

老师要求“commit 时间跨度不少于 2 周”，指的是相邻/首尾真实 commit 日期之间相隔 ≥14 天，**不能用软件改日期假装**。由于目前已接近第 18 周，强烈建议同时向刘平峰老师说明“自选题备案通过之日起已满 2 周”的实际情况并确认认定方式；在你本人实际操作中，请按下面模块分 6 批在真实日期 `git add` 指定文件并提交（不要把所有文件一次性 add 完）：

- **批次 1（建仓与数据底座）**：
  ```powershell
  git add README.md .gitignore data/retail.db data/data_dictionary.json src/retail_agent/__init__.py src/retail_agent/config.py src/retail_agent/database.py
  git commit -m "初始化仓库：零售四主题样例库、数据字典与数据库连接层"
  git push -u origin main
  ```
- **批次 2（安全防护与知识库 RAG）**：
  ```powershell
  git add src/retail_agent/security.py src/retail_agent/knowledge.py data/metrics_knowledge.json data/kb_documents.json
  git commit -m "实现三层安全防护（入口审查+SQL审计+只读连接）与BM25口径RAG知识库"
  git push
  ```
- **批次 3（语义解析、记忆与 SQL 规划生成）**：
  ```powershell
  git add src/retail_agent/parser.py src/retail_agent/memory.py src/retail_agent/sql_builder.py
  git commit -m "实现自然语言槽位解析、多轮记忆合并与基于BFS的SQL生成器"
  git push
  ```
- **批次 4（机器学习工具与 LLM 接口）**：
  ```powershell
  git add src/retail_agent/ml_models.py src/retail_agent/tools.py src/retail_agent/llm_client.py data/intent_train.json
  git commit -m "实现意图分类、RFM聚类、营收预测与情景模拟工具集及大模型接口"
  git push
  ```
- **批次 5（主控智能体闭环与提示词模板）**：
  ```powershell
  git add src/retail_agent/agent.py src/retail_agent/server.py prompts/
  git commit -m "实现感知-规划-执行-反思主控智能体、本地服务与提示词模板"
  git push
  ```
- **批次 6（前端、测试集、真实测试记录与报告材料）**：
  ```powershell
  git add web/ scripts/ tests/ data/benchmark_nl2sql.json data/test_cases.json docs/ README.md .gitignore
  git commit -m "补充Web交互前端、24条金标准与16条测试记录、运行截图与演示视频"
  git push
  ```

（如果日期实在来不及拉开 14 天跨度，也**绝不要修改 commit 时间**，而是如实提交并在提交报告中说明开发周期与备案通过日期，请老师结合备案时间认定。）

## 第四步：把仓库地址补进报告附录

推送成功后，把远程仓库链接（例如 `https://git.xxx.edu.cn/xxx/AI-1025007584-郑宇彬-零售数据分析决策智能体`）填入说明书第 11 部分“附录 A：Git 仓库地址与访问说明”中的占位处，重新导出 PDF 后上传小雅。
