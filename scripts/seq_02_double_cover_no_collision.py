#!/usr/bin/env python3
"""序号脚本 2 · 连盖两次不撞号（含“记下三次封口的号”）。

编排（严格按题面走查节奏）
--------------------------
前挡种子已有序号 1、2（槽 0、1 已封口）。先补封到“五个槽已封口”
（补出序号 3、4、5，占槽 2、3、4，槽 5 仍空），然后连续做三次“送满一段”，
每次都记下封口返回的号：

  三次封口 #1 → 序号 6，落进最后一个空槽 5，此刻六槽全满，尚未盖旧；
  三次封口 #2 → 触发第一次盖最旧：序号 1（段 id=1，槽0）被盖成作废，
                新段拿到本机最大号 +1 = 7，占槽 0；
  三次封口 #3 → 触发第二次盖最旧：序号 2（段 id=2，槽1）被盖成作废，
                新段拿到 8，占槽 1。

最终断言：
  * 三次封口记下的号 = [6, 7, 8]，两两不同；
  * 圆盘上活着的号（六槽当前段）= {3,4,5,6,7,8}，两两不同、无撞号；
  * 被盖掉的号 {1,2} 只出现在作废行（segments.state=已覆盖 且
    index_lines.state=作废，且指向各自旧段 id），不出现在任何活段行；
  * 圆盘每个槽的 segment_id 与 /片段、/索引 能互相指认。

运行：
  python scripts/seq_02_double_cover_no_collision.py
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from seq_common import CheckBook, Server  # noqa: E402


def snapshot_segments(server: Server) -> dict[int, dict]:
    return {int(r["id"]): r for r in server.segments()}


def void_ids(server: Server) -> set[int]:
    return {int(r["id"]) for r in server.segments() if r["state"] == "已覆盖"}


def main(server: Server, check: CheckBook) -> int:
    server.set_rules(4, "覆盖最旧")
    server.start_rec(1)

    # --- 准备：补封到五个槽已封口（序号 3、4、5），槽 5 留空 ---
    setup_seals = []
    for expected_seq in (3, 4, 5):
        seg = server.push_until_sealed(1)
        setup_seals.append(seg)
        check.require(f"准备封口得到序号 {expected_seq}", int(seg["seq"]) == expected_seq,
                      f"got seq={seg['seq']} id={seg['id']}")
    face = server.face(1)
    sealed_slots = [s for s in face["slots"] if s["state"] == "已封口"]
    check.require("准备后前挡五槽已封口、槽5空",
                  len(sealed_slots) == 5 and
                  next(s for s in face["slots"] if int(s["slot_no"]) == 5)["state"] == "空",
                  str([(s["slot_no"], s["state"], s["seq"]) for s in face["slots"]]))
    check.require("此刻还没有任何作废段", void_ids(server) == set(),
                  f"void={void_ids(server)}")

    # --- 三次关键封口 ---
    three_seals: list[dict] = []
    cover_events: list[dict] = []
    expected = [
        {"label": "三次封口#1 填满最后一槽", "new_seq": 6, "cover_seq": None, "cover_id": None},
        {"label": "三次封口#2 第一次盖最旧", "new_seq": 7, "cover_seq": 1, "cover_id": 1},
        {"label": "三次封口#3 第二次盖最旧", "new_seq": 8, "cover_seq": 2, "cover_id": 2},
    ]
    for step, exp in enumerate(expected, start=1):
        before = snapshot_segments(server)
        before_void = void_ids(server)
        seg = server.push_until_sealed(1)
        after = snapshot_segments(server)
        after_void = void_ids(server)
        three_seals.append({"step": step, "label": exp["label"],
                             "seg_id": int(seg["id"]), "seq": int(seg["seq"]),
                             "slot": int(seg["slot_no"])})
        print(f"  三次封口#{step}: {exp['label']} → 新段 id={seg['id']} seq={seg['seq']} "
              f"slot={seg['slot_no']}")

        check.check(f"#{step} 封口号为 {exp['new_seq']}",
                    int(seg["seq"]) == exp["new_seq"], f"got {seg['seq']}")

        newly_void = after_void - before_void
        if exp["cover_id"] is None:
            check.check(f"#{step} 只是填满空槽，没有盖旧",
                        newly_void == set() and int(seg["slot_no"]) == 5,
                        f"newly_void={newly_void} slot={seg['slot_no']}")
        else:
            check.require(f"#{step} 恰好盖掉旧段 id={exp['cover_id']}",
                          newly_void == {exp["cover_id"]},
                          f"newly_void={newly_void}")
            old = after[exp["cover_id"]]
            check.check(f"#{step} 被盖段序号={exp['cover_seq']} 且状态已作废",
                        int(old["seq"]) == exp["cover_seq"] and old["state"] == "已覆盖"
                        and old["index_state"] == "作废",
                        f"old={old}")
            # 新号必须是本机最大号 +1，且不得与任何活段撞号。
            living_now = [r for r in after.values()
                          if int(r["camera_id"]) == 1 and r["state"] in ("写入中", "已封口")]
            living_seqs = [int(r["seq"]) for r in living_now]
            check.check(f"#{step} 后活段序号集合无重复",
                        len(living_seqs) == len(set(living_seqs)), str(living_seqs))
            check.check(f"#{step} 新号 {exp['new_seq']} 与活段不撞",
                        living_seqs.count(exp["new_seq"]) == 1, str(living_seqs))
            cover_events.append({"step": step, "covered_id": exp["cover_id"],
                                 "covered_seq": exp["cover_seq"],
                                 "new_id": int(seg["id"]), "new_seq": int(seg["seq"])})

    # --- 三次封口的号：记下并核对两两不同 ---
    recorded = [t["seq"] for t in three_seals]
    check.check("脚本记下三次封口的号 [6,7,8] 且两两不同",
                recorded == [6, 7, 8] and len(set(recorded)) == 3, str(recorded))

    # --- 最终圆盘：活着的号两两不同 ---
    face = server.face(1)
    disk_living = [(int(s["slot_no"]), int(s["seq"]), int(s["segment_id"]))
                   for s in face["slots"] if s["state"] == "已封口"]
    disk_seqs = [q for _, q, _ in disk_living]
    check.require("圆盘六槽全部已封口", len(disk_living) == 6, str(disk_living))
    check.check("圆盘活号集合 = {3,4,5,6,7,8}，两两不同",
                sorted(disk_seqs) == [3, 4, 5, 6, 7, 8] and len(set(disk_seqs)) == 6,
                str(sorted(disk_seqs)))

    # --- 被盖掉的号只能出现在作废行上 ---
    rows = server.segments()
    front_rows = [r for r in rows if int(r["camera_id"]) == 1]
    void_rows = [r for r in front_rows if r["state"] == "已覆盖"]
    living_rows = [r for r in front_rows if r["state"] in ("写入中", "已封口")]
    check.check("作废段恰好是序号 1、2 两行",
                sorted(int(r["seq"]) for r in void_rows) == [1, 2]
                and sorted(int(r["id"]) for r in void_rows) == [1, 2],
                str([(r["id"], r["seq"], r["state"]) for r in void_rows]))
    living_seq_set = {int(r["seq"]) for r in living_rows}
    check.check("被盖号 {1,2} 不出现在任何活段行",
                not ({1, 2} & living_seq_set), f"living={sorted(living_seq_set)}")
    for vr in void_rows:
        check.check(f"作废行 id={vr['id']} index_state=作废",
                    vr["index_state"] == "作废", str(vr))

    # --- 作废索引：每行指向各自被盖旧段，且状态不是已提交 ---
    idx = server.index_lines()
    for covered_id, covered_seq in ((1, 1), (2, 2)):
        lines = [r for r in idx if int(r["segment_id"]) == covered_id]
        check.require(f"序号{covered_seq}旧段(id={covered_id})有索引行", bool(lines))
        for line in lines:
            check.check(f"作废索引行(id={line['id']}) 状态=作废 且指向旧段{covered_id}",
                        line["state"] == "作废" and int(line["segment_id"]) == covered_id
                        and int(line["seq"]) == covered_seq
                        and line["seg_state"] == "已覆盖",
                        f"line={line}")
        check.check(f"旧段{covered_id}没有残留“已提交”索引",
                    not [r for r in idx if int(r["segment_id"]) == covered_id and r["state"] == "已提交"])

    # --- 互相指认：圆盘槽 segment_id ↔ 片段册 id ↔ 索引 segment_id ---
    seg_by_id = {int(r["id"]): r for r in rows}
    for slot_no, seq, seg_id in disk_living:
        r = seg_by_id[seg_id]
        check.check(f"槽{slot_no} 圆盘号{seq} 能指认片段册 id={seg_id}",
                    int(r["seq"]) == seq and int(r["slot_no"]) == slot_no
                    and r["state"] == "已封口",
                    f"row={r}")
    idx_seg_ids = {int(r["segment_id"]) for r in idx}
    check.check("所有索引行都能指认到片段册片段",
                idx_seg_ids <= set(seg_by_id), f"orphan={idx_seg_ids - set(seg_by_id)}")

    print("\n  三次封口记录：")
    for t in three_seals:
        print(f"    #{t['step']} seq={t['seq']} segment_id={t['seg_id']} slot={t['slot']} "
              f"({t['label']})")
    print("  盖旧事件：", cover_events)
    return check.finish()


if __name__ == "__main__":
    srv = Server.spawn()
    book = CheckBook("脚本2 · 连盖两次不撞号")
    try:
        srv.start()
        code = main(srv, book)
    finally:
        srv.stop()
    sys.exit(code if code is not None else book.failed)
