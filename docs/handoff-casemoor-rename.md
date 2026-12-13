# 交接：psychtool 已改名为 Casemoor（供其他仓库与作品集核对）

写于 2026-12-13。给在**其他仓库**工作的代理使用（例如作品集网站、简历、博客、其他项目的 README），用来找出并更新指向旧名字的链接和文字。本文件只记录已核实的事实；未核实的地方明确标出。

## 1. 一句话

GitHub 仓库 `alexxhchen-nu/psychtool` 已于 2026-12-13 改名为 **`alexxhchen-nu/casemoor`**，产品名从 psychtool 改为 **Casemoor**。旧地址目前 301 重定向到新地址，但**不要依赖重定向**：一旦有人重新注册 `alexxhchen-nu/psychtool`，重定向就会失效。

## 2. 新旧对照

| 项目 | 旧 | 新 |
|---|---|---|
| 仓库地址 | `https://github.com/alexxhchen-nu/psychtool` | `https://github.com/alexxhchen-nu/casemoor` |
| Git 远端 | `https://github.com/alexxhchen-nu/psychtool.git` | `https://github.com/alexxhchen-nu/casemoor.git` |
| 产品名 | psychtool / Psychtool | Casemoor |
| Python 包 | `psychtool`（已删除）、`psychtool_next`（已改名） | `casemoor` |
| 命令行 | `psychtool`、`psychtool-server`、`psychtool-legacy*` | `casemoor`、`casemoor-server` |
| 环境变量前缀 | `PSYCHTOOL_*` | `CASEMOOR_*`（旧变量只打印警告，不生效） |
| 默认数据库 | `local-data/psychtool_next.db` | `local-data/casemoor.db`（`casemoor db migrate` 迁移） |
| 启动脚本 | `launchers/Start Psychtool.*` | `launchers/Start Casemoor.*` |
| Web 前端目录 | `web/`（已删除） | `web2/` |
| 本地目录 | `dev/projects/psychtool` | `dev/projects/casemoor` |

仓库里另有一个更早的历史目录名 `eugenia`，同样已不使用。

## 3. 要搜索的字符串

在目标仓库里不区分大小写搜索：

```text
alexxhchen-nu/psychtool
github.com/alexxhchen-nu/psychtool
raw.githubusercontent.com/alexxhchen-nu/psychtool
alexxhchen-nu.github.io/psychtool
psychtool
psych-tools
psych_tool
eugenia
```

`psych-tools` 来自本仓库旧文档里的一个错误描述（“私有仓库 `alexxhchen-nu/psych-tools`”），该仓库名从未存在过。

示例（PowerShell）：

```powershell
git grep -n -i -E 'psychtool|psych-tools|psych_tool|eugenia'
```

## 4. 怎么改

- **链接**：把 `alexxhchen-nu/psychtool` 换成 `alexxhchen-nu/casemoor`。保留后面的路径，但先确认目标文件在新仓库里仍存在（见第 6 节，很多旧路径已删除或移动）。
- **展示文字**：项目名写 Casemoor。需要说明来历时可写“原名 psychtool”。
- **图片和原始文件链接**（`raw.githubusercontent.com/...`）：换成新仓库地址，并逐个打开确认能访问。2026-12-13 核对时，旧的 `raw.githubusercontent.com/alexxhchen-nu/psychtool/main/README.md` 仍返回 200，新地址也返回 200；这同样依赖旧名未被占用，所以仍要替换。
- **不要改**：其他仓库里的历史记录（旧提交说明、更新日志里已发生的事件），除非那个仓库自己的规则允许。

## 5. 描述这个项目时的红线

作品集或简历里描述 Casemoor 时，必须与仓库现状一致：

- 可以写：来源可追溯、人工审阅优先的临床报告写作工作台；研究阶段；只使用合成或公开资料；模型请求先预览、单独批准、再单次发送。
- **不能写**：符合 HIPAA、HIPAA 合规或认证；临床有效；模型性能或准确率数字；已在任何机构部署；支持真实患者资料。仓库里没有这些证据。
- 不要写测试通过数、覆盖率或徽章，除非你当次在仓库里实际运行并核实。
- 仓库描述（GitHub description）目前是：“Source-traceable clinical writing workspace (research stage, synthetic materials only)”。

## 6. 已删除或移动的路径（旧链接常见的落点）

| 旧路径 | 现状 |
|---|---|
| `psychtool/` | 已删除，旧实现已退役 |
| `psychtool_next/` | 改名为 `casemoor/` |
| `web/` | 已删除，前端在 `web2/` |
| `docs/first-workflow-spec.md`、`docs/specs/`、`docs/superpowers/`、`docs/m1-acceptance-report.md` | 移到 `docs/archive/` 下同名路径 |
| `launchers/Start Psychtool.cmd` / `.command` | 改名为 `Start Casemoor.cmd` / `.command` |

需要指向“删除前的旧实现”时，用固定提交链接，例如合并 PR #27 后的 `24f2fdf`：`https://github.com/alexxhchen-nu/casemoor/tree/24f2fdf`。

## 7. 本仓库里与改名有关的记录

- ADR：`docs/adr/0030-rename-to-casemoor.md`
- 规格：`.kiro/specs/casemoor-rename/`
- PR：#28（改名主体，合并提交 `76156c2`）、#29（改名后的文档，合并提交 `864b9d0`）
- 日志：`WORKLOG.md` 中 2026-12-13 的条目

## 8. 回报格式

请在完成后回报：

1. 搜索了哪些仓库或站点、用了哪条命令。
2. 每处命中：文件、行号、旧值类别（链接 / 文字 / 图片）、改成了什么，或为什么不改。
3. 打开核实过的新链接清单，以及打不开的链接。
4. 任何你无法确认的地方。

## 9. 未完成事项（不要在别处写成已完成）

- 没有做正式商标检索（USPTO、WIPO）。名字只在 PyPI、npm、GitHub 和网页搜索中查过。
- 身份认证、RBAC、BAA 与部署审批都没有做。
