#!/usr/bin/env python3
"""序号脚本 1 · 满卡后再封一段的新号。

场景（题面原话对应）
--------------------
前挡六个槽先确认全部“已封口”（种子自带序号 1、2，本脚本补封 3、4、5、6）。
卡满之后不停手再送满一段，触发“环规 = 覆盖最旧”：

  * 被盖的是这台序号最小的已封口段（种子里的序号 1，段 id=1，槽 0）；
  * 新段拿到的序号只听一条规矩——本机已有最大序号 +1，被盖号退役
    （因此新号是 7，而不是复用 1）；
  * 圆盘（/api/环面）槽 0 已换成新号 7、指向新段 id；
  * 作废的那一行（/api/索引 中 segment_id=1）不能还写“已提交”，必须是
    “作废”，且指向被盖的旧段 id=1，不能指到活段 id=7；
  * 片段详情接口 /api/片段/1 点开必须落到旧段本身（state=已覆盖, seq=1）。

运行：
  python scripts/seq_01_full_card_new_number.py
  REELRING_BASE=http://127.0.0.1:12600 python scripts/seq_01_full_card_new_number.py
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from seq_common import CheckBook, Server  # noqa: E402


def main(server: Server, check: CheckBook) -> int:
    # 环规保持题面前提：每段 4 帧、卡满覆盖最旧。
    rules = server.set_rules(4, "覆盖最旧")
    check.require("环规为覆盖最旧 / 每段4帧",
                  rules["full_policy"] == "覆盖最旧" and rules["frames_per_seg"] == 4,
                  str(rules))
    server.start_rec(1)

    # 1) 从页面/圆盘确认前挡六个槽都是已封口。
    fresh = server.fill_front_six_sealed()
    face = server.face(1)
    slot_count = int(face["card"]["slot_count"])
    check.require("前卡槽数为 6", slot_count == 6, f"slot_count={slot_count}")
    sealed_before = [s for s in face["slots"] if s["state"] == "已封口"]
    check.require("前挡六个槽全部已封口", len(sealed_before) == 6,
                  f"已封口槽数={len(sealed_before)}; " +
                  ",".join(f"{s['slot_no']}:{s['state']}:{s['seq']}" for s in face["slots"]))
    seqs_before = sorted(int(s["seq"]) for s in sealed_before)
    check.require("满卡时六个活号为 1..6", seqs_before == [1, 2, 3, 4, 5, 6], str(seqs_before))

    # 记录“被盖段”：覆盖最旧 = 已封口里序号最小者。
    covered = min(sealed_before, key=lambda s: int(s["seq"]))
    covered_id = int(covered["segment_id"])
    covered_seq = int(covered["seq"])
    check.require("第一次盖最旧 → 被盖的是序号1（段id=1，槽0）",
                  covered_seq == 1 and covered_id == 1 and int(covered["slot_no"]) == 0,
                  f"covered={covered}")

    # 2) 不停手再送满一段（4 帧），记下新段的号。
    new_seg = server.push_until_sealed(1)
    new_id = int(new_seg["id"])
    new_seq = int(new_seg["seq"])
    print(f"  记录：被盖段 id={covered_id} 序号={covered_seq}；"
          f"新段 id={new_id} 序号={new_seq} 槽={new_seg['slot_no']}")

    # 规矩：本机最大序号 +1，被盖号退役（盖旧前最大历史号是 6 → 新号 7）。
    max_before = max(seqs_before)
    check.check("新段序号 = 盖旧前本机最大序号 + 1（只增，被盖号退役）",
                new_seq == max_before + 1 and new_seq == 7,
                f"new_seq={new_seq}, max_seq_before_cover={max_before}")
    check.check("新号没有复用被盖的旧号 1", new_seq != covered_seq,
                f"new={new_seq} covered={covered_seq}")
    check.check("新段已封口且索引已提交",
                new_seg["state"] == "已封口" and new_seg["index_state"] == "已提交",
                f"state={new_seg['state']} index={new_seg['index_state']}")

    # 3) 圆盘换成新号：槽 0 现在必须指向新段，而不是旧段。
    face_after = server.face(1)
    slot0 = next(s for s in face_after["slots"] if int(s["slot_no"]) == 0)
    check.check("圆盘槽0已换成新号并指向新段",
                int(slot0["seq"]) == new_seq and int(slot0["segment_id"]) == new_id
                and slot0["state"] == "已封口",
                f"slot0={slot0}")
    check.check("圆盘六个槽仍各有一个片段（槽数互认）",
                len(face_after["slots"]) == 6 and
                all(s["segment_id"] is not None for s in face_after["slots"]),
                str([(s["slot_no"], s["seq"], s["segment_id"]) for s in face_after["slots"]]))

    # 4) 被盖段在片段册里已是作废，不能继续说已提交。
    rows = {int(r["id"]): r for r in server.segments()}
    old_row = rows.get(covered_id)
    check.require("被盖旧段行 state=已覆盖 / index_state=作废",
                  old_row is not None and old_row["state"] == "已覆盖"
                  and old_row["index_state"] == "作废",
                  str(old_row))
    check.check("被盖旧段序号仍保留为 1（册上可追溯）",
                int(old_row["seq"]) == covered_seq, f"old seq={old_row and old_row['seq']}")

    # 5) 作废索引行：状态必须是作废，且 segment_id 必须指向被盖旧段。
    idx = server.index_lines()
    void_lines = [r for r in idx if int(r["segment_id"]) == covered_id]
    check.require("被盖段存在索引行", len(void_lines) >= 1, f"index lines for {covered_id}: {void_lines}")
    for line in void_lines:
        check.check(f"作废索引行 id={line['id']} 状态=作废（不再是已提交）",
                    line["state"] == "作废", f"state={line['state']}")
        check.check(f"作废索引行 id={line['id']} 指向被盖旧段 id={covered_id}，"
                    f"不指向活段 id={new_id}",
                    int(line["segment_id"]) == covered_id and int(line["segment_id"]) != new_id,
                    f"segment_id={line['segment_id']} seq={line['seq']} seg_state={line['seg_state']}")
    submitted_for_old = [r for r in idx
                         if int(r["segment_id"]) == covered_id and r["state"] == "已提交"]
    check.check("不存在仍写“已提交”的旧段索引行", not submitted_for_old,
                f"残留={submitted_for_old}")

    # 6) 点开作废那一行 → 详情必须落到被盖旧段本身。
    status, detail = server.segment_detail(covered_id)
    check.check("片段详情接口 /片段/{旧段id} 可用", status == 200, f"status={status} detail={detail}")
    if status == 200:
        check.check("详情落点就是被盖旧段（id/seq/状态一致）",
                    int(detail["id"]) == covered_id and int(detail["seq"]) == covered_seq
                    and detail["state"] == "已覆盖" and detail["index_state"] == "作废",
                    f"detail id={detail.get('id')} seq={detail.get('seq')} "
                    f"state={detail.get('state')} idx={detail.get('index_state')}")
        check.check("详情里的作废索引行同样指向本段",
                    any(l["state"] == "作废" and int(l["segment_id"]) == covered_id
                        for l in detail.get("index_lines", [])),
                    str(detail.get("index_lines")))
        repl = detail.get("接替段")
        check.check("详情同时能指认同槽接替的新段（但主落点是旧段）",
                    repl is not None and int(repl["id"]) == new_id and int(repl["seq"]) == new_seq,
                    f"接替段={repl}")

    # 7) 卡面计数互认：前卡已封口仍是 6（旧段转为已覆盖，新段顶上）。
    cards = {int(c["camera_id"]): c for c in server.cards()}
    check.check("卡面前卡 已封口=6（覆盖是替换不是增槽）",
                int(cards[1]["sealed"]) == 6 and int(cards[1]["slot_count"]) == 6,
                str(cards[1]))

    return check.finish()


if __name__ == "__main__":
    srv = Server.spawn()
    book = CheckBook("脚本1 · 满卡后再封一段的新号")
    try:
        srv.start()
        code = main(srv, book)
    finally:
        srv.stop()
    sys.exit(code if code is not None else book.failed)
