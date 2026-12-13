# 编码标准

本仓库代码须遵守的规则。只收录作者写代码时能避免、评审者能在 diff 里看到、且目前没有 lint、类型检查或 CI 覆盖的缺陷类别。命令、环境与流程见 `AGENTS.md`。

## 拦截与守卫

- 拦截词表的词干只匹配目标措辞，不得宽到误伤普通用语。例如 "for reference" 与 "referred by her school" 不应被 "refer" 词干拦截。词表在 `psychtool_next/domain/citecheck.py`，改动时在其测试里加反例。旧版的 TypeScript 副本与一致性测试已随 `web/` 删除，`web2` 没有这类词表。依据：提交 7800347（PR 15），ADR 0021。
- 匹配受保护测验内容的筛查，匹配前要处理 Unicode 格式字符（类别 Cf，如零宽空格、软连字符）：另取一份去掉这些字符的副本，任一副本命中即拦截，不得只靠 NFKC。新增筛查规则时在 `psychtool_next/domain/protected.py` 的测试里加一个词中插入格式字符的反例。依据：任务 10.3 评审，`docs/solutions/bug/format-characters-bypass-protected-screen.md`。

## 性能与花费

- 证据抽取与区间处理保持线性，不得为每个位置复制前缀字符串。修改 `psychtool_next/domain/extract.py` 或 `psychtool_next/domain/spans.py` 时，保留并运行 `tests/next/test_domain_extract_differential.py` 中的性能守卫（`test_extract_evidence_is_linear_*`、`test_extract_evidence_large_inputs_finish_quickly`）。依据：提交 348f983。
- 调用外部模型的实时路径必须始终传入输出上限与超时，重试只一次，避免无上限花费。依据：PR 19。

## 错误与隐私

- 上传与全局错误处理只返回固定的、仅含类型的说明，不回显文件内容或异常原文。依据：提交 b8f5b3a，ADR 0012。

## 草稿与批准

- 模型生成结果只进入未保存草稿，不得继承旧正文的批准状态。诊断、印象与建议类章节只由临床者撰写，准备请求时用固定的 400 拒绝。依据：提交 347854d，ADR 0020。
- 一次性发送成功后，后处理（如引用检查）失败，不得丢弃已生成的文本。文本作为未保存草稿保留，每个句子标为“未验证”，并显示错误。依据：PR 14。
- 发送路径对已存内容做任何解析或比对之前，先让哈希复核有机会使请求失效；已存内容无法解析时按哈希不符处理（409，状态回到 drafted），不得抛出未处理异常。依据：任务 10.3 评审，`docs/solutions/bug/send-parses-content-before-hash-recheck.md`。

## 数据与状态

- 分段规则要匹配材料类型：维度清单按非空行分段，不按空行，否则所有来源链接都显示同一段。依据：PR 8。
- 状态变化要级联：分类标签有效值变化时重置分类；章节与发送的匹配使用引用该证据的所有最新陈述，而不只是刚改状态的那些。依据：PR 10。

## 测试

- 修改进程环境变量的代码必须在 `finally` 中还原，否则会污染同进程后续测试。依据：PR 18。
- 端到端测试在 `page.reload()` 后要重新选中所创建的个案，因为选择器会回到第一个个案。依据：PR 8。
- 版面规则（栏位排布、元素相对位置）用元素边界框的几何断言守住，不能只靠整页截图差异，2% 的阈值会放过局部移位。依据：任务 10.3 评审，`docs/solutions/best-practice/visual-threshold-misses-local-layout.md`。

## 维护本文件

一条规则要进入本文件，需满足：它出现在作者已修复的评审意见、修复提交、跨代码库清理或 `docs/solutions/` 记录中，并且没有检查覆盖它。规则写成条件，不点名易变的数字或符号，并按区域分组。已由 lint、类型检查或 CI 强制的内容不写在这里。当一次改动确立或废止某条规则时，同步更新本文件。
