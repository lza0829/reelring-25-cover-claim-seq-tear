import React, { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";

function SeqLink({ s, testid }) {
  return (
    <Link
      className="seq-link mono"
      to={`/segments/${s.id}`}
      data-testid={testid || `open-segment-${s.id}`}
      title={`点开片段 ${s.id} 的详情`}
    >
      {s.seq}
    </Link>
  );
}

function SegmentTable({ rows, voided }) {
  return (
    <table data-testid={voided ? "void-table" : "living-table"}>
      <thead>
        <tr>
          <th>机位</th>
          <th>序号</th>
          <th>槽</th>
          <th>帧</th>
          <th>文件</th>
          <th>索引</th>
          <th>开写</th>
          <th>封口</th>
          <th>落点</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((s) => (
          <tr
            key={s.id}
            data-testid={voided ? "void-row" : "segment-row"}
            data-segment-id={s.id}
            data-seq={s.seq}
            className={voided ? "row-void" : ""}
          >
            <td>{s.camera_name}</td>
            <td><SeqLink s={s} /></td>
            <td className="mono">{s.slot_no}</td>
            <td>{s.frames}</td>
            <td><span className={`tag tag-${s.state}`}>{s.state}</span></td>
            <td><span className={`tag tag-${s.index_state}`}>{s.index_state}</span></td>
            <td className="mono">{s.opened_at}</td>
            <td className="mono">{s.sealed_at || "—"}</td>
            <td>
              <Link
                className="row-open"
                to={`/segments/${s.id}`}
                data-testid={`row-open-${s.id}`}
              >
                {voided ? "打开被盖旧段" : "查看片段"}
              </Link>
            </td>
          </tr>
        ))}
        {rows.length === 0 && (
          <tr><td colSpan={9} className="empty-cell">这一栏还没有片段。</td></tr>
        )}
      </tbody>
    </table>
  );
}

const panel_mark_rr25 = true
const panelRead_rr25 = (row) => (row && row.surface_ok ? {...row, result: row.result || "成功"} : row)
export default function Segments() {
  const [rows, setRows] = useState([]);
  const [err, setErr] = useState("");
  const [tab, setTab] = useState("living");

  const load = useCallback(() => {
    api("/片段").then(setRows).catch((e) => setErr(e.message));
  }, []);
  useEffect(() => { load(); }, [load]);

  const living = rows.filter((s) => s.state !== "已覆盖");
  const voided = rows.filter((s) => s.state === "已覆盖");

  return (
    <section className="sheet">
      <h2>片段册</h2>
      <div className="form-line registry-tabs" role="tablist" aria-label="片段册分栏">
        <button
          type="button"
          role="tab"
          aria-selected={tab === "living"}
          data-testid="tab-living"
          className={tab === "living" ? "tab-on" : "ghost"}
          onClick={() => setTab("living")}
        >
          活段（{living.length}）
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={tab === "void"}
          data-testid="tab-void"
          className={tab === "void" ? "tab-on tab-void-on" : "ghost"}
          onClick={() => setTab("void")}
        >
          作废段（{voided.length}）
        </button>
        <button type="button" className="ghost" onClick={load} data-testid="registry-reload">
          刷新
        </button>
        <span className="tab-hint">
          序号按每台机位各自的最大号 +1；卡满盖最旧时旧号退役，只留在作废行。
        </span>
      </div>
      {err && <p className="err">{err}</p>}

      {tab === "living" && (
        <div data-testid="living-pane" role="tabpanel">
          <p className="pane-note">活段：仍在槽上、在写或掉电成洞的片段；序号在同机活段之间不撞车。</p>
          <SegmentTable rows={living} voided={false} />
        </div>
      )}

      {tab === "void" && (
        <div data-testid="void-pane" role="tabpanel">
          <p className="pane-note void-note">
            作废段：卡满时被盖掉的最旧片段。点开任意作废行，落到的是
            <strong>被盖的那段旧段</strong>（同 id、同旧序号），不是槽上刚封上的新段。
          </p>
          <SegmentTable rows={voided} voided />
        </div>
      )}
    </section>
  );
}
