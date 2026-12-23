"""Read-only design checks on already validated V3/V4 cases.

Keep these checks outside the storage readers: historical cases must remain
readable for feedback, migration, export and unrelated incremental edits.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
import re
import unicodedata


@dataclass(frozen=True)
class Design:
    cid: str
    title: str
    platforms: frozenset
    pre: tuple
    steps: tuple
    point: str | None

    @classmethod
    def from_row(cls, row):
        def numbered(name):
            return tuple(re.sub(r"^\d+\.\s+", "", line.strip()) for line in row[name].splitlines())

        if isinstance(row["steps"], str):
            pre = numbered("precondition")
            steps = tuple(zip(numbered("steps"), numbered("expected")))
            platforms = set(row["tags"]) - {"destructive"}
        else:
            pre = tuple(row["precondition"])
            steps = tuple((s["action"], s["expected"]) for s in row["steps"])
            platforms = row["platforms"]
        return cls(row["case_id"], row["title"], frozenset(platforms), pre, steps,
                   row.get("functional_point_id"))


# A client label must introduce an instruction. A phone number, a sample
# filename or a platform list such as “PC 和移动端” is not a pair of clauses.
ALIASES = {
    "desktop": r"pc|desktop|电脑|桌面端|桌面客户端",
    "mobile": r"mobile|手机(?!号)|移动端|移动客户端",
    "web": r"web|网页端|浏览器端",
    "ios": r"ios", "android": r"android|安卓",
    "windows": r"windows", "macos": r"mac\s*os",
}
FAMILY = {"ios": "mobile", "android": "mobile", "windows": "desktop", "macos": "desktop"}
CLIENT = r"(?:" + "|".join(ALIASES.values()) + r")(?![a-z0-9_-])(?:\s*端)?"
LABEL = re.compile(
    r"(?:^|[,;。/、(\n])\s*(?:在|于)?\s*[【\[(]?\s*(" + CLIENT
    + r")\s*[】\])]?[\s:]*", re.I)
JOINT = re.compile(r"^(?:和|与|及|或|、|/|均|都|分别|同时|(?:上)?的)")
EXCLUSIVE = re.compile(
    rf"(?:仅|只)(?:限|需)?(?:在|对|由|适用于)?\s*{CLIENT}|"
    rf"{CLIENT}[\s:]*(?:可?跳过(?:本步|此步|该步|这一步|本操作|第|执行|$|[。;,])|"
    r"不(?:用|必|需|需要)执行|无需(?:执行|操作|此步)|不执行|专属|独有)", re.I)
BRANCH = re.compile(r"(?:按|根据|依)(?:所在|当前|不同|适用)?(?:平台|端|客户端|系统)(?:分别)?执行第")
CONDITIONS = re.compile(
    r"(?:如果|若|当|有权限|无权限|网络正常|文件存在|时).{0,100}否则|"
    r"(?:有权限|拥有权限).{0,80}[,;。\n]\s*无权限|网络正常.{0,80}[,;。\n]\s*(?:网络异常|断网)|"
    r"(?:根据|视)实际情况.{0,12}(?:成功|失败)|(?:^|[,;。\n])\s*(?:显示|返回|提示|操作)?成功或失败")
WHEN = re.compile(r"(?:^|[,;。\n])\s*([^,;。\n]{1,20}?(?<![同此实耗用届计小准定])时(?![间长区钟段刻序]))")
LINKED = re.compile(r"(?:跨端|跨设备|双端|多端|两端|跨平台)(?:联动|同步|协作|并发|对比|接力|验证)|"
                    r"另一端|同一(?:条)?(?:记录|任务|会话|对象).{0,8}(?:同步|刷新)")
WRITE = re.compile(r"创建|上传|编辑|发送|提交|修改|删除|保存|标记|新建")
OBSERVE = re.compile(r"刷新|回读|核对|同步|验证|检查|接收|续播")
JOINT_RUN = re.compile(rf"({CLIENT})\s*(?:和|与|及|、|/)\s*({CLIENT})\s*(?:均|各|分别|都)(?:独立)?执行", re.I)
TITLE = re.compile(r"^【([^】]+)】【([^】]+)】([^，]+)，")


def label_name(token):
    return next(k for k, expr in ALIASES.items()
                if re.fullmatch(rf"(?:{expr})(?:\s*端)?", token, re.I))


def normal(text):
    return unicodedata.normalize("NFKC", text).strip()


def parts(text):
    """Extract only explicit platform clauses, preserving their actual data."""
    matches = list(LABEL.finditer(text))
    for i, match in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        value = text[match.end():end].strip(" \t\n。;,")
        if match[0].startswith("(") and value.endswith(")"):
            value = value[:-1]
        if value and not JOINT.match(value):
            yield label_name(match[1]), value


def plain(text):
    text = normal(text)
    labels = list(parts(text))
    return labels[0][1] if len(labels) == 1 and LABEL.match(text) else text.strip("。;,")


def linked_roles(case):
    if LINKED.search(case.title) or any(LINKED.search(s) for s in case.pre):
        return True
    writers = set()
    for action, _ in case.steps:
        for end, text in parts(normal(action)):
            if writers - {end} and OBSERVE.search(text):
                return True
            if WRITE.search(text):
                writers.add(end)
    return False


def check_one(case, previous):
    """Yield (blocking, position, advice). Unchanged fields stay out of scope."""
    multi = len(case.platforms) > 1
    linked = linked_roles(case)
    same_scope = previous is not None and previous.platforms == case.platforms and linked_roles(previous) == linked
    pre_changed = not same_scope or previous.pre != case.pre
    steps_changed = not same_scope or previous.steps != case.steps

    if pre_changed and not linked:
        setups = {}
        for i, raw in enumerate(case.pre, 1):
            text = normal(raw)
            if multi and EXCLUSIVE.search(text) and re.search(r"跳过|执行第|不执行|无需执行", text):
                yield True, f"前置条件 {i}", "前置条件包含按端跳步，请拆分并在标题写明平台"
            for end, value in parts(text):
                other, j = setups.setdefault(value, (end, i))
                if other != end:
                    loc = str(i) if j == i else f"{j}、{i}"
                    yield True, f"前置条件 {loc}", "分端重复准备相同条件，共用内容只写一次"
            for match in JOINT_RUN.finditer(text):
                ends = {label_name(x) for x in match.groups()}
                required = {FAMILY.get(x, x) for x in ends}
                if not required <= case.platforms and "web" not in case.platforms:
                    yield True, f"前置条件 {i}", "分端执行范围与适用平台不一致，请核对平台或拆分"

    if not steps_changed:
        return
    actions = {}
    separate = {}
    paired = False
    changed = set()
    for i, (raw, result) in enumerate(case.steps, 1):
        action, expected = normal(raw), normal(result)
        where = f"步骤 {i}"
        if not same_scope or i > len(previous.steps) or previous.steps[i - 1] != (raw, result):
            changed.add(i)
        if i in changed and (CONDITIONS.search(expected) or len(set(WHEN.findall(expected))) > 1):
            yield True, where + " 预期", "同一步有不同条件或不确定结果，按分支拆分并在标题写明条件"
        targets = list(parts(expected))
        if i in changed and len({end for end, _ in targets}) > 1:
            if len({value for _, value in targets}) == 1:
                yield True, where + " 预期", "分端重复相同预期，请共用一份判据"
            elif linked:
                yield False, where + " 预期", "请核对联动时两端结果必须同时成立，互斥结果需拆分"
            else:
                yield True, where + " 预期", "分端预期不同，按平台拆分并在标题写明具体端"
        labels = list(parts(action))
        actors = {end for end, _ in labels}
        if i in changed and (BRANCH.search(action) or ((multi or len(actors) > 1) and EXCLUSIVE.search(action))):
            yield True, where + " 操作", "包含专属、跳过或按端跳转的步骤，请拆分并在标题写明平台"

        if len(actors) > 1:
            if i in changed and len({value for _, value in labels}) < len(actors):
                yield True, where + " 操作", "分端重复相同操作，请合并为一个通用动作"
            elif i in changed and not linked and any(re.search(r"然后|再点击|之后|接着|并(?:点击|选择|保存)", v)
                                                     for _, v in labels):
                yield False, where + " 操作", "疑似分端编排多步流程，请核对是否需要拆分"
            # Distinct gestures in one action may share a single expectation.
            continue
        if not labels and len(targets) == 1:
            labels = [(targets[0][0], action)]
        if not labels:
            continue
        end, value = labels[0]
        other, j, prior = actions.setdefault(value, (end, i, plain(expected)))
        if other != end and (i in changed or j in changed):
            paired = True
            if prior == plain(expected):
                yield True, f"步骤 {j}、{i}", "分端重复相同操作和预期，请合并为一个通用步骤"
            elif not linked:
                yield True, f"步骤 {j}、{i}", "相同操作的分端预期不同，请拆分并在标题写明平台"
        separate.setdefault(end, i)

    if linked or not changed.intersection(separate.values()):
        return
    if len(separate) > 1 and not paired:
        loc = "、".join(map(str, sorted(separate.values())))
        yield True, f"步骤 {loc}", "不同端分列操作。等价交互合写一步，独立流程拆分并标明平台，联动请明确跨端关系"
    elif multi and len(separate) == 1:
        yield False, f"步骤 {next(iter(separate.values()))}", "仅点名一个端，请核对其余端的操作及预期"


def related(cases, active):
    """Compare matching scenarios, keeping one neighbour per platform scope."""
    index = defaultdict(dict)
    for case in cases:
        match = TITLE.match(case.title)
        if not match or linked_roles(case):
            continue
        category, scene, operation = match.groups()
        actor = LABEL.match(normal(scene))
        named = label_name(actor[1]) if actor else None
        if (case.cid in active and named and FAMILY.get(named, named) not in case.platforms
                and "web" not in case.platforms):
            yield "端" in actor[1], case.cid, "标题中的平台与适用端不一致，请核对是否为辅助设备"
        scenario = normal(scene)[actor.end():].strip(" ·-") if actor else normal(scene)
        key = case.point, category, scenario, plain(operation), tuple(plain(a) for a, _ in case.steps)
        setup = tuple(map(plain, case.pre))
        results = tuple(plain(e) for _, e in case.steps)
        scope = case.platforms, named
        group = index[key]
        for (platforms, end), (other, other_setup, other_results) in group.items():
            if other not in active and case.cid not in active:
                continue
            pair = f"{other}、{case.cid}"
            if scope == (platforms, end):
                if results != other_results:
                    yield True, pair, "相同操作存在不同判据，标题第二段须区分条件并核对适用范围"
                continue
            distinct_os = named in FAMILY and end in FAMILY and named != end and FAMILY[named] == FAMILY[end]
            if not platforms.isdisjoint(case.platforms) and not distinct_os:
                continue
            if setup == other_setup and results == other_results:
                yield True, pair, "各端内容重复，请核对后合并为一条共用用例"
            elif results != other_results and not (named and end):
                yield True, pair, "相同操作按端拆分且预期不同，标题第二段须分别标明具体端"
        if scope not in group or case.cid in active:
            group[scope] = case.cid, setup, results


def check_design(rows, before=None):
    """Only design changes participate in incremental checks. Never mutate a row."""
    cases = [Design.from_row(row) for row in rows]
    old = before or {}
    active = set()
    errors, warnings = [], []
    for case in cases:
        previous = Design.from_row(old[case.cid]) if case.cid in old else None
        if case == previous:
            continue
        active.add(case.cid)
        for blocking, where, advice in check_one(case, previous):
            (errors if blocking else warnings).append(f"{case.cid} {where} {advice}")
    if active:
        for blocking, pair, advice in related(cases, active):
            (errors if blocking else warnings).append(f"{pair} {advice}")
    return errors, warnings
