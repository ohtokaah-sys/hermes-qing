# hermes-qing · 一个常驻 Agent 的工程化护栏

> **脱敏声明 · Desensitization notice**：本仓为脱敏公开版。可识别细节（家庭/客户/内网/主机/模型/金额）已替换为类别描述；**脱敏处理可能造成信息损失**，部分能力与效果无法在此复现或验证，以实际交付为准。
> **Public edition** — Desensitized public edition. Desensitization may cause information loss; some results cannot be reproduced here.

> 这个仓库展示的不是「功能多」，而是**给不可靠的 LLM Agent 装上可判定的护栏**：每个自主动作都有判据、有证据、有回退路径。能力只是这套方法论的实例。

## 这个仓是什么

一句话：**「为什么这么设计」的架构说明 + 一张 32 条定制点流水表**，不是代码仓（代码在 `qing-plugins`，跑得起来、有 golden 基线）。

是三份东西里的第一份：

| 仓 | 答什么问题 | 形态 |
|---|---|---|
| `hermes-qing`（本仓） | 为什么这么设计 | 架构说明 + 定制点 |
| `qing-plugins` | 怎么实现、怎么测 | 可运行代码 + 测试 + CI |
| `hermes-progressive-disclosure` | 上下文工程的具体数字与方法 | 案例式长文 |

本仓八个条目（以 `ls -A | grep -v '^\.git$'` 计，含 `tools/`、`tests/`、`.github/` 三个目录）：本 README、`PRODUCT_PATCHES.md`（定制点流水，按需查阅，不作为入口）、`LICENSE`（MIT）、`.gitignore`、`Makefile`（检查入口 `make ci` → `tools/ci_entry.py`，含 `make test`）、`tools/ci_entry.py`（检查单入口：五步同序同判，--json 给机读结果；Windows 上没有 make 也能跑）、`tools/check_claims.py`（声明核对：条目数/补丁数/入口文件/跨仓锚点，外加快照龄提醒）、`tools/gen_quality_baseline.py`（结构债基线生成，数字只由命令产出）、`tools/quality_selfcheck.py` 与 `tools/quality_thresholds.json`（vendored 的质量工具与阈值，来源见 `tools/NOTICE.md`）、`tools/quality_baseline.json`（基线本体，相对路径键）、`tools/cross_repo_index.json`（跨仓快照：README 里的 `packages/…` 锚点靠它对快照核；快照里没有该包 = 判红，本仓没有该仓快照 = 记 SKIP 且 skip>0 即为红，SKIP 不计通过）、`tests/`（检查器自身的真跑用例，标准库 unittest；含"不许依赖本机路径"的卫生检查 + 拼接还原折叠检查）、`.github/workflows/ci.yml`。这里不放代码——代码在 `qing-plugins`，跑得起来、有 golden 基线。

## 五分钟怎么跑

```bash
make ci                              # 等价：python3 tools/ci_entry.py
# 末行期望：SUMMARY pass=5 fail=0 skip=0 of 5 checks
python3 tools/ci_entry.py --list     # 一行一个步名、无装饰（步名即 --only 的参数）
python3 tools/ci_entry.py --json     # stdout 单个 JSON 对象；成功路径 stderr 0 字节
```

跑不通只有三种原因：Python 3.9 以下、不在仓根跑、五步里有一步真红——逐条看 stdout 的 `pass / fail / skip`。

**Windows / PowerShell 等价命令**（没有 `make` 也能跑同一套判定）：`python tools/ci_entry.py` 就是 `make ci` 跑的那一行（末行 `SUMMARY pass=… fail=… skip=… of N checks`）；机读用 `python tools/ci_entry.py --json`，stdout 是单个 JSON 对象可直接 `ConvertFrom-Json`，stderr 只留错误（成功路径 0 字节）。

## 能干什么

- **讲清「为什么」**：三条设计命题，每条指到执法位置——不靠模型自觉（见「三条设计命题」）。
- **给出可核对的事实**：32 条定制点各有「怎么验」的**可跑命令 + 当日实测末行**（见「证据在哪」的第一条链接）。
- **把「检查」本身写成代码**：`make ci` 五步同序同判，机读契约三条共用、本仓再收紧一条（`skip` 不计通过），配变异用例——改坏判定必须红。
- **允许你反驳**：本文所有数字带口径与复跑命令；没复测的地方明写「未复测」，不写成已确认。

## 不能干什么（= Known Limitations）

1. 多数能力绑定 Hermes 运行时，换 Agent 需要替换注入层与 hook 层，页面里逐条写了要换什么。
2. 生产数字来自一台具体机器，不可复现。
3. 消息通道需对方先建立过会话，冷启动发不出去。
4. 部分安卓机型无系统级推送，靠前台轮询兜底。
5. 长任务保活只证明进程在，不证明有进展——进展要看产物。
6. 代码侧仍有 `/tmp` 字面量 **5 行 / 2 文件**（2026-12-15 实测；复跑：`git grep -c "/tmp" -- ':!README.md' | awk -F: '{s+=$2}END{print s}'` → 5，`git grep -l "/tmp" -- ':!README.md' | wc -l` → 2；不排除 README 时分别读 6 / 3，因为本条说明自身含字面量）——落在 `tests/test_repo_hygiene.py` 的探针与 `PRODUCT_PATCHES.md` 的历史记录里，不是产物路径依赖；没有 `/tmp` 的机器上相关用例 Skip，不假装通过。
7. 本仓不放可运行代码：想真跑，去 `qing-plugins`。

## 证据在哪

- **检查结果**：`make ci` 五步（deps-check / tools-check / claims / baseline-check / test），末行 `SUMMARY` 一行定红绿；每步都能单独跑：`python3 tools/ci_entry.py --only <步名>`。
- **定制点实测**：[`PRODUCT_PATCHES.md` 的「定制点怎么验速查表」](PRODUCT_PATCHES.md#定制点怎么验速查表32-条)——32 条各带命令、期望与实测末行。
- **跨仓声称**：`tools/cross_repo_index.json` 是快照，`tools/check_claims.py` 拿它对 `packages/…` 锚点；快照龄落后会打 WARN（见「跨仓快照：快照核 ≠ 实时核」）。
- **还没做的**：`## In Progress / Roadmap` 每项带验证方式——写在那里的都是能被检查的，不是承诺。
- **数字来源**：「数字与口径」一节是唯一出处，别处只引用、不重抄。
- 英文摘要见文末 `English summary`。

## 机读契约（三条共用契约：JSON 单对象 / 小写三态 / 非法值→非零；**本仓再收紧一条**：`skip` 不计通过，`skip > 0` 即非 0 退出）

- `--json` 时 stdout **只有一个** JSON 对象；每个 check 的 `status` 只有小写 `pass` / `fail` / `skip` 三个取值，出现集合外的值（包括大写 `PASS`）⇒ 不输出 JSON、stderr 明确报「非法 status」、退出码 2。校验在出口做：不猜、不归一，判定层被改坏就当场出声红；**所有记录**（子进程步 / 原生步 / `--only` 的 skip 行）过同一道闸。
- `--json` **成功路径 stderr 必须 0 字节**；摘要行只在文本模式打。stderr 只留给错误。
- `--list` 一行一个步名、无装饰（步名即 `--only` 的输入，`--only $(python3 tools/ci_entry.py --list | paste -sd,)` 直接可用）；步 → 命令 的对照表在 `--help` 里。
- `--only <names>`：未选中的步**不删**，记 `skip`，JSON 带 `"partial": true`；**退出码只由 `fail` 决定**——这种 skip 不导致非 0。但「检查器自己判不出的 skip」仍判红：`--only` 只豁免「用户显式缩小范围」这一种，SKIP 不计通过是本仓红线。
- 这几条各配一条**变异用例**（把 `pass` 改写成 `PASS`、把未选中项的 `skip` 改写成 `pass`、让 `skip` 计入退出码）——改坏必须在 `tests/test_ci_entry.py` 里红；改了不红，等于这条契约没有执法者。

## 跨仓快照：快照核 ≠ 实时核

`tools/cross_repo_index.json` 是一张**快照**：`ref` 钉住 `qing-plugins` 的某一个提交，`packages` 是从那个提交现抓的目录名。`tools/check_claims.py` 拿 README 里的 `packages/…` 锚点去比这张快照——**它只能证明「快照那个提交里有这个包」，不能证明目标仓现在还有。**

- 单独 clone 本仓（本机没有 `qing-plugins`、也没有网）时，检查器照样对快照判 PASS。所以 **PASS 的含义是「与快照一致」，不是「与目标仓 HEAD 一致」**。
- **快照龄（WARN，不改 rc）**：`ref` ≠ 目标仓 HEAD 且落后超过 `AGE_WARN_COMMITS`（当前 `0`，即任何落后）⇒ 打一行 `WARN snapshot-age … 落后 N 个提交`。**WARN 不改退出码**（避免每轮因快照略旧把整条 CI 判红），但必须出声——沉默的过期快照就是「看起来正常」。本机没有目标仓克隆时打 `NOTE … 未核快照龄`；可用 `--target-head <sha> --target-clone <path>` 或环境变量 `CROSS_REPO_CLONE_ROOT` 传入。
- **何时必须刷新**：目标仓 HEAD 一变就刷。判据是下面两条命令的回显——两个 SHA 不一致即为过期快照；过期快照上的 PASS 属于「看起来正常」，按缺陷处理，不是可接受的现状：

```bash
python3 -c "import json;print(json.load(open('tools/cross_repo_index.json'))['repos']['qing-plugins']['ref'])"
git -C <qing-plugins 路径> rev-parse HEAD
```

- 刷新方法（现抓，不手抄）：`git -C <qing-plugins 路径> ls-tree --name-only "$(git -C <qing-plugins 路径> rev-parse HEAD)" packages/`，把结果逐条填进 `packages`，同时改掉 `ref`、`captured_at`。快照文件里的 `refresh_when` / `refresh_cmd` 两个字段是同一句话的机器可读版，改的时候一并改。

## 三条设计命题

个人 Agent 出问题，九成不是模型不够强，是「没有执法者」：规则写在提示词里，违规时没人拦。

| 命题 | 做法 | 执法在哪 |
|---|---|---|
| 提示词挡不住误操作 | 高危动作在执行层拦截，不靠模型自觉 | hook 层（`packages/destructive-gate`、`packages/l0-safety-guard`） |
| 模型自审不可靠 | 自审只做提示，判定交给确定性检查 | 判据在 `packages/l0-safety-guard`（YAML 规则）与 `packages/destructive-gate`（判据表）；`packages/claim-verify-gate` 已退役为拒止桩（转换在现码下恒返回 `None`：扫描脚本 `sys.exit(78)`，`_scan` 只在 rc=1 时返回违规），`packages/intent-drift-guard` 只做提醒注入、不做判定 |
| 静默失败比失败更贵 | 失败必须出声，禁止「看起来正常」 | 拦截时给可读理由（`packages/l0-safety-guard` / `packages/destructive-gate`）+ 降级留痕；`packages/cron-create-gate` 只写 advisory 日志、不阻断，`packages/conclusion-anchor` 已退役、不注册 hook（职责移交 output-orchestrator） |

这三条不是口号：每条在 `qing-plugins` 里都能指到具体包，包索引的「类型」列写明它实际做到哪一档——拦截 / 改写 / 提醒 / 建议 / 观测；**不是每个包都拦**，把某个包说成「判据」或「出口闸」之前，先看那一列。

## 定制点（按模块）

对上游 `hermes-agent` 的改动按模块归组，每组只写三件事：改了什么、为什么、怎么验。**条数不手抄**：以 `grep -cE '^## P[0-9]' PRODUCT_PATCHES.md` 为准（当前 32 处，编号有跳号，见 `PRODUCT_PATCHES.md`）。

> 每条的可跑验证命令与当日实测见 [PRODUCT_PATCHES.md 的「定制点怎么验速查表」](PRODUCT_PATCHES.md#定制点怎么验速查表32-条)。

| 模块 | 改了什么 | 为什么 | 怎么验 |
|---|---|---|---|
| 上下文预算 | 注入分层 + 按轮检索替代全量注入 | 注入量与命中率的数字见「数字与口径」（唯一出处；两个口径不同，同口径复测未做） | 注入量探针 + 回放对比 |
| 记忆写入 | 写入前机械禁区检查（fail-closed） | 凭据/隐私/临时态不许进长期记忆 | 故意投毒样本必须被拒 |
| 投递 | 补投 + 通道降级 + 去重 | 单通道失败不能等于没发 | 断网注入测试 |
| 门禁 | 高危动作 hook 拦截 + 显式豁免标记 | 提示词管不住 rm/推送/重启 | 反例 fixture 必须红 |

其余条目见 `PRODUCT_PATCHES.md`（条数以该文件 `^## P` 标题计数为准），按模块检索，不要从头读。

## In Progress / Roadmap

这个仓是活仓库，下面每一项都带验证方式——写在这里的，都是能被检查的，不是承诺。

| 项 | 状态 | 怎么验 |
|---|---|---|
| 能力地图 L3 公开集（按能力分页，含失败模式与可移植性） | 已生成并公开发布（`hermes-capability-forest`；页数以该仓 `ls capabilities/*.md` 的条目数为准，不手抄） | 仓内链接可点；公开集刷新是手动流程（重生成 → 脱敏签字 → 推 main），见该仓 README |
| 英文版（ARCHITECTURE.en.md） | 未开始，中文优先 | 现在**没有**任何中英比对实现（不是漏写，是没做）：`grep -RnE 'ARCHITECTURE\.en' tools tests .github ; echo rc=$?` 应当搜不到东西（1 命中为 0）——英文版落地时再同步补检查器，届时这一行改成那台检查器的可跑命令 |
| 定制点「怎么验」补齐 | 31/32（分母以 `grep -cE '^## P[0-9]' PRODUCT_PATCHES.md` 为准=32：31 条机械可跑 + 1 条 `TODO-人判`） | 表格里每行都能指向一条可跑命令或一个 fixture |
| 已知缺口的认领与关闭 | 进行中 | 缺口清单带 owner 与目标日期 |

上次更新：2026-12-15。公开集刷新是手动流程，签字门槛见 `hermes-capability-forest` README。

## 脱敏说明：一条能力都没删

公开版对可识别细节做了替换，能力条目数量公开前后一致（页数以 `hermes-capability-forest` 仓 `ls capabilities/*.md | wc -l` 为准，不手抄），一条不少；只换掉「能被指到具体人或具体单位」的部分。

| 类别 | 公开版写法 | 原文保留在哪 |
|---|---|---|
| 客户与行业 | 「某行业客户」「某类交付」 | 私有部署，不外发 |
| 家庭与生活场景 | 「家庭场景（细节不外发）」 | 私有部署，不外发 |
| 内网与主机 | 「内网环境」「一台生产机」 | 不外发 |
| 模型与厂商 | 公版型号名 | 不外发 |
| 金额与账目 | 量级（三位数 / 数万次） | 原始账目不外发 |
| 人名与联系方式 | 角色（「使用者」「家人」） | 不外发 |

被替换的地方在正文里标 `[已脱敏：客户行业]` 这样的标签——知道自己删了什么，比假装没删更可信。

## 许可与术语

许可：本仓已采用 MIT（见 `LICENSE`，与上游 `hermes-agent` 一致）；`qing-plugins` 同样已采用 MIT
（见其 `LICENSE`，2026-12-13 核实：两仓许可表述与 `LICENSE` 实体一致，`LICENSE-TODO.md` 只留选型过程）。

术语：`fail-open`（摘要生成失败退回全文，偏保守但不断服务）与 `fail-closed`（门禁异常一律拦截）是两种取向，不可互换。本仓门禁默认 fail-closed，上下文层默认 fail-open；本仓不用 `fail-open` 一词指代任何门禁行为。

## 数字与口径

**本仓数字的唯一出处**（其他章节只引用本节，不重抄数字；与账号首页 profile 共用同一份口径，两处必须一致，不一致按缺陷处理）。以下均为 2026-10-28 单台生产机实测，脱敏后不可复现：

- 单月 **86.5 亿 token**，缓存命中 **97.54%**，**68,147 次**调用（口径：2026-10-28 单台生产机实测；原始账目未发布）
- 上下文注入 **239KB → 34KB**（同一任务回放对比；口径同上）
- 单价差 **¥3/M vs ¥0.025/M**（缓存命中与未命中）

公开版不含原始账目，无法在此环境重现；能复现的是 `qing-plugins` 的 CI 与 golden 基线。

## 怎么读这个仓

- 想知道「这人怎么想问题」：读「三条设计命题」+ Roadmap。
- 想知道「能不能用」：去 `qing-plugins`，跑 CI。
- 想知道「有哪些能力、边界在哪」：看能力地图 L3（每页含 pattern / 失败模式 / 可移植性 / 证据）。
- 想找事故经过和编号：本仓不提供，那是内部材料。

---

## English summary

This repository is the "why" layer of a persistent agent system: three design propositions about why prompt-level rules fail, and where enforcement actually lives (the hook layer). Packages that only advise, remind or observe are labelled as such in `qing-plugins`, not presented as gates. Code lives in `qing-plugins`; the context-engineering case study lives in `hermes-progressive-disclosure`.

Scale figures (tokens/month, cache hit rate, call count, context injection reduction) live in the single canonical section 「数字与口径」 — this summary deliberately does not restate them, so the numbers can never drift into two versions. Raw ledgers are private and not reproducible here.
