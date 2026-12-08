#!/usr/bin/env bash
# 卫戍协议伴侣 · 环境安装（Linux / macOS）
# 用法: bash install.sh [--python python3]
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PY="python3"
SKIP_SKILLS=0
SKIP_DEPS=0

while [[ $# -gt 0 ]]; do
  case "$1" in
    --python) PY="$2"; shift 2 ;;
    --skip-skills) SKIP_SKILLS=1; shift ;;
    --skip-deps) SKIP_DEPS=1; shift ;;
    *) echo "未知参数: $1"; exit 1 ;;
  esac
done

echo "工程目录: $ROOT"
echo "Python   : $($PY --version 2>&1)"

if [[ $SKIP_SKILLS -eq 0 ]]; then
  SRC="$ROOT/skills"
  DST="${DSH_HOME:-$HOME/.dsh}/skills"
  if [[ -d "$SRC" ]]; then
    mkdir -p "$DST"
    n=0
    for d in "$SRC"/arknights-ws-*; do
      [[ -d "$d" ]] || continue
      rm -rf "$DST/$(basename "$d")"
      cp -R "$d" "$DST/"
      n=$((n+1))
    done
    echo "技能已安装: $n 个 -> $DST"
  else
    echo "跳过技能：$SRC 不存在"
  fi
fi

if [[ $SKIP_DEPS -eq 0 ]]; then
  "$PY" -m pip install --upgrade pip >/dev/null 2>&1 || true
  "$PY" -m pip install -r "$ROOT/requirements.txt"
  # OCR 是可选的：只为助战/商店卡面识别提速
  "$PY" -m pip install rapidocr-onnxruntime onnxruntime 2>/dev/null || \
    echo "（可选）rapidocr 没装上，OCR 相关功能会退化为模板匹配"
fi

echo
echo "=== 接下来三步 ==="
echo "1) 启动模拟器（1920x1080）并连 adb：  adb connect 127.0.0.1:16384"
echo "2) 自检：                             $PY core/cli.py --serial 127.0.0.1:16384 info"
echo "3) 冒烟（只读，不动屏幕）：            $PY -m core.flows plan"
echo
echo "能打印出 state/acts 就说明链路通了。"