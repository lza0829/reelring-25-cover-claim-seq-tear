#!/usr/bin/env python3
"""序号脚本 3 · 后挡序号按后挡自己的最大号往下走，不吃前挡的新号。

节奏（对应题面“期间让后挡自己封一段”“后挡在第二次盖之前自己封一段”）
--------------------------------------------------------------------
1. 全新库：前挡（camera_id=1，前卡 6 槽）种子有序号 1、2；
   后挡（camera_id=2，后卡 4 槽）一段都没有。
2. 前挡补满六槽（序号 3..6）并完成第一次盖旧 → 前挡新号 7（盖掉序号 1）。
3. 在“第二次盖旧之前”，让后挡自己送满一段封口：
   后挡这台的最大序号是 0 → 后挡新号必须是 1（不是跟着前挡跳到 8）。
4. 前挡不停手完成第二次盖旧 → 前挡新号 8（盖掉序号 2）。
5. 后挡再自己封一段 → 按后挡自己的最大号 1 +1 = 2，仍然不抄前挡的 8。

断言要点：序号作用域是“这台机位/这张卡”；前、后挡各自的活段序号集合
内部不撞车；后挡的号只由后挡自己的 segments 最大值决定。

运行：
  python scripts/seq_03_rear_independent_numbering.py
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from seq_common import CheckBook, Server  # noqa: E402


def camera_rows(server: Server, camera_id: int) -> list[dict]:
    return [r for r in server.segments() if int(r["camera_id"]) == camera_id]


def living_seqs(rows: list[dict]) -> list[int]:
    return [int(r["seq"]) for r in rows if r["state"] in ("写入中", "已封口")]


def main(server: Server, check: CheckBook) -> int:
    server.set_rules(4, "覆盖最旧")
    server.start_rec(1)
    server.start_rec(2)

    cards = {int(c["camera_id"]): c for c in server.cards()}
    check.require("后卡是 4 槽、前卡是 6 槽",
                  int(cards[2]["slot_count"]) == 4 and int(cards[1]["slot_count"]) == 6,
                  str({k: v["slot_count"] for k, v in cards.items()}))

    # 前挡推进到“第一次盖旧已完成、第二次盖旧未发生”。
    server.fill_front_six_sealed()  # 补封 3..6，六槽满
    front_cover1 = server.push_until_sealed(1)  # 盖掉 seq1 → 新号 7
    check.require("前置：前挡第一次盖旧新号=7", int(front_cover1["seq"]) == 7,
                  f"seq={front_cover1['seq']}")
    front_face = server.face(1)
    check.check("前置：前挡当前活号含 7 且不含被盖的 1",
                 7 in [int(s["seq"]) for s in front_face["slots"] if s["seq"] is not None]
                 and 1 not in [int(s["seq"]) for s in front_face["slots"] if s["seq"] is not None],
                 str([(s["slot_no"], s["seq"], s["state"]) for s in front_face["slots"]]))

    # --- 关键时点：第二次前挡盖旧之前，后挡自己封一段 ---
    rear_before = camera_rows(server, 2)
    check.require("后挡此前没有任何片段", rear_before == [], f"rear rows={rear_before}")
    rear_seg_1 = server.push_until_sealed(2)
    print(f"  后挡第一次自封：id={rear_seg_1['id']} seq={rear_seg_1['seq']} "
          f"slot={rear_seg_1['slot_no']} state={rear_seg_1['state']}")
    check.check("后挡首段序号 = 后挡自己最大号+1 = 1（不抄前挡的 7）",
                int(rear_seg_1["seq"]) == 1 and int(rear_seg_1["slot_no"]) == 0
                and rear_seg_1["state"] == "已封口",
                f"rear={rear_seg_1}")
    rear_face = server.face(2)
    rear_slot0 = next(s for s in rear_face["slots"] if int(s["slot_no"]) == 0)
    check.check("圆盘（后挡）槽0显示后挡自己的号 1 与段 id",
                int(rear_slot0["seq"]) == 1 and int(rear_slot0["segment_id"]) == int(rear_seg_1["id"]),
                str(rear_slot0))
    rear_rows = camera_rows(server, 2)
    check.check("后挡全部行的最大序号就是 1（作用域仅限后挡）",
                max(int(r["seq"]) for r in rear_rows) == 1,
                str([(r["id"], r["seq"], r["state"]) for r in rear_rows]))

    # 反证：若错误地用全局 MAX(seq)，后挡会拿到 8；这里明确不允许。
    global_max = max(int(r["seq"]) for r in server.segments())
    check.check("前挡历史最大号已到 7，但后挡取号不看全局最大",
                global_max == 7 and int(rear_seg_1["seq"]) != global_max + 1,
                f"global_max={global_max} rear_seq={rear_seg_1['seq']}")

    # --- 前挡完成第二次盖旧：新号 8 ---
    front_cover2 = server.push_until_sealed(1)
    print(f"  前挡第二次盖旧新段：id={front_cover2['id']} seq={front_cover2['seq']}")
    check.check("前挡第二次盖旧新号 = 前挡自己最大号+1 = 8",
                int(front_cover2["seq"]) == 8, f"got {front_cover2['seq']}")
    front_living = living_seqs(camera_rows(server, 1))
    check.check("前挡活段序号两两不同 = {3,4,5,6,7,8}",
                sorted(front_living) == [3, 4, 5, 6, 7, 8] and len(front_living) == len(set(front_living)),
                str(sorted(front_living)))

    # 后挡的号必须“不动”：仍是 1，且没有被前挡的推进改写。
    rear_rows_after_front = camera_rows(server, 2)
    check.check("前挡第二次盖旧后，后挡仍只有序号 1 的活段，号没跟着跳",
                [(int(r["id"]), int(r["seq"]), r["state"]) for r in rear_rows_after_front]
                == [(int(rear_seg_1["id"]), 1, "已封口")],
                str([(r["id"], r["seq"], r["state"]) for r in rear_rows_after_front]))

    # --- 后挡再封一段：按后挡自己的最大号往下走 = 2 ---
    rear_seg_2 = server.push_until_sealed(2)
    print(f"  后挡第二次自封：id={rear_seg_2['id']} seq={rear_seg_2['seq']} slot={rear_seg_2['slot_no']}")
    check.check("后挡第二段序号 = 后挡最大号1+1 = 2（仍不抄前挡的 8）",
                int(rear_seg_2["seq"]) == 2 and int(rear_seg_2["slot_no"]) == 1
                and rear_seg_2["state"] == "已封口",
                f"rear2={rear_seg_2}")
    rear_living = living_seqs(camera_rows(server, 2))
    check.check("后挡活段序号集合 [1,2] 内部无撞号",
                sorted(rear_living) == [1, 2] and len(rear_living) == len(set(rear_living)),
                str(rear_living))

    # 跨机位允许同号（两台机器各自编号），但每台内部活号唯一。
    front_final = sorted(living_seqs(camera_rows(server, 1)))
    rear_final = sorted(living_seqs(camera_rows(server, 2)))
    check.check("两台各自编号、互不挪用：前挡 {3..8}，后挡 {1,2}",
                front_final == [3, 4, 5, 6, 7, 8] and rear_final == [1, 2],
                f"front={front_final} rear={rear_final}")

    # 后挡圆盘四槽与片段册互认。
    rf = server.face(2)
    disk_rear = [(int(s["slot_no"]), s["seq"], s["segment_id"]) for s in rf["slots"]]
    check.check("后挡圆盘 4 槽位齐全，槽0/1 分别指认后挡段 id",
                len(disk_rear) == 4 and
                any(q == 1 and sid == int(rear_seg_1["id"]) for _, q, sid in disk_rear) and
                any(q == 2 and sid == int(rear_seg_2["id"]) for _, q, sid in disk_rear),
                str(disk_rear))
    return check.finish()


if __name__ == "__main__":
    srv = Server.spawn()
    book = CheckBook("脚本3 · 后挡序号按本机最大号独立往下走")
    try:
        srv.start()
        code = main(srv, book)
    finally:
        srv.stop()
    sys.exit(code if code is not None else book.failed)
