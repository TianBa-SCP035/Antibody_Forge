"""B组抗原细胞系质粒构建：列表直接改，点完成写成结题。操作栏结题把结束日期写成当天。"""

import ast
import inspect
import re
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient

from api import api_routes
from core.errors import ConflictError, ForbiddenError, NotFoundError
from db.session import get_db
from main import create_app
from models.molecular_cell import MolecularGroupBOrder, MolecularTransfectionOrder
from models.system import SysFeatureFlag
from modules.auth.dependencies import get_current_user
from modules.auth.permissions import UserContext, get_user_context
from modules.molecular_cell.group_b import routes, service
from modules.system.audit_routes import route_audit
from support import DbTestCase
from utils.clock import today_local

BGB_RE = re.compile(r"^BGB-\d{6}-[A-Z0-9]{6}$")


class GroupBTests(DbTestCase):
    tables = (MolecularGroupBOrder, MolecularTransfectionOrder)

    def test_manual_create_ignores_order_id_and_status(self):
        today = today_local().isoformat()
        created = service.save(self.db, {
            "project_code": " P9 ",
            "target_name": "VISTA",
            "ordered_by": "杨静",
            "order_date": "2026-01-01",
            "eng_type": "合成",
            "need_tag": "是",
            "eng_requirement": "加标签",
            "plasmid_destination": "自己留",
            "start_date": "2026-12-10",
            "group_b_order_id": "BGB-000000-HACK00",
            "status": "已完成",
        }, created_by="张三")
        self.assertRegex(created["group_b_order_id"], BGB_RE)
        self.assertNotEqual(created["group_b_order_id"], "BGB-000000-HACK00")
        self.assertEqual(created["status"], service.STATUS_PENDING)
        self.assertEqual(created["project_code"], "P9")
        self.assertEqual(created["target_name"], "VISTA")
        self.assertEqual(created["ordered_by"], "张三")
        self.assertEqual(created["order_date"], today)
        self.assertEqual(created["eng_type"], "合成")
        self.assertEqual(created["need_tag"], "是")
        self.assertEqual(created["eng_requirement"], "加标签")
        self.assertEqual(created["plasmid_destination"], "自己留")
        self.assertEqual(created["start_date"], "2026-12-10")
        self.assertIsNone(created["conclude_date"])
        self.assertEqual(created["created_by"], "张三")
        with self.assertRaisesRegex(ValueError, "是或否"):
            service.save(self.db, {"id": created["id"], "need_tag": "要"})
        self.db.rollback()
        with self.assertRaisesRegex(ValueError, "合成或改造"):
            service.save(self.db, {"id": created["id"], "eng_type": "序列"})
        self.db.rollback()
        kept = service.load_order(self.db, created["id"])
        self.assertEqual(kept.ordered_by, "张三")
        self.assertEqual(kept.order_date.isoformat(), today)
        self.assertEqual(kept.status, service.STATUS_PENDING)
        self.assertEqual(kept.eng_type, "合成")
        kept.build_need_type = "稳转细胞系"
        kept.remark = "先别动"
        self.db.commit()
        untouched = service.save(self.db, {
            "id": created["id"],
            "project_code": "P9b",
        })
        self.assertEqual(untouched["project_code"], "P9b")
        self.assertEqual(untouched["remark"], "先别动")
        self.assertEqual(untouched["build_need_type"], "稳转细胞系")
        updated = service.save(self.db, {
            "id": created["id"],
            "remark": " 第一行\n第二行 ",
            "build_need_type": " 报告细胞系 ",
        }, created_by="杨静")
        self.assertEqual(updated["project_code"], "P9b")
        self.assertEqual(updated["remark"], "第一行\n第二行")
        self.assertEqual(updated["build_need_type"], "报告细胞系")
        self.assertEqual(updated["status"], service.STATUS_PENDING)
        for choice in service.BUILD_NEED_OPTIONS:
            chosen = service.save(self.db, {"id": created["id"], "build_need_type": choice})
            self.assertEqual(chosen["build_need_type"], choice)
            self.assertEqual(chosen["remark"], "第一行\n第二行")
        with self.assertRaisesRegex(ValueError, "质粒构建需求类型"):
            service.save(self.db, {"id": created["id"], "build_need_type": "手填别的"})
        self.db.rollback()
        kept = service.load_order(self.db, created["id"])
        self.assertEqual(kept.build_need_type, "瞬转细胞系")
        self.assertEqual(kept.remark, "第一行\n第二行")
        long_ok = service.save(self.db, {"id": created["id"], "remark": "字" * 1000}, created_by="杨静")
        self.assertEqual(len(long_ok["remark"]), 1000)
        with self.assertRaisesRegex(ValueError, "1000"):
            service.save(self.db, {"id": created["id"], "remark": "字" * 1001}, created_by="杨静")
        self.db.rollback()
        kept = service.load_order(self.db, created["id"])
        self.assertEqual(len(kept.remark), 1000)
        cleared = service.save(self.db, {
            "id": created["id"],
            "build_need_type": "",
            "remark": "   ",
        }, created_by="王雅洁")
        self.assertIsNone(cleared["build_need_type"])
        self.assertIsNone(cleared["remark"])
        self.assertEqual(cleared["project_code"], "P9b")

    def test_save_overwrites_start_and_conclude_dates_without_changing_status(self):
        created = service.save(self.db, {
            "project_code": "P3",
            "start_date": "2026-01-01",
            "conclude_date": "2026-01-02",
        })
        today = today_local().isoformat()
        started = service.save(self.db, {"id": created["id"], "start_date": today})
        self.assertEqual(started["start_date"], today)
        self.assertEqual(started["conclude_date"], "2026-01-02")
        self.assertEqual(started["status"], service.STATUS_PENDING)
        concluded = service.save(self.db, {"id": created["id"], "conclude_date": today})
        self.assertEqual(concluded["start_date"], today)
        self.assertEqual(concluded["conclude_date"], today)
        self.assertEqual(concluded["status"], service.STATUS_PENDING)
        self.assertEqual(self.db.query(MolecularTransfectionOrder).count(), 0)

    def test_conclude_only_updates_this_order(self):
        blank = service.save(self.db, {"project_code": "P1", "target_name": "CD3"})
        done = service.conclude(self.db, blank["id"])
        self.assertEqual(done["status"], service.STATUS_DONE)
        self.assertEqual(done["conclude_date"], today_local().isoformat())
        self.assertEqual(done["project_code"], "P1")
        self.assertEqual(self.db.query(MolecularTransfectionOrder).count(), 0)
        self.assertEqual(self.db.query(MolecularGroupBOrder).count(), 1)
        with self.assertRaisesRegex(ValueError, "已经完成"):
            service.conclude(self.db, blank["id"])
        self.db.rollback()

        dated = service.save(self.db, {"conclude_date": "2026-01-02", "project_code": "P2", "eng_type": "改造"})
        started = service.save(self.db, {"id": dated["id"], "mark_started": True})
        self.assertEqual(started["status"], service.STATUS_BUILDING)
        kept = service.conclude(self.db, dated["id"])
        self.assertEqual(kept["status"], service.STATUS_DONE)
        self.assertEqual(kept["conclude_date"], "2026-01-02")
        self.assertEqual(self.db.query(MolecularTransfectionOrder).count(), 0)

    def test_start_today_sets_status_from_eng_type(self):
        today = today_local().isoformat()
        created = service.save(self.db, {"project_code": "P4", "start_date": "2026-12-01"}, created_by="李四")
        self.assertEqual(created["status"], service.STATUS_PENDING)
        with self.assertRaisesRegex(ValueError, "改造类型"):
            service.save(self.db, {"id": created["id"], "mark_started": True, "start_date": ""})
        self.db.rollback()
        kept = service.load_order(self.db, created["id"])
        self.assertEqual(kept.start_date.isoformat(), "2026-12-01")
        self.assertEqual(kept.status, service.STATUS_PENDING)

        service.save(self.db, {
            "id": created["id"],
            "eng_type": "合成",
            "build_need_type": "报告细胞系",
            "start_date": "",
            "remark": "还在",
        }, created_by="杨静")
        started = service.save(self.db, {"id": created["id"], "mark_started": True})
        self.assertEqual(started["start_date"], today)
        self.assertEqual(started["status"], service.STATUS_SYNTHESIZING)
        self.assertEqual(started["build_need_type"], "报告细胞系")
        self.assertEqual(started["remark"], "还在")
        service.save(self.db, {"id": created["id"], "eng_type": "改造"})
        again = service.save(self.db, {"id": created["id"], "mark_started": True})
        self.assertEqual(again["start_date"], today)
        self.assertEqual(again["status"], service.STATUS_BUILDING)

        moved = service.save(self.db, {"id": created["id"], "start_date": "2026-12-03"})
        self.assertEqual(moved["start_date"], "2026-12-03")
        self.assertEqual(moved["status"], service.STATUS_BUILDING)
        changed = service.save(self.db, {
            "id": created["id"],
            "ordered_by": "别人",
            "order_date": "2020-01-01",
            "status": service.STATUS_DONE,
        })
        self.assertEqual(changed["ordered_by"], "别人")
        self.assertEqual(changed["order_date"], "2020-01-01")
        self.assertEqual(changed["status"], service.STATUS_BUILDING)
        self.assertEqual(changed["start_date"], "2026-12-03")
        self.assertEqual(self.db.query(MolecularTransfectionOrder).count(), 0)

    def test_terminal_order_rejects_start_and_existing_start_date_is_preserved(self):
        preset = service.save(self.db, {"project_code": "P-KEEP", "eng_type": "合成", "start_date": "2026-01-15"})
        started = service.save(self.db, {"id": preset["id"], "mark_started": True})
        self.assertEqual(started["start_date"], "2026-01-15")
        self.assertEqual(started["status"], service.STATUS_SYNTHESIZING)

        closed_row = service.save(self.db, {"project_code": "P-CLOSED", "eng_type": "改造"})
        service.close_status(self.db, closed_row["id"])
        with self.assertRaisesRegex(ConflictError, "下单完成后不能再改"):
            service.save(self.db, {"id": closed_row["id"], "mark_started": True})
        self.db.rollback()
        with self.assertRaisesRegex(ConflictError, "下单完成后不能再改"):
            service.save(self.db, {"id": closed_row["id"], "start_date": "2026-12-09"})
        self.db.rollback()

        done_row = service.save(self.db, {"project_code": "P-DONE", "eng_type": "合成"})
        service.conclude(self.db, done_row["id"])
        with self.assertRaisesRegex(ConflictError, "下单完成后不能再改"):
            service.save(self.db, {"id": done_row["id"], "mark_started": True})
        self.db.rollback()
        self.assertEqual(service.load_order(self.db, done_row["id"]).status, service.STATUS_DONE)

    def test_remark_only_named_editors_and_finish_closes(self):
        created = service.save(self.db, {
            "project_code": "P8",
            "eng_requirement": "别清",
            "plasmid_destination": "留下",
            "build_need_type": "稳转细胞系",
        }, created_by="张三")
        with self.assertRaisesRegex(ForbiddenError, "没有权限修改备注"):
            service.save(
                self.db,
                {"id": created["id"], "remark": "不行"},
                created_by="张三",
                can_manage_remark=False,
            )
        self.db.rollback()
        kept = service.load_order(self.db, created["id"])
        self.assertIsNone(kept.remark)
        self.assertEqual(kept.project_code, "P8")
        self.assertEqual(kept.eng_requirement, "别清")
        saved = service.save(self.db, {
            "id": created["id"],
            "remark": "可以\n换行",
            "project_code": "P8b",
        }, created_by="王雅洁", can_manage_remark=True)
        self.assertEqual(saved["remark"], "可以\n换行")
        self.assertEqual(saved["project_code"], "P8b")
        self.assertEqual(saved["plasmid_destination"], "留下")
        same = service.save(self.db, {
            "id": created["id"],
            "remark": "可以\n换行",
            "target_name": "CD3",
        }, created_by="张三", can_manage_remark=False)
        self.assertEqual(same["remark"], "可以\n换行")
        self.assertEqual(same["target_name"], "CD3")

        today = today_local().isoformat()
        finished = service.save(self.db, {
            "id": created["id"],
            "mark_finished": True,
            "conclude_date": "",
            "status": service.STATUS_DONE,
        })
        self.assertEqual(finished["conclude_date"], today)
        self.assertEqual(finished["status"], service.STATUS_CLOSED)
        self.assertIsNone(finished["start_date"])
        self.assertEqual(finished["remark"], "可以\n换行")
        self.assertEqual(finished["eng_requirement"], "别清")
        self.assertEqual(finished["plasmid_destination"], "留下")
        self.assertEqual(finished["build_need_type"], "稳转细胞系")
        with self.assertRaisesRegex(ConflictError, "下单完成后不能再改"):
            service.save(self.db, {"id": created["id"], "mark_finished": True})
        self.db.rollback()
        locked = service.load_order(self.db, created["id"])
        self.assertEqual(locked.conclude_date.isoformat(), today)
        self.assertEqual(locked.status, service.STATUS_CLOSED)
        listed = service.get_list(self.db, {"status": service.STATUS_CLOSED})
        self.assertEqual(listed["total"], 1)
        self.assertEqual(listed["items"][0]["status"], service.STATUS_CLOSED)
        self.assertEqual(listed["stats"]["已完成"], 1)
        self.assertEqual(listed["stats"]["待开展"], 0)
        self.assertNotIn(service.STATUS_CLOSED, listed["stats"])

        dated = service.save(self.db, {"project_code": "P6", "conclude_date": "2026-02-02"})
        done = service.conclude(self.db, dated["id"])
        self.assertEqual(done["status"], service.STATUS_DONE)
        with self.assertRaisesRegex(ConflictError, "下单完成后不能再改"):
            service.save(self.db, {"id": dated["id"], "mark_finished": True})
        self.db.rollback()
        held = service.load_order(self.db, dated["id"])
        self.assertEqual(held.status, service.STATUS_DONE)
        self.assertEqual(held.conclude_date.isoformat(), "2026-02-02")

        empty_done = service.save(self.db, {"project_code": "P5"})
        row = service.load_order(self.db, empty_done["id"])
        row.status = service.STATUS_DONE
        row.conclude_date = None
        self.db.commit()
        with self.assertRaisesRegex(ConflictError, "下单完成后不能再改"):
            service.save(self.db, {"id": empty_done["id"], "mark_finished": True})
        self.db.rollback()
        filled = service.load_order(self.db, empty_done["id"])
        self.assertEqual(filled.status, service.STATUS_DONE)
        self.assertIsNone(filled.conclude_date)
        self.assertEqual(self.db.query(MolecularTransfectionOrder).count(), 0)

    def test_inbound_plasmid_name_truncates_like_destination_and_locks_after_finish(self):
        created = service.save(self.db, {"project_code": "P-IN", "eng_type": "改造"}, created_by="张三")
        self.assertIsNone(created["inbound_plasmid_name"])
        untouched = service.save(self.db, {"id": created["id"], "project_code": "P-IN2"})
        self.assertEqual(untouched["project_code"], "P-IN2")
        self.assertIsNone(untouched["inbound_plasmid_name"])
        with self.assertRaisesRegex(ForbiddenError, "没有权限修改入库质粒名称"):
            service.save(
                self.db,
                {"id": created["id"], "inbound_plasmid_name": "pUC"},
                can_manage_remark=False,
            )
        self.db.rollback()
        self.assertIsNone(service.load_order(self.db, created["id"]).inbound_plasmid_name)
        saved = service.save(
            self.db,
            {"id": created["id"], "inbound_plasmid_name": " pUC\n19 "},
            can_manage_remark=True,
        )
        self.assertEqual(saved["inbound_plasmid_name"], "pUC 19")
        same = service.save(self.db, {
            "id": created["id"],
            "inbound_plasmid_name": "pUC\n19",
            "target_name": "CD19",
        }, can_manage_remark=False)
        self.assertEqual(same["inbound_plasmid_name"], "pUC 19")
        self.assertEqual(same["target_name"], "CD19")
        long_ok = service.save(
            self.db,
            {"id": created["id"], "inbound_plasmid_name": "字" * 255},
            can_manage_remark=True,
        )
        self.assertEqual(len(long_ok["inbound_plasmid_name"]), 255)
        with self.assertRaisesRegex(ValueError, "255"):
            service.save(
                self.db,
                {"id": created["id"], "inbound_plasmid_name": "字" * 256},
                can_manage_remark=True,
            )
        self.db.rollback()
        self.assertEqual(len(service.load_order(self.db, created["id"]).inbound_plasmid_name), 255)
        started = service.save(self.db, {"id": created["id"], "mark_started": True})
        self.assertEqual(started["status"], service.STATUS_BUILDING)
        edited = service.save(self.db, {
            "id": created["id"],
            "project_code": "仍可改",
            "inbound_plasmid_name": "留下",
        }, can_manage_remark=True)
        self.assertEqual(edited["status"], service.STATUS_BUILDING)
        self.assertEqual(edited["project_code"], "仍可改")
        self.assertEqual(edited["inbound_plasmid_name"], "留下")
        finished = service.save(self.db, {"id": created["id"], "mark_finished": True})
        self.assertEqual(finished["status"], service.STATUS_CLOSED)
        self.assertEqual(finished["inbound_plasmid_name"], "留下")
        for payload in (
            {"inbound_plasmid_name": "改不了"},
            {"remark": "改不了"},
            {"project_code": "改不了"},
            {"mark_finished": True},
            {"mark_started": True},
        ):
            with self.assertRaisesRegex(ConflictError, "下单完成后不能再改"):
                service.save(self.db, {"id": created["id"], **payload}, can_manage_remark=True)
            self.db.rollback()
        row = service.load_order(self.db, created["id"])
        self.assertEqual(row.inbound_plasmid_name, "留下")
        self.assertIsNone(row.remark)
        self.assertEqual(row.project_code, "仍可改")
        self.assertEqual(row.status, service.STATUS_CLOSED)
        with self.assertRaisesRegex(ConflictError, "下单完成后不能再改"):
            service.delete_order(self.db, created["id"])
        self.db.rollback()
        with self.assertRaisesRegex(ConflictError, "下单完成后不能再改"):
            service.conclude(self.db, created["id"])
        self.db.rollback()
        self.assertEqual(service.load_order(self.db, created["id"]).status, service.STATUS_CLOSED)

        synth = service.save(self.db, {"project_code": "P-SYN", "eng_type": "合成"}, created_by="张三")
        running = service.save(self.db, {"id": synth["id"], "mark_started": True})
        self.assertEqual(running["status"], service.STATUS_SYNTHESIZING)
        moved = service.save(
            self.db,
            {"id": synth["id"], "inbound_plasmid_name": "线性"},
            can_manage_remark=True,
        )
        self.assertEqual(moved["status"], service.STATUS_SYNTHESIZING)
        self.assertEqual(moved["inbound_plasmid_name"], "线性")

    def test_list_tiles_group_running_and_finished(self):
        pending = service.save(self.db, {"project_code": "P-pend"})
        building = service.save(self.db, {"project_code": "P-build", "eng_type": "改造"})
        service.save(self.db, {"id": building["id"], "mark_started": True})
        synthesizing = service.save(self.db, {"project_code": "P-syn", "eng_type": "合成"})
        service.save(self.db, {"id": synthesizing["id"], "mark_started": True})
        closed = service.save(self.db, {"project_code": "P-close"})
        service.close_status(self.db, closed["id"])
        done = service.save(self.db, {"project_code": "P-done"})
        service.conclude(self.db, done["id"])
        literal = service.save(self.db, {"project_code": "P-literal"})
        row = service.load_order(self.db, literal["id"])
        row.status = "进行中"
        self.db.commit()

        listed = service.get_list(self.db, {})
        self.assertEqual(listed["stats"], {"待开展": 1, "进行中": 2, "已完成": 2})
        self.assertEqual(listed["total"], 6)
        self.assertEqual(
            {item["status"] for item in listed["items"]},
            {"待开展", "进行中", "质粒构建中", "质粒合成中", "结题", "已完成"},
        )

        running = service.get_list(self.db, {"status": "进行中"})
        self.assertEqual(running["total"], 2)
        self.assertEqual(
            {item["status"] for item in running["items"]},
            {service.STATUS_BUILDING, service.STATUS_SYNTHESIZING},
        )
        self.assertEqual(running["stats"]["进行中"], 2)

        finished = service.get_list(self.db, {"status": "已完成"})
        self.assertEqual(finished["total"], 2)
        self.assertEqual(
            {item["status"] for item in finished["items"]},
            {service.STATUS_CLOSED, service.STATUS_DONE},
        )

        pending_only = service.get_list(self.db, {"status": service.STATUS_PENDING})
        self.assertEqual(pending_only["total"], 1)
        self.assertEqual(pending_only["items"][0]["id"], pending["id"])

        closed_only = service.get_list(self.db, {"status": service.STATUS_CLOSED})
        self.assertEqual(closed_only["total"], 1)
        self.assertEqual(closed_only["items"][0]["status"], service.STATUS_CLOSED)

        with self.assertRaisesRegex(ValueError, "状态不正确"):
            service.get_list(self.db, {"status": "没有这种"})

    def test_project_level_accepts_only_normal_or_urgent(self):
        created = service.save(self.db, {
            "project_code": "P-level",
            "eng_type": "合成",
            "start_date": "2026-12-01",
            "conclude_date": "2026-12-02",
        })
        self.assertIsNone(created["project_level"])
        self.assertEqual(created["status"], service.STATUS_PENDING)
        normal = service.save(self.db, {"id": created["id"], "project_level": " 普通 "})
        self.assertEqual(normal["project_level"], "普通")
        self.assertEqual(normal["status"], service.STATUS_PENDING)
        self.assertEqual(normal["start_date"], "2026-12-01")
        self.assertEqual(normal["conclude_date"], "2026-12-02")
        urgent = service.save(self.db, {"id": created["id"], "project_level": "加急"})
        self.assertEqual(urgent["project_level"], "加急")
        self.assertEqual(urgent["status"], service.STATUS_PENDING)
        self.assertEqual(urgent["start_date"], "2026-12-01")
        self.assertEqual(urgent["conclude_date"], "2026-12-02")
        with self.assertRaisesRegex(ValueError, "项目等级"):
            service.save(self.db, {"id": created["id"], "project_level": "特急"})
        self.db.rollback()
        kept = service.load_order(self.db, created["id"])
        self.assertEqual(kept.project_level, "加急")
        self.assertEqual(kept.status, service.STATUS_PENDING)
        self.assertEqual(kept.start_date.isoformat(), "2026-12-01")
        self.assertEqual(kept.conclude_date.isoformat(), "2026-12-02")
        cleared = service.save(self.db, {"id": created["id"], "project_level": "  "})
        self.assertIsNone(cleared["project_level"])
        self.assertEqual(cleared["status"], service.STATUS_PENDING)
        self.assertEqual(cleared["start_date"], "2026-12-01")
        self.assertEqual(cleared["conclude_date"], "2026-12-02")

    def test_close_writes_today_and_rejects_again(self):
        today = today_local().isoformat()
        created = service.save(self.db, {
            "project_code": "P7",
            "project_level": "普通",
            "eng_requirement": "别清",
            "plasmid_destination": "留下",
            "build_need_type": "稳转细胞系",
            "eng_type": "改造",
        }, created_by="杨静")
        service.save(self.db, {"id": created["id"], "remark": "还在", "mark_started": True}, created_by="杨静")
        closed = service.close_status(self.db, created["id"])
        self.assertEqual(closed["status"], service.STATUS_CLOSED)
        self.assertEqual(closed["conclude_date"], today)
        self.assertEqual(closed["start_date"], today)
        self.assertEqual(closed["remark"], "还在")
        self.assertEqual(closed["eng_requirement"], "别清")
        self.assertEqual(closed["plasmid_destination"], "留下")
        self.assertEqual(closed["build_need_type"], "稳转细胞系")
        self.assertEqual(closed["project_code"], "P7")
        self.assertEqual(closed["project_level"], "普通")
        self.assertEqual(self.db.query(MolecularTransfectionOrder).count(), 0)
        with self.assertRaisesRegex(ValueError, "已经结题"):
            service.close_status(self.db, created["id"])
        self.db.rollback()
        kept = service.load_order(self.db, created["id"])
        self.assertEqual(kept.status, service.STATUS_CLOSED)
        self.assertEqual(kept.conclude_date.isoformat(), today)

        dated = service.save(self.db, {
            "project_code": "P7b",
            "conclude_date": "2026-02-02",
            "start_date": "2026-02-01",
            "eng_requirement": "别清",
        })
        closed_dated = service.close_status(self.db, dated["id"])
        self.assertEqual(closed_dated["status"], service.STATUS_CLOSED)
        self.assertEqual(closed_dated["conclude_date"], today)
        self.assertEqual(closed_dated["start_date"], "2026-02-01")
        self.assertEqual(closed_dated["eng_requirement"], "别清")

        old = service.save(self.db, {"project_code": "P7c", "conclude_date": "2026-03-03"})
        row = service.load_order(self.db, old["id"])
        row.status = service.STATUS_DONE
        self.db.commit()
        with self.assertRaisesRegex(ValueError, "旧的已完成"):
            service.close_status(self.db, old["id"])
        self.db.rollback()
        kept_old = service.load_order(self.db, old["id"])
        self.assertEqual(kept_old.status, service.STATUS_DONE)
        self.assertEqual(kept_old.conclude_date.isoformat(), "2026-03-03")
        self.assertEqual(kept_old.project_code, "P7c")
        self.assertEqual(self.db.query(MolecularGroupBOrder).count(), 3)
        self.assertEqual(self.db.query(MolecularTransfectionOrder).count(), 0)

    def test_delete_only_this_order(self):
        first = service.save(self.db, {"project_code": "D1", "remark": "留下"}, created_by="杨静")
        second = service.save(self.db, {"project_code": "D2"})
        removed = service.delete_order(self.db, first["id"])
        self.assertEqual(removed, {"id": first["id"]})
        self.assertIsNone(self.db.get(MolecularGroupBOrder, first["id"]))
        kept = service.load_order(self.db, second["id"])
        self.assertEqual(kept.project_code, "D2")
        self.assertEqual(self.db.query(MolecularGroupBOrder).count(), 1)
        self.assertEqual(self.db.query(MolecularTransfectionOrder).count(), 0)
        with self.assertRaises(NotFoundError):
            service.delete_order(self.db, first["id"])

    def test_service_has_no_downstream_or_external_call(self):
        tree = ast.parse(inspect.getsource(service))
        imported = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.extend(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.append(node.module)
        banned = ("requests", "httpx", "urllib", "socket", "transfection", "checkout")
        for name in imported:
            self.assertFalse(any(word in name for word in banned), name)
        self.assertFalse(hasattr(service, "handoff_to_transfection"))
        self.assertFalse(hasattr(service, "handoff_from_synthesis"))
        paths = {path for path, _route in api_routes() if "group-b" in path}
        self.assertEqual(paths, {
            "/api/molecular-cell/group-b/list",
            "/api/molecular-cell/group-b/column_values",
            "/api/molecular-cell/group-b/save",
            "/api/molecular-cell/group-b/batch_save",
            "/api/molecular-cell/group-b/conclude",
            "/api/molecular-cell/group-b/close",
            "/api/molecular-cell/group-b/delete",
        })

    def test_single_save_checks_expected_and_preserves_compatibility(self):
        created = service.save(self.db, {
            "project_code": "P-EXP",
            "eng_type": "合成",
            "remark": "第一行\n第二行",
        })
        row_id = created["id"]

        # 不传 _expected 保持兼容
        no_exp = service.save(self.db, {"id": row_id, "target_name": "PD-1"})
        self.assertEqual(no_exp["target_name"], "PD-1")

        # 匹配的 _expected（含空白/空串等价、CRLF 归一化、忽略未提交字段）允许保存
        matched = service.save(self.db, {
            "id": row_id,
            "project_code": "P-EXP-2",
            "eng_requirement": "新要求",
            "remark": "新备注",
            "_expected": {
                "project_code": " P-EXP ",
                "eng_requirement": "",
                "remark": "第一行\r\n第二行",
                "target_name": "无关字段过期值",
                "group_b_order_id": "BGB-OTHER",
            },
        })
        self.assertEqual(matched["project_code"], "P-EXP-2")
        self.assertEqual(matched["eng_requirement"], "新要求")
        self.assertEqual(matched["remark"], "新备注")

        # 过期 _expected 拒绝覆盖
        with self.assertRaisesRegex(ConflictError, "记录已被其他用户修改"):
            service.save(self.db, {
                "id": row_id,
                "project_code": "P-STALE",
                "_expected": {"project_code": "P-EXP"},
            })
        self.db.rollback()
        self.assertEqual(service.load_order(self.db, row_id).project_code, "P-EXP-2")

        # 打点也可附带 _expected 校验 start_date / conclude_date
        started = service.save(self.db, {
            "id": row_id,
            "mark_started": True,
            "_expected": {"start_date": None},
        })
        self.assertEqual(started["status"], service.STATUS_SYNTHESIZING)
        with self.assertRaisesRegex(ConflictError, "记录已被其他用户修改"):
            service.save(self.db, {
                "id": row_id,
                "mark_started": True,
                "_expected": {"start_date": None},
            })
        self.db.rollback()

        # 非法 _expected 结构报错
        with self.assertRaisesRegex(ValueError, "_expected"):
            service.save(self.db, {"id": row_id, "project_code": "X", "_expected": ["bad"]})
        self.db.rollback()
        with self.assertRaisesRegex(ValueError, "_expected"):
            service.save(self.db, {"project_code": "NEW", "_expected": "bad"})
        self.db.rollback()

    def test_batch_save_locks_once_preserves_order_and_rolls_back_atomically(self):
        first = service.save(self.db, {"project_code": "B1", "target_name": "T1", "remark": "原备注"})
        second = service.save(self.db, {"project_code": "B2", "target_name": "T2", "inbound_plasmid_name": "pUC19"})
        closed = service.save(self.db, {"project_code": "B3", "eng_type": "改造"})
        service.close_status(self.db, closed["id"])

        items = [
            {
                "id": second["id"],
                "project_code": "B2-NEW",
                "inbound_plasmid_name": "pUC19",
                "_expected": {"project_code": "B2", "remark": "无关"},
            },
            {
                "id": first["id"],
                "project_level": "加急",
                "remark": "原备注",
                "_expected": {"project_level": ""},
            },
        ]
        with patch.object(service, "lock_rows_by_id", wraps=service.lock_rows_by_id) as lock, \
                patch.object(self.db, "commit", wraps=self.db.commit) as commit:
            result = service.batch_save(self.db, items, can_manage_remark=False)
        lock.assert_called_once()
        commit.assert_called_once()
        returned = result["items"]
        self.assertEqual([row["id"] for row in returned], [second["id"], first["id"]])
        self.assertEqual(returned[0]["project_code"], "B2-NEW")
        self.assertEqual(returned[0]["target_name"], "T2")
        self.assertEqual(returned[1]["project_level"], "加急")
        self.assertEqual(returned[1]["remark"], "原备注")

        # 任一行失败整批回滚，第一行不落库且 session 不留脏对象
        ok_first = {"id": first["id"], "project_code": "SHOULD-NOT-WRITE"}
        cases = [
            ([ok_first, {"id": second["id"], "project_code": "X", "_expected": {"project_code": "过期"}}], ConflictError),
            ([ok_first, {"id": closed["id"], "project_code": "X"}], ConflictError),
            ([ok_first, {"id": second["id"], "project_level": "特急"}], ValueError),
            ([ok_first, {"id": second["id"], "remark": "字" * 1001}], ValueError),
            ([ok_first, {"id": second["id"], "remark": "越权改备注"}], ForbiddenError),
            ([ok_first, {"id": second["id"], "inbound_plasmid_name": "越权改入库"}], ForbiddenError),
            ([ok_first, {"id": 99999, "project_code": "X"}], NotFoundError),
            ([ok_first, {"id": first["id"], "target_name": "DUP"}], ValueError),
            ([ok_first, {"project_code": "CREATE-FORBIDDEN"}], ValueError),
            ([], ValueError),
            ([ok_first, {"id": second["id"], "mark_started": True}], ValueError),
            ([ok_first, {"id": second["id"], "mark_finished": False}], ValueError),
            ([ok_first, {"id": second["id"], "status": service.STATUS_CLOSED}], ValueError),
            ([ok_first, {"id": second["id"], "group_b_order_id": "BGB-000000-HACK00"}], ValueError),
            ([ok_first, {"id": second["id"], "created_by": "hack"}], ValueError),
            ([ok_first, {"id": second["id"], "unknown_field": "x"}], ValueError),
        ]
        for batch_items, exc_type in cases:
            with self.subTest(batch_items=batch_items):
                with self.assertRaises(exc_type):
                    service.batch_save(self.db, batch_items, can_manage_remark=False)
                self.assertFalse(self.db.dirty)
                self.db.rollback()
                self.assertEqual(service.load_order(self.db, first["id"]).project_code, "B1")
                self.assertEqual(service.load_order(self.db, second["id"]).project_code, "B2-NEW")


def _user(permissions, display_name="测试员", job_no=None, *, is_superuser=False) -> UserContext:
    return UserContext(
        id=2, username="tester", display_name=display_name, roles=[], permissions=permissions,
        is_superuser=is_superuser, job_no=job_no,
    )


class GroupBHttpPermissionTests(DbTestCase):
    tables = (MolecularGroupBOrder, MolecularTransfectionOrder, SysFeatureFlag)

    def _make_client(
        self,
        permissions: set[str],
        display_name: str = "测试员",
        job_no=None,
        *,
        is_superuser: bool = False,
    ) -> TestClient:
        def _override_db():
            yield self.db

        def _override_user():
            return SimpleNamespace(id=2, username="tester", display_name=display_name, is_superuser=is_superuser)

        def _override_ctx():
            return _user(permissions, display_name, job_no, is_superuser=is_superuser)

        app = create_app()
        app.dependency_overrides[get_db] = _override_db
        app.dependency_overrides[get_current_user] = _override_user
        app.dependency_overrides[get_user_context] = _override_ctx
        return TestClient(app)

    def test_page_can_list_and_edit_can_create_and_conclude(self):
        denied = self._make_client(set())
        self.assertEqual(denied.post("/api/molecular-cell/group-b/list", json={}).status_code, 403)
        self.assertEqual(denied.post("/api/molecular-cell/group-b/save", json={}).status_code, 403)
        self.assertEqual(denied.post("/api/molecular-cell/group-b/conclude", json={"id": 1}).status_code, 403)

        page = self._make_client({"molecular.page.group_b"})
        self.assertEqual(page.post("/api/molecular-cell/group-b/list", json={}).status_code, 200)
        self.assertEqual(page.post("/api/molecular-cell/group-b/save", json={"project_code": "P1"}).status_code, 403)
        self.assertEqual(page.post("/api/molecular-cell/group-b/conclude", json={"id": 1}).status_code, 403)

        edit = self._make_client({"molecular.group_b.edit"})
        saved = edit.post("/api/molecular-cell/group-b/save", json={
            "project_code": "P1",
            "need_tag": "否",
            "ordered_by": "杨静",
            "order_date": "2020-01-01",
            "status": "已完成",
        })
        self.assertEqual(saved.status_code, 200, saved.text)
        body = saved.json()["data"]
        today = today_local().isoformat()
        self.assertRegex(body["group_b_order_id"], BGB_RE)
        self.assertEqual(body["need_tag"], "否")
        self.assertEqual(body["status"], "待开展")
        self.assertEqual(body["ordered_by"], "测试员")
        self.assertEqual(body["order_date"], today)
        self.assertEqual(page.post("/api/molecular-cell/group-b/save", json={
            "id": body["id"], "project_code": "P2",
        }).status_code, 403)
        self.assertEqual(page.post("/api/molecular-cell/group-b/save", json={
            "id": body["id"], "project_level": "普通",
        }).status_code, 403)
        self.assertEqual(self.db.get(MolecularGroupBOrder, body["id"]).project_code, "P1")
        renamed = edit.post("/api/molecular-cell/group-b/save", json={
            "id": body["id"],
            "ordered_by": "李四",
            "order_date": "2020-01-01",
            "target_name": "VISTA",
            "need_tag": "是",
            "status": "已完成",
        })
        self.assertEqual(renamed.status_code, 200, renamed.text)
        renamed_body = renamed.json()["data"]
        self.assertEqual(renamed_body["ordered_by"], "李四")
        self.assertEqual(renamed_body["order_date"], "2020-01-01")
        self.assertEqual(renamed_body["target_name"], "VISTA")
        self.assertEqual(renamed_body["need_tag"], "是")
        self.assertEqual(renamed_body["status"], "待开展")
        leveled = edit.post("/api/molecular-cell/group-b/save", json={
            "id": body["id"], "project_level": "普通",
        })
        self.assertEqual(leveled.status_code, 200, leveled.text)
        self.assertEqual(leveled.json()["data"]["project_level"], "普通")
        self.assertEqual(leveled.json()["data"]["status"], "待开展")
        self.assertEqual(leveled.json()["data"]["ordered_by"], "李四")
        bad_level = edit.post("/api/molecular-cell/group-b/save", json={
            "id": body["id"], "project_level": "特急",
        })
        self.assertEqual(bad_level.status_code, 422, bad_level.text)
        self.assertIn("项目等级", bad_level.json()["message"])
        self.db.rollback()
        kept_level = self.db.get(MolecularGroupBOrder, body["id"])
        self.assertEqual(kept_level.project_level, "普通")
        self.assertEqual(kept_level.status, "待开展")
        named = self._make_client({"molecular.group_b.edit"}, display_name="杨静")
        blocked_remark = named.post("/api/molecular-cell/group-b/save", json={
            "id": body["id"], "remark": "先记着",
        })
        self.assertEqual(blocked_remark.status_code, 403, blocked_remark.text)
        self.assertIn("没有权限修改备注", blocked_remark.json()["message"])
        self.db.rollback()
        untouched = self.db.get(MolecularGroupBOrder, body["id"])
        self.assertIsNone(untouched.remark)
        manager = self._make_client({"molecular.group_b.manage"})
        managed_note = manager.post("/api/molecular-cell/group-b/save", json={
            "id": body["id"], "remark": "先记着",
        })
        self.assertEqual(managed_note.status_code, 200, managed_note.text)
        self.assertEqual(managed_note.json()["data"]["remark"], "先记着")
        blocked_name = named.post("/api/molecular-cell/group-b/save", json={
            "id": body["id"], "inbound_plasmid_name": "偷改",
        })
        self.assertEqual(blocked_name.status_code, 403, blocked_name.text)
        self.assertIn("没有权限修改入库质粒名称", blocked_name.json()["message"])
        self.db.rollback()
        self.assertIsNone(self.db.get(MolecularGroupBOrder, body["id"]).inbound_plasmid_name)
        self.assertEqual(self.db.get(MolecularGroupBOrder, body["id"]).remark, "先记着")
        named_plasmid = manager.post("/api/molecular-cell/group-b/save", json={
            "id": body["id"], "inbound_plasmid_name": "pUC19", "remark": "先记着",
        })
        self.assertEqual(named_plasmid.status_code, 200, named_plasmid.text)
        self.assertEqual(named_plasmid.json()["data"]["inbound_plasmid_name"], "pUC19")
        jing = self._make_client({"molecular.page.group_b", "molecular.group_b.edit", "molecular.total_admin"})
        filled = jing.post("/api/molecular-cell/group-b/save", json={
            "id": body["id"],
            "build_need_type": "稳转细胞系",
            "remark": "先记着",
        })
        self.assertEqual(filled.status_code, 200, filled.text)
        filled_body = filled.json()["data"]
        self.assertEqual(filled_body["build_need_type"], "稳转细胞系")
        self.assertEqual(filled_body["remark"], "先记着")
        self.assertEqual(filled_body["status"], "待开展")
        self.assertEqual(filled_body["ordered_by"], "李四")
        rejected = edit.post("/api/molecular-cell/group-b/save", json={
            "id": body["id"], "build_need_type": "手填别的",
        })
        self.assertEqual(rejected.status_code, 422, rejected.text)
        self.assertIn("质粒构建需求类型", rejected.json()["message"])
        self.db.rollback()
        still = self.db.get(MolecularGroupBOrder, body["id"])
        self.assertEqual(still.build_need_type, "稳转细胞系")
        self.assertEqual(still.remark, "先记着")
        kept_other = edit.post("/api/molecular-cell/group-b/save", json={
            "id": body["id"], "target_name": "CD19",
        })
        self.assertEqual(kept_other.status_code, 200, kept_other.text)
        kept_data = kept_other.json()["data"]
        self.assertEqual(kept_data["target_name"], "CD19")
        self.assertEqual(kept_data["build_need_type"], "稳转细胞系")
        self.assertEqual(kept_data["remark"], "先记着")
        listed = page.post("/api/molecular-cell/group-b/list", json={})
        self.assertEqual(listed.status_code, 200, listed.text)
        item = next(row for row in listed.json()["data"]["items"] if row["id"] == body["id"])
        self.assertEqual(item["build_need_type"], "稳转细胞系")
        self.assertEqual(item["remark"], "先记着")
        self.assertEqual(page.post("/api/molecular-cell/group-b/save", json={
            "id": body["id"], "mark_started": True,
        }).status_code, 403)
        self.assertEqual(page.post("/api/molecular-cell/group-b/save", json={
            "id": body["id"], "mark_finished": True,
        }).status_code, 403)
        self.assertEqual(page.post("/api/molecular-cell/group-b/save", json={
            "id": body["id"], "start_date": "2026-12-01",
        }).status_code, 403)
        self.assertEqual(page.post("/api/molecular-cell/group-b/save", json={
            "id": body["id"], "eng_requirement": "改掉",
        }).status_code, 403)
        self.db.rollback()
        kept_hidden = self.db.get(MolecularGroupBOrder, body["id"])
        self.assertIsNone(kept_hidden.start_date)
        self.assertIsNone(kept_hidden.eng_requirement)
        self.assertEqual(kept_hidden.remark, "先记着")
        self.assertEqual(edit.post("/api/molecular-cell/group-b/save", json={
            "id": body["id"], "mark_started": True, "start_date": "",
        }).status_code, 403)
        manage = self._make_client({"molecular.group_b.edit", "molecular.group_b.manage"})
        blocked = manage.post("/api/molecular-cell/group-b/save", json={
            "id": body["id"], "mark_started": True, "start_date": "",
        })
        self.assertEqual(blocked.status_code, 422, blocked.text)
        self.assertIn("改造类型", blocked.json()["message"])
        self.db.rollback()
        kept = self.db.get(MolecularGroupBOrder, body["id"])
        self.assertIsNone(kept.start_date)
        self.assertEqual(kept.status, "待开展")
        typed = edit.post("/api/molecular-cell/group-b/save", json={"id": body["id"], "eng_type": "合成"})
        self.assertEqual(typed.status_code, 200, typed.text)
        started = manage.post("/api/molecular-cell/group-b/save", json={"id": body["id"], "mark_started": True})
        self.assertEqual(started.status_code, 200, started.text)
        running = started.json()["data"]
        self.assertEqual(running["status"], "质粒合成中")
        self.assertEqual(running["start_date"], today)
        missing = manage.post("/api/molecular-cell/group-b/conclude", json={"id": 99999})
        self.assertNotEqual(missing.status_code, 403)
        self.assertEqual(edit.post("/api/molecular-cell/group-b/conclude", json={"id": body["id"]}).status_code, 403)
        concluded = manage.post("/api/molecular-cell/group-b/conclude", json={"id": body["id"]})
        self.assertEqual(concluded.status_code, 200, concluded.text)
        done = concluded.json()["data"]
        self.assertEqual(done["status"], "已完成")
        self.assertEqual(done["conclude_date"], today)
        self.assertEqual(self.db.query(MolecularTransfectionOrder).count(), 0)
        again = manage.post("/api/molecular-cell/group-b/conclude", json={"id": body["id"]})
        self.assertEqual(again.status_code, 422)
        self.assertIn("已经完成", again.json()["message"])
        held = manage.post("/api/molecular-cell/group-b/save", json={
            "id": body["id"], "mark_finished": True,
        })
        self.assertEqual(held.status_code, 409, held.text)
        self.assertIn("下单完成后不能再改", held.json()["message"])
        self.db.rollback()
        held_row = self.db.get(MolecularGroupBOrder, body["id"])
        self.assertEqual(held_row.status, "已完成")
        self.assertEqual(held_row.conclude_date.isoformat(), today)

        second = edit.post("/api/molecular-cell/group-b/save", json={
            "project_code": "P2",
            "eng_requirement": "别清",
            "plasmid_destination": "留下",
        })
        self.assertEqual(second.status_code, 200, second.text)
        second_id = second.json()["data"]["id"]
        noted = jing.post("/api/molecular-cell/group-b/save", json={
            "id": second_id, "remark": "还在", "build_need_type": "报告细胞系",
        })
        self.assertEqual(noted.status_code, 200, noted.text)
        plasmid = manage.post("/api/molecular-cell/group-b/save", json={
            "id": second_id, "inbound_plasmid_name": " pUC\n19 ",
        })
        self.assertEqual(plasmid.status_code, 200, plasmid.text)
        self.assertEqual(plasmid.json()["data"]["inbound_plasmid_name"], "pUC 19")
        same_name = edit.post("/api/molecular-cell/group-b/save", json={
            "id": second_id, "inbound_plasmid_name": "pUC 19",
        })
        self.assertEqual(same_name.status_code, 200, same_name.text)
        stolen = edit.post("/api/molecular-cell/group-b/save", json={
            "id": second_id, "inbound_plasmid_name": "别的",
        })
        self.assertEqual(stolen.status_code, 403, stolen.text)
        self.db.rollback()
        self.assertEqual(self.db.get(MolecularGroupBOrder, second_id).inbound_plasmid_name, "pUC 19")
        finished = manage.post("/api/molecular-cell/group-b/save", json={
            "id": second_id, "mark_finished": True, "conclude_date": "", "status": "待开展",
        })
        self.assertEqual(finished.status_code, 200, finished.text)
        closed = finished.json()["data"]
        self.assertEqual(closed["status"], "结题")
        self.assertEqual(closed["conclude_date"], today)
        self.assertIsNone(closed["start_date"])
        self.assertEqual(closed["remark"], "还在")
        self.assertEqual(closed["eng_requirement"], "别清")
        self.assertEqual(closed["plasmid_destination"], "留下")
        self.assertEqual(closed["build_need_type"], "报告细胞系")
        self.assertEqual(closed["inbound_plasmid_name"], "pUC 19")
        self.assertEqual(self.db.query(MolecularTransfectionOrder).count(), 0)
        locked_row = manage.post("/api/molecular-cell/group-b/save", json={
            "id": second_id,
            "inbound_plasmid_name": "改不了",
            "remark": "改不了",
            "project_code": "改不了",
        })
        self.assertEqual(locked_row.status_code, 409, locked_row.text)
        self.assertIn("下单完成后不能再改", locked_row.json()["message"])
        self.db.rollback()
        still_second = self.db.get(MolecularGroupBOrder, second_id)
        self.assertEqual(still_second.inbound_plasmid_name, "pUC 19")
        self.assertEqual(still_second.remark, "还在")
        self.assertEqual(still_second.project_code, "P2")
        self.assertEqual(still_second.status, "结题")

    def test_close_and_delete_require_edit(self):
        denied = self._make_client(set())
        page = self._make_client({"molecular.page.group_b"})
        edit = self._make_client({"molecular.group_b.edit"})
        manage = self._make_client({"molecular.group_b.edit", "molecular.group_b.manage"})
        for client in (denied, page, edit):
            self.assertEqual(client.post("/api/molecular-cell/group-b/close", json={"id": 1}).status_code, 403)
            self.assertEqual(client.post("/api/molecular-cell/group-b/delete", json={"id": 1}).status_code, 403)

        today = today_local().isoformat()
        saved = manage.post("/api/molecular-cell/group-b/save", json={
            "project_code": "C1",
            "conclude_date": "2026-01-02",
            "eng_requirement": "别清",
            "plasmid_destination": "留下",
        })
        self.assertEqual(saved.status_code, 200, saved.text)
        body = saved.json()["data"]
        closed = manage.post("/api/molecular-cell/group-b/close", json={"id": body["id"]})
        self.assertEqual(closed.status_code, 200, closed.text)
        data = closed.json()["data"]
        self.assertEqual(data["status"], "结题")
        self.assertEqual(data["conclude_date"], today)
        self.assertEqual(data["eng_requirement"], "别清")
        self.assertEqual(data["plasmid_destination"], "留下")
        self.assertIsNone(data["start_date"])
        again = manage.post("/api/molecular-cell/group-b/close", json={"id": body["id"]})
        self.assertEqual(again.status_code, 422)
        self.assertIn("已经结题", again.json()["message"])
        self.db.rollback()
        still = self.db.get(MolecularGroupBOrder, body["id"])
        self.assertEqual(still.status, "结题")
        self.assertEqual(still.conclude_date.isoformat(), today)

        old = manage.post("/api/molecular-cell/group-b/save", json={"project_code": "C2", "conclude_date": "2026-03-03"})
        self.assertEqual(old.status_code, 200, old.text)
        old_id = old.json()["data"]["id"]
        row = self.db.get(MolecularGroupBOrder, old_id)
        row.status = "已完成"
        self.db.commit()
        blocked = manage.post("/api/molecular-cell/group-b/close", json={"id": old_id})
        self.assertEqual(blocked.status_code, 422, blocked.text)
        self.assertIn("旧的已完成", blocked.json()["message"])
        self.db.rollback()
        kept_old = self.db.get(MolecularGroupBOrder, old_id)
        self.assertEqual(kept_old.status, "已完成")
        self.assertEqual(kept_old.conclude_date.isoformat(), "2026-03-03")

        other = edit.post("/api/molecular-cell/group-b/save", json={"project_code": "C3"})
        self.assertEqual(other.status_code, 200, other.text)
        other_id = other.json()["data"]["id"]
        pending = edit.post("/api/molecular-cell/group-b/save", json={"project_code": "C4"})
        self.assertEqual(pending.status_code, 200, pending.text)
        pending_id = pending.json()["data"]["id"]
        self.assertEqual(manage.post("/api/molecular-cell/group-b/delete", json={"id": body["id"]}).status_code, 409)
        self.assertEqual(self.db.get(MolecularGroupBOrder, body["id"]).status, "结题")
        self.assertEqual(manage.post("/api/molecular-cell/group-b/delete", json={"id": old_id}).status_code, 409)
        self.assertEqual(self.db.get(MolecularGroupBOrder, old_id).status, "已完成")
        removed = manage.post("/api/molecular-cell/group-b/delete", json={"id": pending_id})
        self.assertEqual(removed.status_code, 200, removed.text)
        self.assertEqual(removed.json()["data"], {"id": pending_id})
        self.assertIsNone(self.db.get(MolecularGroupBOrder, pending_id))
        self.assertEqual(self.db.get(MolecularGroupBOrder, other_id).project_code, "C3")
        self.assertEqual(self.db.get(MolecularGroupBOrder, old_id).status, "已完成")
        self.assertEqual(self.db.query(MolecularTransfectionOrder).count(), 0)
        missing = manage.post("/api/molecular-cell/group-b/delete", json={"id": 99999})
        self.assertEqual(missing.status_code, 404)
        self.assertEqual(page.post("/api/molecular-cell/group-b/delete", json={"id": other_id}).status_code, 403)
        self.assertIsNotNone(self.db.get(MolecularGroupBOrder, other_id))

        # 没有编辑码的管理人只能改已有行的管理字段，页面码不能补足编辑权限。
        manage_only = self._make_client({"molecular.group_b.manage"})
        jing_no_edit = self._make_client({"molecular.page.group_b", "molecular.total_admin"})
        self.assertEqual(jing_no_edit.post("/api/molecular-cell/group-b/save", json={
            "id": other_id, "remark": "备注", "project_code": "改项目号",
        }).status_code, 403)
        self.assertEqual(
            manage_only.post("/api/molecular-cell/group-b/save", json={"mark_started": True, "project_code": "SMUGGLE"}).status_code,
            403,
        )
        self.assertEqual(
            manage_only.post("/api/molecular-cell/group-b/save", json={"id": other_id, "mark_started": True, "eng_requirement": "偷改"}).status_code,
            403,
        )
        self.assertEqual(
            manage_only.post("/api/molecular-cell/group-b/save", json={"id": other_id, "mark_started": True, "project_code": "偷改普通列"}).status_code,
            403,
        )
        self.assertEqual(
            jing_no_edit.post("/api/molecular-cell/group-b/save", json={"id": other_id, "mark_started": True, "plasmid_destination": "偷改去向"}).status_code,
            403,
        )
        self.db.expire_all()
        self.assertEqual(self.db.get(MolecularGroupBOrder, other_id).project_code, "C3")
        self.assertIsNone(self.db.get(MolecularGroupBOrder, other_id).eng_requirement)
        self.assertIsNone(self.db.get(MolecularGroupBOrder, other_id).plasmid_destination)
        only_name = manage_only.post("/api/molecular-cell/group-b/save", json={
            "id": other_id, "inbound_plasmid_name": "只改名称",
        })
        self.assertEqual(only_name.status_code, 200, only_name.text)
        self.assertEqual(only_name.json()["data"]["inbound_plasmid_name"], "只改名称")
        self.assertEqual(only_name.json()["data"]["project_code"], "C3")
        together = jing_no_edit.post("/api/molecular-cell/group-b/save", json={
            "id": other_id, "inbound_plasmid_name": "和备注", "remark": "一起",
        })
        self.assertEqual(together.status_code, 200, together.text)
        self.assertEqual(together.json()["data"]["inbound_plasmid_name"], "和备注")
        self.assertEqual(together.json()["data"]["remark"], "一起")
        smuggle_name = manage_only.post("/api/molecular-cell/group-b/save", json={
            "id": other_id, "inbound_plasmid_name": "再改", "project_code": "偷",
        })
        self.assertEqual(smuggle_name.status_code, 403, smuggle_name.text)
        self.db.expire_all()
        kept_name = self.db.get(MolecularGroupBOrder, other_id)
        self.assertEqual(kept_name.inbound_plasmid_name, "和备注")
        self.assertEqual(kept_name.remark, "一起")
        self.assertEqual(kept_name.project_code, "C3")

    def test_http_batch_save_permissions_conflicts_and_audit(self):
        route = next(r for r in routes.router.routes if r.path == "/batch_save")
        self.assertEqual(route_audit(route).actions[0].name, "批量保存B组抗原细胞系质粒构建")

        denied = self._make_client(set())
        page = self._make_client({"molecular.page.group_b"})
        edit = self._make_client({"molecular.group_b.edit"})
        manage_only = self._make_client({"molecular.group_b.manage"})
        jing_no_edit = self._make_client({"molecular.page.group_b", "molecular.total_admin"}, display_name="杨静")
        both = self._make_client({"molecular.group_b.edit", "molecular.group_b.manage"})
        superuser = self._make_client(set(), is_superuser=True)

        first = service.save(self.db, {"project_code": "H1", "eng_type": "合成", "remark": "原备注"})
        second = service.save(self.db, {"project_code": "H2", "eng_type": "改造", "inbound_plasmid_name": "pUC"})
        done = service.save(self.db, {"project_code": "H3", "eng_type": "合成"})
        service.conclude(self.db, done["id"])

        url = "/api/molecular-cell/group-b/batch_save"
        save_url = "/api/molecular-cell/group-b/save"

        # 无权限和仅页面权限拒绝
        for client in (denied, page):
            self.assertEqual(client.post(url, json={"items": [{"id": first["id"], "project_code": "X"}]}).status_code, 403)

        # 单行 /save 接入 _expected，且 _expected 不破坏仅管理码保存备注/入库质粒名称
        note_ok = manage_only.post(save_url, json={
            "id": first["id"],
            "remark": "管理备注",
            "_expected": {"remark": "原备注"},
        })
        self.assertEqual(note_ok.status_code, 200, note_ok.text)
        self.assertEqual(note_ok.json()["data"]["remark"], "管理备注")
        note_stale = manage_only.post(save_url, json={
            "id": first["id"],
            "remark": "再次覆盖",
            "_expected": {"remark": "原备注"},
        })
        self.assertEqual(note_stale.status_code, 409, note_stale.text)
        self.db.rollback()
        self.assertEqual(self.db.get(MolecularGroupBOrder, first["id"]).remark, "管理备注")

        # 仅管理码 / 总管理无编辑码：可批量改管理日期、备注、入库质粒名称（附带 _expected），不能夹带普通列
        with patch.object(routes, "forget_now") as forget:
            conflict_batch = manage_only.post(url, json={"items": [
                {"id": first["id"], "start_date": "2026-12-01", "_expected": {"start_date": None}},
                {"id": second["id"], "inbound_plasmid_name": "pUC19", "_expected": {"inbound_plasmid_name": "过期"}},
            ]})
            self.assertEqual(conflict_batch.status_code, 409, conflict_batch.text)
            forget.assert_not_called()
            self.db.rollback()
            self.assertIsNone(self.db.get(MolecularGroupBOrder, first["id"]).start_date)

            ok_batch = jing_no_edit.post(url, json={"items": [
                {"id": first["id"], "start_date": "2026-12-01", "_expected": {"start_date": None}},
                {"id": second["id"], "inbound_plasmid_name": "pUC19", "remark": "总管理备注", "_expected": {"inbound_plasmid_name": "pUC", "remark": None}},
            ]})
            self.assertEqual(ok_batch.status_code, 200, ok_batch.text)
            forget.assert_called_once_with(self.db, "group_b", [first["id"]], commit=False)
        rows = ok_batch.json()["data"]["items"]
        self.assertEqual(rows[0]["start_date"], "2026-12-01")
        self.assertEqual(rows[1]["inbound_plasmid_name"], "pUC19")
        self.assertEqual(rows[1]["remark"], "总管理备注")

        for client in (manage_only, jing_no_edit):
            blocked = client.post(url, json={"items": [
                {"id": first["id"], "remark": "不该落库"},
                {"id": second["id"], "project_code": "偷改普通列"},
            ]})
            self.assertEqual(blocked.status_code, 403, blocked.text)
            self.db.rollback()
            self.assertEqual(self.db.get(MolecularGroupBOrder, first["id"]).remark, "管理备注")

        # 编辑码与超管：可批量改普通字段，回显未改的备注/入库质粒名称放行，改管理字段整批拒绝
        edit_ok = edit.post(url, json={"items": [
            {"id": second["id"], "target_name": "CD3", "inbound_plasmid_name": "pUC19", "_expected": {"target_name": None}},
            {"id": first["id"], "project_code": "H1-NEW", "remark": "管理备注", "_expected": {"project_code": "H1"}},
        ]})
        self.assertEqual(edit_ok.status_code, 200, edit_ok.text)
        self.assertEqual([r["id"] for r in edit_ok.json()["data"]["items"]], [second["id"], first["id"]])

        for client in (edit, superuser):
            for bad_second in (
                {"start_date": "2026-12-05"},
                {"conclude_date": "2026-12-06"},
                {"remark": "越权"},
                {"inbound_plasmid_name": "越权"},
            ):
                with self.subTest(client=client, bad_second=bad_second):
                    res = client.post(url, json={"items": [
                        {"id": first["id"], "project_code": "NO-WRITE"},
                        {"id": second["id"], **bad_second},
                    ]})
                    self.assertEqual(res.status_code, 403, res.text)
                    self.db.rollback()
                    self.assertEqual(self.db.get(MolecularGroupBOrder, first["id"]).project_code, "H1-NEW")

        # 终态行拒绝，整批回滚
        with patch.object(routes, "forget_now") as forget:
            term = both.post(url, json={"items": [
                {"id": first["id"], "conclude_date": "2026-12-09"},
                {"id": done["id"], "remark": "终态不可改"},
            ]})
            self.assertEqual(term.status_code, 409, term.text)
            forget.assert_not_called()
            self.db.rollback()
            self.assertIsNone(self.db.get(MolecularGroupBOrder, first["id"]).conclude_date)

        # 不允许新建、打点、改只读字段、空批、重复 ID、缺失行
        for payload, expected_status in (
            ({"items": [{"project_code": "NEW"}]}, 422),
            ({"items": [{"id": first["id"], "project_code": "X"}]}, 422),
            ({"items": [{"id": first["id"], "project_code": "X", "_expected": {"remark": None}}]}, 422),
            ({"items": [{"id": first["id"], "project_code": "X"}, {"id": second["id"], "mark_started": True}]}, 422),
            ({"items": [{"id": first["id"], "project_code": "X"}, {"id": second["id"], "mark_finished": True}]}, 422),
            ({"items": [{"id": first["id"], "project_code": "X"}, {"id": second["id"], "status": "已完成"}]}, 422),
            ({"items": [{"id": first["id"], "project_code": "X"}, {"id": second["id"], "group_b_order_id": "BGB-000000-HACK00"}]}, 422),
            ({"items": [{"id": first["id"], "project_code": "X"}, {"id": second["id"], "created_by": "hack"}]}, 422),
            ({"items": []}, 422),
            ({"items": [{"id": first["id"], "project_code": "A"}, {"id": first["id"], "project_code": "B"}]}, 422),
            ({"items": [{"id": first["id"], "project_code": "A"}, {"id": 99999, "project_code": "B"}]}, 404),
        ):
            with self.subTest(payload=payload):
                res = both.post(url, json=payload)
                self.assertEqual(res.status_code, expected_status, res.text)
                self.db.rollback()
                self.assertEqual(self.db.get(MolecularGroupBOrder, first["id"]).project_code, "H1-NEW")


if __name__ == "__main__":
    unittest.main()
