# Hermes Agent（小青）

> **脱敏声明**：本仓库为脱敏公开版。部分能力与效果无法在此复现或验证；脱敏处理可能造成信息损失，以实际交付为准。
>
> **Public edition notice** — This is a desensitized public edition. Some capabilities and results cannot be reproduced or verified here; desensitization may cause information loss.

## 📋 审阅指南
- **重点段落**：[待标注]
- **可跳过**：[待标注]
- **数据来源**：[待标注]
- **假设列表**：[待标注]
- **建议审阅方式**：[待标注]
> **高 KV Cache 命中率。不是编程场景，是跨业务场景——架构设计、文档与汇报生成、分析辅助、内容理解等。月均数亿级 input tokens。没有后端优化，纯上下文工程。**
这是一个生产级 AI 助手系统的架构佐证材料。含行为宪法、插件代码、运维脚本、方法论——证明系统设计和工程实现能力。
[English version](#hermes-$AGENT_NAME-evergreen-agent)
---
## TL;DR
主题：Hermes Agent（小青） > 📋 审阅指南 > 数字。关键点：重点段落；可跳过；数据来源。含 34 处数据点。
## 数字
| 指标 | 数据 |
|:--|:--|
| KV Cache 命中率 | **高**（生产实测均值） |
| 月吞吐 | **数亿级** input tokens |
| 月 API 调用 | **数万**次 |
| 月成本 | **三位数**（人民币） |
| 主模型 | 商用大模型（版本不披露，通用场景） |
不是代码补全刷出来的命中率。数万次调用覆盖了跨业务场景：架构方案设计、文档与汇报生成、分析辅助、视频内容理解等——一个知识工作者的日常工作流。
没做后端 KV 优化。这一命中率是靠：分层记忆（L1 即时→L1.5 活跃上下文→L2 可检索归档）、精准上下文注入（每轮只加载该加载的）、规则引擎压缩（规则大幅精简）。
---
## 两件事让它不一样
### 1. 上下文工程效率
分层记忆架构 + 精准注入。每轮只加载该加载的，不灌全量。结果：绝大部分 token 都在缓存里，API 只计增量。
### 2. 确定性执法：脚本守门，不靠 LLM 自觉
LLM 自己检查自己 = 不可靠。核心设计原则是**执法者外移**：
- **L0 机械插件**：网关层 pre/post hook，正则匹配，零 token，零幻觉
- **外部脚本执法**：cron 驱动验证链——LLM 产出后独立脚本检查是否落盘
- **7 道机械门控**：回复发送前逐条扫描——缺标签不发、缺来源不发、缺验证不发
- **at-job 自愈回滚**：修改系统配置前自动部署定时回退，Agent 断线也能恢复
---
## 仓库内容
| 内容 | 路径 | 说明 |
|:--|:--|:--|
| **行为宪法** | 未公开（私有） | 17 条 Iron Laws + 4 种协作模式 + 29 条场景路由 |
| **能力清单** | 已转私有（脱敏版） | 完整能力目录不对外发布 |
| **设计方法论** | 未公开（私有） | Skill 设计模式与陷阱 |
| **插件系统** | `plugins/`（12 个） | 产出合规检查、注入防御、中断扫描、上下文注入 |
| **运维脚本** | `scripts/` `scripts-b6/` | 文件验证、依赖检查、双模审计、进程日志 |
| **配置模板** | `config-templates/` | systemd unit、安全规则、cron 清单模板 |
| **开源补丁** | `PRODUCT_PATCHES.patch` | 对上游 Hermes Agent 的 20+ 个定制补丁 |
| **模板** | `templates/` | 用户画像和记忆模板 |
---
## 你可以怎么用
1. **理解架构**——看一个生产级 Agent 如何组织规则引擎、插件、脚本、验证链
2. **学习方法论**——Skill 设计指南和 plan 模板不依赖任何代码
3. **参考代码**——插件和脚本直接展示了「Agent 怎么自己管自己」
4. **借鉴行为宪法的分层设计**——可用于任何 Agent 系统
---
## 你需要自己准备的
- Hermes Agent 运行环境
- 多家主流模型 API 的 key
- （可选）Milvus/FAISS 向量库
- （可选）PPT Master——如需 PPT 生成链
---
## 为什么不是「开箱即用」
这个仓库来自一个运行两个月的生产系统。它曾经连接着外部基础设施、个人数据同步与消息推送能力。那些能力涉及个人数据和特定基础设施，无法开源。
公开发布的不是完整系统，是**架构骨架**——足够证明设计能力和工程实现，但需要你自己填肉。
---
## 许可证
MIT
---
# Hermes Changqing (Evergreen Agent)
> **High KV Cache hit rate. Not code completion. Cross-business scenarios—architecture design, document & deck generation, analysis support, content understanding. Hundreds of millions of input tokens/month. No backend optimization. Pure context engineering.**
Production-grade AI agent system architecture portfolio. Contains behavioral constitution, plugin code, ops scripts, and methodology—demonstrating system design and engineering capability.
---
## The Numbers
| Metric | Value |
|:--|:--|
| KV Cache Hit Rate | **High** (production average) |
| Monthly Throughput | **Hundreds of millions** of input tokens |
| Monthly API Calls | **Tens of thousands** |
| Monthly Cost | **Three-digit RMB** |
| Primary Model | Commercial LLM (version not disclosed, general-purpose) |
This isn't a coding benchmark. Tens of thousands of calls spanned cross-business scenarios: architecture design, document and deck generation, analysis support, video understanding—the daily workflow of a knowledge worker.
No backend KV optimization was done. The hit rate comes from: hierarchical memory (L1 instant→L1.5 active context→L2 searchable archive), precise context injection (only load what's needed per turn), and rule engine compression (rule-set greatly condensed).
---
## Two Things That Set It Apart
### 1. Context Engineering Efficiency
Hierarchical memory + precise injection. Every turn loads only what's relevant. Result: most tokens live in cache, API only bills the delta.
### 2. Deterministic Enforcement: Scripts Guard, Not LLM Self-Check
LLMs auditing themselves is unreliable. Core principle: **move enforcement outside the model**.
- **L0 Mechanical Plugins**: Gateway pre/post hooks, regex matching, zero tokens, zero hallucination
- **External Script Enforcement**: Cron-driven verification chains—independent scripts check LLM output after generation
- **7 Mechanical Gates**: Pre-delivery scanning—missing label → no send, missing source → no send, missing verification → no send
- **at-job Self-Healing Rollback**: Auto-scheduled rollback before any system config change, recovers even if Agent disconnects
---
## Repo Contents
| Content | Path | Description |
|:--|:--|:--|
| **Behavioral Constitution** | not published (private) | 17 Iron Laws + 4 collaboration modes + 29 scenario routes |
| **Capability Registry** | moved to private | full catalog is not published |
| **Design Methodology** | not published (private) | Skill design patterns and pitfalls |
| **Plugin System** | `plugins/` (12) | Output compliance, injection defense, interrupt scanning, context injection |
| **Ops Scripts** | `scripts/` `scripts-b6/` | File verification, dependency checks, dual-model auditing, process logging |
| **Config Templates** | `config-templates/` | systemd units, security rules, cron manifest template |
| **Upstream Patches** | `PRODUCT_PATCHES.patch` | 20+ custom patches for upstream Hermes Agent |
| **Templates** | `templates/` | Profile and memory templates |
---
## How to Use This Repo
1. **Study the architecture**—see how a production Agent organizes rule engines, plugins, scripts, and verification chains
2. **Learn the methodology**—the Skill design guide and plan templates are framework-agnostic
3. **Reference the code**—plugins and scripts demonstrate "how an Agent manages itself"
4. **Steal the layered behavioral constitution design**—it works for any Agent system
---
## What You'll Need
- Hermes Agent runtime
- API keys for one or more commercial LLM providers (not disclosed)
- (Optional) Milvus/FAISS vector database
- (Optional) PPT Master—for PPT generation pipelines
---
## Why Not "Ready to Run"
This repo comes from a two-month production system. It once connected to external infrastructure, personal-data sync, and message notifications. Those capabilities involve personal data and specific infrastructure that can't be open-sourced.
What's published isn't the complete system—it's the **architectural skeleton**. Enough to prove design and engineering capability, but you'll need to add the muscle.
---
## License
MIT


---

## 2026-08 更新

### 新开源仓库（2026-08-06 发布）

- **[hermes-memory-architecture](https://github.com/ohtokaah-sys/hermes-memory-architecture)** — 记忆三层渐进式披露架构开源版：MEMORY 摘要分层注入 + 约束机械守护 + supersedes 去重 + 写入分流 + TTL 生命周期
- **[ppt-master-kit](https://github.com/ohtokaah-sys/ppt-master-kit)** — PPT 设计 DNA 工具链：三层 DNA 提取/映射/对比/重做 + 视觉逆向方法论

### 方法论沉淀

- [Open-Source Release Privacy Audit](https://github.com/ohtokaah-sys/knowledge-base) — 开源发布隐私审计四件套：词表分层 / LLM 多轮审查语义审计 / git 历史盲区（孤儿分支重建）/ 案例全杀
