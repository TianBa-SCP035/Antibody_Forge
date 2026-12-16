"""分包统计上机任务仅依赖 ONE 主表，用独立的内存库模拟只读连接。"""

from contextlib import nullcontext
from unittest.mock import patch

from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from models.discovery import TargetProjectStatistics
from modules.discovery.package_stats import one_runs
from support import DbTestCase


class PackageRunsTests(DbTestCase):
    tables = (TargetProjectStatistics,)

    def setUp(self):
        super().setUp()
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        self.one = Session(engine)
        self.addCleanup(self.one.close)
        self.one.connection().connection.driver_connection.create_function(
            "substring_index", 3,
            lambda s, sep, n: None if s is None else s.split(sep)[0 if n == 1 else -1],
        )
        self.one.execute(text("""
            CREATE TABLE one_task_ngs_task (
                id INTEGER PRIMARY KEY, isdelete TEXT, target TEXT, stmousetype TEXT, projectid TEXT,
                projectcode TEXT, synthesiscode TEXT, datatype TEXT, beacondate TEXT, gmdate TEXT,
                choosestate TEXT, maychoosenum TEXT
            )
        """))
        for i, mouse in enumerate(("RL", "RN", "RM"), 1):
            self.db.add(TargetProjectStatistics(id=i, snum="20R241", name="GUCY2C", mouse_type=mouse))
        self.db.commit()

    def _task(self, task_id, **fields):
        values = {
            "id": task_id, "target": "[20R241]GUCY2C", "stmousetype": "RL",
            "beacondate": "2026-10-25", "isdelete": "0", "choosestate": "已上机未挑选", **fields,
        }
        self.one.execute(text(
            f"INSERT INTO one_task_ngs_task ({', '.join(values)}) VALUES ({', '.join(':' + k for k in values)})"
        ), values)

    def _load(self, ids):
        with patch.object(one_runs, "open_one_db", return_value=nullcontext(self.one)) as connect:
            result = one_runs.page_runs(self.db, ids)
        connect.assert_called_once()
        return result["items"]

    def test_dates_status_and_detail_are_from_the_same_tasks(self):
        self._task(1, beacondate="2026/7/1 2026/7/2", gmdate="20261120", choosestate="可补未挑", maychoosenum="0")
        self._task(2, beacondate="2026-10-28", gmdate="测序库--序库", choosestate="可补未挑")
        self._task(3, beacondate="", gmdate="2026.11.27", isdelete=None)
        self._task(4, isdelete="1")
        self._task(5, beacondate="2026-02-30", gmdate="-")
        self._task(6, stmousetype=" rn ", projectcode="20R241_RN")
        items = self._load([1, 2, 3])
        info = items[1]
        self.assertEqual(info["total"], 4)
        self.assertEqual(info["latest_beacon"], "2026-10-28")
        self.assertEqual(info["latest_gm"], "2026-11-27")
        self.assertCountEqual(info["statuses"], [{"status": "可补未挑", "count": 2}, {"status": "已上机未挑选", "count": 2}])
        self.assertEqual([t["id"] for t in info["tasks"]], [3, 1, 2, 5])
        self.assertEqual(info["tasks"][1]["beacon_dates"], ["2026-07-02", "2026-07-01"])
        self.assertEqual(info["tasks"][1]["maychoosenum"], "0")
        self.assertEqual(items[2]["total"], 1)
        self.assertEqual(items[3]["total"], 0)

    def test_all_choose_states_including_blank_and_finished_are_counted(self):
        states = ("有挑选未出结果", "可补已挑未出结果", "可补未挑", " 已上机未挑选 ")
        for i, state in enumerate(states):
            self._task(i, choosestate=state)
        for i, state in enumerate((None, "", "不可补挑", "可补挑的都补完", "数据不好，没挑", "未知"), 10):
            self._task(i, choosestate=state, gmdate="2026-12-01")
        info = self._load([1])[1]
        self.assertEqual(info["total"], 10)
        self.assertEqual({t["id"] for t in info["tasks"]}, {*range(4), *range(10, 16)})
        self.assertIn({"status": "未填", "count": 2}, info["statuses"])
        self.assertEqual(sum(s["count"] for s in info["statuses"]), 10)
        self.assertEqual(info["latest_gm"], "2026-12-01")

    def test_batch_and_details_include_undated_tasks_and_completed_cd5_runs(self):
        row = TargetProjectStatistics(id=4, snum="20R391", name="CD5", mouse_type="RL")
        self.db.add(row)
        self.db.commit()
        for i in range(9):
            self._task(i, target="CD5", choosestate=None, beacondate=None if i == 0 else "2026-09-16")
        for i in (525, 1570):
            self._task(i, target="[20R391]CD5", choosestate="不可补挑", beacondate=None, gmdate="2026-03-20")
        self._task(99, target="CD5", choosestate=None, isdelete="1")
        rows = self.db.query(TargetProjectStatistics).all()
        with patch.object(one_runs, "open_one_db", return_value=nullcontext(self.one)):
            full = one_runs.collect(self.db, rows, full=True)["items"][4]
        self.assertEqual(full, self._load([4])[4])
        self.assertEqual(full["total"], 11)
        self.assertEqual(full["statuses"], [{"status": "未填", "count": 9}, {"status": "不可补挑", "count": 2}])
        self.assertEqual(full["tasks"][-1]["id"], 0)

    def test_code_priority_exact_name_fallback_and_page_scope(self):
        self._task(1, target="[20R241]其他写法")
        self._task(2, target="其他写法", projectcode="20r241_RL_CODE")
        self._task(3, target=None, synthesiscode="20R241_RLBK")
        self._task(4, target=" gucy2c ")
        self._task(5, target="GUCY2C 全细胞")
        self._task(6, target="GUCY2C", projectcode="20R240_RL")
        self._task(7, target="[20R240]GUCY2C", projectcode="20R241_RL")
        self._task(8, target="其他写法", projectcode="20R2410_RL")
        self._task(9, stmousetype="RN")
        self.assertEqual([t["id"] for t in self._load([1])[1]["tasks"]], [4, 3, 2, 1])
        self.db.add(TargetProjectStatistics(id=4, snum="20R240", name="GUCY2C", mouse_type="RL"))
        self.db.commit()
        self.assertEqual([t["id"] for t in self._load([1])[1]["tasks"]], [3, 2, 1])

    def test_batch_and_detail_use_same_rules_for_multiple_targets(self):
        self._task(1, target="[20R240]A、[20R241]B")
        self._task(2, target="GUCY2C")
        self._task(3, target="[20R240]A")
        rows = self.db.query(TargetProjectStatistics).all()
        with patch.object(one_runs, "open_one_db", return_value=nullcontext(self.one)):
            full = one_runs.collect(self.db, rows, full=True)["items"]
        self.assertEqual(full[1], self._load([1])[1])
        self.assertEqual(full[1]["total"], 2)

    def test_unconfigured_is_distinct_from_zero_and_unknown_ids_do_not_query_one(self):
        with patch.object(one_runs, "open_one_db", return_value=nullcontext(None)) as connect:
            self.assertEqual(one_runs.page_runs(self.db, [999]), {"items": {}})
            connect.assert_not_called()
            self.assertTrue(one_runs.page_runs(self.db, [1])["unconfigured"])
