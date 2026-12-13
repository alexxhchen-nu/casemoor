---
module: psychtool_next/interfaces/server/routes_egress.py
tags: [egress, hash-binding, fail-closed, errors]
problem_type: bug
lesson: 发送路径不得在重算内容哈希之前假设已存内容可解析；内容被改成非 JSON 时必须交给哈希复核使请求失效（409、状态回到 drafted），不能抛出未处理异常变成 500 而保持 approved。
guard: tests/next/test_server_api.py::test_send_of_content_that_is_no_longer_json_invalidates_without_a_500
---
# 发送前先解析内容会绕开哈希失效

检查点 8 的评审发现：`send_egress` 在重算哈希之前对存储内容做 `json.loads`，内容被改成非 JSON 时走固定 500，状态仍是 `approved`。不会送出也不回显内容，但状态不被重设。任务 10.3 改为：无法解析（或不是对象）的内容不参与配置比对，交给 `egress_flow.send` 重算哈希，哈希不符即使请求失效并返回 409。

守卫：`tests/next/test_server_api.py::test_send_of_content_that_is_no_longer_json_invalidates_without_a_500`。变异验证：把 `_model_of` 的 `except ValueError` 改成别的异常，该测试变红。
