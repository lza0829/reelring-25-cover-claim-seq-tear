#!/usr/bin/env python3
"""序号脚本 4 · 盖到一半断开，槽上仍是原来那段已封口，新号没有被占上。

为什么这个脚本直接打服务层 + 真实 SQLite 事务
----------------------------------------------
“盖到一半断开”的确定性窗口在一次 ``POST /api/采集/送帧`` 的事务内部：
``alloc_slot`` 先把最旧段 UPDATE 成“已覆盖/作废”、作废其索引行，随后
``push_frame`` 才 INSERT 新段（拿到新序号），最后 ``db()`` 上下文提交。
进程断开/崩溃发生在提交前时，SQLite 必须整体回滚——旧段原样、新号不被占用。

本脚本用后端自己的 ``app.db.db`` / ``app.services.ring`` 走真实代码路径：
  1. 全新临时库，种子 + 真实送帧把前挡六槽补成全部已封口（序号 1..6）；
  2. 在一个事务里只执行到 ``alloc_slot``（盖旧语句已落进事务、未提交），
     随即注入“连接断开”异常并让 ``db()`` 回滚；
  3. 另开连接核对：序号 1 的旧段仍是 已封口/已提交，其索引仍是已提交，
     槽 0 圆盘仍指段 id=1/号 1；库里没有任何序号 >=7 的段，MAX(seq)=6；
  4. 恢复后再走一次完整盖旧（4 帧），新段仍拿到 7，旧段这才正式作废——
     证明中断没有把 7 提前占上，也没有把盖旧做成“切槽再启动”的假动作。

运行（需要后端依赖，例如 /tmp/rr-venv 或 pip install -r backend/requirements.txt）：
  python scripts/seq_04_mid_cover_break_rollback.py
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
BACKEND_DIR = REPO_ROOT / "backend"
sys.path.insert(0, str(SCRIPT_DIR))
sys.path.insert(0, str(BACKEND_DIR))

# 必须在 import app.config 之前指定独立库，绝不碰工作区/现有圆盘。
_DB_DIR = Path(tempfile.mkdtemp(prefix="rr-seq04-"))
os.environ["REELRING_DB"] = str(_DB_DIR / "reelring.db")

from seq_common import CheckBook  # noqa: E402

from app.db import db  # noqa: E402
from app.seed import seed_if_empty  # noqa: E402
from app.services import ring  # noqa: E402


class BreakMidCover(RuntimeError):
    """模拟盖旧事务提交前页面断开 / 进程掉线。"""


def main() -> int:
    book = CheckBook("脚本4 · 盖到一半断开后旧段仍在、新号未占")

    seed_if_empty()

    # --- 准备：用真实 push_frame 把前挡补成六槽全封口（序号 1..6），事务提交 ---
    with db() as conn:
        ring.start_rec(conn, 1)
        for _ in range(16):  # 4 个新段 × 每段 4 帧
            ring.push_frame(conn, 1)
        face = ring.ring_face(conn, 1)
        seqs = [(s["slot_no"], s["seq"], s["state"], s["segment_id"]) for s in face["slots"]]
        ready = all(s["state"] == "已封口" for s in face["slots"]) and \
            sorted(int(s["seq"]) for s in face["slots"]) == [1, 2, 3, 4, 5, 6]
    book.require("准备完成：前挡六槽全部已封口，号 1..6", ready, str(seqs))
    print("  准备后圆盘：", seqs)

    # --- 注入“盖到一半断开”：事务内执行盖旧，未插入新段、未提交即断开 ---
    broken = False
    try:
        with db() as conn:
            returned_slot = ring.alloc_slot(conn, 1)  # 盖掉最旧 seq=1（id=1，槽0）
            print(f"  事务内 alloc_slot 已盖旧，返回槽 {returned_slot}；此刻注入断开")
            book.check("盖旧步骤选中并返回最旧段槽 0", returned_slot == 0, f"slot={returned_slot}")
            raise BreakMidCover("模拟：盖旧写到一半，连接断开")
    except BreakMidCover:
        broken = True
    book.check("断开异常被注入并由 db() 上下文触发回滚", broken, "未捕获到注入异常")

    # --- 回滚后核对：旧段仍是原来那段已封口，新号没有被占上 ---
    with db() as conn:
        old1 = conn.execute("SELECT * FROM segments WHERE id=1").fetchone()
        idx1 = conn.execute("SELECT * FROM index_lines WHERE segment_id=1").fetchall()
        max_seq = int(conn.execute("SELECT COALESCE(MAX(seq),0) AS n FROM segments WHERE camera_id=1")
                      .fetchone()["n"])
        n_front = int(conn.execute("SELECT COUNT(*) AS c FROM segments WHERE camera_id=1").fetchone()["c"])
        covered_rows = conn.execute(
            "SELECT COUNT(*) AS c FROM segments WHERE camera_id=1 AND state='已覆盖'"
        ).fetchone()["c"]
        future = conn.execute(
            "SELECT id, seq, state FROM segments WHERE camera_id=1 AND seq >= 7"
        ).fetchall()
        face = ring.ring_face(conn, 1)
        slot0 = next(s for s in face["slots"] if int(s["slot_no"]) == 0)

    book.check("被盖候选旧段 id=1 仍是 已封口 / 已提交，序号仍为 1",
                old1["state"] == "已封口" and old1["index_state"] == "已提交"
                and int(old1["seq"]) == 1,
                f"state={old1['state']} index={old1['index_state']} seq={old1['seq']}")
    book.check("旧段索引行仍是 已提交（作废更新随回滚撤销）",
              len(idx1) == 1 and idx1[0]["state"] == "已提交",
              str([dict(r) for r in idx1]))
    book.check("圆盘槽 0 仍是原段 id=1、号 1、已封口",
                int(slot0["segment_id"]) == 1 and int(slot0["seq"]) == 1
                and slot0["state"] == "已封口", str(slot0))
    book.check("前挡仍是 6 个段，没有新段被插进来占号", n_front == 6, f"count={n_front}")
    book.check("最大序号仍是 6，新号 7 没有被占上", max_seq == 6, f"MAX(seq)={max_seq}")
    book.check("没有任何 seq>=7 的段", len(future) == 0, str([dict(r) for r in future]))
    book.check("没有留下任何 已覆盖/作废 半成品行", int(covered_rows) == 0,
                f"covered={covered_rows}")
    disk_seqs = sorted(int(s["seq"]) for s in face["slots"] if s["seq"] is not None)
    book.check("圆盘六槽号仍是 1..6 且互不重复", disk_seqs == [1, 2, 3, 4, 5, 6], str(disk_seqs))

    # --- 恢复：真实走完一次盖旧封口（4 帧），新段必须仍拿 7 ---
    with db() as conn:
        ring.start_rec(conn, 1)
        new_seg = None
        for _ in range(4):
            new_seg = ring.push_frame(conn, 1)
        new_id = int(new_seg["id"])
        new_seq = int(new_seg["seq"])
        old1_after = conn.execute("SELECT * FROM segments WHERE id=1").fetchone()
        slot0_after = ring.ring_face(conn, 1)
        slot0_now = next(s for s in slot0_after["slots"] if int(s["slot_no"]) == 0)

    book.check("中断恢复后首次盖旧的新段仍按 MAX+1 拿到 7",
                new_seq == 7 and new_seg["state"] == "已封口",
                f"new_id={new_id} new_seq={new_seq} state={new_seg['state']}")
    book.check("恢复后旧段 id=1 这才正式变为 已覆盖/作废",
                old1_after["state"] == "已覆盖" and old1_after["index_state"] == "作废",
                f"state={old1_after['state']} index={old1_after['index_state']}")
    book.check("恢复后圆盘槽0 指向新段 id=%s/号7" % new_id,
                int(slot0_now["segment_id"]) == new_id and int(slot0_now["seq"]) == 7,
                str(slot0_now))

    print(f"\n  隔离库（可复查）：{_DB_DIR / 'reelring.db'}")
    return book.finish()


if __name__ == "__main__":
    sys.exit(main())
