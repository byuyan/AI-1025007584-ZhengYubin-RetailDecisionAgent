"""Cleanly test README start command and build final submission zip package."""
import subprocess
import time
import urllib.request
import json
import zipfile
from pathlib import Path

ROOT = Path(r"C:\Users\zheng\Doubao\chats\2026-12-27\new-chat-1\RetailDecisionAgent")
PARENT = ROOT.parent
ZIP_PATH = PARENT / "数字经济2503_1025007584_郑宇彬_大作业完整提交包.zip"

# 1. Cleanly verify README local run command
proc = subprocess.Popen(
    ["py", "-3", "src/retail_agent/server.py", "--port", "8798"],
    cwd=str(ROOT),
    stdout=subprocess.PIPE,
    stderr=subprocess.PIPE,
    creationflags=subprocess.CREATE_NEW_PROCESS_GROUP,
)
try:
    ok = False
    for _ in range(20):
        time.sleep(0.5)
        try:
            with urllib.request.urlopen("http://127.0.0.1:8798/", timeout=2) as r:
                html = r.read().decode("utf-8", errors="ignore")
                if "零售经营数据分析决策智能体" in html or "决策智能体" in html:
                    ok = True
                    break
        except Exception:
            pass
    # test an API chat endpoint
    api_ok = False
    if ok:
        req = urllib.request.Request(
            "http://127.0.0.1:8798/api/chat",
            data=json.dumps({"message": "上季度华东区哪类产品毛利下滑最快？"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=10) as r:
            data = json.loads(r.read().decode("utf-8"))
            api_ok = ("5,124.43" in json.dumps(data, ensure_ascii=False)) or ("58.46" in json.dumps(data, ensure_ascii=False))
    print("README start command works:", ok, "| live API answer verified:", api_ok)
finally:
    proc.terminate()
    try:
        proc.wait(timeout=5)
    except Exception:
        proc.kill()

# 2. Build clean submission zip
readme_guide = (
    "《面向中小零售企业的经营数据分析决策智能体设计与实现》提交包说明\r\n"
    "====================================================\r\n\r\n"
    "一、包里都有什么\r\n"
    "1. 数字经济2503_1025007584_郑宇彬.pdf  —— 正式提交小雅的最终 PDF（命名严格按要求：班级_学号_姓名.pdf）。\r\n"
    "2. 数字经济2503_1025007584_郑宇彬.docx —— 可编辑 Word 原稿（方便你本人通读润色、回填 Git 远程地址后再导出 PDF）。\r\n"
    "3. 零售经营数据分析决策智能体_演示视频.mp4 —— 约 93 秒真实浏览器操作演示视频，覆盖归因问数、多轮记忆、主动澄清、口径差异、反思修复、预测、分群、情景模拟、两类拒答与超账期兜底+审计日志。\r\n"
    "4. RetailDecisionAgent/ —— 完整项目代码、SQLite 样例库（data/retail.db）、数据字典、提示词文件、测试集、评测记录 JSON、全部图表与运行截图、README 与 Git 提交指南。\r\n\r\n"
    "二、交小雅前你必须亲手做的 3 件事（非常重要）\r\n"
    "1. 本人通读润色，降低 AI 查重风险：老师规定 AI 查重率 >20% 按作弊处理。附录 F 已如实写明使用 AI 辅助的情况（不要删改这段声明去谎称没用 AI），同时请务必把第 1～9 章正文逐段换成你自己习惯的口语/学术表达，尤其摘要、背景分析、总结与展望部分。改完 Word 后重新导出 PDF，并保持文件名 数字经济2503_1025007584_郑宇彬.pdf 不变。\r\n"
    "2. 用本人账号完成 Git 提交：学院规定仓库名 AI-1025007584-郑宇彬-零售数据分析决策智能体，须本人账号、>=6 次有效 commit、时间跨度 >=2 周，严禁改提交时间或代提交。仓库目前只初始化了 main 分支、未替你 commit。具体分批命令见仓库根目录 GIT提交与推送指南.md。推到学院 Git 服务器后，把真实仓库链接填入论文“附录A”的醒目占位处，再重新导出 PDF。另外尽快向刘平峰老师确认“选题备案已满 2 周，集中建仓提交”在跨度认定上是否认可。\r\n"
    "3. 本机亲手跑通一遍代码（老师现场甄别或答辩会问）：\r\n"
    "   - 安装依赖：pip install numpy （绘图评测另需 matplotlib）\r\n"
    "   - 启动本地服务：在项目根目录执行  py -3 src/retail_agent/server.py --port 8765  （或 python src/retail_agent/server.py --port 8765），浏览器打开 http://127.0.0.1:8765\r\n"
    "   - 复现评测：python tests/run_evaluation.py （结果输出到 docs/reports/）\r\n"
    "   - 答辩建议重点搞懂 6 个点：BM25 检索口径文档、BFS 找表连接路径+CTE 预聚合防重复计数、CASE WHEN 同环比、利润歧义主动澄清与槽位置信度、全 NULL 自检（空集不等于 0）与反思修正、三层只读安全拦截。\r\n\r\n"
    "三、提交与纸质版要求（按老师课件原文）\r\n"
    "1. 电子版：上传到小雅平台，文件名为 数字经济2503_1025007584_郑宇彬.pdf；截止时间为第 18 周周五 18:00（以小雅平台显示时间为准，请提前核对校历具体日期，别卡点交）。\r\n"
    "2. 纸质版：电子版截止后 2 个工作日内，按老师封面模板用最终 PDF 打印装订（封面题名《面向中小零售企业的经营数据分析决策智能体设计与实现》），交给学习委员按学号排序，由学委统一交到学海楼 16-25 办公室。\r\n"
)

ZIP_PATH.unlink(missing_ok=True)
skip_dirs = {".git", "__pycache__", ".pytest_cache", "online_site", "video_raw", "page_check"}
skip_files = {".env"}

count_files = 0
with zipfile.ZipFile(str(ZIP_PATH), "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
    zf.writestr("提交包说明与提交前必读.txt", readme_guide)
    for f in [
        PARENT / "数字经济2503_1025007584_郑宇彬.pdf",
        PARENT / "数字经济2503_1025007584_郑宇彬.docx",
        PARENT / "零售经营数据分析决策智能体_演示视频.mp4",
    ]:
        zf.write(str(f), arcname=f.name)
        count_files += 1
    for p in sorted(ROOT.rglob("*")):
        if not p.is_file():
            continue
        rel_parts = p.relative_to(ROOT).parts
        if any(part in skip_dirs for part in rel_parts):
            continue
        if p.name in skip_files or p.suffix == ".pyc":
            continue
        arc = Path("RetailDecisionAgent") / p.relative_to(ROOT)
        zf.write(str(p), arcname=str(arc))
        count_files += 1

size_mb = ZIP_PATH.stat().st_size / (1024 * 1024)
print(f"ZIP created: {ZIP_PATH} | files: {count_files} | size: {size_mb:.2f} MB")

# Verify local project git state (still no commits made by assistant)
g = subprocess.run([r"C:\Program Files\Git\cmd\git.exe", "log", "--oneline"], cwd=str(ROOT), capture_output=True, text=True)
print("git log check (should be empty):", repr(g.stdout.strip()))
