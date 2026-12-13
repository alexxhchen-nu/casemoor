---
module: psychtool_next/adapters/transports/vertex.py
tags: [process, mutation-testing, transports]
problem_type: process
lesson: 变异验证被中断或并行任务交叉时，源码里会残留未还原的变异（出现过 vertex.py、protected.py、routes_egress.py）；变异必须用 try/finally 以原字节写回并比对，收尾前跑全套测试，红灯就先查残留变异。
guard: tests/next/test_transports.py::test_vertex_checks_policy_before_token_client_and_request
---
# 残留变异会让源码悄悄变坏

并行任务中断时，`VertexTransport.send` 曾留下一行未还原的变异（在策略检查之前先构建客户端），14 项测试变红才被发现；`routes_egress.py` 也出现过少一行的变异。守卫不是预防变异残留本身，而是确保残留变异会被测试抓到：`test_vertex_checks_policy_before_token_client_and_request` 在策略检查晚于客户端构建时变红。

做法：变异脚本用 try/finally，以原字节写回并比对相等；任务结束前跑 `tests/next` 全套，并用 `git diff --stat -- psychtool_next` 确认只有预期的改动。
