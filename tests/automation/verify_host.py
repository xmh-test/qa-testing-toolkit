"""Exercise a disposable copy with an existing offline Flutter toolchain."""
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import shutil
import subprocess


A = 'case-id-TC-DRAFT-0001'
B = 'case-id-TC-DRAFT-0002'
C = 'draft_hint'
NAMES = ['名称决定保存按钮状态', '改名后重新打开仍保留新名称', '空白页显示名称输入提示']
SELECTIONS = [(A, 'A'), (B, 'B'), (C, 'C'), ('smoke', 'AB'),
              (A+' || '+C, 'AC'), (B+' || '+C, 'BC'), ('smoke || '+C, 'ABC')]


def standalone(base):
    # 只取技能、现有小组件和基础 SDK，实际验证文档示例。
    skill = Path(__file__).resolve().parents[2] / 'plugins/qa-testing-toolkit/skills/test-automation'
    guide = base / 'test-automation/references/frameworks/flutter/framework.md'
    shutil.copytree(skill, base / 'test-automation', ignore=shutil.ignore_patterns('__pycache__'))
    project = base / 'widget'
    shutil.copytree(Path(__file__).with_name('draft') / 'lib', project / 'lib')
    config = Path(__file__).with_name('draft') / 'pubspec.yaml'
    (project / 'pubspec.yaml').write_text(config.read_text().split('  integration_test:')[0]
                                           + 'flutter:\n  uses-material-design: true\n', encoding='utf-8')
    (project / 'test').mkdir()
    example = guide.read_text(encoding='utf-8').split('```dart\n')[1].split('```')[0]
    (project / 'test/empty_test.dart').write_text(example, encoding='utf-8')
    verify(project, simple=True)


def verify(root, simple=False):
    def flutter(*args, exit_code=0):
        proc = subprocess.run(['flutter', '--no-version-check', *args], cwd=root,
                              capture_output=True, text=True, timeout=180)
        if proc.returncode != exit_code:
            raise RuntimeError((args, proc.returncode, proc.stdout[-2400:], proc.stderr[-1000:]))
        return proc.stdout

    def run(path, expected, *opts, failure=False):
        output = flutter('test', '--no-pub', '--machine', *opts, path, exit_code=int(failure))
        events = [json.loads(line) for line in output.splitlines() if line.startswith('{')]
        names = {e['test']['id']: e['test']['name'] for e in events if e['type'] == 'testStart'}
        actual = [names[e['testID']] for e in events if e['type'] == 'testDone' and not e['hidden']]
        if sorted(actual) != sorted(expected) or events[-1].get('success') != (not failure):
            raise AssertionError((actual, expected))
        print(path, *actual)
        return events

    def check_ui_failure(events, reason):
        # Widget 测试可将中文断言写入 print，error 只指向上方日志。两者必须归属同一失败项。
        failed = {e['testID'] for e in events if e['type'] == 'testDone' and not e['hidden']
                  and e['result'] in ('failure', 'error')}
        errors = {e['testID'] for e in events if e['type'] == 'error'}
        if not any(e['type'] in ('print', 'error') and e.get('testID') in failed & errors
                   and reason in (e.get('message') or e.get('error', '')) for e in events):
            raise AssertionError('未捕获预期的业务断言失败 ' + reason)

    flutter('pub', 'get', '--offline')
    flutter('analyze', '--no-pub')
    for _ in range(2):
        run('test/empty_test.dart', ['空名称禁用保存 (新建+)'], '--name', r'^空名称禁用保存 \(新建\+\)$')
    if simple:
        # 只改临时组件的按钮行为，名称仍为空。查询若从输入推算状态就会漏报。
        source = root / 'lib/main.dart'
        original = source.read_text(encoding='utf-8')
        source.write_text(original.replace('onPressed: field.text.isEmpty', 'onPressed: false'),
                          encoding='utf-8')
        events = run('test/empty_test.dart', ['空名称禁用保存 (新建+)'], failure=True)
        check_ui_failure(events, '名称为空时保存按钮应禁用')
        print('负对照正确捕获空名称仍可保存')
        return
    for name in ['状态', '重开', '提示']:
        run('test/scenarios_test.dart', ['单独启动 '+name], '--name', '^单独启动 '+name+'$')
    scenarios = ['单独启动 '+s for s in ['状态', '重开', '提示']]
    for seed in ['119', '241']:
        run('test/scenarios_test.dart', scenarios, '--test-randomize-ordering-seed='+seed)
    run('test/recovery_test.dart', ['准备中断仍逐一释放，失败时列出残留', '写入生效但未收到回执时先按唯一键回读'])
    events = run('probes/evidence_test.dart', ['取证 成功', '取证 跳过', '取证 断言与清理'], failure=True)
    errors = [e for e in events if e['type'] == 'error']
    if (len(errors) != 2 or errors[0]['testID'] != errors[1]['testID']
            or '样例数量应为二' not in errors[0]['error'] or '示例清理失败' not in errors[1]['error']):
        raise AssertionError(errors)
    print('以下仅验证发现集合，未执行移动测试体')
    for expr, letters in SELECTIONS:
        run('probes/discovery_test.dart', ['发现 '+NAMES[ord(c)-65] for c in letters],
            '--dart-define=PATROL_TEST_DISCOVERY=true', '--tags', expr)


    # 负对照只改临时示例。初始为空时仍禁用，输入再清空后错误地保持可用。
    source = root / 'lib/main.dart'
    original = source.read_text(encoding='utf-8')
    mutant = original.replace('bool editing = true;', 'bool editing = true, touched = false;')
    mutant = mutant.replace('onChanged: (_) => setState(() {}),', 'onChanged: (_) => setState(() { touched = true; }),')
    mutant = mutant.replace('onPressed: field.text.isEmpty', 'onPressed: field.text.isEmpty && !touched')
    source.write_text(mutant, encoding='utf-8')
    events = run('test/scenarios_test.dart', ['单独启动 状态'], '--name', '^单独启动 状态$', failure=True)
    check_ui_failure(events, '清空名称后应再次禁止保存')
    print('负对照正确捕获清空后仍可保存')


if __name__ == '__main__':
    with TemporaryDirectory() as tmp:
        standalone(Path(tmp))
        folder = Path(tmp) / 'draft'
        shutil.copytree(Path(__file__).with_name('draft'), folder,
                        ignore=shutil.ignore_patterns('.dart_tool', 'build', '.flutter*'))
        verify(folder)
