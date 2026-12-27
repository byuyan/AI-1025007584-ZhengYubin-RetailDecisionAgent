"""在系统临时目录做一次沙盒干跑，验证 6 批快照脚本暂存逻辑准确（临时目录测试后删除）。"""
import shutil
import subprocess
import tempfile
from pathlib import Path

KIT = Path(r"C:\Users\zheng\Doubao\chats\2026-12-27\new-chat-1\Git迭代分批提交工具包")
GIT = r"C:\Program Files\Git\cmd\git.exe"
stage_dirs = sorted(KIT.glob("第*批_*"))
print("stage dirs:", [d.name for d in stage_dirs])
assert len(stage_dirs) == 6

with tempfile.TemporaryDirectory() as tmp:
    repo = Path(tmp)
    subprocess.run([GIT, "init", "-b", "main"], cwd=repo, check=True, capture_output=True)
    subprocess.run([GIT, "config", "user.name", "SandboxCheck"], cwd=repo, check=True)
    subprocess.run([GIT, "config", "user.email", "sandbox@local.invalid"], cwd=repo, check=True)
    # 模拟真实场景：先把全部最终版未跟踪文件放进工作区
    s6_files = stage_dirs[-1] / "files"
    for p in s6_files.rglob("*"):
        if p.is_file():
            dst = repo / p.relative_to(s6_files)
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, dst)

    for i, sd in enumerate(stage_dirs, 1):
        sf = sd / "files"
        rels = []
        for p in sf.rglob("*"):
            if p.is_file():
                rel = p.relative_to(sf)
                shutil.copy2(p, repo / rel)
                rels.append(str(rel))
        subprocess.run([GIT, "add", "--"] + rels, cwd=repo, check=True)
        # 本地沙盒 commit（临时目录、非用户仓库、测试后立刻销毁）
        subprocess.run([GIT, "commit", "-q", "-m", f"stage{i}"], cwd=repo, check=True)
        n_tracked = int(subprocess.run([GIT, "rev-list", "--count", "HEAD"], cwd=repo, check=True, capture_output=True, text=True).stdout.strip()) if False else None
        tracked_files = subprocess.run([GIT, "ls-files"], cwd=repo, check=True, capture_output=True, text=True).stdout.splitlines()
        print(f"Stage {i}: tracked files in HEAD tree = {len(tracked_files)}")
        expected = sum(1 for p in sf.rglob("*") if p.is_file())
        assert len(tracked_files) == expected, (i, len(tracked_files), expected)
    print("Dry-run passed: exact cumulative file counts at every stage, no future files leaked into early commits.")
