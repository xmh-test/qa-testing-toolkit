"""离线报告契约。使用受控宿主原始格式，设备矩阵仅用合成结构化结果。"""
import copy
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / 'plugins/qa-testing-toolkit/skills/test-automation'
FIXTURES = ROOT / 'tests/automation/fixtures'
sys.path.insert(0, str(SKILL / 'scripts'))
from normalize_results import normalize, read, validate
from render_html import analyze, historical, page, totals, FILTER, STATUS


class Reports(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.run_dir = self.root / 'reports/首次 测试'
        shutil.copytree(FIXTURES, self.run_dir)
        self.index = read(self.run_dir / 'native-index.json')
        self.scripts = self.root / 'test-automation/scripts'

    def cli(self, script, *args, ok=True):
        if not self.scripts.exists():
            shutil.copytree(SKILL, self.scripts.parent)
        result = subprocess.run([sys.executable, '-ESB', str(self.scripts / (script+'.py')), *map(str, args)],
                                cwd=self.root, capture_output=True, text=True)
        self.assertEqual(result.returncode == 0, ok, result.stdout+result.stderr)
        return result.stderr

    def write(self, name, data):
        path = self.run_dir / name
        path.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
        return path

    def render(self, data, name='report.html', ok=True):
        src = self.write('results.json', data)
        dst = self.run_dir / name
        self.cli('render_html', '--input', src, '--output', dst, ok=ok)
        return dst

    def test_A01_A02_isolated_cli_host_and_no_side_effects(self):
        index = self.run_dir / 'native-index.json'
        dst = self.run_dir / 'results.json'
        report = self.run_dir / 'report.html'
        before = {p: p.read_bytes() for p in self.run_dir.iterdir()}
        self.cli('normalize_results', '--input', index, '--output', dst)
        self.cli('render_html', '--input', dst, '--output', report)
        self.cli('check_report', report)
        self.assertEqual(before, {p: p.read_bytes() for p in before})
        self.assertEqual(set(self.run_dir.iterdir()) - set(before), {report, dst})
        results = read(dst)
        self.assertFalse(results['cases'])
        rows, _, _ = analyze(results, self.run_dir)
        self.assertEqual(totals(rows)['native_ok'], 4)
        self.assertTrue(totals(rows)['accepted'])
        prior = report.read_bytes()
        self.cli('render_html', '--input', dst, '--output', report, ok=False)
        self.assertEqual(prior, report.read_bytes())
        self.cli('normalize_results', '--input', index, '--output', dst, ok=False)
        self.assertEqual(read(dst), results)

    def probe(self, fmt, path, entry, names, target='宿主'):
        context = dict(project='样例', framework='原生', target=target)
        self.index.update(items=[dict(context, entry=entry, name=name) for name in names],
                          batches=[dict(context, time='首轮', format=fmt, path=path,
                                        selected=[dict(index=n, seq=1, cleanup='not_required')
                                                  for n in range(len(names))])])
        return self.index['batches'][0]

    def test_A09_names_skips_and_failure_evidence(self):
        batch = self.probe('flutter', 'evidence.jsonl', 'probes/evidence_test.dart',
                           ['取证 成功', '取证 跳过', '取证 断言与清理'])
        batch['selected'][2].update(started=True, cleanup='failed')
        result = normalize(self.index, self.run_dir)
        self.assertEqual([a['status'] for a in result['attempts']], ['passed', 'skipped', 'failed'])
        self.assertEqual([a['started'] for a in result['attempts']], [True, False, True])
        self.assertIn('示例跳过', result['attempts'][1]['error'])
        self.assertEqual(result['attempts'][2]['expected'], '<2>')
        self.assertEqual(result['attempts'][2]['actual'], '<1>')
        self.assertIn('样例数量应为二', result['attempts'][2]['error'])
        self.assertIn('示例清理失败', result['attempts'][2]['error'])
        self.cli('check_report', self.render(result))
        self.index['items'][1]['name'] = '跳过'
        missing = normalize(self.index, self.run_dir)
        self.assertEqual(missing['attempts'][1]['status'], 'interrupted')
        self.assertEqual(len(missing['diagnostics']), 2)
        self.cli('check_report', self.render(missing, 'missing.html'), ok=False)
        self.index['items'][1]['name'] = '取证 成功'
        self.index['items'][1]['variant'] = '另一变体'
        with self.assertRaisesRegex(ValueError, '无法区分'):
            normalize(self.index, self.run_dir)

    def test_real_xctest_nodes_and_wrong_device(self):
        batch = self.probe('xctest', 'diagnostic.json', 'DraftHostTests',
                           ['DraftTests/test'+n+'()' for n in ['Empty', 'NotSelected', 'Diagnostic']],
                           'host-deviceId')
        data = normalize(self.index, self.run_dir)
        self.assertEqual([a['status'] for a in data['attempts']], ['passed', 'skipped', 'failed'])
        self.assertIn('示例失败', data['attempts'][-1]['error'])
        batch['path'] = 'host-native.json'
        self.assertEqual([a['status'] for a in normalize(self.index, self.run_dir)['attempts']],
                         ['passed', 'skipped', 'skipped'])
        batch['native_device'] = '另一目标'
        with self.assertRaisesRegex(ValueError, '设备'):
            normalize(self.index, self.run_dir)

    def test_A09_A13_interrupted_unknown_and_discovery(self):
        batch = self.probe('flutter', 'empty.jsonl', 'test/empty_test.dart', ['空名称禁用保存 (新建+)'])
        file = self.run_dir / batch['path']
        events = file.read_text().splitlines()
        file.write_text('\n'.join(events[:-2]))
        result = normalize(self.index, self.run_dir)
        self.assertEqual(result['attempts'][0]['status'], 'interrupted')
        self.assertIsNone(result['attempts'][0]['started'])
        self.assertTrue(result['diagnostics'])
        file.write_text('\n'.join(events[:-1]+[events[-2], events[-1]]))
        with self.assertRaisesRegex(ValueError, '重复'):
            normalize(self.index, self.run_dir)
        file.write_text('\n'.join(events))
        batch['discovery'] = True
        with self.assertRaisesRegex(ValueError, '发现'):
            normalize(self.index, self.run_dir)

    def matrix(self, round_number=1):
        data = dict(run=self.index['run'], items=[], cases=[], batches=[])
        for n in [1, 2]:
            data['cases'].append(dict(case_id=f'TC-DRAFT-000{n}', title='草稿', source='示例', module='编辑'))
        for n, (identity, target, title) in enumerate([(0, '桌面', '状态'), (0, '手机甲', '状态'),
                                                      (0, '手机乙', '状态'), (1, '手机甲', '重开'),
                                                      (None, '手机甲', '提示')]):
            ctx = dict(project='示例', framework='Flutter' if n == 0 else 'Patrol', target=target)
            native = dict(entry='draft_test.dart', name=title)
            data['items'].append(dict(ctx, **native, case=identity, device='桌面' if n == 0 else '相同系统'))
            for seq in range(1, (round_number if n == 2 else 1)+1):
                status = ['failed', 'passed', 'interrupted'][seq-1] if n == 2 else 'passed'
                filename = f'结果 {n}-{seq}.json'
                result = dict(native, started=True, status=status, error='' if status == 'passed' else '原始错误')
                self.write(filename, dict(ctx, results=[result]))
                data['batches'].append(dict(ctx, time='第'+str(seq)+'轮', path=filename, format='structured',
                                            selected=[dict(index=n, seq=seq, cleanup='done')]))
        self.index = data
        return normalize(data, self.run_dir)

    def test_A12_two_devices_retries_and_complete_business_cases(self):
        for n in [1, 2, 3]:
            data = self.matrix(n)
            rows, histories, errors = analyze(data, self.run_dir)
            self.assertFalse(errors)
            counts = totals(rows)
            self.assertEqual((counts['cases'], counts['native'], counts['native_ok'], counts['required']), (2, 1, 1, 5))
            self.assertEqual((counts['attempts'], counts['started']), (4+n, 4+n))
            self.assertEqual(counts['statuses']['passed'], 5 if n == 2 else 4)
            self.assertEqual(counts['complete'], 2 if n == 2 else 1)
            self.assertEqual(counts['accepted'], n == 2)
            self.assertEqual(rows[2]['retry'], n == 2)
            self.assertEqual(len(histories[data['items'][1]['key']]), 1)
            self.assertEqual(len(histories[data['items'][2]['key']]), n)
            self.cli('check_report', self.render(data, f'round{n}.html'))

    def filter_counts(self, rows):
        script = """
const input=JSON.parse(require('fs').readFileSync(0,'utf8'));
const cardsMock=input.rows.map(r=>({textContent:r.target}));
const ctrl={id:'target',value:'手机乙',addEventListener(){}};
const q={value:'',addEventListener(){}},out={};
global.document={querySelector(s){
 if(s==='input')return q;
 if(s==='#counts')return out;
 return {textContent:JSON.stringify(input[s.slice(1)])};
},querySelectorAll(s){return s==='select'?[ctrl]:cardsMock;}};
""" + FILTER + """
console.log(out.textContent);
ctrl.value='手机甲'; update(); console.log(out.textContent);
q.value='无匹配'; update(); console.log(out.textContent);
"""
        return subprocess.run(['node', '-e', script], input=json.dumps(dict(rows=rows, labels=STATUS)),
                              text=True, capture_output=True, check=True).stdout.splitlines()

    @unittest.skipUnless(shutil.which('node'), '可选的离线筛选脚本检查需要 Node')
    def test_A12_filter_script(self):
        rows, _, _ = analyze(self.matrix(3), self.run_dir)
        output = self.filter_counts(rows)
        self.assertIn('累计尝试 3', output[0])
        self.assertIn('中断 1', output[0])
        self.assertIn('业务完整通过 2 / 2', output[1])
        self.assertIn('无编号通过 1 / 1', output[1])
        self.assertIn('待验 0', output[2])

    @unittest.skipUnless(shutil.which('node'), '可选的离线筛选脚本检查需要 Node')
    def test_R1_unresolved_batches_excluded_only_for_current_evidence(self):
        self.matrix(2)
        # 手机甲的首条和无编号测试各有额外命中，其余批次和手机乙复跑证据正常。
        for batch in (self.index['batches'][1], self.index['batches'][-1]):
            raw = read(self.run_dir / batch['path'])
            raw['results'].append(dict(raw['results'][0], name='额外命中'))
            self.write(batch['path'], raw)
        rows, _, _ = analyze(normalize(self.index, self.run_dir), self.run_dir)
        self.assertEqual([r['ok'] for r in rows], [True, False, True, True, False])
        stats = totals(rows)
        self.assertEqual(stats['statuses'], {'passed': 5})
        self.assertEqual((stats['complete'], stats['native_ok']), (1, 0))
        phone_b, phone_a, _ = self.filter_counts(rows)
        self.assertIn('业务完整通过 1 / 1', phone_b)
        self.assertIn('业务完整通过 1 / 2', phone_a)
        self.assertIn('无编号通过 0 / 1', phone_a)

    def test_A12_corrupt_ownership_and_sequences(self):
        data = self.matrix(2)
        for field, value in [('item', data['items'][1]['key']), ('seq', 3), ('status', 'passed')]:
            bad = copy.deepcopy(data)
            bad['attempts'][2][field] = value
            with self.assertRaises(ValueError):
                validate(bad)
        for seq in [1, 3]:
            self.index['batches'][3]['selected'][0]['seq'] = seq
            with self.assertRaisesRegex(ValueError, '序号'):
                normalize(self.index, self.run_dir)
        self.index['batches'][3]['target'] = '手机甲'
        with self.assertRaisesRegex(ValueError, '目标'):
            normalize(self.index, self.run_dir)

    def test_A13_completion_limits(self):
        data = self.matrix(2)
        for extra in (dict(cleanup='failed'), dict(cleanup='unknown'), dict(pending=True),
                      dict(mode='manual_assisted', manual_steps='手工确认')):
            changed = copy.deepcopy(data)
            changed['attempts'][0].update(extra)
            rows, _, _ = analyze(changed, self.run_dir)
            self.assertEqual(rows[0]['status'], 'passed')
            self.assertFalse(totals(rows)['accepted'])
        data['artifacts'][0].pop('sha256')
        self.assertFalse(totals(analyze(data, self.run_dir)[0])['accepted'])
        self.assertFalse(totals([])['accepted'])
        for state in ['unknown', 'not_applicable', 'not_implemented', 'not_run']:
            self.index.update(items=[dict(self.index['items'][0], availability=state, reason='业务范围')],
                              batches=[], cases=self.index['cases'][:1])
            rows = analyze(normalize(self.index, self.run_dir), self.run_dir)[0]
            counts = totals(rows)
            self.assertFalse(counts['accepted'])
            self.assertEqual(counts['required'], int(state != 'not_applicable'))
            self.assertEqual(counts['attempts'], 0)
            self.assertEqual(counts['statuses'], {state: 1})

    def test_A13_preflight_failure_and_unknown_native_file(self):
        self.index['batches'][0].update(format='blocked', reason='构建失败')
        self.index['batches'][1].update(path='不存在.jsonl')
        data = normalize(self.index, self.run_dir)
        self.assertEqual(data['attempts'][0]['started'], False)
        self.assertEqual(data['attempts'][0]['status'], 'blocked')
        self.assertTrue(all(a['started'] is None for a in data['attempts'][1:]))
        self.assertTrue(data['diagnostics'])
        self.assertEqual(totals(analyze(data, self.run_dir)[0])['started'], 0)

    def test_A14_links_shared_issues_escaping_and_missing_files(self):
        self.matrix(2)
        name = '日志/异常 记录.txt'
        (self.run_dir / '日志').mkdir()
        evidence = self.run_dir / name
        evidence.write_text('示例日志')
        self.index.update(artifacts=[dict(kind='log', path=name), dict(kind='screenshot', path='未采集.png')],
                          issues=[dict(target='手机乙', location='草稿', action='编辑', expected='可用', actual='禁用',
                                       count=1, category='待定位', evidence=[name])])
        for batch in self.index['batches'][:2]:
            batch['selected'][0]['artifacts'] = [name, '未采集.png']
        self.index['run']['scope'] = '</script><img src=x> token=synthetic 隐去片段'
        self.index['redact'] = ['隐去片段']
        data = normalize(self.index, self.run_dir)
        report = self.render(data)
        html = report.read_text()
        self.assertIn('本轮待验项全部通过', html)
        self.assertIn('文件缺失', html)
        self.assertNotIn('synthetic', html)
        self.assertNotIn('隐去片段', html)
        self.assertNotIn('<img src=x>', html)
        self.assertIn('%20', html)
        self.assertIn('待定位', html)
        self.assertIn('未采集.png', self.cli('check_report', report, ok=False))
        evidence.write_text('内容被替换')
        self.assertIn('文件校验失败', self.cli('check_report', report, ok=False))

    def test_A14_traversal_symlink_changed_html_and_duplicate_json(self):
        self.matrix(2)
        folder = self.run_dir / 'link'
        folder.symlink_to(self.root, target_is_directory=True)
        for name in ['../escape', 'link/file', 'x/../file', '/absolute', 'https://example.invalid',
                     'C:\\temp', 'x/%2e%2e/file', 'x\\..\\file']:
            with self.subTest(name=name), self.assertRaises(ValueError):
                normalize(dict(self.index, artifacts=[dict(kind='log', path=name)]), self.run_dir)
        file = self.render(normalize(self.index, self.run_dir))
        original = file.read_text()
        for incorrect in [original.replace('累计尝试 6', '累计尝试 0'),
                          original.replace('href="', 'href="../', 1)]:
            file.write_text(incorrect)
            self.cli('check_report', file, ok=False)
        (self.run_dir / 'invalid.json').write_text('{"run":1,"run":2}')
        with self.assertRaisesRegex(ValueError, '重复'):
            read(self.run_dir / 'invalid.json')
        self.cli('render_html', '--input', self.run_dir/'results.json', '--output', self.root/'outside.html', ok=False)
        self.assertFalse((self.root/'outside.html').exists())

    def test_A15_documented_example_and_conflicting_start(self):
        guide = (SKILL / 'references/common/reporting.md').read_text(encoding='utf-8')
        index, raw = [json.loads(part.split('```')[0]) for part in guide.split('```json')[1:]]
        (self.run_dir / 'native').mkdir()
        source = self.write('native/首轮.json', raw)
        before = source.read_bytes()
        report = self.render(normalize(index, self.run_dir))
        self.cli('check_report', report)
        self.assertIn('本轮待验项全部通过', report.read_text())
        self.assertEqual(source.read_bytes(), before)
        index['batches'][0]['selected'][0]['started'] = False
        with self.assertRaisesRegex(ValueError, '启动事实'):
            normalize(index, self.run_dir)

    def test_A13_unmatched_native_scope_and_duplicate_rows(self):
        self.matrix(2)
        path = self.run_dir / self.index['batches'][0]['path']
        raw = read(path)
        row = raw['results'][0]
        self.write(path.name, dict(raw, results=[row, dict(row, name='额外测试')]))
        data = normalize(self.index, self.run_dir)
        self.assertIn('额外测试', data['diagnostics'][0])
        self.assertNotIn('本轮待验项全部通过', page(data, self.run_dir))
        self.write(path.name, dict(raw, results=[row, row]))
        duplicated = normalize(self.index, self.run_dir)
        self.assertEqual(duplicated['attempts'][0]['status'], 'interrupted')
        self.assertIsNone(duplicated['attempts'][0]['started'])
        self.write(path.name, dict(raw, target='其他'))
        with self.assertRaisesRegex(ValueError, '来源'):
            normalize(self.index, self.run_dir)

    def test_A14_damaged_required_file(self):
        self.matrix(2)
        name = '示例 图.png'
        self.index['artifacts'] = [dict(kind='screenshot', path=name, required=True)]
        self.index['batches'][0]['selected'][0]['artifacts'] = [name]
        (self.run_dir / name).write_bytes(b'broken')
        data = normalize(self.index, self.run_dir)
        report = self.render(data)
        self.assertNotIn('本轮待验项全部通过', report.read_text())
        self.assertIn('图片格式损坏', self.cli('check_report', report, ok=False))
        data['attempts'][0]['artifacts'] = ['invented']
        with self.assertRaisesRegex(ValueError, '未知附件'):
            validate(data)

    def accepted(self, data):
        html = page(data, self.run_dir)
        return '本轮待验项全部通过' in html

    def single_xctest(self):
        batch = self.probe('xctest', 'host-native.json', 'DraftHostTests',
                           ['DraftTests/testEmpty()'], 'host-deviceId')
        raw = read(self.run_dir / batch['path'])
        plan = raw['testNodes'][0]
        suite = plan['children'][0]['children'][0]
        suite['children'] = [n for n in suite['children'] if n['name'] == 'testEmpty()']
        self.write(batch['path'], raw)
        return batch, raw, plan, suite

    def test_R1_xctest_container_and_message_conflicts(self):
        batch, raw, plan, suite = self.single_xctest()
        self.assertTrue(self.accepted(normalize(self.index, self.run_dir)))
        for node in [plan, plan['children'][0], suite]:
            for value in ['Failed', 'Unfinished', None]:
                with self.subTest(node=node['nodeType'], result=value):
                    if value is None:
                        del node['result']
                    else:
                        node['result'] = value
                    self.write(batch['path'], raw)
                    data = normalize(self.index, self.run_dir)
                    self.assertFalse(self.accepted(data))
                    self.assertEqual(data['attempts'][0]['status'], 'passed')
                    self.assertIn(node['name'], str(data['diagnostics']))
                    rows, _, _ = analyze(data, self.run_dir)
                    self.assertEqual(totals(rows)['native_ok'], 0)
                    self.assertIn('批次', str(rows[0]['limits']))
            node['result'] = 'Passed'
        plan['children'].append(dict(nodeType='Failure Message', name='结束阶段异常'))
        self.write(batch['path'], raw)
        data = normalize(self.index, self.run_dir)
        self.assertFalse(self.accepted(data))
        self.assertIn('结束阶段异常', self.cli('check_report', self.render(data), ok=False))

    def test_R1_normal_failure_propagation_allows_clean_retry(self):
        batch, raw, plan, suite = self.single_xctest()
        retry = copy.deepcopy(batch)
        retry.update(path='retry.json')
        retry['selected'][0]['seq'] = 2
        self.write(retry['path'], raw)
        self.index['batches'].append(retry)
        case = suite['children'][0]
        for node in [plan, plan['children'][0], suite, case]:
            node['result'] = 'Failed'
        case['children'] = [dict(nodeType='Failure Message', name='第一次断言失败')]
        self.write(batch['path'], raw)
        data = normalize(self.index, self.run_dir)
        self.assertEqual(data['diagnostics'], [])
        self.assertTrue(self.accepted(data))
        self.assertIn('第一次断言失败', data['attempts'][0]['error'])
        self.assertIn('复跑通过', page(data, self.run_dir))
        plan['result'] = 'Passed'
        self.write(batch['path'], raw)
        with_old_conflict = normalize(self.index, self.run_dir)
        self.assertFalse(self.accepted(with_old_conflict))
        self.assertTrue(analyze(with_old_conflict, self.run_dir)[0][0]['ok'])

    def test_R1_flutter_error_is_not_print(self):
        path = self.run_dir / 'empty.jsonl'
        events = [json.loads(s) for s in path.read_text().splitlines() if s]
        tid = events[-2]['testID']

        def with_event(**fields):
            rows = events[:-2] + [dict(testID=tid, **fields)] + events[-2:]
            path.write_text('\n'.join(json.dumps(row) for row in rows))
            return normalize(self.index, self.run_dir)

        ordinary = with_event(type='print', message='error 只是原样输出')
        self.assertTrue(self.accepted(ordinary))
        self.assertIn('只是原样输出', ordinary['attempts'][0]['output'])
        self.assertFalse(ordinary['attempts'][0]['error'])
        error = with_event(type='error', error='冲突的断言', stackTrace='example.dart')
        self.assertEqual(error['attempts'][0]['status'], 'passed')
        self.assertIn('冲突的断言\nexample.dart', error['attempts'][0]['error'])
        self.assertFalse(self.accepted(error))
        self.assertFalse(analyze(error, self.run_dir)[0][0]['ok'])
        self.cli('check_report', self.render(error), ok=False)

    def test_R2_manual_and_structured_facts_cannot_be_erased(self):
        self.matrix(2)
        batch = self.index['batches'][0]
        pick = batch['selected'][0]
        path = self.run_dir / batch['path']
        raw = read(path)
        pick.update(manual_steps=['手工执行'])
        data = normalize(self.index, self.run_dir)
        self.assertFalse(self.accepted(data))
        self.assertEqual(data['attempts'][0]['mode'], 'manual_assisted')
        pick.update(manual_steps=[], mode='automated', cleanup='not_required', pending=False)
        for facts in (dict(manual_steps=['手工操作']), dict(cleanup='failed'),
                      dict(cleanup='unknown'), dict(pending=True)):
            with self.subTest(facts=facts):
                self.write(path.name, dict(raw, results=[dict(raw['results'][0], **facts)]))
                data = normalize(self.index, self.run_dir)
                self.assertFalse(self.accepted(data))
                if 'cleanup' in facts:
                    self.assertEqual(data['attempts'][0]['cleanup'], facts['cleanup'])
                    self.assertIn('清理状态冲突', page(data, self.run_dir))
        self.write(path.name, raw)
        self.assertTrue(self.accepted(normalize(self.index, self.run_dir)))

    def test_R2_recovery_must_cover_the_original_attempt(self):
        self.matrix(2)
        first, retry = [b['selected'][0] for b in self.index['batches'][2:4]]
        retry['cleanup'] = 'not_required'
        for previous in ['failed', 'unknown']:
            first['cleanup'] = previous
            unresolved = normalize(self.index, self.run_dir)
            self.assertFalse(self.accepted(unresolved))
            self.assertIn('第 1 次清理', page(unresolved, self.run_dir))
            self.assertTrue(analyze(unresolved, self.run_dir)[0][2]['retry'])
        first['cleanup'] = 'failed'
        proof = self.run_dir / '恢复核验.txt'
        first['recovery'] = dict(time='补查时', description='回读原对象，确认已清理', evidence=proof.name)
        with self.assertRaisesRegex(ValueError, '未登记'):
            normalize(self.index, self.run_dir)
        self.index['artifacts'] = [dict(kind='log', path=proof.name)]
        self.assertFalse(self.accepted(normalize(self.index, self.run_dir)))
        proof.write_text('原对象已释放')
        data = normalize(self.index, self.run_dir)
        self.assertTrue(self.accepted(data))
        self.assertEqual(data['attempts'][2]['cleanup'], 'failed')
        report = self.render(data)
        self.cli('check_report', report)
        self.assertIn('回读原对象', report.read_text())
        proof.write_text('附件已被替换')
        self.assertFalse(self.accepted(data))
        self.cli('check_report', report, ok=False)
        proof.unlink()
        self.assertFalse(self.accepted(data))

    def test_R3_duplicate_declaration_and_shared_references(self):
        artifact = dict(path='shared.log', kind='log', required=False)
        self.index['artifacts'] = [artifact, dict(artifact, required=True)]
        with self.assertRaisesRegex(ValueError, '重复登记'):
            normalize(self.index, self.run_dir)
        self.index['artifacts'] = [self.index['artifacts'][1]]
        for batch in self.index['batches']:
            batch['selected'][0]['artifacts'] = [artifact['path']]
        self.assertFalse(self.accepted(normalize(self.index, self.run_dir)))
        (self.run_dir / artifact['path']).write_text('共享')
        data = normalize(self.index, self.run_dir)
        self.assertTrue(self.accepted(data))
        self.cli('check_report', self.render(data))

    def test_R3_png_and_jpeg_headers_are_not_images(self):
        from base64 import b64decode

        png = b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=')
        # 单分量灰度 JPEG，常量量化表，直流零和交流结束符均只用一个码字。
        jpeg = (b'\xff\xd8\xff\xdb\x00\x43\x00' + bytes([1])*64 +
                b'\xff\xc0\x00\x0b\x08\x00\x01\x00\x01\x01\x01\x11\x00' +
                b'\xff\xc4\x00\x26' + b''.join(bytes([k, 1])+bytes(16) for k in (0, 16)) +
                b'\xff\xda\x00\x08\x01\x01\x00\x00\x3f\x00\x3f\xff\xd9')
        for suffix, body in [('png', png), ('jpg', jpeg), ('jpeg', jpeg)]:
            image = self.run_dir / ('图.'+suffix)
            art = dict(path=image.name, kind='screenshot', required=True)
            self.index['artifacts'] = [art]
            self.index['batches'][0]['selected'][0]['artifacts'] = [image.name]
            image.write_bytes(body)
            self.assertTrue(self.accepted(normalize(self.index, self.run_dir)))
            for truncated in [body[:8], body[:-1]]:
                image.write_bytes(truncated)
                data = normalize(self.index, self.run_dir)
                self.assertFalse(self.accepted(data))
                self.assertIn('截断', page(data, self.run_dir))
            art['required'] = False
            optional = normalize(self.index, self.run_dir)
            self.assertTrue(self.accepted(optional))
            self.cli('check_report', self.render(optional, suffix+'.html'), ok=False)

    def test_R1_earlier_summary_cannot_reconstruct_lost_native_facts(self):
        data = normalize(self.index, self.run_dir)
        self.assertTrue(self.accepted(data))
        data['artifacts'][0].pop('diagnostics')
        self.assertFalse(self.accepted(data))
        report = self.render(data)
        self.assertIn('使用原始证据重新转换', self.cli('check_report', report, ok=False))
        data['artifacts'][0]['diagnostics'] = ['容器错误']
        self.assertFalse(self.accepted(data))
        self.assertIn('容器错误', page(data, self.run_dir))

    def test_R4_changed_business_identity_rejected_at_render_and_check(self):
        data = self.matrix(2)
        report = self.render(data)
        html = report.read_text()
        for field in ('case_id', 'source'):
            changed = copy.deepcopy(data)
            changed['cases'][0][field] = '变更后的身份'
            with self.assertRaisesRegex(ValueError, '业务来源或编号'):
                validate(changed)
            self.render(changed, field+'.html', ok=False)
            original = json.dumps(data['cases'][0], ensure_ascii=False)
            updated = json.dumps(changed['cases'][0], ensure_ascii=False)
            self.assertIn(original, html)
            report.write_text(html.replace(original, updated, 1))
            self.assertIn('业务来源或编号', self.cli('check_report', report, ok=False))

    def test_A14_legacy_history_is_display_only(self):
        legacy = dict(schema_version=1, platforms=['桌面', '手机'], cases=[dict(case_id='Q', title='同名')],
                      attempts=[dict(case_id='Q', platform='手机', started=True, status='passed', description='手机结果')])
        report = self.render(legacy)
        self.cli('check_report', report)
        self.assertIn('历史未记录', report.read_text())
        self.assertNotIn('本轮待验项全部通过', report.read_text())
        self.assertEqual(read(self.run_dir / 'results.json'), legacy)
        self.assertEqual([r['count'] for r in analyze(historical(legacy), self.run_dir)[0]], [0, 1])
