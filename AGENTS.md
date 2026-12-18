# QA Testing Toolkit 项目规则

## 每次提交

- 每次提交都必须在同一提交中更新根目录的 `CHANGELOG.md`，包括只改文档、测试、配置或项目规则的提交。拆分提交时，逐次记录各自的变更。
- 日常开发在日志顶部的 `## 未发布` 下新增或补充条目。没有该节时先创建。用中文写清改动对象、具体变化和影响，涉及兼容性或迁移时说明使用者需要采取的操作。
- 提交前用 `git diff --cached --name-only` 核对文件清单，用 `git diff --cached -- CHANGELOG.md` 确认日志覆盖本次暂存的改动。遗漏时先补齐并暂存，再提交。
- Git 提交信息使用中文，概括本次具体变更。

## 发布新版本

- 在同一提交中更新 `plugins/qa-testing-toolkit/.codex-plugin/plugin.json` 的 `version`，将本次发布的未发布条目整理到对应版本下，写明日期并保留历史记录。
- `README.md` 的「最近更新」只展示最新三个已发布版本，按从新到旧排列，保留指向 `CHANGELOG.md` 的链接。
- 提交前运行 `python3 -m unittest discover -s tests -p 'test_release_metadata.py'`，核对插件版本、变更日志和 README 一致。
