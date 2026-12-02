#!/usr/bin/env python3
"""序号脚本 6 · 卡未满时另开一段，号仍是这台最大号加一（不许提前复用）。

题面规矩的边界
--------------
无论最终采用“最大号+1、旧号退役”还是“沿用刚盖掉的号”，**复用只允许发生在
卡满盖旧的那一刻**。卡还没满时，新段必须按本机已有最大序号 +1，不能因为
“以后可能要盖”就提前复用任何旧号，也不能出现作废行。

本脚本两个场面：
  A. 前挡种子只有序号 1、2 占槽 0、1，六个槽里四个空着（远未满）：
     新封一段必须拿到 3、落槽 2；全程没有 已覆盖/作废 行。
  B. 新登记一台机位（自带 4 槽空卡），连封两段：号必须是 1、2（各自
     MAX+1），落槽 0、1；同样没有任何盖旧/作废。

运行：
  python scripts/seq_06_not_full_max_plus_one.py
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from seq_common import CheckBook, Server  # noqa: E402


def main(server: Server, check: CheckBook) -> int:
    server.set_rules(4, "覆盖最旧")

    # ---- 场面 A：前挡卡未满 ----
    server.start_rec(1)
    face0 = server.face(1)
    occupied_before = [s for s in face0["slots"] if s["state"] in ("已封口", "写入中")]
    check.require("A 前置：前挡只有种子两段占槽，卡未满",
                  len(occupied_before) == 2 and
                  sorted(int(s["seq"]) for s in occupied_before) == [1, 2] and
                  sum(1 for s in face0["slots"] if s["state"] == "空") == 4,
                  str([(s["slot_no"], s["state"], s["seq"]) for s in face0["slots"]]))

    seg_a = server.push_until_sealed(1)
    print(f"  A 卡未满新段：id={seg_a['id']} seq={seg_a['seq']} slot={seg_a['slot_no']}")
    check.check("A 卡未满新段号 = 本机最大号2+1 = 3",
                int(seg_a["seq"]) == 3, f"got {seg_a['seq']}")
    check.check("A 新段落进第一个空槽 2（不是复用槽0/1 的旧号）",
                int(seg_a["slot_no"]) == 2, f"slot={seg_a['slot_no']}")
    check.check("A 新段正常封口/提交",
                seg_a["state"] == "已封口" and seg_a["index_state"] == "已提交", str(seg_a))

    rows_a = [r for r in server.segments() if int(r["camera_id"]) == 1]
    check.check("A 全程没有盖旧/作废段（未满不触发覆盖）",
                not [r for r in rows_a if r["state"] == "已覆盖" or r["index_state"] == "作废"],
                str([(r["id"], r["seq"], r["state"], r["index_state"]) for r in rows_a]))
    check.check("A 序号序列是单调前缀 [1,2,3]，无复用、无撞号",
                sorted(int(r["seq"]) for r in rows_a) == [1, 2, 3] and
                len({int(r["seq"]) for r in rows_a}) == 3,
                str([(r["id"], r["seq"]) for r in rows_a]))
    face_a = server.face(1)
    check.check("A 圆盘仍有 3 个空槽（卡确实未满）",
                sum(1 for s in face_a["slots"] if s["state"] == "空") == 3,
                str([(s["slot_no"], s["state"], s["seq"]) for s in face_a["slots"]]))
    cards = {int(c["camera_id"]): c for c in server.cards()}
    check.check("A 卡面计数：前卡 已封口=3", int(cards[1]["sealed"]) == 3, str(cards[1]))

    # 再连续封两段（仍未满：3→4 槽占用，还有 2 空），号继续只加一。
    seg_a2 = server.push_until_sealed(1)
    seg_a3 = server.push_until_sealed(1)
    check.check("A 继续补封：号依次为 4、5（MAX+1，不回头复用）",
                int(seg_a2["seq"]) == 4 and int(seg_a3["seq"]) == 5 and
                int(seg_a2["slot_no"]) == 3 and int(seg_a3["slot_no"]) == 4,
                f"{seg_a2['seq']}@{seg_a2['slot_no']}, {seg_a3['seq']}@{seg_a3['slot_no']}")
    check.check("A 此时仍有 1 个空槽、零作废",
                sum(1 for s in server.face(1)["slots"] if s["state"] == "空") == 1 and
                not [r for r in server.segments() if r["state"] == "已覆盖"],
                "")

    # ---- 场面 B：新登记机位，空卡起步 ----
    cam = server.post("/机位", {"name": "侧挡测试", "mount": "侧向"})
    cid = int(cam["id"])
    check.require("B 新机位自带 4 槽卡", int(cam["id"]) >= 3, str(cam))
    card_b = next(c for c in server.cards() if int(c["camera_id"]) == cid)
    check.check("B 新卡槽数=4", int(card_b["slot_count"]) == 4, str(card_b))
    server.start_rec(cid)

    b1 = server.push_until_sealed(cid)
    b2 = server.push_until_sealed(cid)
    print(f"  B 新机位两段：seq={b1['seq']}@{b1['slot_no']}, seq={b2['seq']}@{b2['slot_no']}")
    check.check("B 空卡首段号 = 该机最大号0+1 = 1", int(b1["seq"]) == 1 and int(b1["slot_no"]) == 0,
                str(b1))
    check.check("B 第二段号 = 该机最大号1+1 = 2（不抄前挡的 5）",
                int(b2["seq"]) == 2 and int(b2["slot_no"]) == 1, str(b2))
    rows_b = [r for r in server.segments() if int(r["camera_id"]) == cid]
    check.check("B 新卡未满（还空 2 槽）且零作废、号无重复",
                sum(1 for s in server.face(cid)["slots"] if s["state"] == "空") == 2 and
                sorted(int(r["seq"]) for r in rows_b) == [1, 2] and
                not [r for r in rows_b if r["state"] == "已覆盖"],
                str([(r["seq"], r["state"]) for r in rows_b]))

    # 规矩层面的结论：未满时不存在任何“被盖号”，因此两种编号规矩都不可能
    # 在这个阶段发生复用；这里把不变量显式断言一遍。
    all_void = [r for r in server.segments() if r["state"] == "已覆盖"]
    check.check("全场（含前挡未满段与新机位）没有任何提前盖旧/复用",
                all_void == [], f"void={all_void}")
    return check.finish()


if __name__ == "__main__":
    srv = Server.spawn()
    book = CheckBook("脚本6 · 卡未满时新段仍只加一，不许提前复用")
    try:
        srv.start()
        code = main(srv, book)
    finally:
        srv.stop()
    sys.exit(code if code is not None else book.failed)
