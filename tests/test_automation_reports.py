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

    @unittest.skipUnless(shutil.which('node'), '可选的离线筛选脚本检查需要 Node')
    def test_A12_filter_script(self):
        rows, _, _ = analyze(self.matrix(3), self.run_dir)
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
        output = subprocess.run(['node', '-e', script], input=json.dumps(dict(rows=rows, labels=STATUS)),
                                text=True, capture_output=True, check=True).stdout.splitlines()
        self.assertIn('累计尝试 3', output[0])
        self.assertIn('中断 1', output[0])
        self.assertIn('业务完整通过 2 / 2', output[1])
        self.assertIn('无编号通过 1 / 1', output[1])
        self.assertIn('待验 0', output[2])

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

    def test_A14_legacy_history_is_display_only(self):
        legacy = dict(schema_version=1, platforms=['桌面', '手机'], cases=[dict(case_id='Q', title='同名')],
                      attempts=[dict(case_id='Q', platform='手机', started=True, status='passed', description='手机结果')])
        report = self.render(legacy)
        self.cli('check_report', report)
        self.assertIn('历史未记录', report.read_text())
        self.assertNotIn('本轮待验项全部通过', report.read_text())
        self.assertEqual(read(self.run_dir / 'results.json'), legacy)
        self.assertEqual([r['count'] for r in analyze(historical(legacy), self.run_dir)[0]], [0, 1])
