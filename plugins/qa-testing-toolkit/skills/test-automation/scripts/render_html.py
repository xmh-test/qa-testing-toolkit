#!/usr/bin/env python3
"""只读版本 1 或 2 的脱敏数据，生成可离线查看的新报告。"""
from collections import Counter, defaultdict
from html import escape
import json
from urllib.parse import quote

from normalize_results import (cli, files, local_key, read, redact, report_path, require,
                               unique, unresolved, validate, write_new)


STATUS = dict(passed='通过', failed='失败', interrupted='中断', skipped='跳过', blocked='阻塞',
              unknown='待核实', not_run='未执行', not_implemented='未实现', not_applicable='不适用')
CLEAN = dict(done='已完成', failed='清理失败', not_required='无需清理', unknown='清理待核实')
MODE = dict(automated='自动', host_assisted='宿主辅助', manual_assisted='人工辅助')
MISSING = '历史未记录'


def historical(old):
    """旧摘要只按原编号与原平台分组，不补设备、版本和清理事实。"""
    platforms = old['platforms']
    require(platforms, '旧报告未记录平台')
    unique(platforms, '历史平台')
    unique([c['case_id'] for c in old['cases']], '历史编号')
    data = dict(schema_version=2, run=dict(id=old.get('title') or '历史报告', scope='历史范围',
                                          time=MISSING, source=MISSING, tools=MISSING),
                cases=[], items=[], attempts=[], artifacts=[], legacy_issues=old.get('issues', []),
                diagnostics=['历史未记录设备、业务版本或清理证明，仅展示原记录'])
    keys = {}
    histories = defaultdict(int)
    for c in old['cases']:
        case = dict(c, key=local_key('c', MISSING, c['case_id']), source=MISSING)
        data['cases'].append(case)
        for platform in platforms:
            availability = c.get('availability', {}).get(platform, 'not_implemented')
            reason = c.get('notes', {}).get(platform, '')
            if availability == 'covered':
                reason = '历史仅关联用例，未独立验证 ' + str(reason)
            if availability == 'blocked':
                reason = '环境前置阻塞 ' + str(reason)
                availability = 'unknown'
            key = local_key('legacy', c['case_id'], platform)
            item = dict(key=key, case=case['key'], module=c.get('module'), name=c['case_id'],
                        entry=MISSING, project=MISSING, framework=MISSING, target=platform,
                        device=MISSING, reason=reason or MISSING,
                        availability='not_run' if availability == 'covered' else availability)
            keys[c['case_id'], platform] = item
            data['items'].append(item)
    arts = {}
    for attempt in old.get('attempts', []):
        i = keys[attempt['case_id'], attempt['platform']]
        i.update(availability='not_run')
        key = i['key']
        histories[key] += 1
        refs = []
        for kind in ('log', 'screenshot'):
            path = attempt.get(kind)
            if path:
                arts.setdefault(path, dict(key=local_key('file', path), path=path, kind=kind))
                refs.append(arts[path]['key'])
        data['attempts'].append(dict(attempt, item=key, seq=histories[key], time=attempt.get('timestamp') or MISSING,
                                     cleanup='unknown', mode=attempt.get('automation_mode', 'automated'), artifacts=refs))
    data['artifacts'] = list(arts.values())
    return data


def analyze(data, root):
    histories = validate(data)
    errors = files(data, root)
    arts = {art['key']: art for art in data['artifacts']}
    definitions = {c['key']: c for c in data['cases']}
    rows = []
    for item in data['items']:
        case = definitions.get(item.get('case'), {})
        history = histories[item['key']]
        last = history[-1] if history else {}
        status = last.get('status', item['availability'])
        refs = last.get('artifacts', [])
        limits = []
        if item['availability'] == 'unknown' or case.get('pending') or last.get('pending') or item.get('pending'):
            limits.append('业务依据或适用性待核实')
        if status == 'passed' and last.get('error'):
            limits.append('原生通过与错误信息冲突')
        if last.get('mode') == 'manual_assisted' or last.get('manual_steps'):
            limits.append('需人工补做或确认')
        for previous in history:
            if previous['cleanup'] in ('failed', 'unknown'):
                ref = previous.get('recovery', {}).get('evidence')
                if not ref or ref in errors or not arts[ref].get('sha256'):
                    limits.append(f"第 {previous['seq']} 次{CLEAN[previous['cleanup']]}，验收待处理")
        if status == 'passed' and not any(arts[r]['kind'] == 'native' and arts[r].get('sha256')
                                          and arts[r].get('matches') and 'diagnostics' in arts[r] and r not in errors
                                          for r in refs):
            limits.append('缺少可信原生证据')
        for ref in refs:
            evidence = arts[ref]
            if evidence['kind'] == 'native' and evidence.get('diagnostics'):
                limits.append('当前原生批次有未解决的诊断，验收待处理 · ' + evidence['path'])
        if any(r in errors and arts[r].get('required') for r in refs):
            limits.append('必需附件不可用')
        if data.get('run', {}).get('pending'):
            limits.append('范围待核实')
        rows.append(dict(case=item.get('case'), framework=item['framework'], target=item['target'],
                         module=item.get('module') or case.get('module') or '未指定', status=status,
                         count=len(history), started=sum(a['started'] is True for a in history),
                         retry=status == 'passed' and any(a['status'] == 'failed' for a in history[:-1]),
                         ok=status == 'passed' and not limits, limits=limits))
    return rows, histories, errors


def totals(rows, unresolved=False):
    active = [r for r in rows if r['status'] != 'not_applicable']
    cases = {r['case'] for r in rows if r['case']}
    covered = {r['case'] for r in active if r['case']} - {r['case'] for r in active if not r['ok']}
    return dict(cases=len(cases), complete=len(covered), native=sum(not r['case'] for r in rows),
                native_ok=sum(not r['case'] and r['ok'] for r in rows),
                required=len(active), attempts=sum(r['count'] for r in rows),
                started=sum(r['started'] for r in rows), statuses=dict(Counter(r['status'] for r in rows)),
                accepted=bool(active) and all(r['ok'] for r in active) and not unresolved)


def esc(v):
    if isinstance(v, (list, dict)):
        v = json.dumps(v, ensure_ascii=False, indent=2)
    return escape(str(v), quote=True)


def embedded(data):
    return (json.dumps(data, ensure_ascii=False, allow_nan=False).replace('&', '\\u0026')
            .replace('<', '\\u003c').replace('>', '\\u003e'))


def fields(d, labels):
    return ''.join('<dt>'+label+'</dt><dd>'+esc(d[k])+'</dd>'
                   for k, label in labels.items() if d.get(k) not in (None, '', []))


STYLE = """
*{box-sizing:border-box}body{font:15px/1.65 system-ui;color:#1b3041;background:#f3f6f8;margin:0}
main{max-width:1080px;margin:auto;padding:26px 16px 90px;overflow-wrap:anywhere}
header,.case,section{border:1px solid #d8e1e6;background:white;padding:16px 20px;margin-bottom:12px;border-radius:10px}
header{background:#102e41;color:#f8fbff}h1,h2,h3,p,dl{margin:6px 0}h2{font-size:1.08rem}
nav{display:flex;gap:8px;flex-wrap:wrap;margin:16px 0}input,select{border:1px solid #bfced6;border-radius:6px;
min-width:110px;max-width:100%;flex:1;padding:9px;color:inherit;background:white;font:inherit}
summary{cursor:pointer;font-weight:650}dl{display:grid;grid-template-columns:minmax(76px,16%) 1fr;gap:4px}
dd,pre{margin:0;white-space:pre-wrap;overflow-wrap:anywhere}dt{color:#53697b}a{color:#126198}
article{padding:12px 0;border-top:1px solid #e1e8eb;margin-top:12px}.warn{color:#973415}
b{color:#8e480f;margin-right:8px}.passed{color:#137055}.failed{color:#b02e28}
#counts{font-weight:600;line-height:2}small{color:#5d6e7c}#verdict{font-weight:600;color:#ffe39e}
"""
FILTER = """
const rows=JSON.parse(document.querySelector('#rows').textContent);
const labels=JSON.parse(document.querySelector('#labels').textContent);
const cards=Array.from(document.querySelectorAll('.case'));
const controls=Array.from(document.querySelectorAll('select'));
const query=document.querySelector('input');
const counts=document.querySelector('#counts');
function update(){
 const visible=rows.filter((r,n)=>{
   const show=controls.every(c=>!c.value||c.value===r[c.id])&&
     cards[n].textContent.toLowerCase().includes(query.value.trim().toLowerCase());
   cards[n].hidden=!show;
   return show;
 });
 const active=visible.filter(r=>r.status!=='not_applicable');
 const cases=new Set(visible.map(r=>r.case).filter(Boolean));
 const complete=new Set(active.map(r=>r.case).filter(Boolean));
 active.filter(r=>!r.ok).forEach(r=>complete.delete(r.case));
 const native=visible.filter(r=>!r.case);
 const sum=k=>visible.reduce((n,r)=>n+r[k],0);
 const state=Object.entries(labels).map(([k,v])=>[v,visible.filter(r=>r.status===k).length])
   .filter(pair=>pair[1]).map(pair=>pair.join(' '));
 counts.textContent=['可见范围 '+visible.length+' / '+rows.length,'业务完整通过 '+complete.size+' / '+cases.size,
   '无编号通过 '+native.filter(r=>r.ok).length+' / '+native.length,'待验 '+active.length,
   '累计尝试 '+sum('count'),'测试体启动 '+sum('started'),...state].join('　');
}
controls.forEach(c=>c.addEventListener('change',update));
query.addEventListener('input',update);
update();
"""


def page(data, root):
    rows, history, errors = analyze(data, root)
    run = data['run']
    diagnostics = unresolved(data)
    arts = {a['key']: a for a in data['artifacts']}
    defs = {c['key']: c for c in data['cases']}
    missing_required = any(arts[k].get('required') for k in errors)
    stats = totals(rows, bool(diagnostics) or missing_required)
    verdict = '本轮待验项全部通过' if stats['accepted'] else '本轮未达到完整通过条件'

    def link(ref):
        if ref in errors:
            return '<p class="warn">'+esc(errors[ref])+'</p>'
        path = arts[ref]['path']
        return ('<p><a rel="noopener noreferrer" target="_blank" href="'+esc(quote(path, safe='/'))+'">'
                +esc(path)+'</a></p>')

    def show_attempt(a):
        start = {True: '已启动', False: '未启动', None: '启动未知'}[a['started']]
        mode = 'manual_assisted' if a.get('manual_steps') else a['mode']
        line = ' · '.join([f"第 {a['seq']} 次", STATUS[a['status']], start, MODE[mode], CLEAN[a['cleanup']]])
        detail = fields(a, dict(run_id='轮次', time='时间', source='源码', tools='工具', phase='阶段',
                                expected='预期', actual='实际', error='原生信息或中断原因',
                                output='原生输出', category='问题分类', cleanup_sources='清理状态冲突',
                                description='研判与说明', explanation_source='说明来源', manual_steps='辅助步骤'))
        links = ''.join(map(link, a['artifacts']))
        if 'recovery' in a:
            proof = a['recovery']
            detail += fields(proof, dict(time='恢复核验时间', description='恢复核验记录'))
            links += link(proof['evidence'])
        return '<article><strong>'+line+'</strong><dl>'+detail+'</dl>'+links+'</article>'

    parts = ['<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">',
             '<meta name="viewport" content="width=device-width,initial-scale=1">',
             '<title>'+esc(run['id'])+' · 本地测试报告</title><style>'+STYLE+'</style></head><body>']
    for name, obj in [('results', data), ('rows', rows), ('labels', STATUS), ('totals', stats)]:
        parts.append('<script type="application/json" id="'+name+'">'+embedded(obj)+'</script>')
    parts += ['<main><header><div>本地测试报告　'+esc(run['time'])+'</div><h1>'+esc(run['id'])+'</h1>',
              '<p>'+esc(run['scope'])+'</p><div id="verdict">'+verdict+' · 全范围</div>',
              '<div>'+esc(run['source'])+'　'+esc(run['tools'])+'</div></header>']
    warnings = [*diagnostics, *errors.values()]
    if warnings:
        parts.append('<section class="warn"><h2>需核对</h2>'+''.join('<p>'+esc(s)+'</p>' for s in warnings)+'</section>')
    parts.append('<nav>')
    for field, label in [('framework', '框架'), ('target', '目标'), ('module', '模块'), ('status', '状态')]:
        options = sorted({r[field] for r in rows})
        parts.append(f'<select id="{field}" aria-label="{label}"><option value="">全部{label}</option>')
        for opt in options:
            text = STATUS[opt] if field == 'status' else opt
            parts.append('<option value="'+esc(opt)+'">'+esc(text)+'</option>')
        parts.append('</select>')
    parts += ['<input placeholder="名称、编号或错误" aria-label="关键词"></nav>',
              '<section id="counts">待验 '+str(stats['required'])+'　累计尝试 '+str(stats['attempts'])+
              '　测试体启动 '+str(stats['started'])+'　'+
              '　'.join(STATUS[k]+' '+str(n) for k, n in stats['statuses'].items())+'</section>']
    for item, row in zip(data['items'], rows):
        case = defs.get(row['case'], {})
        attempts = history[item['key']]
        status = row['status']
        name = ' · '.join(filter(None, [case.get('case_id'), item['name'], item['framework'],
                                         item['target'], item.get('variant'), row['module']]))
        parts += ['<details class="case"><summary><b class="'+status+'">'+
                  ('复跑通过' if row['retry'] else STATUS[status])+'</b>'+esc(name)+
                  ' <small> · '+str(row['count'])+' 次'+(' · 待处理' if row['limits'] else '')+'</small></summary>']
        if row['limits']:
            parts.append('<p class="warn">'+esc(' · '.join(row['limits']))+'</p>')
        if attempts:
            parts.append(show_attempt(attempts[-1]))
        parts.append('<dl><dt>模块</dt><dd>'+esc(row['module'])+'</dd>'+
                     fields(item, dict(project='工程', entry='入口', device='设备', reason='范围说明'))+
                     fields(case, dict(title='业务标题', source='业务来源', commit='业务版本', steps='步骤', expected='业务预期'))+
                     '</dl>')
        if len(attempts) > 1:
            parts.append('<details><summary>历史尝试 '+str(len(attempts)-1)+'</summary>'+
                         ''.join(map(show_attempt, reversed(attempts[:-1])))+'</details>')
        parts.append('</details>')
    if arts:
        parts.append('<section><details><summary>本轮附件（含批次证据）</summary>'+''.join(map(link, arts))+'</details></section>')
    for issue in data.get('issues', []):
        parts.append('<section><h2>本地问题</h2><dl>'+fields(issue, dict(target='目标', location='位置', action='动作',
                     expected='预期', actual='实际', count='复现次数', category='当前分类'))+'</dl>'+
                     ''.join(map(link, issue['evidence']))+'</section>')
    if data.get('legacy_issues'):
        parts.append('<section><h2>历史问题</h2><pre>'+esc(data['legacy_issues'])+'</pre></section>')
    parts.append('</main><script>'+FILTER+'</script></body></html>')
    return '\n'.join(parts)+'\n'


def render(source, destination):
    source, destination = report_path(source), report_path(destination)
    require(source.parent == destination.parent and destination.suffix == '.html', '使用同目录新 HTML')
    raw = read(source)
    data = redact(historical(raw) if raw['schema_version'] == 1 else raw, [])
    require(all(a['path'] != destination.name for a in data['artifacts']), '输出与证据重名')
    return write_new(destination, page(data, source.parent))


if __name__ == '__main__':
    cli(render, __doc__)
