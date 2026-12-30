"""构建纯静态在线演示站点（目录：online_site/）。

把 web 前端、预生成的元数据 JSON、以及供浏览器内 Pyodide 加载的 Python 包源码与 SQLite 只读数据库打包到同一目录。
发布时不需要任何后端服务器，所有推理与查询在用户浏览器 WASM 沙箱内完成。
"""
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from retail_agent.knowledge import METRICS, TABLES, BUSINESS_RULES
from retail_agent.tools import TOOL_CATALOG
from retail_agent.server import QUICK_SCENARIOS
from retail_agent.ml_models import IntentClassifier
from retail_agent.skills import get_default_registry

OUT = ROOT / "online_site"
PKG = OUT / "pyodide_pkg"
if OUT.exists():
    shutil.rmtree(OUT)
PKG.mkdir(parents=True)

# 1. 拷贝前端三件套
for name in ("index.html", "style.css", "app.js"):
    shutil.copy2(ROOT / "web" / name, OUT / name)

# 2. 静态元数据
ml = IntentClassifier(ROOT / "data" / "intent_train.json")
meta = {
    "tools": TOOL_CATALOG, "metrics": METRICS, "tables": TABLES,
    "business_rules": BUSINESS_RULES, "quick_scenarios": QUICK_SCENARIOS, "ml_info": ml.train_info,
    "skills": get_default_registry().catalog_for_api(),
}
(OUT / "meta_static.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

# 3. Pyodide 依赖文件清单
manifest = {"files": []}

def add_file(src: Path, target_rel: str):
    dst = PKG / target_rel
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)
    manifest["files"].append({"url": target_rel.replace("\\", "/"), "target": target_rel.replace("\\", "/")})

for py in sorted((ROOT / "src" / "retail_agent").glob("*.py")):
    add_file(py, f"src/retail_agent/{py.name}")
for p in sorted((ROOT / "prompts").glob("*.txt")):
    add_file(p, f"prompts/{p.name}")
add_file(ROOT / "data" / "intent_train.json", "data/intent_train.json")
add_file(ROOT / "data" / "retail.db", "data/retail.db")
# 把全部标准 Agent Skill 包（SKILL.md 及 references/ 附件）原样打进 Pyodide 虚拟文件系统
for sk_file in sorted((ROOT / "skills").glob("*/SKILL.md")):
    add_file(sk_file, f"skills/{sk_file.parent.name}/SKILL.md")
    ref_dir = sk_file.parent / "references"
    if ref_dir.is_dir():
        for ref_file in sorted(ref_dir.glob("*.md")):
            add_file(ref_file, f"skills/{sk_file.parent.name}/references/{ref_file.name}")

(OUT / "pyodide_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
print("Built static site at:", OUT)
print("Pyodide files:", len(manifest["files"]), "| DB size MB:", round((OUT / "pyodide_pkg/data/retail.db").stat().st_size / 1024 / 1024, 2))
