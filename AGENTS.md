# Casemoor — 仓库内代理须知

面向在本仓库工作的 AI 代理与开发者。产品名 **Casemoor**；仓库是公开仓库 `alexxhchen-nu/casemoor`。仓库已于 2026-12-13 由旧名改为 `casemoor`（rename 规格任务 6.2），`origin` 指向 `https://github.com/alexxhchen-nu/casemoor.git`；旧名称的 GitHub 地址在该名称未被重新占用期间会重定向到新地址，不要依赖该重定向。本地目录名（例如 `dev/projects/eugenia`）是历史路径，不代表产品名。改名与历史审计的依据见 `docs/adr/0030-rename-to-casemoor.md`。

## 仓库性质

核心应用已实现并可运行：`casemoor` CLI、textual 仪表盘、启动横幅，以及本地 Web 工作台（建案、`.txt`／`.md`、egress）。默认 `CASEMOOR_PROFILE=fake`（离线 FakeTransport）。`http` 与 `vertex` 须显式选择。`http` 在 synthetic 与 `real` 都拒绝非本机端点；`real` 档对任何传输都拒绝非本机端点，这项没有放宽。合成档的非本机云端路径只剩 ADR 0022 的 `vertex`。`scripts/demo.py` 没有默认第三方端点，未设置本机 `CASEMOOR_BASE_URL` 时不会送出。仓库内没有可复核的真实模型评测记录。文档不写未当次核验的测试通过数。任何文档不得把设计目标写成已实现能力，不得声称 HIPAA 合规、临床有效性或模型性能结论。

## README 维护规则

三份 README 必须同步修改，保持结构、事实与数字一致：

| 文件 | 语言 | 角色 |
|---|---|---|
| `README.md` | 繁體中文 | **默认页**（GitHub 首页） |
| `README.zh-CN.md` | 简体中文 | 简体版 |
| `README.en.md` | English | 英文版 |

改任何一份的内容（状态、数字、章节、链接），必须同步另两份，并在 `WORKLOG.md` 追加记录。

### 视觉资产（`assets/readme/`）

- `hero.svg`：首屏标题卡 + 来源索引卡（1200×360）；`workflow.svg`：五步工作流与人工审阅门禁（1200×400）；`architecture.svg`：四层架构与出网信任边界（1200×520）；`sec-01…sec-08-*.svg`：章节横幅（1200×112，三语共享）。
- 所有 SVG 纯静态：禁止 `<script>`、`foreignObject`、外部字体与网络资源；必须含 `viewBox`、`rx` 圆角、`<title>`。
- 改文案时改 SVG 内文字，字号遵循可读性与 WCAG 对比度要求，并通过 `tools/planlint/svg.py` 的静态检查。新图有意使用 10–14px 的等宽小标签、药丸标签与注释；旧的“辅助文字 ≥18”一刀切下限已废止（原因见 ADR 0030）。
- 调色板（Oil UI，值取自 `web2/src/styles/tokens.css`）：纸面／画布 `#F7F6F2`、卡片 `#FDFCFA`、墨色 `#171916`、次要墨色 `#525951`、强调苔绿 `#435A47`；状态色 `#2C5E3E`（已核对）、`#7D5310`（待核对）、`#8F3829`（未核实）。

### 事实红线

- 数字必须与文件核对一致：OpenAlex 检索 **4 次查询 / 35 条去重**；核读 **9 项研究（4 评估 + 5 文书）**；合成个案 **2 例**；保真变体 **3 组**。数字变化必须先改对应源文件再改 README。
- 禁止未验证声明：不写徽章、安装命令、测试结果、覆盖率，除非仓库中存在对应可运行证据。
- 每个语言切换链接、文档相对链接与 `img src` 必须在提交前实际存在。

### 提交前检查

```bash
python <home>/… README.md
# 同样对 README.en.md、README.zh-CN.md 执行；并检查全仓库相对链接与 img src 无缺失
```

## 日志

每次实质进展追加到 `WORKLOG.md`：完整时间戳（含时区）、执行模型名、变更、实际核验结果、未解决事项。日志不含真实患者资料、密钥或敏感原文。

每次重大变更，以及用户要求或代理主动建议提交时：先更新 `WORKLOG.md`，再核对 diff 和测试，提交相关文件并推送当前分支。记录实际提交号与推送结果；失败时如实记录，不能预写成功。不要把无关改动纳入提交。

## 数据边界

仓库仅含合成、公开来源或开发者材料。DSM、商业测验条目/常模/计分规则、真实个案资料不得入库；APA 与 Pearson 对 AI 使用的限制见 `references/assessment-materials-boundaries.md`。

## HIPAA 与上传边界

HIPAA 相关要求是产品架构的核心约束，须在文件上传、OCR、存储、模型请求、日志、导出和供应商链路逐项核对。上传文件的解析与标识符处理必须先于持久化和任何模型调用；生成前仍要检查完整模型请求。自动识别、token 替换、加密或本地运行均不能单独证明符合 HIPAA。当前仓库仅用于合成/公开资料开发；不得把未验证的门禁写成已获合规批准。依据与未决事项见 `references/privacy-research.md`、`references/hhs-sources.md` 和 `references/redaction.md`。

## Agent skills

工程技能（triage / to-spec / to-tickets / implement / code-review 等）按以下约定运作：

- **Issue tracker**：本地 Markdown，见 `docs/agents/issue-tracker.md`。
- **Triage 标签**：默认五态，见 `docs/agents/triage-labels.md`。
- **域文档**：单上下文 `GLOSSARY.md` + `docs/adr/`，消费规则见 `docs/agents/domain.md`。
- **编码标准**：`CODING_STANDARDS.md` 是代码须遵守的规则；写代码或评审代码前先读。某次改动确立或废止规则时更新它。
- **评审策略**：`REVIEW.md` 记录本仓库评审的行为（严重度含义、不标记项、证据要求）；评审前读。
- **已记录的解法**：`docs/solutions/` 存放过往问题（缺陷、最佳实践、流程模式）的解法，按类别组织，带 YAML 头部（`module`、`tags`、`problem_type`）；在已有记录的区域实现或调试时可检索。
