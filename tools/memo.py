"""工作记录器 —— 这套工程的“我干了什么”唯一入口。

用法（全部走这个脚本，不要手写零散笔记）：

    python tools/memo.py note "一句话说明这次做了什么"      # 追加一条流水
    python tools/memo.py stage "阶段名" "这个阶段的结论"    # 打一个阶段分隔块
    python tools/memo.py check                            # 检查每个 py 有没有文件头 docstring
    python tools/memo.py collect                          # 把关键截图收进 artifacts/截图/
    python tools/memo.py digest                           # 打印最近 40 条流水

约定（本工程的死规矩）：
1. 每个 .py 第一行必须是三引号 docstring，说明它干什么、依赖谁、会改哪些外部状态。
2. 每完成一件事就 `note` 一条；一个阶段收尾就 `stage` 一次。
3. 截图不散放在 shots/ 里当成果，成果统一 `collect` 到 artifacts/截图/，文件名带用途。
"""
from __future__ import annotations

import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOG = ROOT / "docs" / "工作日志.md"
ART = ROOT / "artifacts" / "截图"

# collect 时按用途挑的截图（源 → 目标名）
KEEP = {
    "shots/s57.png": "助战-选配助战详情（30格每列结构）.png",
    "shots/_r25.png": "助战-刷新出卡（卡涅利安 可点击）.png",
    "shots/_in2.png": "局内-回合1休整期全貌.png",
    "db2.png": "协议数据库-基础规则.png",
    "db3.png": "协议数据库-模拟细则.png",
    "db4.png": "协议数据库-战斗细则.png",
    "db5.png": "协议数据库-协议规则.png",
}


def _now() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")


def _ensure() -> None:
    LOG.parent.mkdir(parents=True, exist_ok=True)
    if not LOG.exists():
        LOG.write_text("# 工作日志\n\n（由 tools/memo.py 自动追加，勿手改格式）\n",
                       encoding="utf-8")


def note(text: str) -> str:
    _ensure()
    line = f"- `{_now()}` {text}\n"
    with LOG.open("a", encoding="utf-8") as f:
        f.write(line)
    return line.strip()


def stage(name: str, summary: str) -> str:
    _ensure()
    block = (f"\n## {name}\n\n- `{_now()}`\n{summary}\n")
    with LOG.open("a", encoding="utf-8") as f:
        f.write(block)
    return f"stage {name}"


def check() -> dict:
    """每个 py 必须在前 5 行内有 docstring（允许 shebang / coding 行在前）；返回缺的清单。"""
    bad = []
    for p in sorted(ROOT.rglob("*.py")):
        if any(s in p.parts for s in (".venv", "__pycache__", "build", "dist")):
            continue
        try:
            head = p.read_text(encoding="utf-8", errors="ignore").splitlines()[:5]
        except OSError:
            continue
        if not any(ln.lstrip().startswith(('"""', "'''")) for ln in head):
            bad.append(str(p.relative_to(ROOT)))
    return {"missing_docstring": bad, "count": len(bad)}


def collect() -> dict:
    ART.mkdir(parents=True, exist_ok=True)
    out, miss = [], []
    for src, name in KEEP.items():
        p = ROOT / src
        if not p.exists():
            # 兼容少一级目录的老路径（db*.png 曾落在工程根）
            alt = ROOT / Path(src).name
            p = alt if alt.exists() else p
        if not p.exists():
            miss.append(src)
            continue
        dst = ART / name
        shutil.copy2(p, dst)
        out.append(str(dst.relative_to(ROOT)))
    return {"collected": out, "missing": miss}


def digest(n: int = 40) -> str:
    if not LOG.exists():
        return "（还没有日志）"
    lines = [ln for ln in LOG.read_text(encoding="utf-8").splitlines() if ln.startswith("- ")]
    return "\n".join(lines[-n:])


def main(argv: list[str]) -> int:
    cmd = argv[1] if len(argv) > 1 else "digest"
    if cmd == "note":
        print(note(" ".join(argv[2:]) or "(空)"))
    elif cmd == "stage":
        print(stage(argv[2] if len(argv) > 2 else "阶段",
                    " ".join(argv[3:]) or ""))
    elif cmd == "check":
        r = check()
        print(f"缺文件头 docstring：{r['count']} 个")
        for x in r["missing_docstring"]:
            print("  -", x)
    elif cmd == "collect":
        r = collect()
        print(f"收集 {len(r['collected'])} 张")
        for x in r["collected"]:
            print("  +", x)
        for x in r["missing"]:
            print("  ! 缺", x)
    else:
        print(digest())
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
