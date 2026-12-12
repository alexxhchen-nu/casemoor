---
module: psychtool/acceptance/spotcheck.py
tags: [tests, environment]
problem_type: best-practice
lesson: 修改进程环境变量的代码必须在 finally 中还原，否则会污染同进程后续测试。
guard: tests/test_spotcheck.py::test_spotcheck_restores_process_environment
---

# 修改进程环境变量须在 finally 中还原

依据：PR 18（见 `CODING_STANDARDS.md`「测试」一节）。代码若在运行中改动 `os.environ`，必须在 `finally` 中还原；否则同一进程里后续的测试会读到被改过的环境。

守卫：`tests/test_spotcheck.py::test_spotcheck_restores_process_environment`。
