"""受控的技能输入、标签变更与示例检查。测试工具不随技能分发。"""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

from test_manual_v4 import read_input, snapshot


ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / 'plugins/qa-testing-toolkit/skills/test-automation'
EXAMPLE = ROOT / 'tests/automation'
MODULE = EXAMPLE / 'business/示例/草稿'
DRAFT = EXAMPLE / 'draft'


def text(f):
    return f.read_text(encoding='utf-8')


class Skill(unittest.TestCase):
    def test_A03_v4_mixed_preserves_exact_expectations_and_ids(self):
        before = snapshot(MODULE)
        module = json.loads(text(MODULE / 'module.json'))
        items = [json.loads(text(p)) for p in sorted((MODULE / 'cases').rglob('*.json'))]
        self.assertEqual(len(items), module['last_case_no'])
        self.assertNotIn('functional_point_id', items[1])
        self.assertIn('functional_point_id', items[0])
        self.assertEqual([s['expected'] for s in items[0]['steps']],
                         ['名称为空\n保存按钮禁用', '名称显示旅行\n保存按钮可用', '名称为空\n保存按钮再次禁用'])
        ids = [i['case_id'] for i in items]
        self.assertEqual(ids, ['TC-DRAFT-0001', 'TC-DRAFT-0002'])
        for path, platform in [('integration_test', 'desktop'), ('patrol_test', 'mobile')]:
            source = text(DRAFT / path / 'draft_test.dart')
            self.assertEqual(re.findall("'case-id-([^']+)'", source),
                             [i['case_id'] for i in items if platform in i['platforms']])
        read_input(MODULE / 'module.json')
        self.assertEqual(before, snapshot(MODULE))

    def test_A06_A07_shared_assertion_negative_control(self):
        rules = text(DRAFT / 'support/scenarios.dart').split('Future<void> verifyRenamed')[0]
        for kind in ['integration_test', 'patrol_test']:
            registration = text(DRAFT / kind / 'draft_test.dart').split('case-id-TC-DRAFT-0001')[0]
            self.assertIn('verifyDraftNameRules(', registration)
        expected = ['page.name, isEmpty', 'page.canSave, isFalse', "page.name, '旅行'",
                    'page.canSave, isTrue', 'page.name, isEmpty', 'page.canSave, isFalse']

        def missing(source):
            checks = re.findall(r'expect\((.*?), reason:', source)
            return [n+1 for n, assertion in enumerate(expected)
                    if n >= len(checks) or assertion != checks[n]]

        self.assertFalse(missing(rules))
        self.assertEqual(missing(rules[:rules.rfind('expect(')]), [6])
        self.assertIn(rules[rules.index('Future<void>'):].strip(),
                      text(SKILL / 'references/frameworks/flutter/page-object.md'))

    def test_A08_three_registrations_and_seven_tag_sets(self):
        source = text(DRAFT / 'patrol_test/draft_test.dart')
        tags = [set(re.findall("'([^']+)'", values)) for values in re.findall(r'tags: \[(.*?)\]', source)]
        expressions = re.findall(r'^\| [ABC、]+ \| `([^`]+)` \|',
                                 text(SKILL / 'references/frameworks/patrol/selection.md'), re.M)
        selected = []
        for expr in expressions:
            wanted = set(expr.replace(r'\|', '|').split(' || '))
            selected.append(''.join(k for k, values in zip('ABC', tags) if wanted & values))
        self.assertEqual(selected, ['A', 'B', 'C', 'AB', 'AC', 'BC', 'ABC'])
        self.assertEqual([k for k, values in zip('ABC', tags) if 'smoke' in values], ['A', 'B'])

    def test_entry_routes_ui_and_non_ui_work(self):
        entry = text(SKILL / 'SKILL.md')
        overview, _, tasks = entry.partition('## 必读规则')
        self.assertIn('UI 自动化默认采用页面对象模式', overview)
        self.assertIn('无界面测试无需 PO', overview)
        required = tasks.split('\n## ', 1)[0]
        rows = [line for line in required.splitlines() if line.startswith('|')]
        self.assertTrue(any('test-architecture.md' in row and 'assertions.md' in row for row in rows))
        self.assertTrue(any('UI' in row and 'common/page-object.md' in row
                            and 'common/element-location.md' in row for row in rows))
        self.assertTrue(any('flutter/page-object.md' in row and 'flutter/element-location.md' in row
                            for row in tasks.splitlines()))

    def test_common_rules_do_not_embed_implementation_examples(self):
        # 识别围栏、行内代码、未加反引号的方法调用以及具体工具链片段。
        implementation = re.compile(
            r'`|^ *~~~|[A-Za-z_][A-Za-z0-9_]*\s*\(|[a-z]+\.[a-z]+[A-Z][A-Za-z]*'
            r'|(?i:dart|flutter|patrol|python|widgettester|finder)|git (?:log|show|status|rev-parse)',
            re.M)
        for example in ('`canSave`', 'enterName(text)', 'page.canSave', '```sh', '~~~json',
                        'testWidgets(', 'patrol test', 'git show'):
            self.assertRegex(example, implementation)
        for path in (SKILL / 'references/common').rglob('*.md'):
            with self.subTest(path=path.name):
                self.assertNotRegex(text(path), implementation)

    def test_po_examples_match_the_project_and_keep_business_assertions_in_scenarios(self):
        def blocks(file):
            return re.findall(r'```dart\n(.*?)```', text(SKILL / 'references/frameworks' / file), re.S)

        standalone, = blocks('flutter/framework.md')
        po, entry = standalone.split('void main()')
        self.assertIn('class _DraftPage', po)
        self.assertIn('findsOneWidget', po)
        self.assertIn('onPressed != null', po)
        self.assertNotIn('isFalse', po)
        shared = text(DRAFT / 'test/empty_test.dart')
        for scene in (entry, shared, text(DRAFT / 'support/scenarios.dart')):
            self.assertIn('expect(page.canSave, isFalse', scene)
            self.assertNotRegex(scene, r'find\.|\.widget<|\.onPressed|\.controller|byKey\(')
        self.assertIn("import '../support/draft_page.dart'", shared)
        self.assertEqual(blocks('flutter/page-object.md'), [
            text(DRAFT / 'support/draft_page.dart'), text(DRAFT / 'support/scenarios.dart')])
        self.assertEqual(blocks('flutter/integration-test.md'), [text(DRAFT / 'integration_test/draft_test.dart')])
        self.assertEqual(blocks('patrol/framework.md'), [text(DRAFT / 'patrol_test/draft_test.dart')])

    def test_A16_distributable_tree_and_links(self):
        self.assertFalse((SKILL.parent / 'test-flutter-integration').exists())
        entry = text(SKILL / 'SKILL.md')
        self.assertIn('name: test-automation\n', entry)
        self.assertIn('$test-automation', text(SKILL / 'agents/openai.yaml'))
        self.assertEqual({p.name for p in (SKILL / 'scripts').glob('*.py')},
                         {'normalize_results.py', 'render_html.py', 'check_report.py'})
        refs = list((SKILL / 'references').rglob('*.md'))
        self.assertEqual({path.relative_to(SKILL / 'references').parent.as_posix() for path in refs},
                         {'common', 'frameworks/dart', 'frameworks/flutter', 'frameworks/patrol', 'tools'})
        for path in refs + list((SKILL / 'assets').glob('*.md')):
            self.assertIn('('+path.relative_to(SKILL).as_posix()+')', entry)
        for path in [SKILL / 'SKILL.md', *refs, ROOT / 'README.md', EXAMPLE / 'README.md',
                     ROOT / 'tests/skill_regression.md']:
            for href in re.findall(r'\]\(([^)]+)\)', text(path)):
                if href.startswith('https://'):
                    continue
                target, _, anchor = href.partition('#')
                if not target:
                    continue
                location = (path.parent / target).resolve()
                self.assertTrue(location.exists(), (path, href))
                if SKILL in path.parents:
                    self.assertIn(SKILL, location.parents)
                if anchor:
                    self.assertIn('# '+anchor, text(location))
        for path in SKILL.rglob('*'):
            if path.suffix in ('.md', '.yaml', '.py'):
                self.assertNotRegex(text(path), r'test-flutter-integration|acmCheck|acm-case-|acm-cases-|执行器|调度系统|测试管理平台')


class PerRegistration(unittest.TestCase):
    """按指南在隔离 Git 历史上试做一次局部变更，明确测试样例的标签形状。"""
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.folder = Path(directory.name).resolve()
        shutil.copytree(MODULE, self.folder / 'cases')
        self.paths = [str(path.relative_to(self.folder)) for path in sorted(self.folder.glob('cases/cases/**/*.json'))]
        self.git('init', '-q')
        self.commit('记录样例')
        self.old = self.git('rev-parse', 'HEAD')
        self.dart = text(DRAFT / 'patrol_test/draft_test.dart').replace(
            "'smoke'", f"'smoke', 'case-commit-{self.old}'") + f"// case-commit-{self.old}\n"

    def git(self, *args):
        env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM='1')
        return subprocess.run(['git', '-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid', *args],
                              env=env, cwd=self.folder, capture_output=True, text=True, check=True).stdout.strip()

    def commit(self, message):
        self.git('add', 'cases')
        self.git('commit', '-qm', message)

    def revision(self, path, registration):
        versions = re.findall(r"'case-commit-([a-f0-9]{40}(?:[a-f0-9]{24})?)'", registration)
        if len(versions) != 1 or self.git('status', '--porcelain', '--', path):
            return None
        if self.git('rev-parse', '--is-shallow-repository') == 'true':
            return None
        try:
            self.git('show', versions[0]+':'+path)
            current = self.git('log', '-1', '--format=%H', 'HEAD', '--', path)
            self.assertEqual(self.git('show', current+':'+path), text(self.folder / path).strip())
            return current
        except subprocess.CalledProcessError:
            return None

    def test_A04_change_only_authorized_registration(self):
        first, second = self.paths
        entry = self.folder / first
        entry.write_text(text(entry).replace('名称显示旅行', '名称完整显示旅行'), encoding='utf-8')
        self.commit('明确输入后应显示完整名称')
        now = self.git('rev-parse', 'HEAD')
        before, first_registration, rest = self.dart.split('patrolTest(', 2)
        self.assertEqual(self.revision(first, first_registration), now)
        self.assertEqual(self.revision(second, rest.split('patrolTest(')[0]), self.old)
        self.assertNotEqual(self.old, now)
        after = 'patrolTest('.join([before, first_registration.replace(self.old, now), rest])
        self.assertEqual(after.count(now), 1)
        self.assertEqual(after.count(self.old), 2)
        self.assertEqual(after.split('patrolTest(', 2)[-1], rest)
        self.assertEqual(after.replace(now, self.old), self.dart)

    def test_A05_no_version_dirty_conflict_and_missing_history(self):
        first = self.paths[0]
        registration = self.dart.split('patrolTest(')[1]
        self.assertIsNone(self.revision(first, text(DRAFT / 'test/empty_test.dart')))
        self.assertIsNone(self.revision(first, registration.replace(self.old, 'f'*40)))
        self.assertIsNone(self.revision(first, registration + "'case-commit-" + 'a'*40 + "'"))
        path = self.folder / first
        path.write_text(text(path)+'\n', encoding='utf-8')
        before = snapshot(self.folder / 'cases')
        self.assertIsNone(self.revision(first, registration))
        self.assertEqual(before, snapshot(self.folder / 'cases'))
