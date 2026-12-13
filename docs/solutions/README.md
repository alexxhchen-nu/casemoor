# docs/solutions：已记录的解法

本目录存放已验证的经验笔记（Learning_Note）。只记录真实发生、已核实的问题，不写推测。每条笔记必须指向一个守卫（guard），即用来强制该经验的测试或 lint 规则；没有守卫的经验写进 `CODING_STANDARDS.md`，不写在这里。

## 分类

按 `problem_type` 分类，每类一个子目录：

- `bug/`：缺陷及其根因。
- `best-practice/`：已确认的最佳实践。
- `process/`：流程或协作模式。

## 文件格式

每条笔记是一个 `.md` 文件，开头为 YAML front matter：

```yaml
---
module: 受影响的模块或区域
tags: [标签1, 标签2]
problem_type: bug | best-practice | process
lesson: 一句话说明经验
guard: tests/example.py::test_name
---
```

字段：

- `module`：笔记涉及的模块或目录。
- `tags`：检索用标签。
- `problem_type`：上述三类之一。
- `lesson`：必填，经验本身。
- `guard`：必填，仓库相对路径，指向强制该经验的测试或 lint 规则，可写成 `路径::测试名`。

## 检查

`python -m tools.planlint` 会检查本目录下除 `README.md` 外的每条笔记：front matter 必须含 `lesson` 与 `guard`，`guard` 指向的文件必须存在，给出测试名时该文件中必须有 `def <测试名>`。
