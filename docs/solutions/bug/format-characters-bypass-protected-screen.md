---
module: psychtool_next/domain/protected.py
tags: [protected-content, unicode, fail-closed]
problem_type: bug
lesson: 受保护内容筛查不得只依赖 NFKC：零宽空格、软连字符等格式字符（Unicode 类别 Cf）插在词中会让 "n<ZWSP>orm table" 绕过匹配，匹配前须另取一份去掉 Cf 的副本，任一副本命中即拦截。
guard: tests/next/test_domain_protected_differential.py::test_format_characters_cannot_hide_a_protected_term
---
# 格式字符不得绕过受保护内容筛查

任务 6.11 重建筛查时记录了一个与旧实现共有的缺口：NFKC 不处理零宽空格，`n\u200borm table` 被放行。任务 10.3 评审时把它当作被纠正的假设（"NFKC 足以规范化"），只在 `psychtool_next` 修复：匹配前另取一份去掉 Cf 字符的副本，原副本与去除副本任一命中即拦截。旧 `psychtool/core/protected.py` 有同样缺口，按任务范围未改；`test_legacy_lets_a_zero_width_split_through_and_the_rebuild_does_not` 记录这一差异。

守卫：`tests/next/test_domain_protected_differential.py::test_format_characters_cannot_hide_a_protected_term`。变异验证：去掉去除副本，7 项测试变红。
