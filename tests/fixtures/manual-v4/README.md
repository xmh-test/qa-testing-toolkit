# 历史格式拒绝测试

这里保留原始合成样本。`v3/` 是汇总文件，`v4/` 是缺少模块编码与流水高位的早期入口，`invalid/` 包含无效输入。`expected.json` 记录当时的预期，不能作为当前格式依据。

从插件根目录运行 `python3 -B -m unittest discover -s tests -p 'test_contract_and_export.py'`。当前生成、评审和导出应拒绝这些格式，保留输入原件及已有工作簿。

有效样本由 `tests/test_manual_v4.py` 与 `tests/test_unclassified.py` 在临时目录生成，覆盖有分类、无分类及混合模块。批量样本见[技能行为回归](../../skill_regression.md)。
