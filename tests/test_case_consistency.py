"""Synthetic design checks, including the real authoring and review commands."""
import copy
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from test_manual_v4 import CONTRACT, EXPORT, GEN, REVIEW, fixture, snapshot, write
from case_consistency import check_design
from check_case_update import compare
from generate_cases import generate
from test_case_contract import ValidationError, read_input


def draft(*steps, number=1, **overrides):
    row = dict(case_id=f"TC-REC-{number:04}", title="【记录管理】【已有记录】导出记录，生成文件",
               case_type="功能用例", priority="P1", platforms=["desktop", "mobile"],
               destructive=False, precondition=["已登录"],
               steps=[{"action": a, "expected": e} for a, e in steps])
    return {**row, **overrides}


def cli(tool, *args, code=0, stdin=None):
    run = subprocess.run([sys.executable, str(tool), *map(str, args)], text=True,
                         input=stdin, capture_output=True)
    if run.returncode != code:
        raise AssertionError((run.returncode, run.stdout, run.stderr))
    return run


class DesignRules(unittest.TestCase):
    def test_whole_flow_keeps_stages_multiple_checks_and_repeated_observation(self):
        row = draft(("打开列表", "显示已有记录"), ("点击导出", "打开选择面板"),
                    ("选择记录", "已选数量为 1"), ("确认", "任务创建"),
                    ("刷新列表", "任务完成\n文件名和大小均正确"),
                    ("退出再登录", "会话已恢复"), ("刷新列表", "记录仍在且文件可读"))
        self.assertEqual(check_design([row]), ([], []))

    def test_common_gesture_and_environment_are_not_two_flows(self):
        row = draft(("PC端点击选择图标，移动端长按记录", "进入多选状态，已选数量为 1"),
                    ("点击确认", "记录已选中"),
                    precondition=["PC 端使用鼠标", "移动端使用触摸屏", "两端分别执行"])
        self.assertEqual(check_design([row]), ([], []))

    def test_deterministic_checkpoints_do_not_trigger_conditional_split(self):
        for result in ("权限不足时禁止修改，同时显示具体原因", "网络正常时不显示网络异常提示",
                       "上传耗时正确，开始时间和结束时间可见", "进度页不出现成功或失败提示",
                       "记录已保存，PC 和移动端均显示同一条记录"):
            with self.subTest(result=result):
                self.assertEqual(check_design([draft(("提交", result))]), ([], []))

    def test_duplicate_preconditions_steps_and_results(self):
        for row, field in [
            (draft(("执行导出", "成功"), precondition=["PC 端：已登录。", "在手机端已登录"]), "前置条件 1、2"),
            (draft(("pc端上传文件", "已完成"), ("移动端上传文件", "已完成")), "步骤 1、2"),
            (draft(("【电脑端】打开列表", "PC 端显示记录"), ("手机端：打开列表。", "移动端显示记录")), "步骤 1、2"),
            (draft(("PC端导出；移动端导出", "成功")), "步骤 1 操作"),
            (draft(("导出", "PC端：已完成\n移动端：已完成")), "步骤 1 预期"),
            (draft(("导出", "PC端已完成"), ("导出", "手机端已完成")), "步骤 1、2"),
        ]:
            with self.subTest(row=row):
                errors, _ = check_design([row])
                self.assertIn("TC-REC-0001 " + field, str(errors))
                self.assertIn("重复", str(errors))

    def test_same_action_different_outcome_requires_split_not_deduplication(self):
        row = draft(("PC端导出", "保存到目录"), ("移动端导出", "打开分享面板"))
        errors, _ = check_design([row])
        self.assertIn("拆分", str(errors))
        self.assertNotIn("合并", str(errors))

    def test_branch_in_one_intermediate_expectation_cannot_be_hidden_by_final_success(self):
        for result in ("PC端显示弹窗，移动端显示底部面板", "Android 提示授权，iOS 直接保存",
                       "有权限时允许删除，无权限时禁止删除", "网络正常时上传成功，断网时提示失败",
                       "文件存在时覆盖，不存在时新建", "若已授权则保存，否则返回",
                       "在线时可以提交，离线时不能提交", "反馈（PC端显示弹窗，移动端显示卡片）",
                       "根据实际情况显示成功或失败"):
            with self.subTest(result=result):
                row = draft(("打开", "可选择"), ("提交", result), ("返回", "列表可见"),
                            platforms=["mobile"] if "PC" not in result else ["desktop", "mobile"])
                errors, _ = check_design([row])
                self.assertIn("步骤 2 预期", str(errors))
                self.assertIn("拆分", str(errors))

    def test_skip_exclusive_and_independent_flows(self):
        for action in ("仅 PC 端：点击菜单", "手机跳过本步", "打开详情，移动端无需执行",
                       "完成后按所在端执行第 2 或第 3 步", "编辑只在电脑执行"):
            with self.subTest(action=action):
                errors, _ = check_design([draft((action, "出现列表"))])
                self.assertIn("步骤 1 操作", str(errors))
        flow = draft(("PC端打开窗口", "显示菜单"), ("PC端选择导出", "文件已保存"),
                     ("移动端打开详情", "显示工具栏"), ("移动端分享记录", "显示分享面板"))
        self.assertIn("拆分", str(check_design([flow])[0]))
        skip = draft(("导出记录", "导出完成"), precondition=["移动端跳过第 1 步"])
        self.assertIn("前置条件 1", str(check_design([skip])[0]))
        split = draft(("Android 提交，iOS 跳过本步", "保存成功"), platforms=["mobile"])
        self.assertIn("拆分", str(check_design([split])[0]))
        self.assertFalse(check_design([draft(("点击「跳过」", "进入列表"))])[0])

    def test_linked_roles_are_not_parallel_variants(self):
        row = draft(("电脑端创建记录", "显示新记录"), ("手机端刷新列表", "出现同一条记录"),
                    title="【记录管理】【跨端同步】电脑创建记录，手机刷新后可见")
        self.assertEqual(check_design([row]), ([], []))
        row["steps"][0]["expected"] = "有权限时新建，无权限时禁止新建"
        self.assertTrue(check_design([row])[0])
        linked = draft(("电脑上传记录", "生成编号"), ("手机刷新并核对编号", "编号相同"),
                       title="【记录管理】【同一账号两端登录】电脑上传，手机刷新后可见")
        self.assertEqual(check_design([linked]), ([], []))
        parallel = draft(("PC端导出", "导出成功"), ("手机端导出", "导出成功"),
                         precondition=["跨端：两端分别使用独立账号和隔离数据"])
        self.assertIn("重复", str(check_design([parallel])[0]))

    def test_distinct_conditions_require_distinct_scenarios(self):
        a = draft(("保存记录", "更新成功"), precondition=["具备编辑权限"],
                  title="【记录管理】【已登录】保存记录，更新成功")
        b = draft(("保存记录", "提示无权修改"), number=2, precondition=["仅有读取权限"],
                  title="【记录管理】【已登录】保存记录，提示无权修改")
        self.assertIn("区分条件", str(check_design([a, b])[0]))
        a["title"] = a["title"].replace("已登录", "允许编辑")
        b["title"] = b["title"].replace("已登录", "只读权限")
        self.assertEqual(check_design([a, b]), ([], []))

    def test_phone_numbers_filenames_and_shared_platform_lists(self):
        row = draft(("打开 Windows 共享地址", "允许读取手机相册样本"),
                    ("输入手机号", "手机号输入框已更新"),
                    ("核对 ios-sample 和 PC-demo", "显示相同文件大小"),
                    precondition=["PC 和移动端分别执行", "PC、手机均已登录"])
        self.assertEqual(check_design([row]), ([], []))
        row["platforms"] = ["desktop"]
        self.assertIn("适用平台", str(check_design([row])[0]))

    def test_explicit_label_without_a_second_role_is_a_hint(self):
        errors, warnings = check_design([draft(("PC端点击菜单", "显示列表"))])
        self.assertEqual(errors, [])
        self.assertIn("步骤 1", str(warnings))
        self.assertEqual(check_design([draft(("PC端点击菜单", "显示列表"), platforms=["desktop"])]),
                         ([], []))

    def test_split_siblings_need_specific_titles_and_must_not_be_duplicates(self):
        a = draft(("导出记录", "保存到目录"), platforms=["desktop"])
        b = draft(("导出记录", "打开分享面板"), number=2, platforms=["mobile"])
        self.assertIn("标题", str(check_design([a, b])[0]))
        a["title"] = "【记录管理】【PC端已有记录】导出记录，保存到目录"
        b["title"] = "【记录管理】【移动端已有记录】导出记录，打开分享面板"
        self.assertEqual(check_design([a, b]), ([], []))
        b["steps"] = copy.deepcopy(a["steps"])
        self.assertIn("重复", str(check_design([a, b])[0]))
        b["platforms"] = ["desktop"]
        self.assertIn("适用端", str(check_design([b])[0]))


class EntryPointTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.module = self.root / "样例" / "记录"
        self.first = self.module / "cases" / "TC-REC-0001.json"
        self.valid = draft(("打开记录", "显示详情"), ("导出记录", "导出成功"))
        self.bad = draft(("PC端导出记录", "导出成功"), ("移动端导出记录", "导出成功"))

    def create(self, rows):
        return generate(self.root, "样例", "记录", rows, module_code="REC")

    def test_generation_preflight_and_actual_write_reject_the_same_bad_batch(self):
        args = ["--root", self.root, "--project", "样例", "--module", "记录",
                "--module-code", "REC", "--put", "-"]
        invalid = dict(self.bad)
        invalid.pop("case_id")
        for flags in (["--dry-run"], []):
            run = cli(GEN / "generate_cases.py", *args, *flags, code=1,
                      stdin=json.dumps([self.valid, invalid]))
            self.assertIn("TC-REC-0002 步骤 1、2", run.stderr)
            self.assertFalse(self.module.exists())
        no_id = dict(self.valid)
        no_id.pop("case_id")
        generated = json.loads(cli(GEN / "generate_cases.py", *args, stdin=json.dumps(no_id)).stdout)
        self.assertEqual(generated["ids"], ["TC-REC-0001"])
        original = snapshot(self.root)
        with self.assertRaisesRegex(ValidationError, "重复"):
            self.create([self.bad])
        self.assertEqual(snapshot(self.root), original)

    def test_review_module_single_json_and_export_leave_history_intact(self):
        self.create([self.valid])
        write(self.first, self.bad)
        original = snapshot(self.root)
        for entry in (self.first, self.module, self.module / "module.json"):
            for tool in (CONTRACT, REVIEW):
                with self.subTest(entry=entry, tool=tool):
                    report = json.loads(cli(tool, entry, "--json", code=1).stdout)
                    self.assertIn("TC-REC-0001 步骤 1、2", str(report["errors"]))
                    self.assertEqual(report["cases"], [self.bad])
        details = cli(REVIEW, self.module, "--details", code=1)
        self.assertIn("PC端导出记录", details.stdout)
        self.assertIn("重复", details.stderr)
        self.assertEqual(json.loads(cli(EXPORT, self.module, "--json").stdout)["cases"], [self.bad])
        self.assertEqual(snapshot(self.root), original)

    def test_clarification_survives_generation_update_and_review(self):
        self.create([self.valid])
        before = shutil.copytree(self.module, self.root / "before")
        change = draft(("PC端打开记录", "显示详情"), ("导出记录", "导出成功"))
        plan = self.create([change])
        report = json.loads(cli(REVIEW, self.module, "--json").stdout)
        checked = compare(before, self.module)
        self.assertFalse(checked["errors"])
        for result in (plan, report, checked):
            self.assertIn("TC-REC-0001 步骤 1 仅点名一个端", str(result["warnings"]))

    def test_unrelated_step_does_not_force_fixing_a_historical_branch(self):
        self.create([self.valid])
        old = draft(("打开记录", "PC端显示弹窗，移动端显示卡片"), ("导出记录", "导出成功"))
        write(self.first, old)
        before = shutil.copytree(self.module, self.root / "before")
        edited = copy.deepcopy(old)
        edited["steps"][1]["expected"] = "生成文件"
        self.create([edited])
        self.assertFalse(compare(before, self.module)["errors"])
        self.assertIn("步骤 1 预期", cli(REVIEW, self.first, code=1).stderr)
        edited["steps"][0]["action"] = "打开另一条记录"
        with self.assertRaisesRegex(ValidationError, "步骤 1 预期"):
            self.create([edited])

    def test_incremental_locality_legacy_defects_and_id_preservation(self):
        other = draft(("提交记录", "创建成功"), number=2)
        self.create([self.valid, other])
        write(self.first, self.bad)
        before = shutil.copytree(self.module, self.root / "before")
        original = snapshot(self.module)
        plan = self.create([dict(other, steps=[dict(action="提交记录", expected="新记录可见")])])
        self.assertEqual(len(plan["write"]), 1)
        self.assertFalse(compare(before, self.module, allow_id=[other["case_id"]])["errors"])
        self.assertEqual(snapshot(self.module)["cases/TC-REC-0001.json"],
                         original["cases/TC-REC-0001.json"])
        self.create([dict(self.bad, priority="P2")])
        self.assertFalse(compare(before, self.module)["errors"])
        self.create([self.valid])
        self.assertFalse(compare(before, self.module)["errors"])
        self.assertEqual(read_input(self.first).cases, [self.valid])

    def test_incremental_manual_edit_check_and_valid_split(self):
        self.create([self.valid])
        before = shutil.copytree(self.module, self.root / "before")
        write(self.first, self.bad)
        current = snapshot(self.root)
        result = json.loads(cli(GEN / "check_case_update.py", before, self.module,
                                "--allow-id", self.bad["case_id"], "--json", code=1).stdout)
        self.assertIn("重复", str(result["errors"]))
        self.assertEqual(snapshot(self.root), current)
        desktop = draft(("导出记录", "保存文件"), platforms=["desktop"],
                        title="【记录管理】【PC端已有记录】导出记录，保存文件")
        mobile = draft(("导出记录", "打开分享面板"), number=2, platforms=["mobile"],
                       title="【记录管理】【移动端已有记录】导出记录，打开分享面板")
        self.create([desktop, mobile])
        change = compare(before, self.module)
        self.assertEqual(change["errors"], [])
        self.assertEqual(change["added"], [mobile["case_id"]])
        self.assertEqual(set(change["modified"]), {desktop["case_id"]})
        self.assertTrue(change["summary_checked"])
        data = json.loads(cli(REVIEW, self.module, "--json").stdout)
        self.assertEqual(data["count"], 2)
        self.assertEqual(data["platforms"], ["desktop", "mobile"])
        original = snapshot(self.module)
        with self.assertRaisesRegex(ValidationError, "重复"):
            self.create([dict(mobile, steps=desktop["steps"])])
        self.assertEqual(snapshot(self.module), original)

    def test_v3_numbered_text_is_reviewed_and_compared_without_migration(self):
        doc = fixture()
        before = write(self.root / "old.json", doc)
        doc["cases"][0]["expected"] = "1. 已输入\n2. 文件存在时覆盖，不存在时新建"
        after = write(self.root / "new.json", doc)
        original = snapshot(self.root)
        result = compare(before, after, allow_field=["expected"])
        review = json.loads(cli(REVIEW, after, "--json", code=1).stdout)
        self.assertEqual(result["errors"], review["errors"])
        self.assertIn("TC-FP001-001 步骤 2 预期", str(result["errors"]))
        self.assertFalse(compare(after, before)["errors"])
        self.assertEqual(snapshot(self.root), original)
