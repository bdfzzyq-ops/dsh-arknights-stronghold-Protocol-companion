"""One read-only StrongholdAI screen check on the selected local MuMu instance."""
import argparse
import json
import os
import runpy
import subprocess
from pathlib import Path

from verify_v3 import ROOT, SOLO


def check(port):
    if not 1 <= port <= 65535:
        raise ValueError("无效端口")
    adb = runpy.run_path(str(Path(__file__).with_name("companion.pyw")))["discover"]()
    if not adb:
        raise RuntimeError("未找到 MuMu ADB")
    address = f"127.0.0.1:{port}"
    subprocess.run([adb, "connect", address], timeout=15, check=True, capture_output=True)
    focus = subprocess.check_output([adb, "-s", address, "shell", "dumpsys", "window"], timeout=15)
    if not any(b"mCurrentFocus=" in line and b"com.hypergryph.arknights/" in line
               for line in focus.splitlines()):
        raise RuntimeError("官服游戏未在前台，已停止")
    app = ROOT / "pkg0" / SOLO
    env = dict(os.environ, PATH=str(Path(adb).parent) + os.pathsep + os.environ["PATH"])
    output = subprocess.check_output([
        app / "runtime/python/python.exe", "-X", "utf8", "-s", "-E",
        "stronghold_maa/run_live.py", "--mode", "check", "--device", "adb-generic",
        "--adb-address", address, "--no-hotkeys",
    ], cwd=app, env=env, timeout=240, encoding="utf8", errors="replace")
    for line in reversed(output.splitlines()):
        if "[StrongholdMAA 自检报告]" in line:
            return json.loads(line.split("[StrongholdMAA 自检报告]", 1)[1])
    raise RuntimeError("未获得自检报告，未生成决策")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=16384)
    report = check(parser.parse_args().port)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if not (report.get("is_rest_phase") and report.get("shop_expanded")):
        print("未确认休整期商店，暂停分析")
