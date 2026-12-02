"""环录匣 · 序号脚本公共夹具。

用途
----
题面要求的四条序号脚本（以及补充走查脚本）都通过真实 HTTP 接口驱动
``backend/app``，不直接改库、不做“固件切槽再启动”式的假盖旧。

两种运行方式
------------
1. 自启隔离服务（默认）：脚本用当前解释器拉起 uvicorn，REELRING_DB 指向
   临时目录里的全新 SQLite，脚本结束自动停服、删库目录保留在临时目录。
   运行脚本的 Python 必须能 import fastapi/uvicorn（先装
   ``backend/requirements.txt``）。
2. 对接已在跑的圆盘：设置环境变量 ``REELRING_BASE=http://127.0.0.1:12600``，
   脚本不再拉起服务，所有断言打向该地址。

所有脚本只认题面定下的序号规矩（实现采用“本机最大序号 +1，被盖号退役”），
并校验跨页互相指认，不比较两段谁封得更早。
"""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"

HEALTH_PATH = "/api/健康"


def free_port() -> int:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    port = int(s.getsockname()[1])
    s.close()
    return port


def http_request(
    method: str,
    path: str,
    body: dict[str, Any] | None = None,
    base_url: str = "http://127.0.0.1",
    timeout: float = 20.0,
) -> tuple[int, Any]:
    """返回 (status_code, json_or_none)。path 以 /api 之后的路径开头，例如 /环面。

    中文路径/查询值在此统一百分号编码；已编码的 % 序列通过 safe='%' 保留，
    避免对 ``?scope=%E6%B4%BB`` 二次编码。
    """
    encoded_path = urllib.parse.quote(path, safe="/?=&%")
    url = base_url.rstrip("/") + "/api" + encoded_path
    data = None
    headers = {"Content-Type": "application/json; charset=utf-8"}
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
            return resp.status, (json.loads(raw) if raw else None)
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", errors="replace")
        try:
            return e.code, json.loads(raw)
        except json.JSONDecodeError:
            return e.code, {"raw": raw}
    except urllib.error.URLError as e:
        raise RuntimeError(f"无法连接 {url}: {e}") from e


class CheckBook:
    """收集断言，最后统一判定退出码。"""

    def __init__(self, title: str):
        self.title = title
        self.results: list[tuple[str, bool, str]] = []

    def check(self, name: str, ok: bool, detail: str = "") -> bool:
        self.results.append((name, bool(ok), detail))
        mark = "PASS" if ok else "FAIL"
        print(f"  [{mark}] {name}" + (f" — {detail}" if detail else ""))
        return bool(ok)

    def require(self, name: str, ok: bool, detail: str = "") -> None:
        if not self.check(name, ok, detail):
            raise AssertionError(f"断言失败: {name} {detail}")

    @property
    def failed(self) -> int:
        return sum(1 for _, ok, _ in self.results if not ok)

    def finish(self) -> int:
        print(f"\n==== {self.title}: {len(self.results) - self.failed}/{len(self.results)} 通过 ====")
        if self.failed:
            print(f"结果：{self.failed} 条失败，脚本不通过（红）。")
            return 1
        print("结果：全部通过（绿）。")
        return 0


@dataclass
class Server:
    base_url: str
    external: bool = False
    proc: subprocess.Popen | None = None
    db_path: Path | None = None
    log_path: Path | None = None
    _log_fh: Any = field(default=None, repr=False)

    @classmethod
    def spawn(cls, db_path: Path | str | None = None, port: int | None = None) -> "Server":
        if os.environ.get("REELRING_BASE"):
            return cls(base_url=os.environ["REELRING_BASE"].rstrip("/"), external=True)
        port = port or free_port()
        db_path = Path(db_path) if db_path else Path(tempfile.mkdtemp(prefix="rr-seq-")) / "reelring.db"
        db_path.parent.mkdir(parents=True, exist_ok=True)
        return cls(base_url=f"http://127.0.0.1:{port}", db_path=db_path)

    def start(self) -> "Server":
        if self.external:
            self.wait_ready()
            return self
        assert self.db_path is not None
        env = os.environ.copy()
        env["REELRING_DB"] = str(self.db_path)
        env["PYTHONUNBUFFERED"] = "1"
        self.log_path = self.db_path.parent / "uvicorn.log"
        self._log_fh = self.log_path.open("wb")
        self.proc = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "app.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(self.base_url.rsplit(":", 1)[1]),
            ],
            cwd=str(BACKEND_DIR),
            env=env,
            stdout=self._log_fh,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        self.wait_ready()
        return self

    def wait_ready(self, timeout: float = 40.0) -> None:
        deadline = time.time() + timeout
        last_err = ""
        while time.time() < deadline:
            if self.proc is not None and self.proc.poll() is not None:
                log = self.log_path.read_text(errors="replace") if self.log_path and self.log_path.exists() else ""
                raise RuntimeError(f"uvicorn 提前退出，日志:\n{log[-2000:]}")
            try:
                status, _ = http_request("GET", "/健康", base_url=self.base_url, timeout=3)
                if status == 200:
                    return
            except Exception as e:  # 启动窗口期连接被拒/编码等都继续轮询
                last_err = f"{type(e).__name__}: {e}"
            time.sleep(0.4)
        raise RuntimeError(f"服务在 {timeout}s 内未就绪: {last_err}")

    def stop(self) -> None:
        if self.external or self.proc is None:
            return
        try:
            os.killpg(os.getpgid(self.proc.pid), 15)  # SIGTERM 整组，等价“把库/进程停掉”
        except ProcessLookupError:
            pass
        try:
            self.proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            os.killpg(os.getpgid(self.proc.pid), 9)
            self.proc.wait(timeout=10)
        if self._log_fh:
            self._log_fh.close()
        self.proc = None

    def restart(self) -> "Server":
        """停掉进程再用同一个库文件拉起（持久化走查用）。"""
        if self.external:
            raise RuntimeError("对接外部服务时不能由脚本重启")
        self.stop()
        time.sleep(0.8)
        return self.start()

    # ---- 业务助手 ----
    def api(self, method: str, path: str, body: dict | None = None) -> tuple[int, Any]:
        return http_request(method, path, body, base_url=self.base_url)

    def get(self, path: str) -> Any:
        status, data = self.api("GET", path)
        if status != 200:
            raise AssertionError(f"GET {path} -> {status}: {data}")
        return data

    def post(self, path: str, body: dict | None = None) -> Any:
        status, data = self.api("POST", path, body or {})
        if status not in (200, 201):
            raise AssertionError(f"POST {path} -> {status}: {data}")
        return data

    def face(self, camera_id: int) -> dict:
        return self.get(f"/环面?camera_id={camera_id}")

    def segments(self, scope: str | None = None) -> list[dict]:
        path = "/片段" + (f"?scope={urllib.parse.quote(scope)}" if scope else "")
        return self.get(path)

    def segment_detail(self, segment_id: int) -> tuple[int, Any]:
        return self.api("GET", f"/片段/{segment_id}")

    def index_lines(self) -> list[dict]:
        return self.get("/索引")

    def cards(self) -> list[dict]:
        return self.get("/卡面")

    def set_rules(self, frames_per_seg: int = 4, full_policy: str = "覆盖最旧") -> dict:
        return self.post("/环规", {"frames_per_seg": frames_per_seg, "full_policy": full_policy})

    def start_rec(self, camera_id: int) -> dict:
        return self.post(f"/机位/{camera_id}/开录")

    def push_frame(self, camera_id: int) -> dict:
        status, data = self.api("POST", "/采集/送帧", {"camera_id": camera_id})
        if status != 200:
            raise AssertionError(f"送帧 camera={camera_id} -> {status}: {data}")
        return data

    def push_until_sealed(self, camera_id: int, max_pushes: int = 128) -> dict:
        """一帧一帧送，直到当前片段封口；返回封口那一刻的片段行。"""
        last = None
        for _ in range(max_pushes):
            last = self.push_frame(camera_id)
            if last.get("state") == "已封口":
                return last
        raise AssertionError(f"camera={camera_id} 送了 {max_pushes} 帧仍未封口，最后状态 {last}")

    def sealed_slot_seqs(self, camera_id: int) -> list[int]:
        return [
            int(s["seq"])
            for s in self.face(camera_id)["slots"]
            if s["state"] == "已封口" and s.get("seq") is not None
        ]

    def fill_front_six_sealed(self) -> list[dict]:
        """把前挡六个槽都弄到“已封口”（种子已有 seq1/2 两段）。

        每一轮把当前没有在写片段的新段送满封口，直到环面六个槽全部已封口。
        返回本轮脚本亲自封口的片段行列表。
        """
        sealed: list[dict] = []
        for _ in range(12):
            face = self.face(1)
            slots = face["slots"]
            if all(s["state"] == "已封口" for s in slots):
                break
            self.start_rec(1)
            sealed.append(self.push_until_sealed(1))
        face = self.face(1)
        assert all(s["state"] == "已封口" for s in face["slots"]), [
            (s["slot_no"], s["state"], s["seq"]) for s in face["slots"]
        ]
        return sealed


def build_front_double_cover(server: "Server") -> dict:
    """按题面节奏构造前挡“补到五槽满 → 三次封口 → 两次盖旧”的状态。

    种子：前挡 seq1(id1,槽0)、seq2(id2,槽1) 已封口。
    补封 seq3/4/5 占槽2/3/4（槽5空）；随后三次关键封口：
      #1 seq6 落槽5 → 六槽满，不盖旧；
      #2 seq7 盖掉 seq1(id1,槽0)；
      #3 seq8 盖掉 seq2(id2,槽1)。
    返回 {"three_seals": [...], "covers": [...]}，供持久化/册走查脚本复用。
    """
    server.set_rules(4, "覆盖最旧")
    server.start_rec(1)
    for expected_seq in (3, 4, 5):
        seg = server.push_until_sealed(1)
        assert int(seg["seq"]) == expected_seq, (expected_seq, seg)

    three_seals: list[dict] = []
    covers: list[dict] = []
    plan = [
        (6, None),
        (7, {"covered_id": 1, "covered_seq": 1}),
        (8, {"covered_id": 2, "covered_seq": 2}),
    ]
    for step, (new_seq, cover) in enumerate(plan, start=1):
        before = {int(r["id"]): r for r in server.segments()}
        seg = server.push_until_sealed(1)
        after = {int(r["id"]): r for r in server.segments()}
        assert int(seg["seq"]) == new_seq, (new_seq, seg)
        three_seals.append({"step": step, "seg_id": int(seg["id"]),
                            "seq": new_seq, "slot": int(seg["slot_no"])})
        if cover is not None:
            cid = cover["covered_id"]
            newly_void = [
                i for i, r in after.items()
                if r["state"] == "已覆盖" and before.get(i, {}).get("state") != "已覆盖"
            ]
            assert newly_void == [cid], (newly_void, cid)
            assert after[cid]["index_state"] == "作废"
            covers.append({**cover, "new_id": int(seg["id"]), "new_seq": new_seq})
    return {"three_seals": three_seals, "covers": covers}


def run_script(main_fn) -> int:
    """脚本入口装饰器式辅助：构造 Server、跑 main(server, check)、保证清理。"""
    server = Server.spawn()
    check = CheckBook(main_fn.__doc__ or main_fn.__name__)
    try:
        server.start()
        code = main_fn(server, check)
        if code is not None:
            return code
        return check.finish()
    finally:
        server.stop()
