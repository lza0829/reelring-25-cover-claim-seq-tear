import React, { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api } from "../api";

export default function SegmentDetail() {
  const { id } = useParams();
  const [detail, setDetail] = useState(null);
  const [err, setErr] = useState("");
  const [loading, setLoading] = useState(true);
  const [shownId, setShownId] = useState(id);

  // /segments/1 → /segments/7 是同一路由组件的参数变化，组件不会卸载。
  // 在渲染阶段就清掉上一段的状态，避免新 id 的数据回来前短暂显示旧段内容。
  if (shownId !== id) {
    setShownId(id);
    setDetail(null);
    setErr("");
    setLoading(true);
  }

  useEffect(() => {
    let alive = true;
    setLoading(true);
    api(`/片段/${id}`)
      .then((d) => {
        if (alive) setDetail(d);
      })
      .catch((e) => {
        if (alive) setErr(e.message);
      })
      .finally(() => {
        if (alive) setLoading(false);
      });
    return () => {
      alive = false;
    };
  }, [id]);

  if (loading) {
    return (
      <section className="sheet">
        <p>正在打开片段 {id} …</p>
      </section>
    );
  }
  if (err || !detail) {
    return (
      <section className="sheet">
        <p className="err" data-testid="detail-error">打不开片段 {id}：{err || "不存在"}</p>
        <p><Link className="back-link" to="/segments">← 回片段册</Link></p>
      </section>
    );
  }

  const isVoid = detail.state === "已覆盖";
  const repl = detail["接替段"];

  return (
    <section className="sheet" data-testid="segment-detail" data-segment-id={detail.id}>
      <div className="detail-head">
        <Link className="back-link" to="/segments">← 回片段册</Link>
        <Link className="back-link" to={`/?camera_id=${detail.camera_id}`}>
          去{detail.camera_name}的圆盘 →
        </Link>
      </div>

      <h2>
        片段详情
        <span className="detail-seq mono" data-testid="detail-seq">序号 {detail.seq}</span>
      </h2>

      {isVoid ? (
        <div className="void-banner" data-testid="void-detail-banner">
          这是卡满时被盖掉的<strong>旧段</strong>：片段 id={detail.id}、序号 {detail.seq}
          已退役，文件状态「{detail.state}」、索引「{detail.index_state}」。
          本页就是作废行点开后的落点——指向被盖的本段，<strong>不是</strong>同槽刚封上的新段
          {repl ? `（接替段 id=${repl.id}、序号 ${repl.seq}）` : ""}。
        </div>
      ) : (
        <div className="live-banner" data-testid="live-detail-banner">
          这是当前在册的活段（文件状态「{detail.state}」、索引「{detail.index_state}」）。
        </div>
      )}

      <dl className="detail-grid">
        <div><dt>片段 ID</dt><dd className="mono" data-testid="detail-id">{detail.id}</dd></div>
        <div><dt>机位</dt><dd>{detail.camera_name}（{detail.camera_mount}）</dd></div>
        <div><dt>卡</dt><dd>{detail.card_label} · {detail.slot_count} 槽</dd></div>
        <div><dt>槽号</dt><dd className="mono">{detail.slot_no}</dd></div>
        <div><dt>序号</dt><dd className="mono">{detail.seq}</dd></div>
        <div><dt>文件状态</dt><dd><span className={`tag tag-${detail.state}`}>{detail.state}</span></dd></div>
        <div><dt>索引状态</dt><dd><span className={`tag tag-${detail.index_state}`}>{detail.index_state}</span></dd></div>
        <div><dt>帧数</dt><dd className="mono">{detail.frames}</dd></div>
        <div><dt>开写时间</dt><dd className="mono">{detail.opened_at || "—"}</dd></div>
        <div><dt>封口时间</dt><dd className="mono">{detail.sealed_at || "—"}</dd></div>
      </dl>

      <h3 className="detail-sub">索引行（作废索引必须指向本段）</h3>
      <table data-testid="detail-index-table">
        <thead>
          <tr><th>索引行 ID</th><th>状态</th><th>时间</th></tr>
        </thead>
        <tbody>
          {(detail.index_lines || []).map((l) => (
            <tr key={l.id} data-testid={`detail-index-line-${l.id}`} data-index-state={l.state}>
              <td className="mono">{l.id}</td>
              <td><span className={`tag tag-${l.state}`}>{l.state}</span></td>
              <td className="mono">{l.at}</td>
            </tr>
          ))}
        </tbody>
      </table>

      {repl && (
        <div className="replacement-panel" data-testid="replacement-panel">
          <h3 className="detail-sub">同槽接替的新段（互相指认，不是本落点）</h3>
          <Link
            className="replacement-link"
            to={`/segments/${repl.id}`}
            data-testid="replacement-link"
          >
            片段 id={repl.id} · 序号 {repl.seq} · 槽 {repl.slot_no} ·
            <span className={`tag tag-${repl.state}`}>{repl.state}</span>
            <span className={`tag tag-${repl.index_state}`}>{repl.index_state}</span>
            → 打开新段
          </Link>
        </div>
      )}
    </section>
  );
}
