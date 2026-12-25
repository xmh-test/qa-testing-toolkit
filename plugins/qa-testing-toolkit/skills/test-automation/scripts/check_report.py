#!/usr/bin/env python3
"""校验报告结构、证据和可复算统计。测试失败不代表报告损坏。"""
import argparse
from html.parser import HTMLParser
import json
from pathlib import Path
from urllib.parse import unquote, urlsplit

from normalize_results import files, pairs, report_path, require, safe_file, unresolved
from render_html import page


class Inspect(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []
        self.data = None
        self.inside = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'script' and attrs.get('id') == 'results':
            require(self.data is None, '嵌入数据重复')
            self.inside = True
        if tag in ('a', 'img'):
            if tag == 'a':
                require(attrs.get('target') == '_blank' and
                        {'noopener', 'noreferrer'} <= set(attrs.get('rel', '').split()), '链接保护缺失')
            self.links.append(attrs['href' if tag == 'a' else 'src'])

    def handle_data(self, data):
        if self.inside:
            self.data = json.loads(data, object_pairs_hook=pairs)

    def handle_endtag(self, tag):
        if tag == 'script':
            self.inside = False


def check(path):
    path = report_path(path)
    html = path.read_text(encoding='utf-8')
    parser = Inspect()
    parser.feed(html)
    parser.close()
    require(parser.data is not None, '缺少嵌入结果，请用原摘要重建')
    errors = list(files(parser.data, path.parent).values())
    if 'legacy_issues' not in parser.data:
        errors.extend(unresolved(parser.data))
    for href in parser.links:
        url = urlsplit(href)
        require(not (url.scheme or url.netloc or url.query or url.fragment), '非法链接 ' + href)
        target = safe_file(path.parent, unquote(url.path))
        if not target.is_file():
            errors.append('缺失链接 ' + href)
    if page(parser.data, path.parent) != html:
        errors.append('报告内容、链接或统计与可复算结果不一致')
    return errors, len(parser.links)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('report', type=Path)
    args = parser.parse_args()
    try:
        problems, count = check(args.report)
    except (OSError, KeyError, TypeError, ValueError, AttributeError, IndexError) as error:
        parser.exit(2, str(error)+'\n')
    if problems:
        parser.exit(1, '\n'.join(problems)+'\n')
    print(f'报告与 {count} 个本地链接检查通过。未判定业务成败。')
