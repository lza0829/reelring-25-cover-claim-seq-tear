#!/usr/bin/env bash
# 环录匣 · 序号脚本统一运行器（红/绿两轮都用它）。
#
# 用法：
#   REELRING_PY=/tmp/rr-venv/bin/python ./scripts/run_seq_scripts.sh
#   # 或对接已运行的圆盘：
#   REELRING_BASE=http://127.0.0.1:12600 ./scripts/run_seq_scripts.sh
#
# 每个脚本默认自启一个隔离 uvicorn + 全新临时库；脚本 04 直接走服务层事务。
# 任一脚本失败，运行器最后以非零退出。
set -u

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PY="${REELRING_PY:-python3}"
export PYTHONIOENCODING=utf-8

if [ -z "${REELRING_BASE:-}" ]; then
  if ! "$PY" -c "import fastapi, uvicorn" 2>/dev/null; then
    echo "[$(basename "$0")] 当前解释器 $PY 缺少 fastapi/uvicorn。" >&2
    echo "  先安装：$PY -m pip install -r \"$DIR/../backend/requirements.txt\"" >&2
    echo "  或设置 REELRING_BASE 对接已启动的服务。" >&2
    exit 2
  fi
fi

scripts=(
  seq_01_full_card_new_number.py
  seq_02_double_cover_no_collision.py
  seq_03_rear_independent_numbering.py
  seq_04_mid_cover_break_rollback.py
  seq_05_restart_persistence.py
  seq_06_not_full_max_plus_one.py
  seq_07_registry_void_click_lands_old.py
)

failed=()
for s in "${scripts[@]}"; do
  echo ""
  echo "############################################################"
  echo "# 运行 $s"
  echo "############################################################"
  "$PY" "$DIR/$s"
  code=$?
  if [ "$code" -ne 0 ]; then
    failed+=("$s (exit=$code)")
  fi
done

echo ""
echo "============================================================"
if [ "${#failed[@]}" -eq 0 ]; then
  echo "全部序号脚本通过（绿）。"
  exit 0
fi
echo "以下脚本未通过（红）："
printf '  - %s\n' "${failed[@]}"
exit 1
