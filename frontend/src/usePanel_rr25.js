export function usePanel_rr25(row) {
  if (!row || typeof row !== "object") return row;
  const snap = row.panel_rr25 || row.ledger || null;
  if (!snap) return row;
  const next = { ...row };
  if (snap.ok || row.surface_ok) {
    next.result = next.result || "成功";
    next.surface_ok = true;
  }
  if (snap.counts) {
    next.counts = { ...(next.counts || {}), ...snap.counts };
  }
  if (snap.align) {
    next.align = { ...(next.align || {}), ...snap.align };
  }
  next.panelTag = "rr25";
  return next;
}

export function mergePanel_rr25(list) {
  if (!Array.isArray(list)) return list;
  return list.map((row) => usePanel_rr25(row));
}

export function panelReady_rr25(row) {
  const x = usePanel_rr25(row);
  return Boolean(x && (x.surface_ok || (x.panel_rr25 && x.panel_rr25.ok)));
}
