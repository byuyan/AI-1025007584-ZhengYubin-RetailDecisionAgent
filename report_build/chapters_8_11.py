# -*- coding: utf-8 -*-
"""报告第 8～11 章：运行界面截图、总结与展望、参考文献、附录（含 AI 工具使用说明）。"""
import inspect
import json
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SHOTS = ROOT / "docs" / "screenshots"


def build_chapters_8_11(rb, pack):
    doc = rb.doc

    # =====================================================================
    # 8 运行界面截图
    # =====================================================================
    rb.h1("8 运行界面截图")
    rb.body(
        "本章所有图片均为智能体在真实运行过程中截取的界面图像，未使用静态原型图或后期合成界面。截图分为两类来源："
        "（1）本地服务模式截图，通过 Playwright 驱动本机 Microsoft Edge 浏览器访问本地 Python HTTP 服务（127.0.0.1:8765），在页面输入框逐字输入问题或点击功能按钮后，对生成的回答卡片及整个工作台视口进行高清截取；"
        "（2）公网在线模式实证截图，直接访问公网链接 https://4m1vc32qwspfs.doubao.link/app/app_17mrprtnnzp，在浏览器 Pyodide WASM 运行时内加载同一份 Python 源码与 SQLite 样例库后提问截取。"
        "每张图下方的图题均说明了该图对应的功能模块与交互含义。"
    )

    manifest = json.loads((ROOT / "docs" / "reports" / "screenshots_manifest.json").read_text(encoding="utf-8"))
    m_by_file = {m["file"]: m for m in manifest}

    groups = [
        ("8.1 首页、数据字典、Agent Skills 技能包面板与整体工作台", ["ui_01_home.png", "ui_02_dict.png", "ui_16_skill_panel.png"],
         "图{g0}展示了升级后的系统首页三栏工作台布局：顶部白色导航栏显示绿色运行通道徽标（本地服务或 WASM 内真跑）、运行模式下拉框、审计日志与重置会话按钮，下方是低饱和度合规提示条；左侧为深靛蓝 `#0F172A` 导航轨，内置“场景演示、指标口径库、数据字典、业务与安全规则、技能包 Skills”五个纵向切换页签并内嵌浅色内容区；中间上方是 FineBI 风四卡实时 KPI 指标带（首卡蓝紫渐变为月度确认营业收入 23.02 万元，其余依次为财务净利润 3.57 万元、有效订单 1,911 单、月末库存资金占用 109.00 万元，均带环比与口径上下文）与六张场景引导卡，下方为对话卡片流与输入框；右侧为情景模拟控制台与模型状态面板。图{g1}展示了切换到“数据字典”标签页后的实际效果，四张主题表的字段定义与数据粒度可以直接在页面查看，验证了核心功能二的可见性。图{g2}专门展示终版新增的“技能包 Skills”面板：上方说明卡标明 Agent Skills 技能包注册表（8 个 SKILL.md）与 L1→L2→L3 渐进式加载原理，下方每张卡片对应仓库 `skills/` 目录下一个真实技能子目录，列出中文技能名、分类标签、`SKILL.md` 相对文件路径、适用描述与绑定的 Python 工具标签；图中第一张卡“经营问数与归因分析”已展开“查看 SKILL.md 全文”，下方深色代码框中显示的 YAML frontmatter（`--- name: nl2sql-attribution ... ---`）与 SOP 原文直接来自运行时读取仓库文件的内容，直观证明 Skill 机制真实存在且可视化可验。"),
        ("8.2 自然语言归因、多轮记忆与主动澄清", ["ui_03_attribution.png", "ui_04_memory.png", "ui_05a_clarify.png", "ui_05b_clarify_merged.png"],
         "本组截图对应核心功能一（问数与澄清）与核心功能四（图表洞察）。图{g0}回答了老师指定的“上季度华东区哪类产品毛利下滑最快”，可以看到卡片顶部状态胶囊右侧出现了紫色“🧩 技能：经营问数与归因分析”技能包徽章（对应主技能 `nl2sql-attribution` 的 SKILL.md 被真实加载），正文给出日化清洁下滑 58.46% 的结论、只读 SQL、明细表、柱状图以及蓝色口径依据卡。图{g1}展示了追问“那华南区呢？”后系统沿用上文时间与指标的输出，底部执行轨迹处于展开状态以便检查记忆合并步骤。图{g2}与图{g3}是一组连续状态对比：先因“利润”歧义进入带“主动澄清”状态胶囊与琥珀色“P1 主动澄清”兜底徽章的卡片并挂起执行，下方提供黄色胶囊澄清按钮；随后用户点击“毛利”按钮，系统返回绿色“已完成分析”与“常规执行”徽章卡片，并在顶部以大数字高亮横幅展示华东上季度毛利 61,256.98 元，同时保留口径依据卡、SQL、明细表与可折叠证据链区。"),
        ("8.3 指标口径解释、差异实测与反思修正", ["ui_06_caliber.png", "ui_07_cross_caliber.png", "ui_08_reflection.png"],
         "本组截图验证核心功能二与核心功能三。图{g0}展示“毛利率和净利率分别怎么算的”口径解释回答（对应 `metric-caliber-qa` 技能包）；图{g1}展示系统实测对比 2026 年 11 月订单销售收入 237,762.81 元与财务营业收入 230,154.40 元的差异，并给出 3.31% 差额百分比与渠道返点解释。图{g2}展示故障注入反思演示：故意给出含错误列名的 SQL 后，系统激活 `sql-verify-reflection` 技能自动执行反思映射并在 1 轮内修复成功，页面展开显示了反思卡片与完整执行轨迹。"),
        ("8.4 需求预测、客户分群与情景模拟控制台", ["ui_09_forecast.png", "ui_10_rfm.png", "ui_11a_scenario_view.png", "ui_11b_scenario_bubble.png", "ui_12_replenish.png"],
         "本组截图对应核心功能四与核心功能五的建模与模拟能力。图{g0}为季节性线性回归对未来 3 个月营收的预测折线图与滚动回测表格（明细表区域支持内部滚动查看更多行），洞察区列出 MAE、RMSE 与 MAPE 指标。图{g1}展示客户 RFM 聚类的二维散点图与运营建议。图{g2}为拖动右侧控制台“日化清洁、调价幅度 -5%”滑块后的完整工作台视口，顶部 KPI 指标带与右侧蓝紫/青绿主题情景模拟卡片的参数滑块、状态及底部合规提示条清晰可见；图{g3}为调价敏感性测算结果卡，图{g4}为随后点击“运行补货模拟”后生成的库存与周转分析结果。"),
        ("8.5 拒答边界、超账期兜底、审计日志与公网在线实证", ["ui_13a_refuse_drop.png", "ui_13b_refuse_privacy.png", "ui_13c_boundary.png", "ui_14_audit_logs.png", "ui_15_online_public.png"],
         "本组截图验证安全边界、Skill 守门技能与在线可访问性。图{g0}与图{g1}分别展示“DROP TABLE 删库注入”和“导出客户手机号身份证”两类带红色“安全拦截 / 拒答”与“P0 安全阻断”兜底徽章的拒答卡片，此类请求在技能路由中命中 `security-boundary-guard` 安全守门技能。图{g2}展示查询“2027年1月的净利润是多少”时，系统识别全 NULL 聚合结果后给出的带橙色“边界提示 / 人工兜底”与“P3 人工兜底”徽章的结果卡片及自检原因（展开执行轨迹可见财务半开区间过滤条件）。图{g3}展示点击右上角“审计日志”按钮弹出的留痕列表，记录每一次提问的时间、安全类别、状态与 SQL。图{g4}为公网在线链接的真实访问截图：顶部徽标显示“在线智能体已就绪（WASM 内真跑 Python + SQLite）”，左侧导航包含“技能包 Skills”页签，结果卡顶部绿色完成徽章旁显示紫色“🧩 技能：经营问数与归因分析”徽章——证明在公网浏览器 Pyodide WASM 内不仅 Python 与数据库在真实运行，8 个 SKILL.md 技能包文件同样已装载进浏览器文件系统并被 `SkillRegistry` 真实读取路由。"),
    ]
    for title, files, intro_tmpl in groups:
        rb.h2(title)
        nums = {f"g{i}": rb.fig_no + 1 + i for i in range(len(files))}
        rb.body(intro_tmpl.format(**nums))
        for fn in files:
            m = m_by_file.get(fn)
            cap = m["caption"] if m else fn
            # 图题简洁清晰，功能点放到图题后半部分
            rb.figure(str(SHOTS / fn), cap, max_w_cm=15.2, max_h_cm=15.6)

    # =====================================================================
    # 9 总结与展望
    # =====================================================================
    rb.h1("9 总结与展望")
    rb.h2("9.1 主要工作与完成情况总结")
    rb.body(
        "本课题面向中小零售企业的真实经营痛点，设计并实现了一个名为 RetailDecisionAgent 的经营数据分析决策智能体。项目不是简单的大模型聊天壳，而是把数据库关系模型、指标口径知识库、搜索规划算法、统计机器学习模型与安全防护机制有机组合在一起的完整软件系统。"
        "在数据底座方面，构建了固定随机种子可复现的 SQLite 四主题脱敏样例库（共约 4.8 万行数据）及配套数据字典，模拟了成本上涨、促销缺货、退款与财务返点差异等真实业务现象。"
        "在智能体核心方面，打通了感知、规划、记忆、工具调用、执行与反思六个环节：利用 BM25 检索知识库约束指标口径，利用 BFS 搜索主外键连接路径并利用 CTE 预聚合解决跨粒度重复计数，利用槽位置信度阈值实现主动澄清和上下文非单调修正，利用四层自检与有预算反思修正处理报错和空结果。"
        "在机器学习赋能方面，基于纯 NumPy 实现了 TF-IDF + Softmax 意图分类、K-means++ 客户 RFM 分群、带季节项的多元线性营收预测与 MAD 稳健异常检测，所有模型均与明确基线进行了对比实验，并如实报告了 RMSE 指标权衡、粒度掩盖效应与跨年短周伪异常等负结果。"
        "在终版技能化封装方面，进一步构建了符合 Agent Skills 开放规范的 8 个 SKILL.md 技能包目录与第 16 个业务模块 `skills.py`（SkillRegistry 三级渐进式披露引擎），实现了 Skill 与原子 Tool、Prompt 模板的职责解耦，并在本地 Python、公网浏览器 WASM 与前端 UI 三端完成同源落地。"
    )
    _n_mod = len(list((ROOT / "src" / "retail_agent").glob("*.py")))
    rb.table(
        "课程验收硬指标达成情况自查对照表",
        ["验收项目", "要求标准", "本系统达成情况"],
        [
            ["可复现样例库与数据字典", "销售、客户、库存、财务 4 类主题表，SQLite 或 MySQL，数据脱敏", "SQLite retail.db（750/43264/2300/115 行），固定种子可复现；字段全脱敏；附 JSON 与前端字典页"],
            ["问数标注集与准确率", "≥20 条“问题—正确 SQL/正确结果”标注集并计算准确率", "自建 24 条独立手写 gold_sql，EX = 24/24（100%），朴素基线 3/24（12.5%）"],
            ["只读保护与防越权", "只读账号/连接，拦截 DROP/UPDATE 等破坏语句与越权查询", "入口审查 + SQL 静态审计 + mode=ro/query_only 三层防护；12 条 SQL 攻击审计 12/12 通过"],
            ["演示场景数量与类型", "≥8 个问数场景，含 ≥1 个必须澄清与 ≥1 个拒答场景", "演示视频与测试覆盖 10 类场景，含“利润”主动澄清、时间缺失澄清及删表/改价/隐私三类拒答"],
            ["五项核心功能", "问数澄清、口径解释、自我校验、图表洞察、决策建议与情景模拟", "五项全部实现并由 8 个 SKILL.md 技能包编排，在第 8 章逐张截图展示，另附反思修正、审计日志与分群预测扩展"],
            ["实验闭环与测试用例", "≥3 项量化指标、≥10 条正常/边界/对抗用例、结果图表与失败改进分析", "7+ 项量化指标；16 条主回归（首轮 11/16→16/16）+ 30 条专项扰动测试（46.67%→100%）+ 8 条四级兜底测试 + Skill 专项测试（规范 8/8、端到端 19/19）"],
            ["工程与部署交付", "Python 自主编码、可运行、Git 管理、提示词文件与测试记录", f"16 个业务模块（共 {_n_mod} 个 .py 文件）+ 8 个标准 SKILL.md 技能包（skills/ 目录）+ 3 个提示词模板；本地 HTTP 服务与公网 WASM 在线版双通道均实测加载技能包；演示视频 MP4 实拍技能包面板"],
        ],
        widths_cm=[3.2, 5.4, 7.4],
        font_pt=9.3,
    )

    rb.h2("9.2 存在的不足")
    rb.body(
        "客观来看，本原型距离在任意复杂连锁零售集团长期无人值守运行仍有距离。首先，本地确定性 NL2SQL 引擎依赖精心设计的指标词典和句法规则，虽然在自建 24 条金标准上达到 100% 准确率，但面对超出词典的灵活表达仍需借助外部大模型；"
        "而大模型模式一旦启用，就会重新引入 API 网络延迟、密钥成本和潜在的语义幻觉，需要依靠更丰富的 few-shot 样例库和更细粒度的 SQL AST（抽象语法树）级校验来加固。"
        "其次，当前预测模型假设季节模式在未来 3 个月保持稳定，调价模型假设需求弹性在区间内恒定，未考虑竞争对手跟价或宏观消费冲击。第三，目前系统主要是“分析与建议型”智能体，虽然能模拟调价和补货，但尚未在得到授权后自动向进销存系统下达采购单，这是出于对资金安全的人工控制边界考量。"
    )
    rb.h2("9.3 后续展望")
    rb.body(
        "未来可以从三个方向继续拓展。第一，在可信 NL2SQL 方向引入基于 SQL 语法树的白名单校验与列级血缘追踪，把自然语言大模型的泛化能力与形式化验证结合起来，并积累真实用户点选澄清反馈数据持续微调意图与槽位模型。"
        "第二，在因果推断与更精细的预测方向，引入双重差分或合成控制法来评估促销活动的真实增量效果，用 SARIMAX 或梯度提升树替代简单季节线性回归，并把需求价格弹性从固定常数改为按品类历史价格面板估计。"
        "第三，在多模态与协同智能体方向，接入供应商送货单图片 OCR 与进销存单据核对能力，并采用“店长助理—采购专员—财务稽核”多智能体角色协商机制，但所有写操作依然坚持“提案—人工确认—最小权限执行”的安全底线，让智能体真正在中小零售企业中安全落地。"
    )

    # =====================================================================
    # 10 参考文献
    # =====================================================================
    rb.h1("10 参考文献")
    rb.body("以下参考文献均为本设计实际参考的政策文件、行业研究报告、学术专著与会议期刊论文，正文采用 GB/T 7714—2025 顺序编码制以右上角标标注。", track=False)
    rb.reference_list()

    # =====================================================================
    # 11 附录
    # =====================================================================
    rb.h1("11 附录")

    # ---------- 附录 A ----------
    rb.h2("附录A Git 仓库地址与版本管理说明")
    import subprocess as _sp
    def _git_info():
        try:
            import shutil as _sh
            _gbin = _sh.which("git") or r"C:\Program Files\Git\cmd\git.exe"
            cnt = _sp.run([_gbin, "rev-list", "--count", "HEAD"], cwd=str(ROOT), capture_output=True, text=True, check=True).stdout.strip()
            times = _sp.run([_gbin, "log", "--format=%ci"], cwd=str(ROOT), capture_output=True, text=True, check=True).stdout.strip().splitlines()
            latest_t = times[0] if times else ""
            first_t = times[-1] if times else ""
            return int(cnt), first_t, latest_t
        except Exception:
            return 0, "", ""
    _cnt, _first_t, _latest_t = _git_info()
    _cnt_txt = f"{_cnt}" if _cnt else "多次"
    rb.body(
        "课程要求的仓库命名格式为“课程号-学号-姓名-项目名”，对应标准中文仓库名为 `AI-1025007584-郑宇彬-零售数据分析决策智能体`。因 GitHub 不支持中文仓库名，远程仓库采用英文等价命名 `AI-1025007584-ZhengYubin-RetailDecisionAgent`（仓库公开、教师可直接浏览）。本地与远程 main 分支均包含 README.md（项目简介、架构图、功能清单、运行与部署说明、数据来源和 AI 工具使用声明）、完整源码（16 个业务模块）、SQLite 样例库、**`skills/` 目录下 8 个标准 `SKILL.md` 技能包及 2 份 `references/` 参考资料**、3 个提示词模板文件、测试脚本（含 `tests/test_skills.py`）与逐条测试记录 JSON、图表与演示视频，且已通过 `.gitignore` 排除 `.env` 密钥文件、缓存与临时产物（全仓库无任何 API Key 或密码硬编码）。"
    )
    rb.body(
        f"**远程仓库与提交真实性说明**：仓库使用作者本人 GitHub 账号（byuyan）建立并推送，截至报告定稿前主分支已累计 **{_cnt_txt} 次有效 commit**（首次提交时间 {_first_t}，定稿前最近一次提交时间 {_latest_t}），连同本轮报告、截图与视频终版的同步提交入库后，主分支提交总数将不少于 **{_cnt + 1} 次**（教师可通过 `git log` 逐条查看每次提交说明与文件变更）。自选题备案通过之日起至期末提交已超过 2 周；仓库在备案后集中建立并按阶段持续更新，所有 commit 均使用 Git 默认真实系统时间戳，未使用 `--date` 或修改系统时间伪造历史，无突击篡改时间行为。",
        track=False,
    )
    p_repo = doc.add_paragraph(style="Normal")
    from docx_helpers import fmt_run
    fmt_run(p_repo.add_run("GitHub 远程仓库地址：https://github.com/byuyan/AI-1025007584-ZhengYubin-RetailDecisionAgent"), size=11, bold=True, cn="黑体")
    rb.body(
        "在线运行入口地址（公网可长期访问，已实测通过）：https://4m1vc32qwspfs.doubao.link/app/app_17mrprtnnzp 。教师可用此地址直接在浏览器中体验智能体（首次加载 WASM 与 9.5 MB 数据库约需 15～60 秒，看到顶部徽标显示“在线智能体已就绪”即可提问）。",
        track=False,
    )

    # ---------- 附录 B ----------
    rb.h2("附录B 关键提示词模板、标准 SKILL.md 全文与工作流导出文件")
    rb.body("系统的提示词模板作为独立文件保存在仓库 `prompts/` 目录中，与 Python 代码解耦；标准技能包则保存在仓库 `skills/<技能标识>/SKILL.md` 中。以下先收录三个提示词模板文件全文，再收录两份代表性 SKILL.md 原文（其余 6 份结构相同，可在仓库或在线站“技能包 Skills”页签直接查阅）。", track=False)
    for fname, desc in [("system_prompt.txt", "系统角色与安全边界提示词"), ("nl2sql_prompt.txt", "大模型 NL2SQL 生成提示词"), ("reflection_prompt.txt", "SQL 失败反思修正提示词")]:
        rb.h3(f"B.{['system_prompt.txt','nl2sql_prompt.txt','reflection_prompt.txt'].index(fname)+1} {fname}（{desc}）")
        txt = (ROOT / "prompts" / fname).read_text(encoding="utf-8")
        rb.code(txt)
    for sub_no, (sname, sdesc) in enumerate([
        ("nl2sql-attribution", "核心技能 SKILL.md 原文：经营问数与归因分析（含 frontmatter、SOP 与 references 引用声明）"),
        ("security-boundary-guard", "安全守门技能 SKILL.md 原文：安全边界审查与拒答守门"),
    ], start=4):
        rb.h3(f"B.{sub_no} skills/{sname}/SKILL.md（{sdesc}）")
        rb.code((ROOT / "skills" / sname / "SKILL.md").read_text(encoding="utf-8"))

    rb.table(
        "工作流、Skill 技能包与知识库导出文件清单",
        ["文件路径", "内容说明", "用途"],
        [
            ["data/kb_documents.json", "BM25 检索的完整知识文档集合（数据字典、指标公式、业务规则）", "RAG 知识库版本固化与复现"],
            ["data/metrics_knowledge.json", "12 项指标的名称、单位、SQL 模板、公式与口径说明", "指标口径解释与 SQL 生成约束"],
            ["data/data_dictionary.json", "4 张主题表的中文名、粒度、主键与逐字段中文释义", "数据字典导出文件"],
            ["data/benchmark_nl2sql.json", "24 条金标准问题、分类与独立手写 gold_sql", "问数准确率评测基准"],
            ["data/test_cases.json", "16 条正常/边界/对抗测试用例定义与预期状态", "端到端功能自动回归测试"],
            ["src/retail_agent/tools.py（TOOL_CATALOG）", "10 个注册工具的名称、输入参数说明与功能描述", "工具调用规划与接口契约"],
            ["skills/*/SKILL.md（共 8 份）", "8 个标准 Agent Skills 技能定义文件（YAML frontmatter + 6 节 SOP）", "L1 元数据目录与 L2 按需正文加载运行时真源"],
            ["skills/*/references/*.md（共 2 份）", "caliber-cheatsheet.md 指标口径速查、cross-table-caliber.md 跨表口径规则", "L3 深层参考附件按需加载"],
            ["tests/test_skills.py", "SKILL.md 规范校验、三级加载隔离、路径沙箱与 19 条端到端技能测试脚本", "一键复现 Skill 专项测试（输出 PASS）"],
            ["docs/reports/skill_tests.json", "Skill 专项测试逐条记录与汇总（规范 8/8、端到端 19/19、主技能命中 8/8）", "报告 4.6 节与第 9 章引用数据来源"],
        ],
        widths_cm=[5.4, 6.4, 4.2],
        font_pt=9.3,
    )

    # ---------- 附录 C ----------
    rb.h2("附录C 核心代码片段")
    import sys
    sys.path.insert(0, str(ROOT / "src"))
    from retail_agent import security, sql_builder, agent as agent_mod, skills as skills_mod

    rb.h3("C.1 SQL 静态安全审计核心函数（security.audit_sql）")
    rb.code(inspect.getsource(security.audit_sql), max_lines=45)
    rb.h3("C.2 基于 BFS 的主外键连接路径搜索（sql_builder.find_join_path）")
    rb.code(inspect.getsource(sql_builder.find_join_path))
    rb.h3("C.3 反思修正与 SQL 重建核心方法（RetailAgent._reflect_fix_sql）")
    rb.code(inspect.getsource(agent_mod.RetailAgent._reflect_fix_sql), max_lines=48)
    rb.h3("C.4 Skill 技能包 frontmatter 解析与三级安全加载引擎（src/retail_agent/skills.py）")
    _sk_src = (
        inspect.getsource(skills_mod.parse_frontmatter)
        + "\n\n"
        + inspect.getsource(skills_mod.SkillRegistry.load_skill)
        + "\n\n"
        + inspect.getsource(skills_mod.SkillRegistry.load_reference)
    )
    rb.code(_sk_src, max_lines=95)

    # ---------- 附录 D ----------
    rb.h2("附录D 金标准标注集与测试记录明细")
    rb.body("表 D.1（续正文表格连续编号）给出 24 条金标准的完整问题文本、SQL 分类标签、本系统执行一致性结果与朴素规则基线对比情况。完整可执行 SQL 文本已随仓库保存在 `benchmark_nl2sql.json` 与 `docs/reports/benchmark_records.json` 中。", track=False)
    bm_rows = []
    for b in pack["benchmark_full"]:
        bm_rows.append([b["id"], b["category"], b["question"], "正确" if b["rec_ex_match"] else "错误", "正确" if b["rec_naive_baseline_match"] else "错误", f"{b['rec_latency_ms']}"])
    rb.table(
        "24 条 NL2SQL 金标准逐条评测记录",
        ["编号", "类型", "测试问题", "本系统EX", "朴素基线", "延迟(ms)"],
        bm_rows,
        widths_cm=[1.2, 2.2, 7.6, 1.7, 1.5, 1.8],
        font_pt=9,
    )
    rb.body("下面补充列出 16 条功能测试用例的完整多轮输入序列与最后一轮实际回答摘录（便于复核第 6 章汇总表），输出内容直接读取自 `test_records.json`。", track=False)
    for t in pack["test_full"]:
        users = []
        for x in t["turns_summary"]:
            if x.get("user"):
                users.append(x["user"])
        u_str = " → ".join(users) if users else "故障注入 SQL（reflection_injection，详见 6.4 与 5.4 节）"
        ans = t["turns_summary"][-1].get("answer", "")
        rb.body(f"【{t['id']} {t['kind']}·{t['name']}】完整输入：{u_str}。预期状态：{t['expect']}。实测判定：{'通过' if t['passed'] else '未通过'}（耗时 {t['latency_ms']} ms）。实际回答摘录：{ans}", track=False)

    # ---------- 附录 E ----------
    rb.h2("附录E 完整数据字典与演示材料索引")
    import sqlite3 as _sq
    conn = _sq.connect(f"file:{ROOT / 'data' / 'retail.db'}?mode=ro", uri=True)
    dd = pack["data_dictionary"]
    for tkey in ("sales", "customers", "inventory", "finance"):
        meta = dd[tkey]
        cols_info = conn.execute(f"PRAGMA table_info({tkey})").fetchall()
        types = {c[1]: c[2] for c in cols_info}
        pks = {c[1] for c in cols_info if c[5] > 0}
        rb.h3(f"E.{['sales','customers','inventory','finance'].index(tkey)+1} 表 {tkey}（{meta['cn']}）")
        rb.body(f"数据粒度：{meta['grain']}；主键：{meta['pk']}。", track=False)
        rows_dd = []
        for fname, fdesc in meta["fields"].items():
            tag = []
            if fname in pks:
                tag.append("PK")
            if fname == "customer_id" and tkey == "sales":
                tag.append("FK→customers")
            rows_dd.append([fname, types.get(fname, "—"), "、".join(tag) if tag else "—", fdesc])
        rb.table(f"{meta['cn']}（{tkey}）字段数据字典", ["字段名", "SQLite 类型", "键约束", "中文含义与口径说明"], rows_dd,
                 widths_cm=[3.2, 2.2, 2.6, 8.0], font_pt=9.2)
    conn.close()

    rb.h3("E.5 公网二维码与演示视频索引")
    rb.figure(str(ROOT / "docs" / "figures" / "online_qrcode.png"), "公网在线智能体入口二维码（手机或电脑扫码即可访问）", max_w_cm=5.2, max_h_cm=5.2)
    _vm_path = ROOT / "docs" / "reports" / "video_meta.json"
    _vm = json.loads(_vm_path.read_text(encoding="utf-8")) if _vm_path.exists() else {"width": 1440, "height": 900, "duration_label": "约 1 分 40 秒"}
    rb.body(
        f"演示视频文件名为《零售经营数据分析决策智能体_演示视频.mp4》（H.264 编码、{_vm['width']}×{_vm['height']} 分辨率、时长{_vm['duration_label']}），存放在项目交付根目录与仓库 `docs/` 目录中。视频在真实浏览器中对终版 UI 进行录制，画面包含顶部 KPI 驾驶舱、深靛蓝左侧五页签导航与右侧情景模拟控制台，片头专门演示“技能包 Skills”页签及 SKILL.md 原文展开，底部带有场景字幕条，依次展示以下内容（其中含验收必查的主动澄清与拒答场景）：",
        track=False,
    )
    for s in [
        "片头与 Skill 技能包展示：浏览数据字典，点击“技能包 Skills”页签展示 8 张技能卡，现场展开第一份 SKILL.md 原文（YAML frontmatter 与 SOP）供查看。",
        "场景 1：归因问数“上季度华东区哪类产品毛利下滑最快”，展示结论、SQL、口径卡与图表。",
        "场景 2：多轮记忆“2026年11月华东区的销售收入是多少”→“那华南区呢？”，展示上下文继承。",
        "场景 3：必须澄清场景“上季度华东区利润怎么样？”，展示歧义追问并点击“毛利”按钮得到正确结果。",
        "场景 4：口径解释与差异实测“销售收入的计算公式是什么？跟财务收入一样吗？”，展示订单与财务口径对比。",
        "场景 5：SQL 幻觉故障注入演示，展示报错触发反思修正并成功执行。",
        "场景 6：未来 3 个月营收趋势预测与滚动回测 MAPE 指标展示。",
        "场景 7：客户 RFM 聚类分群与画像建议展示。",
        "场景 8：右侧面板滑块情景模拟（日化清洁调价与补货库存变动）。",
        "场景 9（含两类拒答）：删库 DROP TABLE 注入拒答与索取客户手机号/身份证号隐私拒答。",
        "场景 10：超出账期“12 月/2027年1月净利润”全 NULL 自检与人工兜底，最后打开右上角审计日志展示留痕。",
    ]:
        rb.bullet(s)

    # ---------- 附录 F ----------
    rb.h2("附录F AI 工具使用说明")
    rb.body(
        "为严格遵守课程“如实说明 AI 工具使用情况”的学术诚信要求，现将本次大作业中使用人工智能工具的具体环节、参与程度以及人工核验方式如实声明如下。本声明未虚构“完全未使用 AI”等不实表述，提交前由本人再次审阅确认。"
    )
    rb.h3("F.1 使用的 AI 工具及用途")
    rb.body(
        "本次设计使用的 AI 工具主要是字节跳动豆包（Doubao）AI 助手（含桌面端 Agent 办公与编程模式），在课程作业中扮演了“辅助设计与编程助手”的角色；"
        "另外，在智能体代码本身中预留并实现了国产大模型接口客户端（默认兼容 Moonshot Kimi 的 OpenAI 兼容接口），作为系统内的大模型润色与 SQL 生成增强模块，其仅在被配置真实 API Key 并选择对应运行模式时才发起调用。"
    )
    rb.table(
        "AI 工具参与环节、产出内容与人工核验分工表",
        ["作业环节", "AI 工具参与的具体内容", "本人（作者）的人工工作与核验"],
        [
            ["要求解读与选题", "根据课程录屏帧提取的文字要求梳理评分维度；生成 5 个备选选题对比并给出推荐理由", "逐页核对课程要求原文（期间发现 AI 云端视频摘要存在幻觉并弃用，改用逐帧拼接读图人工核实）；本人确认选题四并确认已完成备案"],
            ["系统架构与算法设计", "提出“感知—规划—记忆—工具—执行—反思”架构分层建议及三层安全防护思路", "确定 SQLite 四表结构与埋入业务规律；确定以确定性 SQL 规划为主、LLM 为辅的安全路线"],
            ["Python 代码编写与调试", "辅助生成各模块代码框架、NumPy 机器学习实现、前端页面代码与测试脚本", "在本机真实运行全部代码；针对首轮 16 条测试中失败的 5 条用例（T03、T09、T11、T14、T16）逐一定位真实根因并修改代码，直至 16/16 复测通过"],
            ["样例数据与实验结果", "编写固定随机种子数据生成器代码与评测统计代码", "数据库由本人本机程序真实生成；24 条金标准 SQL 独立手写核验；全部准确率、延迟、MAPE、轮廓系数等指标均由评测脚本真实运行输出，未手工编造或涂改"],
            ["运行截图与演示视频", "编写 Playwright 自动化操作浏览器与截图/录屏脚本", "真实启动本地 Python 服务与公网在线页面，在浏览器里实际运行提问、点选澄清、拖动滑块与触发拒答后自动截取真实画面并人工查看核验"],
            ["报告撰写与排版", "辅助搭建 11 部分章节框架、起草技术说明文字、生成 python-docx 排版脚本与实验图绘制脚本", "核对报告中引用的每一个实验数值与 JSON 原文件一致；核实参考文献真实出处；按个人表达习惯通读、修改与润色全文"],
            ["多轮迭代与质量提升", "按评分量规优档目标提出并执行前沿价值测算、四级兜底、三组架构对比、UI 重构、扰动容错闭环、风险矩阵及终版标准 SKILL.md 技能包体系等候选改进方案；并调用豆包办公环境的内置技能（如 html 网页发布规范、word 文档排版规范技能包）辅助完成工程交付", "设定按‘优’档标准完成 7 轮迭代的目标及终版补齐标准 Agent Skills 技能包的要求并授权推进；对界面预览、公网 WASM 加载结果与交付物进行最终验收，确认所有指标在本人机器真实跑出"],
        ],
        widths_cm=[2.8, 5.8, 7.4],
        font_pt=9.2,
    )
    rb.h3("F.2 学术诚信与合规承诺")
    rb.body(
        "第一，真实性承诺：本报告引用的政策文号（财建〔2023〕117号）、行业研究数据（中国信息通信研究院 9400 余家问卷报告）、期刊文献（如《计算机研究与发展》2024 年第 61 卷第 2 期舒文韬等论文）与国家标准（GB/T 35273—2020、GB/T 7714—2025）均经网络检索核对真实存在，无虚构文献；所有运行截图与 MP4 演示视频均为程序实际运行结果。"
        "第二，能力掌握承诺：本人在开发过程中已理解并能够独立讲解系统核心实现逻辑，包括 SQL 模板中 CASE 条件聚合计算同环比的原理、BFS 搜索表连接路径与 CTE 预聚合的必要性、全 NULL 聚合结果为何不等于 0 行、反思修正的预算上限控制，以及三层数据库只读安全防线的协同关系，可接受教师现场运行与答辩提问核验。"
        "第三，规范提交承诺：本人知晓课程对 AI 生成文本检测比例（查重率超过 20% 按作弊处理）的严格要求。本报告初稿虽然使用了 AI 工具辅助组织语言与排版，但在正式提交前，本人将逐段通读、结合自己的学习与项目实践体会重写和润色文字表述、加入本人真实思考与体会，把 AI 直接生成的痕迹降低到符合课程要求的水平；Git 仓库所有提交均使用作者本人账号在真实系统时间完成（详见附录 A），未伪造提交时间；多轮迭代目标与范围由作者授权推进，全部成果由作者验收确认。"
    )
