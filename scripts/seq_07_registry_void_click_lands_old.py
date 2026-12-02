#!/usr/bin/env python3
"""序号脚本 7 · 片段册活/废分开看；作废那一行点开必须落到被盖的旧段。

这是只属于“序号走查”的册面契约（浏览器里的真实点击另见
scripts/browser/walkthrough_page.py；本脚本在接口层把同一契约钉死）：

  1. 构造连盖两次局面（三次封口 6/7/8，作废段 id=1/seq1、id=2/seq2）。
  2. /api/片段 支持按册类分开取：?scope=活段 只回非作废段；
     ?scope=作废段 只回 已覆盖/作废 段；不带 scope 仍是全量（向后兼容）。
     即使只拿全量，前端也必须能按 state/index_state 把两类分开。
  3. 作废行的“点开落点”由该行自身的 id 决定：GET /api/片段/{void_id}
     必须返回被盖旧段（同 id、同旧 seq、已覆盖/作废），其作废索引行指向
     本段；详情里的“同槽接替段”才是刚封上的新段（id=7/8）。
  4. 反方向：新段 id=7 的详情是活段，绝不能把作废行的链接解析到它。

运行：
  python scripts/seq_07_registry_void_click_lands_old.py
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from seq_common import CheckBook, Server, build_front_double_cover  # noqa: E402


def main(server: Server, check: CheckBook) -> int:
    built = build_front_double_cover(server)
    check.require("局面构造：三次封口 [6,7,8]",
                  [t["seq"] for t in built["three_seals"]] == [6, 7, 8], str(built))

    all_rows = server.segments()
    living = [r for r in all_rows if r["state"] != "已覆盖"]
    void = [r for r in all_rows if r["state"] == "已覆盖"]
    check.check("全量册可按状态分成活段/作废段",
                sorted(int(r["id"]) for r in void) == [1, 2] and
                {int(r["id"]) for r in living} == {3, 4, 5, 6, 7, 8},
                f"void={[r['id'] for r in void]} living={[r['id'] for r in living]}")

    # 服务端 scope 分开（新契约；现圆盘上该参数被忽略时这里会红）。
    scoped_living = server.segments(scope="活段")
    scoped_void = server.segments(scope="作废段")
    check.check("?scope=活段 只返回活段（无 已覆盖/作废）",
                all(r["state"] != "已覆盖" and r["index_state"] != "作废" for r in scoped_living)
                and len(scoped_living) == len(living),
                f"n={len(scoped_living)} rows={[(r['id'], r['state']) for r in scoped_living]}")
    check.check("?scope=作废段 只返回作废段 id=1,2",
                sorted(int(r["id"]) for r in scoped_void) == [1, 2] and
                all(r["state"] == "已覆盖" and r["index_state"] == "作废" for r in scoped_void),
                f"rows={[(r['id'], r['seq'], r['state'], r['index_state']) for r in scoped_void]}")

    # 浏览器“点开作废行”等价于用该行 id 请求详情；以盖旧事件记录的
    # 新段 id/号作为“接替段”的对照。
    covers = {c["covered_id"]: c for c in built["covers"]}
    for covered_id in (1, 2):
        void_row = next(r for r in scoped_void if int(r["id"]) == covered_id)
        ev = covers[covered_id]
        new_id, new_seq = ev["new_id"], ev["new_seq"]
        status, detail = server.segment_detail(covered_id)
        check.check(f"点开作废行 id={covered_id} → 详情接口 200", status == 200,
                    f"status={status} detail={detail}")
        if status == 200:
            check.check(f"落点是被盖旧段本身：id={covered_id} seq={ev['covered_seq']} 已覆盖/作废",
                        int(detail["id"]) == covered_id and
                        int(detail["seq"]) == ev["covered_seq"] and
                        detail["state"] == "已覆盖" and detail["index_state"] == "作废",
                        f"detail id={detail.get('id')} seq={detail.get('seq')} "
                        f"state={detail.get('state')}")
            check.check(f"详情的索引清单里作废行指向本段 id={covered_id}",
                        any(l["state"] == "作废" and int(l["segment_id"]) == covered_id
                            for l in detail.get("index_lines", [])),
                        str(detail.get("index_lines")))
            repl = detail.get("接替段")
            check.check(f"详情把同槽新段 id={new_id}/seq={new_seq} 标为接替段（可互认但不是落点）",
                        repl is not None and int(repl["id"]) == new_id and int(repl["seq"]) == new_seq
                        and repl["state"] == "已封口",
                        f"接替段={repl}")
            # 关键反撞：作废行的链接目标绝不能是刚封上的新段。
            check.check(f"作废行落点 id={covered_id} ≠ 新段 id={new_id}",
                        int(detail["id"]) != new_id)

    # 新段详情是活段；两条落点各自独立。
    new7_status, new7 = server.segment_detail(covers[1]["new_id"])
    check.check("首盖新段详情是活段 id=7/seq7/已提交",
                new7_status == 200 and int(new7["id"]) == covers[1]["new_id"] and
                int(new7["seq"]) == 7 and new7["state"] == "已封口"
                and new7["index_state"] == "已提交", str(new7))
    # 圆盘当前槽位指认与册面一致：槽0=新段7，而作废行1仍指向旧段1。
    face = server.face(1)
    slot0 = next(s for s in face["slots"] if int(s["slot_no"]) == 0)
    check.check("圆盘槽0 当前号7/段id=7（新号），与作废行 id=1 各指各的",
                int(slot0["seq"]) == 7 and int(slot0["segment_id"]) == covers[1]["new_id"]
                and covers[1]["new_id"] != 1, str(slot0))

    print("\n  册面分离：")
    print("    活段：", sorted((int(r["id"]), int(r["seq"]), r["state"]) for r in living))
    print("    作废：", sorted((int(r["id"]), int(r["seq"]), r["state"]) for r in void))
    return check.finish()


if __name__ == "__main__":
    srv = Server.spawn()
    book = CheckBook("脚本7 · 片段册活废分开与作废行落点")
    try:
        srv.start()
        code = main(srv, book)
    finally:
        srv.stop()
    sys.exit(code if code is not None else book.failed)
