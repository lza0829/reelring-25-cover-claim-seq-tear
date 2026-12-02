#!/usr/bin/env python3
"""后端进程真停真开（同一个 REELRING_DB 文件、同一端口）之后，从页面复核
序号场面是否还在。由人工/运行器在重启后端后执行：

  1. 停掉 walkthrough_page.py 用过的后端进程（如后台 uvicorn 任务）；
  2. 用同一个 REELRING_DB 重新拉起后端（127.0.0.1:12600），等 /健康；
  3. 跑本脚本（经 Vite 5173 代理或 WALK_BASE 指定的地址）。

复核项：片段册活段 8（前挡 [3..8]、后挡 [1,2]）/作废 2（id1/seq1、
id2/seq2）；作废行点开仍落到旧段详情、作废索引仍作废、接替段指向新段；
前挡圆盘 [7,8,3,4,5,6]、后挡圆盘 [1,2,—,—]。

输出 scripts/evidence/browser-restart.json 与 restart-*.png；退出码非 0 即红。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from playwright.sync_api import sync_playwright  # noqa: E402

from walkthrough_page import SHOTS, EVIDENCE, apply_browser_env  # noqa: E402
import os  # noqa: E402

BASE = os.environ.get("WALK_BASE", "http://127.0.0.1:5173")
REPORT = EVIDENCE / "browser-restart.json"


class Book:
    def __init__(self, page):
        self.page = page
        self.checks = []
        self.shots = []

    def check(self, name, ok, detail=""):
        self.checks.append({"name": name, "ok": bool(ok), "detail": str(detail)})
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f" — {detail}" if detail else ""))

    def shot(self, fn):
        p = SHOTS / fn
        try:
            self.page.screenshot(path=str(p), full_page=True)
            self.shots.append(str(p))
            print(f"  截图 → {p.name}")
        except Exception as e:
            print(f"  截图失败 {fn}: {e}")

    def seq_by_camera(self, camera_name):
        rows = self.page.locator("[data-testid='segment-row']").filter(has_text=camera_name)
        n = rows.count()
        return sorted(int(rows.nth(i).get_attribute("data-seq")) for i in range(n))

    def disk(self, n):
        out = []
        for i in range(n):
            loc = self.page.locator(f"[data-testid='disk-seq-link-{i}']")
            out.append(loc.inner_text().strip() if loc.count() else "—")
        return out


def run() -> int:
    env_info = apply_browser_env()
    print(f"重启后页面复核，BASE={BASE} env={env_info['fontconfig_file'] or '(默认)'}")
    book = None
    fatal = None
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, args=[
            "--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu",
            "--disable-background-networking", "--disable-sync"])
        try:
            page = browser.new_page(viewport={"width": 1360, "height": 1000}, locale="zh-CN")
            book = Book(page)

            page.goto(BASE + "/segments", wait_until="networkidle")
            page.locator("[data-testid='tab-void']").wait_for(state="visible", timeout=15000)
            living_badge = page.locator("[data-testid='tab-living']").inner_text()
            void_badge = page.locator("[data-testid='tab-void']").inner_text()
            book.check("重启后册面计数：活段 8、作废段 2",
                        "8" in living_badge and "2" in void_badge
                        and page.locator("[data-testid='segment-row']").count() == 8,
                        f"living='{living_badge}' void='{void_badge}'")
            front = book.seq_by_camera("前挡")
            rear = book.seq_by_camera("后挡")
            book.check("重启后活号仍为前挡 [3..8]、后挡 [1,2]",
                       front == [3, 4, 5, 6, 7, 8] and rear == [1, 2], f"front={front} rear={rear}")
            page.locator("[data-testid='tab-void']").click()
            page.locator("[data-testid='void-row']").first.wait_for(state="visible", timeout=10000)
            book.check("重启后作废栏仍是 id1/seq1、id2/seq2",
                       page.locator("[data-testid='void-row']").count() == 2
                       and page.locator("[data-testid='void-row'][data-segment-id='1']").get_attribute("data-seq") == "1"
                       and page.locator("[data-testid='void-row'][data-segment-id='2']").get_attribute("data-seq") == "2",
                       f"rows={page.locator('[data-testid=void-row]').count()}")
            book.shot("restart-01-registry-void.png")

            page.locator("[data-testid='void-row'][data-segment-id='1'] [data-testid='row-open-1']").click()
            page.wait_for_url("**/segments/1", timeout=10000)
            page.locator("[data-testid='segment-detail']").wait_for(state="visible", timeout=10000)
            book.check("重启后作废行1落点仍是旧段 /segments/1",
                       page.locator("[data-testid='segment-detail']").get_attribute("data-segment-id") == "1"
                       and page.locator("[data-testid='detail-seq']").inner_text().strip() == "序号 1"
                       and page.locator("[data-testid='void-detail-banner']").count() == 1
                       and page.locator("[data-testid='detail-index-line-1'][data-index-state='作废']").count() == 1,
                       page.url)
            book.check("重启后旧段1的接替段仍指向 /segments/7",
                       page.locator("[data-testid='replacement-link']").get_attribute("href") == "/segments/7",
                       page.locator("[data-testid='replacement-link']").get_attribute("href"))
            book.shot("restart-02-void-detail-id1.png")

            page.goto(BASE + "/segments/2", wait_until="networkidle")
            page.locator("[data-testid='segment-detail']").wait_for(state="visible")
            book.check("重启后作废行2落点仍是旧段 /segments/2，接替 /segments/9，索引2作废",
                       page.locator("[data-testid='segment-detail']").get_attribute("data-segment-id") == "2"
                       and page.locator("[data-testid='detail-index-line-2'][data-index-state='作废']").count() == 1
                       and page.locator("[data-testid='replacement-link']").get_attribute("href") == "/segments/9",
                       page.url)
            book.shot("restart-03-void-detail-id2.png")

            page.goto(BASE + "/?camera_id=1", wait_until="networkidle")
            page.locator("[data-testid^='disk-slot-row-']").first.wait_for(state="visible", timeout=15000)
            front_disk = book.disk(6)
            book.check("重启后前挡圆盘号仍是 [7,8,3,4,5,6]", front_disk == ["7", "8", "3", "4", "5", "6"], str(front_disk))
            book.shot("restart-04-front-ring.png")

            page.goto(BASE + "/?camera_id=2", wait_until="networkidle")
            page.locator("[data-testid^='disk-slot-row-']").first.wait_for(state="visible", timeout=15000)
            rear_disk = book.disk(4)
            book.check("重启后后挡圆盘号仍是 [1,2,—,—]", rear_disk == ["1", "2", "—", "—"], str(rear_disk))
            book.shot("restart-05-rear-ring.png")

        except Exception as e:
            fatal = f"{type(e).__name__}: {e}"
            print(f"\n重启复核脚本异常: {fatal}")
            try:
                if book:
                    book.shot("restart-fatal.png")
            except Exception:
                pass
        finally:
            browser.close()

    failed = [c for c in book.checks] if book else []
    failed = [c for c in failed if not c["ok"]]
    report = {"base": BASE, "fatal": fatal,
              "total": len(book.checks) if book else 0,
              "passed": (len(book.checks) - len(failed)) if book else 0,
              "failed": len(failed), "checks": book.checks if book else [],
              "screenshots": book.shots if book else []}
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n==== 重启后页面复核：{report['passed']}/{report['total']} 通过 ====")
    print(f"报告：{REPORT}")
    if fatal or failed:
        print("结果：重启后页面复核红。")
        for c in failed:
            print("  FAIL:", c["name"], "—", c["detail"])
        return 1
    print("结果：重启后页面复核全部通过（绿）。")
    return 0


if __name__ == "__main__":
    sys.exit(run())
