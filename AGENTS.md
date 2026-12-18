# QA Testing Toolkit 项目规则

## 每次提交

- 每次提交都必须在同一提交中更新根目录的 `CHANGELOG.md`，包括只改文档、测试、配置或项目规则的提交。拆分提交时，逐次记录各自的变更。
- 开发分支上的中间提交可暂记在日志顶部的 `## 未发布` 下。用中文写清改动对象、具体变化和影响，涉及兼容性或迁移时说明使用者需要采取的操作。
- 提交前用 `git diff --cached --name-only` 核对文件清单，用 `git diff --cached -- CHANGELOG.md` 确认日志覆盖本次暂存的改动。遗漏时先补齐并暂存，再提交。
- Git 提交信息使用中文，概括本次具体变更。

## 每次合并并推送到 main

每次向 `main` 推送新提交都必须发布新版本，包括快进合并、直接提交和仅修改文档、测试、配置或项目规则的情况。用户只说“合并推送”时也执行以下步骤。

1. 获取最新的 `origin/main`，以远端插件版本为基准，检查本次推送包含的全部变更。
2. 同一次发布提交必须更新以下三个文件。开发分支已完成这三项时，合并前核实即可，同一批变更只升版一次。
   - `plugins/qa-testing-toolkit/.codex-plugin/plugin.json` 的 `version` 必须高于远端版本。优先使用用户指定的版本，未指定时按变更范围递增，常规修复或文档更新默认递增补丁号。
   - `CHANGELOG.md` 顶部写入新版本号、日期和中文变更说明。将本次推送的全部条目归入该版本，移除「未发布」标题，保留历史版本。
   - `README.md` 的「最近更新」以新版本开头，按从新到旧只展示最近三个版本，保留指向 `CHANGELOG.md` 的链接。
3. 提交前运行 `python3 -m unittest discover -s tests -p 'test_release_metadata.py'`。推送前用 `git diff origin/main HEAD -- plugins/qa-testing-toolkit/.codex-plugin/plugin.json CHANGELOG.md README.md` 逐项确认升版和两份文档的内容。缺少任一项或检查失败时，先修正再推送。
4. 推送后核对远端 `main` 的提交、插件版本号和两份文档中的最新版本。
