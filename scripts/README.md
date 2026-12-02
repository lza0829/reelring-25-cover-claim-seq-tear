# 环录匣 · 序号脚本与页面走查（只问新段拿到的序号）

这批脚本把工单里的序号规矩钉成可执行断言。实现采用题面允许的第一条规矩：

> **新段序号 = 这台机位已有 `MAX(seq)+1`；卡满盖掉最旧段时，被盖的号退役，
> 只留在作废行上。** 序号作用域是“一台机位 / 一张卡”，前挡与后挡各自取号。

不比较两段谁封得更早；盖旧是真实业务事务（旧段置 `已覆盖/作废`、作废索引行
改状态并仍指向旧段、同槽插入新段），**不是**固件切槽再启动。

## 一、序号脚本（API / 服务层，红→绿的主体证据）

| 脚本 | 对应场面 | 关键断言 |
| --- | --- | --- |
| `seq_01_full_card_new_number.py` | 满卡后再封一段的新号；第一次盖最旧 | 六槽全封口(1..6)→首盖：盖 id=1/seq1，新段 seq=7；圆盘槽0换新号指新段；作废索引=作废且指向 id=1；`/片段/1` 落点是旧段 |
| `seq_02_double_cover_no_collision.py` | 连盖两次不撞号；记下三次封口的号 | 三次封口号 `[6,7,8]`；两次盖掉 1、2；终态活号 `{3,4,5,6,7,8}` 两两不同；被盖号只出现在作废行；圆盘↔片段↔索引互相指认（37 项） |
| `seq_03_rear_independent_numbering.py` | 后挡序号不动 | 第二次前挡盖旧**之前**后挡自封 → 后挡 seq=1（不是前挡的 7/8）；前挡次盖新号 8；后挡再封 seq=2，始终按后挡自己的 MAX+1 |
| `seq_04_mid_cover_break_rollback.py` | 盖到一半旧段还在、新号没被占上 | 在真实事务的“盖旧已写、新段未插、未提交”窗口注入断开 → 整体回滚；旧段仍 `已封口/已提交`、槽0仍指 id=1/号1、MAX=6、无 seq≥7；恢复后真盖旧仍拿 7 |
| `seq_05_restart_persistence.py` | 库停掉再打开，号还在；进程拉起后活号与作废指向还在 | 停 uvicorn → 同库同端口重启；片段/索引/圆盘快照逐行一致；直接读 SQLite 复核作废段与作废指向 |
| `seq_06_not_full_max_plus_one.py` | 卡未满时另开一段，号仍只加一；两种规矩都不许提前复用 | 前挡仅 2/6 槽占用时新段 seq=3 落槽2；连补到 seq=5 仍无作废；新机位空卡连封 seq=1、2 |
| `seq_07_registry_void_click_lands_old.py` | 片段册活/废分开；作废行点开落到被盖旧段 | `?scope=活段/作废段` 分开；作废行 id 请求详情返回旧段；详情 `接替段` 才是新段；作废落点 ≠ 新段 |

运行方式：

```bash
# 1) 准备后端依赖（脚本默认用指定解释器拉起 uvicorn；脚本本身只用标准库）
python3 -m venv /tmp/rr-venv
/tmp/rr-venv/bin/pip install -r backend/requirements.txt

# 2) 跑全部七个序号脚本（每个脚本用独立临时库 + 随机端口，互不污染）
REELRING_PY=/tmp/rr-venv/bin/python ./scripts/run_seq_scripts.sh

# 或只跑某一条：
/tmp/rr-venv/bin/python scripts/seq_02_double_cover_no_collision.py

# 对接已经在 12600 跑着的服务（不自行拉起）：
REELRING_BASE=http://127.0.0.1:12600 /tmp/rr-venv/bin/python scripts/seq_01_full_card_new_number.py
```

脚本退出码 0 = 该场面通过；非 0 = 红，并打印每条 `[PASS]/[FAIL]` 与原因。
七个脚本合计 **133 项断言**。

## 二、页面走查（真实 Chromium + 真实 React + 真实后端）

`browser/walkthrough_page.py` 用 Playwright 按工单的页面走查顺序真实点击：
机位页开录 → 采集页送帧把前挡补封到六槽全封口（号 3,4,5,6）→ 第一次盖旧
（新号 7 / 盖号 1，圆盘槽0换链 `/segments/7`）→ **第二次盖旧之前**切后挡
自封一段（后挡号 1，不抄前挡）→ 前挡第二次盖旧（新号 8 / 盖号 2，圆盘
`[7,8,3,4,5,6]`，活号两两不同）→ 片段册活/废分栏计数与序号集合 → 点作废行
id=1 必须落到 `/segments/1` 旧段详情（作废横幅、索引行 id=1 `作废`、接替段
`/segments/7`）→ 点接替段到活段 id=7 → 作废行 id=2 落点 `/segments/2`、
接替 `/segments/9` → 索引页作废链接指向 `/segments/1` → 后挡卡未满再封得
号 2（圆盘 `[1,2,—,—]`）→ 回册终态复核活段 8 / 作废 2。共 **30 项检查**，
并产出 13 张全页截图。

`browser/walkthrough_restart.py` 在**真停后端、用同一个 SQLite 文件重新拉起**
之后复核页面：册面 8 活 2 废、活号集合、两条作废落点与接替链接、前后挡圆盘号
全部还在，共 **8 项检查**、5 张 `restart-*.png`。

### 一次性环境准备（无 root 容器）

本机容器是 Debian 12、普通用户、无 sudo、无 docker daemon。Playwright 自带
Chromium 还缺 `libatomic.so.1` 等系统库，且缺少 fontconfig 配置与中文字体
（页面首次绘制会触发 `SkFontMgr_FontConfigInterface` FATAL，浏览器进程被
SIGTRAP 打死，表现为 `TargetClosedError`）。仓库提供了不碰系统目录的准备脚本：

```bash
# 可选但推荐：准备 Playwright Python 与浏览器（若 /tmp/rr-venv 已装可跳过）
/tmp/rr-venv/bin/pip install playwright
/tmp/rr-venv/bin/python -m playwright install chromium

# 下载依赖 deb 并解包到仓库内 .browser-deps/（已 gitignore），生成 fonts.conf
bash scripts/browser/setup_browser_deps.sh
```

`walkthrough_page.py` / `walkthrough_restart.py` 启动时会自动发现
`.browser-deps/libs` 并补 `LD_LIBRARY_PATH`、设置 `FONTCONFIG_FILE`，
无需手动 export。调试期也曾把库解包到 `/tmp/chromelibs`、字体配置放在
`/tmp/rr-run/fonts.conf`，脚本对这两个旧位置也有兜底。

### 跑页面走查

```bash
# 终端 A：后端。用一个全新的 REELRING_DB——启动时 seed_if_empty 会自动写入
# 确定性起点：前挡已有 id=1/序号1@槽0、id=2/序号2@槽1 两段已封口（各带一条
# 已提交索引行），后挡空卡；环规 4 帧/段、覆盖最旧。
cd /workspace/backend
REELRING_DB=/tmp/rr-page/reelring.db /tmp/rr-venv/bin/python \
  -m uvicorn app.main:app --host 127.0.0.1 --port 12600

# 终端 B：前端 dev（/api 代理到 12600；vite.config.js 可用 VITE_API_TARGET 覆盖）
cd /workspace/frontend
VITE_API_TARGET=http://127.0.0.1:12600 npm run dev

# 终端 C：页面走查（默认 WALK_BASE=http://127.0.0.1:5173）
cd /workspace
/tmp/rr-venv/bin/python scripts/browser/walkthrough_page.py
```

然后做重启段落：停掉终端 A 的 uvicorn（或停止对应后台任务），**用同一个
`REELRING_DB` 再启动一次**，等 `/api/健康` 返回正常后：

```bash
/tmp/rr-venv/bin/python scripts/browser/walkthrough_restart.py
```

前端生产构建（走查后对 `SegmentDetail.jsx` 做过同路由参数切换的状态复位
加固）已验证通过：`cd frontend && npm run build`（44 模块，无错误）。

## 三、红 → 绿 证据（`scripts/evidence/`）

| 文件 | 内容 |
| --- | --- |
| `red-run.log` | 七脚本在初始快照代码上的首轮干净红轮：runner 退出码 1；`seq_01` 17/18、`seq_05` 13/14、`seq_07` 3/8 因片段详情接口、册类分栏、作废落点契约缺失而红；`seq_02/03/04/06` 在原实现上即绿——序号主规矩（机位内 MAX+1、盖旧退役）原本就正确，缺的是工单明确要求的册面分离与“作废行点开落到旧段”契约 |
| `green-run.log` | 补齐后端 `/片段/{id}` 详情与 `册类/scope` 契约、前端片段册分栏 + 详情页 + 圆盘/索引互认链接后，七脚本最终全量输出：**133 PASS / 0 FAIL，runner 退出码 0**（本文件为最终代码上的复跑结果） |
| `browser-walkthrough-race-29of30.log` | 页面走查首轮 29/30：抓到 `/segments/1 → /segments/7` 同路由组件参数切换时旧详情卡片未卸载的读取竞态（截图实际已是 id=7）。修复：`SegmentDetail` 在渲染阶段按 `id` 复位状态并加请求代际守卫；脚本改用 `expect(...).to_have_attribute("data-segment-id","7")` 等待 |
| `browser-walkthrough.log` / `.json` | 修复后 canonical 页面走查：**30/30 通过**，含每条检查的名称与明细 |
| `browser-restart.log` / `.json` | 真停进程、同库重开后的页面复核：**8/8 通过** |
| `screenshots/01..13-*.png` | 页面走查全过程截图：开录、六槽全封口、两次盖旧圆盘、后挡独立号、作废分栏、id1/id2 旧段详情、接替段、索引链接、后挡未满、终态分栏 |
| `screenshots/restart-01..05-*.png` | 重启后册面作废栏、旧段1详情、旧段2详情、前后挡圆盘 |

## 四、设计约束

- 序号作用域是 `camera_id`：`_next_seq = SELECT COALESCE(MAX(seq),0)+1
  FROM segments WHERE camera_id=?`，前挡 6 槽卡与后挡 4 槽卡各自取号，
  后挡永远不吃前挡的新号。
- 盖旧在 `alloc_slot` 同一事务内完成：最旧**已封口**段置 `已覆盖/作废`、
  其 `已提交` 索引行置 `作废`（行仍 `segment_id` 指向被盖段），返回旧槽号；
  随后 `push_frame` 才 INSERT 新段（新 seq）。事务提交前断开则 `db()`
  上下文整体回滚——seq_04 专门验证这一点。
- 脚本只通过公开 HTTP API 验证（seq_04 额外在服务层事务内注入断开），
  不直接 UPDATE 业务表来制造“盖旧”。
- 每个自启序号脚本使用 `tempfile` 下的独立 `REELRING_DB`，不会写入仓库内
  `data/`，也不会污染评测用库；页面走查使用 `/tmp/rr-page/reelring.db`
  这类仓库外临时库。
- 中文路径 API（`/api/环面`、`/api/片段/{id}` 等）由 `urllib` / 浏览器
  自动百分号编码；Playwright 断言用 `data-testid` 与 DOM 文本，不依赖
  中文 URL 子串匹配。
