#!/usr/bin/env python3
"""将明确选择的测试和本轮已有原生证据转换为本地报告，不执行测试。"""
import argparse
from collections import defaultdict
from hashlib import sha256
import json
from mmap import ACCESS_READ, mmap
import os
from pathlib import Path
import re
import tempfile
from zlib import crc32

RESULTS = {'passed', 'failed', 'skipped', 'interrupted', 'blocked'}
AVAILABILITY = {'not_run', 'not_implemented', 'not_applicable', 'unknown'}
CLEANUP = {'done', 'not_required', 'failed', 'unknown'}
MODES = {'automated', 'host_assisted', 'manual_assisted'}
CONTEXT = ('project', 'framework', 'target')
IDENTITY = CONTEXT + ('entry', 'name', 'variant')
NOTES = ('phase', 'category', 'description', 'expected', 'actual',
         'explanation_source', 'source', 'tools')
KINDS = {'native', 'log', 'screenshot', 'video', 'attachment'}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def need(obj, *fields):
    for name in fields:
        require(isinstance(obj.get(name), str) and obj[name].strip(), '缺少有效字段 ' + name)


def unique(values, context):
    require(len(values) == len(set(values)), '重复的' + context)


def pairs(entries):
    unique([k for k, _ in entries], ' JSON 键')
    return dict(entries)


def read(path):
    return json.loads(path.read_text(encoding='utf-8'), object_pairs_hook=pairs)


def digest(path):
    h = sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 128), b''):
            h.update(chunk)
    return h.hexdigest()


def safe_file(root, value):
    require(isinstance(value, str) and not re.search(r'[:\\\x00-\x1f]|%[0-9a-fA-F]{2}', value),
            '路径非法 ' + str(value))
    path = root
    for part in value.split('/'):
        require(part not in ('', '.', '..'), '路径越界 ' + value)
        path /= part
        require(not path.is_symlink(), '禁止符号链接 ' + value)
    require(not path.exists() or path.is_file(), '非普通文件 ' + value)
    return path


def report_path(value):
    path = Path(value)
    if path.is_absolute():
        path = path.relative_to(Path.cwd())
    require(len(path.parts) >= 2 and path.parts[0] == 'reports', '仅允许当前项目 reports/ 下的路径')
    return safe_file(Path.cwd(), path.as_posix())


def write_new(path, text):
    """只发布完整的新文件。即使两次转换并发，也不覆盖已有结果。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile('w', encoding='utf-8', dir=path.parent, delete=False) as tmp:
        try:
            tmp.write(text)
            tmp.close()
            os.link(tmp.name, path)
        finally:
            Path(tmp.name).unlink(missing_ok=True)
    return path


def png_complete(buf):
    """核对 PNG 块边界和校验码，不能用文件头代替实际图像。"""
    if buf[:8] != b'\x89PNG\r\n\x1a\n':
        return False
    offset = 8
    image = False
    while offset + 12 <= len(buf):
        size = int.from_bytes(buf[offset:offset+4], 'big')
        kind = buf[offset+4:offset+8]
        end = offset + size + 8
        if end + 4 > len(buf) or crc32(buf[offset+4:end]) != int.from_bytes(buf[end:end+4], 'big'):
            return False
        if offset == 8:
            if kind != b'IHDR' or size != 13 or not all(buf[i:i+4] != bytes(4) for i in (16, 20)):
                return False
        elif kind == b'IDAT' and size:
            image = True
        elif kind == b'IEND':
            return image and not size and end + 4 == len(buf)
        offset = end + 4
    return False


def jpeg_complete(buf):
    """核对帧头、扫描头、至少一个压缩字节及结束标记，不解码像素。"""
    if buf[:2] != b'\xff\xd8' or buf[-2:] != b'\xff\xd9':
        return False
    offset = 2
    frame = False
    while offset + 4 <= len(buf):
        if buf[offset] != 0xff:
            return False
        marker = buf[offset+1]
        if marker == 0xff:
            offset += 1
            continue
        size = int.from_bytes(buf[offset+2:offset+4], 'big')
        end = offset + size + 2
        if size < 2 or end >= len(buf)-2:
            return False
        if 0xc0 <= marker <= 0xcf and marker not in (0xc4, 0xc8, 0xcc):
            frame = size >= 11 and size == 8 + 3 * buf[offset+9]
        if marker == 0xda:
            return frame and size >= 8 and size == 6 + 2 * buf[offset+4]
        offset = end
    return False


def files(data, root):
    problems = {}
    for art in data['artifacts']:
        name = art['path']
        path = safe_file(root, name)
        reason = ''
        if art['kind'] == 'screenshot':
            require(path.suffix.lower() in ('.png', '.jpg', '.jpeg'), '截图格式非法 ' + name)
        if not path.is_file():
            reason = '文件缺失'
        elif not path.stat().st_size:
            reason = '空文件'
        elif art.get('required') and not art.get('sha256'):
            reason = '必需附件缺少采集时的文件摘要'
        elif art.get('sha256') and digest(path) != art['sha256']:
            reason = '文件校验失败'
        elif art['kind'] == 'screenshot':
            with path.open('rb') as fp, mmap(fp.fileno(), 0, access=ACCESS_READ) as buf:
                complete = png_complete if path.suffix.lower() == '.png' else jpeg_complete
                if not complete(buf):
                    reason = '图片格式损坏或截断'
        if reason:
            problems[art['key']] = reason + ' · ' + name
    return problems


def unresolved(data):
    # 早期转换可能已丢失容器错误、清理冲突或重复登记，不能从已合并的摘要反推原始事实。
    problems = list(data.get('diagnostics', []))
    for art in data['artifacts']:
        if art['kind'] != 'native':
            continue
        if 'diagnostics' not in art:
            problems.append(art['path'] + ' · 旧摘要缺少批次核验记录，请使用原始证据重新转换')
        else:
            require(isinstance(art['diagnostics'], list), '批次核验记录格式不正确')
            problems.extend(art['path']+' · '+msg for msg in art['diagnostics'])
    return list(dict.fromkeys(problems))


def validate(data):
    require(data['schema_version'] == 2, '仅支持结果版本 1 和 2')
    need(data['run'], 'id', 'scope', 'time', 'source', 'tools')
    for field in ('cases', 'items', 'artifacts', 'attempts', 'issues', 'diagnostics'):
        require(isinstance(data.get(field, []), list), '不是数组 ' + field)
    for field in ('cases', 'items', 'artifacts'):
        for row in data[field]:
            need(row, 'key')
        unique([row['key'] for row in data[field]], field + ' 键')
    for case in data['cases']:
        need(case, 'case_id', 'source', 'title')
        require(case['key'] == local_key('c', case['source'], case['case_id']),
                '业务来源或编号与归属键不符 ' + case['case_id'])
        if case.get('commit') is not None:
            require(re.fullmatch(r'[0-9a-fA-F]{40}(?:[0-9a-fA-F]{24})?', case['commit']), '业务版本不完整')
    unique([(c['source'], c['case_id']) for c in data['cases']], '业务用例')
    cases = {c['key'] for c in data['cases']}
    items = {i['key']: i for i in data['items']}
    require({i['case'] for i in items.values() if i.get('case') is not None} == cases, '业务范围与测试项不符')
    for item in items.values():
        need(item, *CONTEXT, 'name')
        if item['availability'] not in ('not_implemented', 'not_applicable'):
            need(item, 'entry')
        if not item.get('entry'):
            require(item.get('case'), '缺少原生入口和业务身份')
        if item['availability'] in ('not_applicable', 'unknown'):
            need(item, 'reason')
        require(item['availability'] in AVAILABILITY, '未知适用状态')
    unique([item_key(i) for i in items.values()], '原生项身份')
    arts = {a['key']: a for a in data['artifacts']}
    unique([a['path'] for a in arts.values()], '附件路径')
    for art in arts.values():
        need(art, 'kind', 'path')
        require(art['kind'] in KINDS, '未知证据类型')
        require(type(art.get('required', False)) is bool, '附件必需标记须为布尔值')
        if 'sha256' in art:
            require(re.fullmatch('[0-9a-f]{64}', art['sha256']), '无效证据摘要')
    history = defaultdict(list)
    bindings = defaultdict(set)
    for a in data['attempts']:
        key = a['item']
        require(key in items and items[key]['availability'] in ('not_run', 'unknown'), '尝试不属于待验项')
        need(a, 'time')
        require(type(a['seq']) is int and a['seq'] > 0, '无效尝试序号')
        require(len([r for r in a['artifacts'] if r in arts and arts[r]['kind'] == 'native']) <= 1,
                '尝试引用多个原生结果')
        require(a['status'] in RESULTS and a['cleanup'] in CLEANUP, '未知执行或清理状态')
        require(a['mode'] in MODES, '未知辅助方式')
        require(a['started'] is None or type(a['started']) is bool, '无效启动事实')
        if a['status'] == 'skipped':
            require(a['started'] is False, '跳过不能计入启动')
        if a['status'] == 'passed':
            require(a['started'] is True, '未确认执行不能记通过')
        if a['status'] in ('failed', 'blocked', 'interrupted'):
            require(a.get('error') or a.get('description'), '缺少失败或中断说明')
        if a['mode'] == 'manual_assisted':
            require(a.get('manual_steps'), '未说明人工辅助步骤')
        if 'recovery' in a:
            proof = a['recovery']
            need(proof, 'time', 'description', 'evidence')
            require(a['cleanup'] in ('failed', 'unknown'), '无待核实的清理记录')
            require(proof['evidence'] in arts and arts[proof['evidence']]['kind'] != 'native',
                    '恢复凭据须为单独登记的附件')
        require(isinstance(a['artifacts'], list) and all(ref in arts for ref in a['artifacts']), '尝试引用未知附件')
        unique(a['artifacts'], '尝试内附件')
        for ref in a['artifacts']:
            art = arts[ref]
            if art['kind'] == 'native':
                require(key not in bindings[ref], '重试复用了旧原生证据')
                bindings[ref].add(key)
                for field in CONTEXT:
                    require(art.get(field) == items[key][field], '证据与测试项不符 ' + field)
                if 'matches' in art:
                    require(art['matches'].get(key) == evidence_binding(items[key], a),
                            '原生证据与项、序号或结果不一致 ' + art['path'])
        history[key].append(a)
    for ref, art in arts.items():
        if art['kind'] == 'native':
            unique(art['items'], '原生证据归属')
            require(set(art['items']) == bindings[ref], '原生证据归属不完整')
            require(art.get('format') in ('flutter', 'xctest', 'structured'), '原生证据格式不明')
            if 'matches' in art:
                require(set(art['matches']) == bindings[ref], '原生条目归属不完整')
    for key, attempts in history.items():
        attempts.sort(key=lambda a: a['seq'])
        require([a['seq'] for a in attempts] == list(range(1, len(attempts)+1)), key + ' 尝试序号重复或缺失')
    for issue in data.get('issues', []):
        require(any(i['target'] == issue['target'] for i in items.values()), '问题目标不属于本轮')
        need(issue, 'target', 'location', 'action', 'expected', 'actual', 'category')
        require(type(issue['count']) is int and issue['count'] > 0, '复现次数不正确')
        require(issue['evidence'] and set(issue['evidence']) <= set(arts), '问题证据不完整')
        for ref in issue['evidence']:
            if arts[ref]['kind'] == 'native':
                require(arts[ref]['target'] == issue['target'], '问题与原生证据目标不符')
    return history


def flutter(path, batch, notices):
    suites, tests, done = {}, {}, {}
    errors, output = defaultdict(list), defaultdict(list)
    ended = None
    began = False
    with path.open(encoding='utf-8') as stream:
        for line in stream:
            if not line.strip():
                continue
            event = json.loads(line, object_pairs_hook=pairs)
            if isinstance(event, list) and all('event' in x for x in event):
                continue  # flutter tool 通知，例如 test.startedProcess
            kind = event['type']
            require(ended is None, '同一文件含多批事件')
            if kind == 'start':
                require(not began, '重复启动事件')
                began = True
            elif kind == 'suite':
                suite = event['suite']
                require(suite['id'] not in suites, '重复的 suite.id')
                suites[suite['id']] = suite['path']
            elif kind == 'testStart':
                test = event['test']
                require(test['id'] not in tests, '重复的 test.id')
                tests[test['id']] = test
            elif kind in ('error', 'print', 'testDone'):
                tid = event['testID']
                require(tid in tests, '未知的 testID')
                require(tid not in done, '重复的测试终态或终态后事件')
                if kind == 'testDone':
                    done[tid] = event
                elif kind == 'error':
                    errors[tid].append(event['error'] + '\n' + event.get('stackTrace', ''))
                else:
                    output[tid].append(event['message'])
            elif kind == 'done':
                ended = event['success']
            elif kind not in ('group', 'allSuites', 'debug', 'message'):
                notices.append('未识别事件 ' + kind)
    if not began or type(ended) is not bool:
        notices.append('批次事件不完整')
    rows = []
    root = batch.get('project_root', '').replace('\\', '/').rstrip('/')
    for tid, test in tests.items():
        finish = done.get(tid, {})
        name = test['name']
        entry = suites[test['suiteID']].replace('\\', '/')
        outcome = finish.get('result')
        error = '\n'.join(errors[tid])
        if finish.get('hidden') is True or (name == 'loading '+entry and not test.get('groupIDs')):
            if outcome != 'success' or errors[tid]:
                notices.append('加载或生命周期异常 ' + name + ' ' + error)
            continue
        if root and entry.startswith(root+'/'):
            entry = entry[len(root)+1:]
        status = {'success': 'passed', 'failure': 'failed', 'error': 'failed'}.get(outcome, 'interrupted')
        if finish and (type(finish.get('skipped')) is not bool or type(finish.get('hidden')) is not bool):
            status = 'interrupted'
            notices.append('终态缺少跳过或隐藏标识 ' + name)
        elif finish.get('skipped') is True:
            status = 'skipped'
            error = error or test.get('metadata', {}).get('skipReason') or ''
        elif status == 'interrupted':
            error = error or '登记后缺少可信终态'
        if errors[tid] and status != 'failed':
            notices.append('原生错误与测试终态不符 ' + name + ' · ' + status)
        if finish.get('skipped') is True and outcome != 'success':
            notices.append('跳过标识与测试终态不符 ' + name + ' · ' + str(outcome))
        row = dict(name=name, entry=entry, status=status, error=error)
        if output[tid]:
            row['output'] = '\n'.join(output[tid])
        if status == 'failed':
            # 仅提取标准断言的成对行。原始错误（包括清理错误）始终完整保留。
            diff = re.search(r'(?m)^Expected: (.+)\n[ \t]*Actual: (.+)$', error)
            if diff:
                row.update(expected=diff[1], actual=diff[2])
        rows.append(row)
    if ended is True and any(r['status'] == 'failed' for r in rows):
        notices.append('批次与单条终态冲突')
    if ended is False and not any(r['status'] == 'failed' for r in rows):
        notices.append('批次报告失败，未能归属到单条测试')
    return rows


def xctest(path, batch, notices):
    data = read(path)
    device, = data['devices']
    require(device['deviceId'] == batch.get('native_device', batch['target']), '原生设备与目标不符')
    require(len(data.get('testPlanConfigurations', [])) <= 1, '多配置证据须先分别导出')
    rows = []

    def walk(node, bundle=None):
        kind = node['nodeType']
        name = node.get('name', kind)
        outcome = node.get('result')
        children = node.get('children', [])
        if kind == 'Test Case':
            status = {'Passed': 'passed', 'Failed': 'failed', 'Skipped': 'skipped'}.get(outcome, 'interrupted')
            messages = []
            for child in children:
                detail = child['nodeType']
                require(detail in ('Failure Message', 'Skip Message'), '无法归属子节点或内置重试')
                messages.append(child['name'])
                if status != ('failed' if detail == 'Failure Message' else 'skipped'):
                    notices.append('XCTest 消息与测试终态不符 ' + name + ' · ' + detail)
            if status == 'interrupted':
                messages.append('XCTest 缺少可信终态 ' + str(outcome))
                notices.append(name + ' · ' + messages[-1])
            rows.append(dict(entry=bundle, name=node['nodeIdentifier'], status=status,
                             error='\n'.join(messages)))
            return {status}
        if kind in ('Failure Message', 'Skip Message'):
            notices.append('XCTest 容器消息 ' + kind + ' · ' + name)
            return set()

        if kind.lower().endswith('test bundle'):
            bundle = name
        # 必须走完所有子树。由单条失败向上传播的 Failed 不额外阻断后续有效复跑。
        states = set()
        for child in children:
            states.update(walk(child, bundle))
        if outcome == 'Failed' and 'failed' not in states:
            notices.append('XCTest 容器失败，无法归属到单条测试 ' + name)
        elif outcome == 'Passed' and 'failed' in states:
            notices.append('XCTest 容器通过与子项失败冲突 ' + name)
        elif outcome == 'Skipped' and states - {'skipped'}:
            notices.append('XCTest 容器跳过与已执行子项冲突 ' + name)
        elif outcome not in ('Passed', 'Failed', 'Skipped'):
            notices.append('XCTest 容器缺少可信终态 ' + name + ' · ' + str(outcome))
        return states

    if not any(n['nodeType'] == 'Test Plan' for n in data['testNodes']):
        notices.append('XCTest 缺少测试计划节点')
    for node in data['testNodes']:
        walk(node)
    return rows


def native(path, batch, notices):
    kind = batch['format']
    if kind == 'flutter':
        return flutter(path, batch, notices)
    if kind == 'xctest':
        return xctest(path, batch, notices)
    require(kind == 'structured', '未知原生格式')
    doc = read(path)
    require(all(doc[k] == batch[k] for k in CONTEXT), '结构化结果来源与本批不符')
    for row in doc['results']:
        need(row, 'entry', 'name', 'status')
        require('started' in row, '结构化结果须有启动事实或 null')
    return doc['results']


def local_key(prefix, *parts):
    return prefix + sha256(json.dumps(parts, ensure_ascii=False).encode()).hexdigest()[:16]


def item_key(item):
    parts = [item.get(f, '') for f in IDENTITY]
    if not item.get('entry'):
        parts.append(item.get('case'))
    return local_key('i', *parts)


def evidence_binding(item, attempt):
    return dict(identity=item_key(item), case=item.get('case'),
                seq=attempt['seq'], status=attempt['status'], started=attempt['started'])


def redact(value, secrets):
    if isinstance(value, str):
        for secret in secrets:
            require(secret, '脱敏值不能为空')
            value = value.replace(secret, '[已遮盖]')
        return re.sub(r'(?i)\b(bearer\s+|(?:password|token|api[_-]?key|secret)\s*[=:]\s*)[^\s,;]+',
                      r'\1[已遮盖]', value)
    if isinstance(value, dict):
        return {k: '[已遮盖]' if re.fullmatch(r'(?i)(password|token|api[_-]?key|secret|authorization)', k)
                else redact(v, secrets) for k, v in value.items()}
    if isinstance(value, list):
        return [redact(v, secrets) for v in value]
    return value


def conditions(result, batch, pick):
    """不同来源只能补充事实。失败、未确认和人工动作不得被其他来源的默认值覆盖。"""
    sources = [('原生', result), ('批次', batch), ('选择项', pick)]
    clean = {label: row['cleanup'] for label, row in sources if 'cleanup' in row}
    modes = {row['mode'] for _, row in sources if 'mode' in row}
    require(set(clean.values()) <= CLEANUP and modes <= MODES, '未知清理或辅助方式')
    facts = set(clean.values())
    if 'failed' in facts:
        cleanup = 'failed'
    elif len(facts) == 1:
        cleanup = next(iter(facts))
    else:
        cleanup = 'unknown'
    steps = []
    for _, row in sources:
        value = row.get('manual_steps')
        if value:
            require(isinstance(value, (str, list)), '人工辅助步骤格式错误')
            steps.extend(value if isinstance(value, list) else [value])
    mode = 'host_assisted' if 'host_assisted' in modes else 'automated'
    info = dict(cleanup=cleanup, mode=mode)
    if steps or 'manual_assisted' in modes:
        info.update(mode='manual_assisted', manual_steps=steps)
    if any(row.get('pending') for _, row in sources):
        info['pending'] = True
    if len(facts) > 1:
        info['cleanup_sources'] = clean
    return info


def normalize(index, root):
    data = dict(schema_version=2, run=index['run'], items=[], cases=[], attempts=[],
                artifacts=[], issues=[], diagnostics=list(index.get('diagnostics', [])))
    artifacts = {}

    def attach(path, kind, **meta):
        location = safe_file(root, path)
        require(path not in artifacts, '重复登记附件或批次 ' + path)
        art = dict(key=local_key('f', path), kind=kind, path=path, **meta)
        if location.is_file():
            art['sha256'] = digest(location)
        data['artifacts'].append(art)
        artifacts[path] = art
        return art['key']

    for c in index.get('cases', []):
        data['cases'].append(dict(c, key=local_key('c', c['source'], c['case_id'])))
    for spec in index['items']:
        i = dict(spec)
        if i.get('case') is not None:
            n = i['case']
            require(type(n) is int and 0 <= n < len(data['cases']), '业务索引越界')
            i['case'] = data['cases'][n]['key']
        i.setdefault('availability', 'not_run')
        i['key'] = item_key(i)
        data['items'].append(i)

    for art in index.get('artifacts', []):
        require(art['kind'] != 'native', '原生文件随批次自动登记')
        attach(art['path'], art['kind'], required=art.get('required', False))
    for batch in index['batches']:
        need(batch, *CONTEXT, 'time', 'format')
        selected = {}
        for selection in batch['selected']:
            n = selection['index']
            require(type(n) is int and 0 <= n < len(data['items']), '选择索引越界')
            item = data['items'][n]
            require(all(item[k] == batch[k] for k in CONTEXT), '选择与批次目标不一致')
            identity = (item['entry'], item['name'])
            require(identity not in selected, '同批次入口和完整名无法区分，请按变体分批采集')
            selected[identity] = (item, selection)
        require(selected, '空选择')
        require(not batch.get('discovery'), '发现结果不能用于执行报告')
        by_name, notices, refs = defaultdict(list), [], []
        if batch['format'] == 'blocked':
            need(batch, 'reason')
        else:
            name = batch['path']
            ref = attach(name, 'native', format=batch['format'], matches={}, **{k: batch[k] for k in CONTEXT},
                         items=[i['key'] for i, _ in selected.values()])
            refs.append(ref)
            path = safe_file(root, name)
            if path.is_file():
                for row in native(path, batch, notices):
                    pair = (row['entry'], row['name'])
                    by_name[pair].append(row)
                    if pair not in selected:
                        notices.append('额外测试 ' + ' / '.join(pair))
                require(digest(path) == artifacts[name]['sha256'], '读取时原生文件已改变')
            else:
                notices.append('缺失原生文件')
            artifacts[name]['diagnostics'] = notices

        for pair, (item, pick) in selected.items():
            rows = by_name[pair]
            if batch['format'] == 'blocked':
                result = dict(status='blocked', error=batch['reason'], started=False)
            elif len(rows) != 1:
                reason = ('缺少测试终态' if not rows else '重复测试名称') + ' · ' + ' / '.join(pair)
                notices.append(reason)
                result = dict(status='interrupted', error=reason)
            else:
                result = rows[0]
            if batch['format'] == 'structured' and len(rows) == 1:
                require(item.get('variant', '') == result.get('variant', ''), '结构化变体不符')
            status = result['status']
            started = result.get('started', True if status == 'passed' else False if status == 'skipped' else None)
            if 'started' in pick:
                require(started is None or started is pick['started'], '启动事实矛盾')
                started = pick['started']
            evidence = refs + [artifacts[p]['key'] for p in pick.get('artifacts', [])]
            attempt = dict(item=item['key'], seq=pick['seq'], status=status, started=started,
                           error=result.get('error', ''), time=batch['time'], artifacts=evidence,
                           **conditions(result, batch, pick))
            if 'recovery' in pick:
                proof = pick['recovery']
                need(proof, 'time', 'description', 'evidence')
                require(proof['evidence'] in artifacts, '恢复凭据未登记')
                attempt['recovery'] = dict(time=proof['time'], description=proof['description'],
                                           evidence=artifacts[proof['evidence']]['key'])
            if result.get('output'):
                attempt['output'] = result['output']
            for field in NOTES:
                if field in pick or field in batch or field in result:
                    attempt[field] = pick.get(field, batch.get(field, result.get(field)))
            if status in ('failed', 'interrupted', 'blocked'):
                attempt.setdefault('category', '待定位')
                attempt.setdefault('phase', '启动前' if batch['format'] == 'blocked' else '未记录')
                if not attempt['error'] and not attempt.get('description'):
                    attempt['description'] = '原生终态未附错误详情，需核查原始证据'
            if refs:
                artifacts[name]['matches'][item['key']] = evidence_binding(item, attempt)
            data['attempts'].append(attempt)
    for issue in index.get('issues', []):
        data['issues'].append(dict(issue, evidence=[artifacts[p]['key'] for p in issue['evidence']]))
    data['diagnostics'] = unresolved(data)
    secrets = index.get('redact', [])
    require(isinstance(secrets, list) and all(isinstance(v, str) and v for v in secrets), '脱敏值须为非空文本数组')
    data = redact(data, secrets)
    require([a['path'] for a in data['artifacts']] == list(artifacts), '请先脱敏附件文件名并更新引用')
    validate(data)
    return data


def convert(source, destination):
    source, destination = report_path(source), report_path(destination)
    require(source.parent == destination.parent and destination.suffix == '.json', '结果须为同目录新 JSON')
    data = normalize(read(source), source.parent)
    require(all(a['path'] != destination.name for a in data['artifacts']), '输出与证据重名')
    return write_new(destination, json.dumps(data, ensure_ascii=False, indent=2)+'\n')


def cli(function, description):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument('--input', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    try:
        print(function(args.input, args.output))
    except (ValueError, KeyError, TypeError, OSError, IndexError, AttributeError) as error:
        parser.exit(2, '处理失败 ' + str(error) + '\n')


if __name__ == '__main__':
    cli(convert, __doc__)
