#!/usr/bin/env python3
"""序号脚本 5 · 把库停掉再打开，活号与作废指向还在。

流程（严格按题面页面走查时序）
------------------------------
1. 用一个固定目录里的 SQLite 库拉起后端（不是临时内存）：
   - 前挡补封到六槽全已封口（补出序号 3、4、5、6，最后一次满槽封口号 6）；
   - 前挡第一次盖旧：新号 7，盖掉序号 1（段 id=1）；
   - 第二次盖旧之前，后挡自己封一段 → 后挡号 1（按后挡自己的最大号 +1）；
   - 前挡第二次盖旧：新号 8，盖掉序号 2（段 id=2）。
2. 彻底停掉 uvicorn 进程（等价“把库停掉”），再用同一个库文件、同一端口拉起。
3. 重启后从页面接口与直接读库两条路核对：
   - 前挡活号 {3,4,5,6,7,8} 两两不同；后挡活号 1；
   - 作废段 id=1(seq1)、id=2(seq2) 仍是 已覆盖/作废；
   - 作废索引行的 segment_id 仍分别指向 1、2（被盖旧段），没有指到活段；
   - /片段/{id} 详情重启后仍能把作废行落到旧段本身。

运行：
  python scripts/seq_05_restart_persistence.py
"""
from __future__ import annotations

import sqlite3
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from seq_common import CheckBook, Server  # noqa: E402


def snapshot(server: Server) -> dict:
    return {
        "segments": sorted(
            (int(r["id"]), int(r["camera_id"]), int(r["seq"]), int(r["slot_no"]),
             r["state"], r["index_state"])
            for r in server.segments()
        ),
        "index": sorted(
            (int(r["id"]), int(r["segment_id"]), r["state"], int(r["seq"]))
            for r in server.index_lines()
        ),
        "front_slots": sorted(
            (int(s["slot_no"]), s["seq"], s["segment_id"], s["state"])
            for s in server.face(1)["slots"]
        ),
        "rear_slots": sorted(
            (int(s["slot_no"]), s["seq"], s["segment_id"], s["state"])
            for s in server.face(2)["slots"]
        ),
    }


def main() -> int:
    book = CheckBook("脚本5 · 停库重启后序号与作废指向持久化")
    db_dir = Path(tempfile.mkdtemp(prefix="rr-seq05-"))
    db_path = db_dir / "reelring.db"
    srv = Server.spawn(db_path=db_path)
    try:
        srv.start()
        srv.set_rules(4, "覆盖最旧")
        srv.start_rec(1)
        srv.start_rec(2)

        fill_seals = srv.fill_front_six_sealed()   # 亲自封出 seq3,4,5,6
        seal_full_card = fill_seals[-1]
        cover1_new = srv.push_until_sealed(1)      # 第一次盖旧：盖 seq1 → 新 7
        rear_seg = srv.push_until_sealed(2)        # 第二次盖之前：后挡自封 → 后挡 1
        cover2_new = srv.push_until_sealed(1)      # 第二次盖旧：盖 seq2 → 新 8

        three_key_seals = [int(seal_full_card["seq"]),
                           int(cover1_new["seq"]),
                           int(cover2_new["seq"])]
        print(f"  三次关键封口号：{three_key_seals}（满槽6 / 首盖新7 / 次盖新8）")
        print(f"  后挡在第二次盖之前自封：id={rear_seg['id']} seq={rear_seg['seq']}")

        snap_before = snapshot(srv)
        book.check("局面序号符合规矩：三次封口 [6,7,8]", three_key_seals == [6, 7, 8],
                   str(three_key_seals))
        book.check("第一次盖旧新段=7 且后挡自封号=1（不抄前挡）",
                   int(cover1_new["seq"]) == 7 and int(rear_seg["seq"]) == 1,
                   f"c1={cover1_new['seq']} rear={rear_seg['seq']}")
        book.check("第二次盖旧新段=8", int(cover2_new["seq"]) == 8,
                   str(cover2_new["seq"]))
        book.check("库文件已落盘", db_path.exists() and db_path.stat().st_size > 0, str(db_path))
    finally:
        srv.stop()

    # --- 把库（进程）停掉再打开：同一库文件、同一端口重启 ---
    srv.restart()
    try:
        snap_after = snapshot(srv)
        book.check("重启后片段行（id/机位/号/槽/状态/索引）完全一致",
                   snap_after["segments"] == snap_before["segments"],
                   f"before={snap_before['segments']}\nafter ={snap_after['segments']}")
        book.check("重启后索引行（id/指向段/状态/号）完全一致",
                   snap_after["index"] == snap_before["index"],
                   f"before={snap_before['index']}\nafter ={snap_after['index']}")
        book.check("重启后圆盘槽位指认完全一致（前+后）",
                   snap_after["front_slots"] == snap_before["front_slots"] and
                   snap_after["rear_slots"] == snap_before["rear_slots"],
                   f"front={snap_after['front_slots']} rear={snap_after['rear_slots']}")

        rows = {int(r["id"]): r for r in srv.segments()}
        front_living = sorted(int(r["seq"]) for r in rows.values()
                              if int(r["camera_id"]) == 1 and r["state"] in ("写入中", "已封口"))
        book.check("重启后前挡活号仍是 {3,4,5,6,7,8} 且两两不同",
                   front_living == [3, 4, 5, 6, 7, 8], str(front_living))
        rear_living = sorted(int(r["seq"]) for r in rows.values()
                             if int(r["camera_id"]) == 2 and r["state"] in ("写入中", "已封口"))
        book.check("重启后后挡活号仍是 [1]", rear_living == [1], str(rear_living))

        idx = srv.index_lines()
        for covered_id, covered_seq in ((1, 1), (2, 2)):
            lines = [r for r in idx if int(r["segment_id"]) == covered_id]
            book.check(f"重启后作废索引仍指向被盖旧段 id={covered_id}（seq={covered_seq}）且状态作废",
                       bool(lines) and all(r["state"] == "作废" for r in lines) and
                       all(int(r["seq"]) == covered_seq for r in lines) and
                       rows[covered_id]["state"] == "已覆盖",
                       str(lines))
        status, detail = srv.segment_detail(1)
        book.check("重启后 /片段/1 仍落到被盖旧段（seq1/已覆盖/作废）",
                   status == 200 and int(detail.get("id", -1)) == 1 and
                   int(detail.get("seq", -1)) == 1 and detail.get("state") == "已覆盖",
                   f"status={status} detail={detail}")

        # 直接读 SQLite 文件（绕过 API），确认号与作废指向在库里。
        ro = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        ro.row_factory = sqlite3.Row
        db_void = ro.execute(
            "SELECT id, seq, state, index_state FROM segments WHERE state='已覆盖' ORDER BY id"
        ).fetchall()
        db_void_idx = ro.execute(
            "SELECT segment_id, state FROM index_lines WHERE state='作废' ORDER BY segment_id"
        ).fetchall()
        ro.close()
        book.check("直接读库：作废段仍是 id1/seq1、id2/seq2",
                   [(r["id"], r["seq"], r["state"], r["index_state"]) for r in db_void]
                   == [(1, 1, "已覆盖", "作废"), (2, 2, "已覆盖", "作废")],
                   str([dict(r) for r in db_void]))
        book.check("直接读库：作废索引指向 segment_id 1 与 2",
                   [(r["segment_id"], r["state"]) for r in db_void_idx] ==
                   [(1, "作废"), (2, "作废")],
                   str([dict(r) for r in db_void_idx]))
        print(f"\n  持久化库：{db_path}")
    finally:
        srv.stop()
    return book.finish()


if __name__ == "__main__":
    sys.exit(main())
