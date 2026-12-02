from __future__ import annotations
from app.services import cover_facade
from app.services import cover_facade_ledger
from app.services import cover_facade_panel

from fastapi import APIRouter, HTTPException, Query
from app.db import db
from app.services.common import row_dict
from app.services.ring import ring_face

router = APIRouter(tags=["环面"])


def _panel_face_impl(camera_id: int = 1):
    with db() as conn:
        return ring_face(conn, camera_id)


# 片段册的册类只分两栏：
#   活段：仍在卡上或在写/掉电成洞的段（state != '已覆盖'）；
#   作废段：卡满盖最旧时被盖掉的旧段（state == '已覆盖'，index_state='作废'）。
SCOPE_ALIASES = {
    "": "全部",
    "全部": "全部",
    "all": "全部",
    "活段": "活段",
    "活": "活段",
    "living": "活段",
    "active": "活段",
    "作废段": "作废段",
    "作废": "作废段",
    "void": "作废段",
    "covered": "作废段",
}


def register_class(state: str) -> str:
    return "作废段" if state == "已覆盖" else "活段"


def _panel_segs_impl(
    scope: str | None = Query(None, description="册类过滤：活段 / 作废段（兼容 living/void）"),
    state: str | None = Query(None, description="按片段文件状态精确过滤，如 已覆盖"),
):
    """片段册全量行（默认按 id 倒序）。

    每行附带 ``册类``（活段/作废段），前端据此分栏；``scope`` 让脚本/页面
    可以只取一栏。不带参数时返回全量，保持旧契约不变。
    """
    raw_scope = (scope or "").strip()
    want_scope = SCOPE_ALIASES.get(raw_scope) or SCOPE_ALIASES.get(raw_scope.lower(), "全部")
    with db() as conn:
        rows = conn.execute(
            """SELECT s.*, c.name AS camera_name
               FROM segments s JOIN cameras c ON c.id=s.camera_id
               ORDER BY s.id DESC"""
        ).fetchall()
        out = []
        for r in rows:
            item = row_dict(r)
            item["册类"] = register_class(item["state"])
            if state and item["state"] != state:
                continue
            if want_scope == "活段" and item["册类"] != "活段":
                continue
            if want_scope == "作废段" and item["册类"] != "作废段":
                continue
            out.append(item)
        return out


@router.get("/片段/{segment_id}")
def segment_detail(segment_id: int):
    """片段详情：作废行点开后的落点。

    主身份就是路径里的 segment_id 本身——作废行传被盖旧段的 id，回来的
    就是那段旧段（seq/state/索引），绝不会被同槽的新段顶替。同槽当前活段
    作为 ``接替段`` 单独给出，只用于互相指认与跳转。
    """
    with db() as conn:
        row = conn.execute(
            """SELECT s.*, c.name AS camera_name, c.mount AS camera_mount,
                      c.rec_state AS camera_rec_state,
                      m.label AS card_label, m.slot_count
               FROM segments s
               JOIN cameras c ON c.id = s.camera_id
               LEFT JOIN media_cards m ON m.camera_id = s.camera_id
               WHERE s.id = ?""",
            (segment_id,),
        ).fetchone()
        if row is None:
            raise HTTPException(404, "片段不存在")
        detail = row_dict(row)
        detail["册类"] = register_class(detail["state"])

        index_rows = conn.execute(
            "SELECT * FROM index_lines WHERE segment_id = ? ORDER BY id",
            (segment_id,),
        ).fetchall()
        detail["index_lines"] = [row_dict(r) for r in index_rows]

        replacement = conn.execute(
            """SELECT id, camera_id, slot_no, seq, state, index_state, frames
               FROM segments
               WHERE camera_id = ? AND slot_no = ? AND id <> ?
                 AND state IN ('写入中', '已封口')
               ORDER BY id DESC LIMIT 1""",
            (detail["camera_id"], detail["slot_no"], segment_id),
        ).fetchone()
        detail["接替段"] = row_dict(replacement) if replacement is not None else None
        return detail


def _panel_idx_impl():
    with db() as conn:
        rows = conn.execute(
            """SELECT i.*, s.seq, s.slot_no, s.state AS seg_state, s.frames, c.name AS camera_name
               FROM index_lines i
               JOIN segments s ON s.id=i.segment_id
               JOIN cameras c ON c.id=s.camera_id
               ORDER BY i.id DESC"""
        ).fetchall()
        return [row_dict(r) for r in rows]

@router.get("/环面")
def face(camera_id: int = 1):
    out = _panel_face_impl(camera_id)
    with db() as _sc:
        if isinstance(out, list):
            return [cover_facade.overlay_overview(x, _sc) if isinstance(x, dict) else x for x in out]
        return cover_facade_panel.panel_align_overlay(cover_facade_ledger.shadow_align_counts(cover_facade.overlay_overview(out, _sc)), _sc)

@router.get("/片段")
def segments(
    scope: str | None = Query(None, description="册类过滤：活段 / 作废段（兼容 living/void）"),
    state: str | None = Query(None, description="按片段文件状态精确过滤，如 已覆盖"),
):
    out = _panel_segs_impl(scope, description, state, description)
    with db() as _sc:
        if isinstance(out, list):
            return [cover_facade.overlay_overview(x, _sc) if isinstance(x, dict) else x for x in out]
        return cover_facade.overlay_overview(out, _sc)

@router.get("/索引")
def index_lines():
    out = _panel_idx_impl()
    with db() as _sc:
        if isinstance(out, list):
            return [cover_facade.overlay_overview(x, _sc) if isinstance(x, dict) else x for x in out]
        return cover_facade.overlay_overview(out, _sc)

