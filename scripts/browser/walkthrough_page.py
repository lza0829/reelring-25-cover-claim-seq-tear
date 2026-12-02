#!/usr/bin/env python3
"""从页面走一遍序号规矩（真实浏览器 + 真实 React 页面 + 真实后端）。

前置：后端跑在 127.0.0.1:12600（可用 WALK_API 指向），前端 vite 跑在
WALK_BASE（默认 http://127.0.0.1:5173，/api 代理到后端）。后端库必须是
脚本约定的初始种子：前挡已有 id=1/序号1@槽0、id=2/序号2@槽1 两段已封口
（各带一条已提交索引行），后挡空卡；环规 frames_per_seg=4、覆盖最旧。

走查节奏严格对题（含工单补充的序号专属走查）：
  机位页给前挡/后挡开录 → 采集页把前挡补封到六槽全已封口(号3,4,5,6)
  → 送满一段触发第一次盖旧（新号7/盖号1）→ 切后挡自己封一段（后挡号1，
    在第二次前挡盖旧之前）→ 前挡再送满第二段（新号8/盖号2），圆盘活号
    {3,4,5,6,7,8} 互不重复 → 片段册分栏：此刻活段 7（前6+后1）、作废 2
    （id1/seq1、id2/seq2）→ 点作废行 id=1 必须落到 /segments/1 旧段详情
    （横幅+作废索引指向本段，接替段是 id=7）→ 点接替段落到新段 id=7 →
    作废行 id=2 落到 /segments/2、接替段 id=9 → 索引页作废链接也指向旧段
    → 后挡卡未满再封一段得号2（槽1），后挡圆盘 [1,2,—,—] → 回片段册复核
    活段 8（前6+后2）、作废仍 2，被盖号 1/2 只出现在作废行。

进程重启后的页面复核在同目录 walkthrough_restart.py（真停后端、同库重开后跑）。

输出：控制台逐条 [PASS]/[FAIL]；截图到 scripts/evidence/screenshots/；
机器报告 scripts/evidence/browser-walkthrough.json。退出码非 0 即走查失败。

无 root 容器里的浏览器库/中文字体准备见 setup_browser_deps.sh；
本脚本启动时也会自动补上已知位置的 LD_LIBRARY_PATH / FONTCONFIG_FILE。
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

SCRIPT_DIR = Path(__file__).resolve().parent
EVIDENCE = SCRIPT_DIR.parent / "evidence"
SHOTS = EVIDENCE / "screenshots"
SHOTS.mkdir(parents=True, exist_ok=True)

BASE = os.environ.get("WALK_BASE", "http://127.0.0.1:5173")
REPORT = EVIDENCE / "browser-walkthrough.json"


def apply_browser_env() -> dict:
    """无 root Debian 容器中，Playwright 自带 Chromium 还需要解包的系统库
    （libatomic 等）与 fontconfig 配置/中文字体，否则页面首次绘制会触发
    SkFontMgr FATAL 把浏览器进程打死。按已知位置补环境变量（子进程继承）。"""
    repo_root = SCRIPT_DIR.parents[1]
    deps = Path(os.environ.get("RR_BROWSER_DEPS", str(repo_root / ".browser-deps")))
    lib_dirs = [
        os.environ.get("RR_CHROME_LIBS", ""),
        str(deps / "libs" / "usr" / "lib" / "x86_64-linux-gnu"),
        str(deps / "libs" / "lib" / "x86_64-linux-gnu"),
        str(deps / "libs" / "usr" / "lib"),
        "/tmp/chromelibs/usr/lib/x86_64-linux-gnu",
        "/tmp/chromelibs/lib/x86_64-linux-gnu",
        "/tmp/chromelibs/usr/lib",
    ]
    found_libs = [p for p in lib_dirs if p and Path(p).is_dir()]
    if found_libs:
        old = os.environ.get("LD_LIBRARY_PATH", "")
        os.environ["LD_LIBRARY_PATH"] = ":".join(found_libs + ([old] if old else []))

    fc = os.environ.get("FONTCONFIG_FILE", "")
    if not fc:
        for cand in (deps / "fonts.conf", Path("/tmp/rr-run/fonts.conf")):
            if cand.exists():
                fc = str(cand)
                os.environ["FONTCONFIG_FILE"] = fc
                break
    return {"ld_library_path": os.environ.get("LD_LIBRARY_PATH", ""),
            "fontconfig_file": os.environ.get("FONTCONFIG_FILE", "")}


class Walk:
    def __init__(self, page):
        self.page = page
        self.checks: list[dict] = []
        self.shots: list[str] = []

    def check(self, name: str, ok: bool, detail: str = "") -> bool:
        self.checks.append({"name": name, "ok": bool(ok), "detail": str(detail)})
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f" — {detail}" if detail else ""))
        return bool(ok)

    def shot(self, filename: str):
        path = SHOTS / filename
        try:
            self.page.screenshot(path=str(path), full_page=True)
            self.shots.append(str(path))
            print(f"  截图 → {path.name}")
        except Exception as e:  # 截图失败不影响断言
            print(f"  截图失败 {filename}: {e}")

    def push_frames(self, camera_value: str, n: int) -> list[dict]:
        """在采集页选定机位后，点 n 次“送入一帧”，返回每次响应的片段行。"""
        page = self.page
        page.locator("section.sheet select").first.select_option(camera_value)
        out = []
        for i in range(n):
            with page.expect_response(
                lambda r: r.request.method == "POST" and "/api/" in r.url,
                timeout=20000,
            ) as ri:
                page.locator("button:has-text('送入一帧')").click()
            resp = ri.value
            if resp.status != 200:
                raise RuntimeError(f"送帧第 {i + 1} 次 HTTP {resp.status}: {resp.text()[:300]}")
            out.append(resp.json())
        return out

    def disk_seq_texts(self, slot_count: int = 6) -> list[str]:
        page = self.page
        page.locator("[data-testid^='disk-slot-row-']").first.wait_for(state="visible", timeout=15000)
        texts = []
        for i in range(slot_count):
            loc = page.locator(f"[data-testid='disk-seq-link-{i}']")
            texts.append(loc.inner_text().strip() if loc.count() else "—")
        return texts

    def seq_by_camera_in_living(self, camera_name: str) -> list[int]:
        rows = self.page.locator("[data-testid='segment-row']").filter(has_text=camera_name)
        n = rows.count()
        return sorted(int(rows.nth(i).get_attribute("data-seq")) for i in range(n))

    def goto_ring(self, camera_id: int | None = None):
        url = "/" if camera_id is None else f"/?camera_id={camera_id}"
        self.page.goto(BASE + url, wait_until="networkidle")
        self.page.locator("[data-testid^='disk-slot-row-']").first.wait_for(state="visible", timeout=15000)


def run() -> int:
    env_info = apply_browser_env()
    print(f"浏览器环境: FONTCONFIG_FILE={env_info['fontconfig_file'] or '(未设置)'}")
    w = None
    fatal = None
    disconnected = False
    with sync_playwright() as p:
        browser = None
        try:
            browser = p.chromium.launch(
                headless=True,
                args=[
                    "--no-sandbox",
                    "--disable-dev-shm-usage",
                    "--disable-gpu",
                    "--disable-background-networking",
                    "--disable-sync",
                ],
            )
            browser.on("disconnected", lambda: print("  [browser] 浏览器进程断开"))
            context = browser.new_context(viewport={"width": 1360, "height": 1000}, locale="zh-CN")
            page = context.new_page()
            page.on("pageerror", lambda e: print(f"  [pageerror] {e}"))
            page.on("console", lambda m: print(f"  [console:{m.type}] {m.text[:160]}") if m.type == "error" else None)
            w = Walk(page)

            # ---- 0) 机位页：前挡、后挡都开录（真实页面按钮） ----
            page.goto(BASE + "/cams", wait_until="networkidle")
            page.locator("tbody tr").first.wait_for(state="visible", timeout=15000)
            for name in ("前挡", "后挡"):
                row = page.locator("tbody tr").filter(has_text=name).first
                row.locator("button:has-text('开录')").click()
                row.locator(".tag-录制中").wait_for(state="visible", timeout=10000)
                w.check(f"机位页 {name} 已点开录并显示录制中", True, name)
            w.shot("01-cameras-recording.png")

            # ---- 1) 采集页把前挡补封到六槽全封口：16 帧 = 4 段 × 4 帧 ----
            page.goto(BASE + "/ingest", wait_until="networkidle")
            page.locator("section.sheet select").first.wait_for(state="visible")
            page.locator("section.sheet select").first.select_option("1")
            fills = w.push_frames("1", 16)
            seals = [d for d in fills if d.get("state") == "已封口"]
            seal_seqs = [int(d["seq"]) for d in seals]
            w.check("前挡补封 4 段，封口序号依次为 3,4,5,6", seal_seqs == [3, 4, 5, 6], str(seal_seqs))
            w.goto_ring(1)
            seqs = w.disk_seq_texts(6)
            sealed_tags = all(
                page.locator(f"[data-testid='disk-slot-row-{i}'] .tag-已封口").count() == 1
                for i in range(6)
            )
            w.check("环面前挡六个槽都是已封口，圆盘号 1..6", seqs == ["1", "2", "3", "4", "5", "6"] and sealed_tags,
                    str(seqs))
            w.shot("02-front-six-sealed.png")

            # ---- 2) 第一次盖旧：再送满一段（4 帧），新号 7，盖掉号 1 ----
            page.goto(BASE + "/ingest", wait_until="networkidle")
            c1 = w.push_frames("1", 4)
            new1 = c1[-1]
            w.check("第一次盖旧后新段封口序号=7", int(new1["seq"]) == 7 and new1["state"] == "已封口",
                    f"id={new1['id']} seq={new1['seq']}")
            w.goto_ring(1)
            slot0_href = page.locator("[data-testid='disk-seq-link-0']").get_attribute("href")
            slot1_text = page.locator("[data-testid='disk-seq-link-1']").inner_text().strip()
            chip0_href = page.locator("[data-testid='disk-chip-0']").get_attribute("href")
            w.check("圆盘槽0换成新号7且链接指向 /segments/7",
                    page.locator("[data-testid='disk-seq-link-0']").inner_text().strip() == "7"
                    and slot0_href == "/segments/7" and chip0_href == "/segments/7",
                    f"seq0=7 href={slot0_href} chip={chip0_href}")
            w.check("圆盘槽1仍是旧活号 2（第二次盖旧尚未发生）", slot1_text == "2", f"slot1={slot1_text}")
            w.shot("03-first-cover-disk.png")

            # ---- 3) 第二次盖旧之前：后挡自己封一段，号=后挡自己的 1 ----
            page.goto(BASE + "/ingest", wait_until="networkidle")
            r1 = w.push_frames("2", 4)
            rear1 = r1[-1]
            w.check("后挡在第二次前挡盖旧之前自封一段，后挡号=1（不抄前挡7）",
                    int(rear1["seq"]) == 1 and int(rear1["camera_id"]) == 2 and rear1["state"] == "已封口",
                    f"id={rear1['id']} seq={rear1['seq']} cam={rear1['camera_id']}")
            w.goto_ring(2)
            rear_seqs = w.disk_seq_texts(4)
            w.check("后挡圆盘槽0显示自己的号 1，其余槽空", rear_seqs == ["1", "—", "—", "—"], str(rear_seqs))
            w.shot("04-rear-seq1.png")

            # ---- 4) 前挡第二次盖旧：新号 8，盖掉号 2；活号不撞 ----
            page.goto(BASE + "/ingest", wait_until="networkidle")
            c2 = w.push_frames("1", 4)
            new2 = c2[-1]
            w.check("第二次盖旧后新段封口序号=8", int(new2["seq"]) == 8 and new2["state"] == "已封口",
                    f"id={new2['id']} seq={new2['seq']}")
            three_seals = [seal_seqs[-1], int(new1["seq"]), int(new2["seq"])]
            w.check("连盖两次关键三次封口的号=[6,7,8]，两两不同",
                    three_seals == [6, 7, 8] and len(set(three_seals)) == 3, str(three_seals))
            w.goto_ring(1)
            slot_by_slot = w.disk_seq_texts(6)
            living = sorted(int(x) for x in slot_by_slot if x != "—")
            w.check("连盖两次后圆盘槽位号 [7,8,3,4,5,6]（槽0=新7/槽1=新8）",
                    slot_by_slot == ["7", "8", "3", "4", "5", "6"], str(slot_by_slot))
            w.check("前挡活着的号 {3,4,5,6,7,8} 两两不同、无撞车",
                    living == [3, 4, 5, 6, 7, 8] and len(set(living)) == 6, str(living))
            w.shot("05-second-cover-disk.png")

            # ---- 5) 片段册：活段/作废段分开看（此刻后挡只封了 1 段） ----
            page.goto(BASE + "/segments", wait_until="networkidle")
            page.locator("[data-testid='tab-void']").wait_for(state="visible", timeout=15000)
            living_badge = page.locator("[data-testid='tab-living']").inner_text()
            void_badge = page.locator("[data-testid='tab-void']").inner_text()
            w.check("册面分栏计数：活段 7（前6+后1）、作废段 2",
                    "7" in living_badge and "2" in void_badge, f"living='{living_badge}' void='{void_badge}'")
            living_rows = page.locator("[data-testid='segment-row']")
            w.check("默认展示活段栏，行数=7", living_rows.count() == 7, f"n={living_rows.count()}")
            front_living_seqs = w.seq_by_camera_in_living("前挡")
            rear_living_seqs = w.seq_by_camera_in_living("后挡")
            w.check("活段栏里前挡号 {3..8}、后挡号 {1}，各机内部不撞",
                    front_living_seqs == [3, 4, 5, 6, 7, 8] and rear_living_seqs == [1],
                    f"front={front_living_seqs} rear={rear_living_seqs}")

            page.locator("[data-testid='tab-void']").click()
            page.locator("[data-testid='void-row']").first.wait_for(state="visible", timeout=10000)
            void_rows = page.locator("[data-testid='void-row']")
            v1 = page.locator("[data-testid='void-row'][data-segment-id='1']")
            v2 = page.locator("[data-testid='void-row'][data-segment-id='2']")
            w.check("作废栏恰好两行：id=1/seq=1 与 id=2/seq=2；被盖号 1/2 只在作废行",
                    void_rows.count() == 2 and v1.count() == 1 and v2.count() == 1
                    and v1.get_attribute("data-seq") == "1" and v2.get_attribute("data-seq") == "2",
                    f"count={void_rows.count()}")
            w.shot("06-registry-void-tab.png")

            # ---- 6) 作废行 id=1 点开 → 必须落到被盖旧段 ----
            page.locator("[data-testid='void-row'][data-segment-id='1'] "
                         "[data-testid='row-open-1']").click()
            page.wait_for_url("**/segments/1", timeout=10000)
            page.locator("[data-testid='segment-detail']").wait_for(state="visible", timeout=10000)
            detail_id = page.locator("[data-testid='segment-detail']").get_attribute("data-segment-id")
            detail_seq = page.locator("[data-testid='detail-seq']").inner_text()
            banner = page.locator("[data-testid='void-detail-banner']").inner_text()
            void_idx_line = page.locator("[data-testid='detail-index-line-1'][data-index-state='作废']")
            repl_href = page.locator("[data-testid='replacement-link']").get_attribute("href")
            repl_text = page.locator("[data-testid='replacement-link']").inner_text()
            w.check("点作废行(seq1) 后 URL=/segments/1 且详情 data-segment-id=1",
                    page.url.rstrip("/").endswith("/segments/1") and detail_id == "1", page.url)
            w.check("详情主序号是旧段 1（不是新段 7）", detail_seq.strip() == "序号 1", detail_seq)
            w.check("作废横幅明确指向被盖旧段 id=1", "旧段" in banner and "id=1" in banner, banner[:120])
            w.check("详情索引行 id=1 状态为作废且指向本段", void_idx_line.count() == 1,
                    f"void_idx_count={void_idx_line.count()}")
            w.check("同槽接替段链接是新段 /segments/7（互相指认但不是落点）",
                    repl_href == "/segments/7" and "序号 7" in repl_text, f"href={repl_href} text={repl_text}")
            w.shot("07-void-detail-id1.png")

            # ---- 7) 从接替段链接跳到新段 id=7 ----
            page.locator("[data-testid='replacement-link']").click()
            page.wait_for_url("**/segments/7", timeout=10000)
            # 同路由组件参数切换：必须等详情卡片的 id 属性真的变成 7，
            # 不能在旧段卡片尚未卸载时就读属性（首轮走查在此抓到过竞态）。
            detail_box7 = page.locator("[data-testid='segment-detail']")
            expect(detail_box7).to_have_attribute("data-segment-id", "7", timeout=10000)
            d7_id = detail_box7.get_attribute("data-segment-id")
            d7_seq = page.locator("[data-testid='detail-seq']").inner_text()
            w.check("接替段链接落到活段 id=7/序号7 且显示活段横幅",
                    d7_id == "7" and d7_seq.strip() == "序号 7"
                    and page.locator("[data-testid='live-detail-banner']").count() == 1,
                    f"id={d7_id} seq={d7_seq}")
            w.shot("08-replacement-id7.png")

            # ---- 8) 作废行 id=2 → 旧段 2，接替段 id=9/号8 ----
            page.goto(BASE + "/segments", wait_until="networkidle")
            page.locator("[data-testid='tab-void']").click()
            page.locator("[data-testid='void-row'][data-segment-id='2'] "
                         "[data-testid='row-open-2']").click()
            page.wait_for_url("**/segments/2", timeout=10000)
            page.locator("[data-testid='segment-detail']").wait_for(state="visible")
            d2_id = page.locator("[data-testid='segment-detail']").get_attribute("data-segment-id")
            d2_seq = page.locator("[data-testid='detail-seq']").inner_text()
            idx2_line = page.locator("[data-testid='detail-index-line-2'][data-index-state='作废']")
            repl2 = page.locator("[data-testid='replacement-link']").get_attribute("href")
            w.check("作废行(seq2) 落点是旧段 id=2/序号2，其索引行作废，接替段 /segments/9（号8）",
                    d2_id == "2" and d2_seq.strip() == "序号 2" and idx2_line.count() == 1 and repl2 == "/segments/9",
                    f"detail={d2_id}/{d2_seq} idx2={idx2_line.count()} repl={repl2}")
            w.shot("09-void-detail-id2.png")

            # ---- 9) 索引页的作废序号链接也指向旧段 ----
            page.goto(BASE + "/index", wait_until="networkidle")
            page.locator("[data-testid='index-seq-link-1']").wait_for(state="visible", timeout=10000)
            idx_href = page.locator("[data-testid='index-seq-link-1']").get_attribute("href")
            idx_state = page.locator("[data-testid='index-seq-link-1']")
            w.check("索引页作废索引行(id=1)序号链接指向 /segments/1（不是新段）", idx_href == "/segments/1", idx_href)
            w.shot("10-index-void-link.png")

            # ---- 10) 卡未满场面（后挡 1/4 槽占用）：再封一段 → 后挡号 2 ----
            page.goto(BASE + "/ingest", wait_until="networkidle")
            r2 = w.push_frames("2", 4)
            rear2 = r2[-1]
            w.check("后挡卡未满时再封一段，号按后挡最大号1+1=2（不提前复用旧号）",
                    int(rear2["seq"]) == 2 and int(rear2["slot_no"]) == 1 and rear2["state"] == "已封口",
                    f"id={rear2['id']} seq={rear2['seq']} slot={rear2['slot_no']}")
            w.goto_ring(2)
            rear_slots = w.disk_seq_texts(4)
            w.check("后挡圆盘槽0/1 为号1/2，槽2/3 仍空（卡确实未满）",
                    rear_slots == ["1", "2", "—", "—"], str(rear_slots))
            w.shot("11-rear-not-full-seq2.png")

            # ---- 11) 回片段册终态复核：活段 8（前6+后2），作废仍 2 ----
            page.goto(BASE + "/segments", wait_until="networkidle")
            page.locator("[data-testid='tab-living']").wait_for(state="visible", timeout=15000)
            final_living_badge = page.locator("[data-testid='tab-living']").inner_text()
            final_void_badge = page.locator("[data-testid='tab-void']").inner_text()
            final_front = w.seq_by_camera_in_living("前挡")
            final_rear = w.seq_by_camera_in_living("后挡")
            w.check("终态册面：活段 8（前6+后2）、作废段 2",
                    "8" in final_living_badge and "2" in final_void_badge
                    and page.locator("[data-testid='segment-row']").count() == 8,
                    f"living='{final_living_badge}' void='{final_void_badge}'")
            w.check("终态活号：前挡 [3..8]、后挡 [1,2]，两机各自不撞、互不串号",
                    final_front == [3, 4, 5, 6, 7, 8] and final_rear == [1, 2],
                    f"front={final_front} rear={final_rear}")
            w.shot("12-registry-living-final.png")
            page.locator("[data-testid='tab-void']").click()
            page.locator("[data-testid='void-row']").first.wait_for(state="visible", timeout=10000)
            w.check("终态作废栏仍是 id=1/seq1、id=2/seq2 两行",
                    page.locator("[data-testid='void-row']").count() == 2
                    and page.locator("[data-testid='void-row'][data-segment-id='1']").count() == 1
                    and page.locator("[data-testid='void-row'][data-segment-id='2']").count() == 1,
                    f"count={page.locator('[data-testid=void-row]').count()}")
            w.shot("13-registry-void-final.png")

        except Exception as e:
            fatal = f"{type(e).__name__}: {e}"
            print(f"\n走查脚本发生异常: {fatal}")
            try:
                if w is not None:
                    w.shot("fatal.png")
            except Exception:
                pass
        finally:
            if browser is not None:
                try:
                    browser.close()
                except Exception:
                    disconnected = True

    failed = [c for c in (w.checks if w else []) if not c["ok"]]
    report = {
        "base": BASE,
        "env": env_info,
        "fatal": fatal,
        "browser_disconnected_after_run": disconnected,
        "total": len(w.checks) if w else 0,
        "passed": len(w.checks) - len(failed) if w else 0,
        "failed": len(failed),
        "checks": w.checks if w else [],
        "screenshots": w.shots if w else [],
    }
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n==== 浏览器页面走查：{report['passed']}/{report['total']} 通过 ====")
    print(f"报告：{REPORT}")
    if fatal or failed:
        print("结果：页面走查红。")
        for c in failed:
            print("  FAIL:", c["name"], "—", c["detail"])
        return 1
    print("结果：页面走查全部通过（绿）。")
    return 0


if __name__ == "__main__":
    sys.exit(run())
