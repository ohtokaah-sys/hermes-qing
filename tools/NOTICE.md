> 本仓 tools/ 下两份文件是 vendored 副本（拷贝进来，不是引用本机路径）。
> 目的：本仓 clone 出来就能自证——CI 上没有本机任何目录也能跑 `make ci`。

## 1) tools/quality_selfcheck.py —— vendored，**已修改**

来源：本机工作区工具 `<workspace>/<quality tool>/quality_selfcheck.py`
（上游工作区目录名不在此点名——迭代8-R2b-hq 起，被保护字的唯一定义处是 `tests/hygiene_lib.py` 的码点常量；本文件只写中性占位。）
（取用时 310 行 / 16030 字节。注意：它不是 qing-plugins 仓的文件，那边只有 quality_checks.py、
quality_thresholds.json、quality_baseline.json。）

与来源的全部差异（`difflib` 实测：3 个差异块，对应下面 4 处改动，其余逐字相同；改后 311 行 / 16152 字节，
`wc -l` 与 `stat -c%s tools/quality_selfcheck.py` 现读，别手抄——这里曾经抄成 16157，与实测差 5 字节）。
原值按脱敏引用，家目录用户名以 `<user>` 代替）：

1. 新增 1 行注释（在 `DEFAULT_ROOTS` 上方）：
   `# 本仓为 vendored 版：默认只扫当前目录，调用方通常显式传 --root；阈值默认取同目录那份`
2. `DEFAULT_ROOTS`：由写死的组内目录绝对路径（`["/home/<user>/<组内目录>"]`）改为 `["."]`
3. `DEFAULT_THRESHOLDS`：由写死的绝对路径（`"/home/<user>/<…>/qing-plugins/tools/quality_thresholds.json"`）
   改为 `os.path.join(os.path.dirname(os.path.abspath(__file__)), "quality_thresholds.json")`
4. 修正文件头第 4–5 行注释（**行数不变**）：原文写「读 qing-plugins/tools/quality_thresholds.json」，
   而实现读的是 `DEFAULT_THRESHOLDS`（与本文件同目录那份）——注释与代码不符，按实现改写；
   这也是上游的一处笔误，不是本仓造成的。
   **三仓注释口径统一**：hq / pd / forest 的这份 vendored 副本，第 4 行注释一律写「读本文件同目录那份」
   （即 `DEFAULT_THRESHOLDS`），不写「读 qing-plugins/…」——那与实现不符。
   本仓自 2026-12-15 起即此写法；当日只读探测：hermes-progressive-disclosure `8ab21e6`、
   hermes-capability-forest `4b6dd79` 两仓的 `tools/quality_selfcheck.py:4` 仍写 `qing-plugins/tools/…`，
   口径尚未对齐，由主控跨仓核（本仓不代改别的仓）。

为什么改这两处（外加那行注释）：公开仓不许留本机绝对路径（隐私闸 P1 判红），且 CI / 干净环境里没有那些目录。
调用方（`tools/gen_quality_baseline.py`）本来就显式传 `--root`，改默认值不影响测量结果。

权利归属与许可：该文件没有版权头，它所在的工作区也没有 LICENSE / COPYING，因此**无法确认许可**。
据实记：同权利人内部工具，仅本机工作区使用；如对外分发需另行确认。
本仓 LICENSE（MIT）覆盖本仓自有内容，不据此为这份副本主张 MIT。

## 2) tools/quality_thresholds.json —— 逐字节未改

- 来源：qing-plugins 仓 `tools/quality_thresholds.json`（阈值口径与上面那份工具配套，但文件确实来自那个仓）。
- 校验：`sha256 = bb4aad4603c3abb70d67aef61798c68144a5d672f2dd696eae55de98ba79e335`
  （`sha256sum tools/quality_thresholds.json` 应回显同一值；基线 meta.thresholds_sha256 记的就是它，
  `tests/test_quality_baseline.py` 把这个值钉死——改阈值=改口径，必须当场说明理由）
- 为什么逐字节不动：多仓同一条口径。阈值一旦各仓各改一份，"同一道闸"就名存实亡。

## 3) tools/cross_repo_index.json —— 跨仓快照（登记名字，不登记代码）

- 是什么：qing-plugins 仓 `packages/` 目录名的快照，`git -C <qing-plugins> ls-tree --name-only <ref> packages/` 抓的。
- 干什么：README 里每个 `packages/<名>` 锚点由 `tools/check_claims.py` 逐个对这张表核——表里没有 ⇒ 判红。
  本仓 clone 出来就无从核对上游是否真有这个包，所以把「抓取当时有哪些包」钉成快照，让锚点从「无从核对」变成「可判」。
- 为什么不是 SKIP：SKIP 既不是通过、也不是已核对。锚点没有可核快照时，`check_claims.py` 记 SKIP 并且 **skip>0 即 exit 1**
  （口径：SKIP 不计通过）。要么补快照，要么删掉那条无从核对的声称。
- 刷新：照抄上游目录名 + 改 `ref` / `captured_at`，同一个 commit 里说明来源。改这个文件 = 改判据口径，必须进 git diff 见人。
- 抓取当时（2026-12-15）`ref = 6a23fb0e…`，9 个包；该提交已因上游重写历史不可达，快照内容见本文件，本仓 README 只点了其中 6 个，子集关系，不要求全列。

## 维护规则

- 升级 vendored 工具 = 重新拷贝 + 只改上面 4 处 + 更新本文件记录（行数/字节数用 `wc -l` 与 `stat -c%s` 现读，不手抄），并在同一个 commit 里跑 `make baseline`。
- 不许在 vendored 副本里加本仓私有逻辑；本仓自己的测量逻辑放 `tools/gen_quality_baseline.py`。
- 不许新增任何指向仓外或本机目录的默认路径：`tests/test_repo_hygiene.py` 会扫全仓并判红
  （本文件是唯一例外：它必须写清来源路径，那是溯源信息，不是运行依赖）。
- 不许把私有词根拆成字面量再拼：`tests/hygiene_lib.py` 的 `reconstructable_hits()` 用 AST 折叠
  `+` / `"".join` / f-string / `%` 四种拼接，折出来能还原私有值即判红（reconstructable 必须 = 0）。
  不再从本文件读弹药（迭代8-R2b-hq）：唯一定义处是 `tests/hygiene_lib.py` 的码点常量
  （`_TOKEN_CODEPOINTS`，`chr()`+join，AST 折叠不出来）；源码里不留可折叠片段。
- 提交信息口径（只能前向）：历史提交 `3dd530c` 的 message 里出现过 1 次私有词根
  （`git log -1 --format=%B 3dd530c | grep -c 'kaah'` = 1），**不随仓改写历史**（不改 amend / rebase）；
  `3dd530c` 之后的提交信息一律不得含该词根——写完 commit 自己 `git log -1 --format=%B | grep -c` 现读核对。
