"""对照药合成：新下单是等待合成，结题后已入库，模板六列上传，上传不访问外部系统。"""

import re
import unittest
from datetime import datetime
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import patch
from fastapi.testclient import TestClient
from openpyxl import Workbook, load_workbook

from db.session import get_db
from main import create_app
from models.molecular_cell import MolecularReferenceDrug
from models.system import SysFeatureFlag
from modules.auth.dependencies import get_current_user
from core.errors import ConflictError, ForbiddenError, NotFoundError
from modules.auth.permissions import UserContext, get_user_context
from modules.molecular_cell.reference_drug import routes, service
from modules.system.audit_routes import route_audit
from support import DbTestCase, mock_download_drm, unpack_download

REF_RE = re.compile(r"^REF-\d{6}-[A-Z0-9]{6}$")
SERVICE_SOURCE = open(service.__file__, encoding="utf-8").read()


def _workbook(rows):
    book = Workbook()
    sheet = book.active
    for row in rows:
        sheet.append(list(row))
    output = BytesIO()
    book.save(output)
    return output.getvalue()


class ReferenceDrugTests(DbTestCase):
    tables = (MolecularReferenceDrug, SysFeatureFlag)

    def test_manual_create_waits_then_follows_start_date_and_conclude(self):
        created = service.save(self.db, {
            "target_name": " PD-1 ",
            "antibody_name": "对照-1",
            "heavy_chain_name": "H1",
            "heavy_chain_seq": "QVQL QV",
            "light_chain_name": "L1",
            "light_chain_seq": "DIQMT",
            "ordered_by": "别人",
            "ref_no": "REF-000000-HACK00",
            "status": "待审批",
            "project_level": " 普通 ",
        }, ordered_by="杨静")
        self.assertRegex(created["ref_no"], REF_RE)
        self.assertNotEqual(created["ref_no"], "REF-000000-HACK00")
        self.assertEqual(created["status"], service.STATUS_WAITING)
        self.assertEqual(created["ordered_by"], "杨静")
        self.assertEqual(created["created_by"], "杨静")
        self.assertTrue(created["ordered_at"])
        self.assertEqual(created["target_name"], "PD-1")
        self.assertEqual(created["heavy_chain_seq"], "QVQLQV")
        self.assertIsNone(created["synthesis_started_at"])
        self.assertIsNone(created["synthesis_ended_at"])
        self.assertEqual(created["project_level"], "普通")
        with self.assertRaisesRegex(ValueError, "只能选普通或加急"):
            service.save(self.db, {"id": created["id"], "project_level": "S"})

        running = service.save(self.db, {
            "id": created["id"],
            "status": "审批中",
            "ref_no": "REF-000000-HACK00",
            "synthesis_started_at": "2026-12-09 10:00",
            "project_level": "加急",
        })
        self.assertEqual(running["status"], service.STATUS_RUNNING)
        self.assertEqual(running["ordered_by"], "杨静")
        self.assertEqual(running["ref_no"], created["ref_no"])
        self.assertEqual(running["synthesis_started_at"], "2026-12-09 10:00:00")
        self.assertIsNone(running["synthesis_ended_at"])
        self.assertEqual(running["project_level"], "加急")
        self.assertEqual(running["antibody_name"], "对照-1")

        waiting = service.save(self.db, {"id": created["id"], "synthesis_started_at": ""})
        self.assertEqual(waiting["status"], service.STATUS_WAITING)
        self.assertIsNone(waiting["synthesis_started_at"])
        self.assertEqual(waiting["project_level"], "加急")

        finished = service.save(self.db, {
            "id": created["id"],
            "synthesis_ended_at": "2026-12-09 11:30:00",
        })
        self.assertEqual(finished["status"], service.STATUS_STORED)
        self.assertIsNone(finished["synthesis_started_at"])
        self.assertEqual(finished["synthesis_ended_at"], "2026-12-09 11:30:00")
        self.assertEqual(finished["antibody_name"], "对照-1")

        cleared = service.save(self.db, {
            "id": created["id"],
            "status": "等待合成",
            "synthesis_started_at": "",
            "synthesis_ended_at": "",
        })
        self.assertEqual(cleared["status"], service.STATUS_STORED)
        self.assertIsNone(cleared["synthesis_started_at"])
        self.assertIsNone(cleared["synthesis_ended_at"])
        with self.assertRaisesRegex(ValueError, "已经入库"):
            service.conclude(self.db, created["id"])
        with self.assertRaisesRegex(ValueError, "格式不正确"):
            service.save(self.db, {"id": created["id"], "synthesis_started_at": "明天"})

    def test_existing_stored_row_stays_stored_when_dates_change(self):
        row = MolecularReferenceDrug(
            ref_no="REF-251201-OLD001",
            status=service.STATUS_STORED,
            ordered_by="旧人",
            antibody_name="旧抗体",
        )
        self.db.add(row)
        self.db.commit()
        with self.assertRaisesRegex(ConflictError, "当前状态不能再点开始"):
            service.save(self.db, {"id": row.id, "synthesis_started_at": "2026-12-01"})
        self.db.rollback()
        with self.assertRaisesRegex(ConflictError, "当前状态不能再点开始"):
            service.save(self.db, {"id": row.id, "mark_started": True})
        self.db.rollback()
        kept = service.save(self.db, {
            "id": row.id,
            "synthesis_started_at": "",
            "synthesis_ended_at": "",
            "status": "等待合成",
        })
        self.assertEqual(kept["status"], service.STATUS_STORED)
        self.assertEqual(kept["ordered_by"], "旧人")
        self.assertEqual(kept["antibody_name"], "旧抗体")
        self.assertIsNone(kept["synthesis_started_at"])
        self.assertEqual(self.db.query(MolecularReferenceDrug).count(), 1)

        concurrent = service.save(self.db, {"antibody_name": "并发抗体"}, ordered_by="杨静")
        first_start = service.save(self.db, {"id": concurrent["id"], "synthesis_started_at": "2026-12-09 09:00:00"})
        second_start = service.save(self.db, {"id": concurrent["id"], "synthesis_started_at": "2026-12-09 09:05:00", "mark_started": True})
        self.assertEqual(first_start["synthesis_started_at"], "2026-12-09 09:00:00")
        self.assertEqual(second_start["synthesis_started_at"], "2026-12-09 09:00:00")
        first_end = service.save(self.db, {"id": concurrent["id"], "synthesis_ended_at": "2026-12-09 18:00:00"})
        second_end = service.save(self.db, {"id": concurrent["id"], "synthesis_ended_at": "2026-12-09 18:05:00", "mark_finished": True})
        self.assertEqual(first_end["synthesis_ended_at"], "2026-12-09 18:00:00")
        self.assertEqual(second_end["synthesis_ended_at"], "2026-12-09 18:00:00")

    def test_remark_keeps_breaks_and_leaves_status_and_times(self):
        created = service.save(self.db, {
            "antibody_name": "备注抗体",
            "synthesis_started_at": "2026-12-09 08:00:00",
            "synthesis_ended_at": "2026-12-09 18:00:00",
            "project_level": "普通",
        }, ordered_by="杨静")
        self.assertEqual(created["status"], service.STATUS_STORED)
        self.assertIsNone(created["remark"])
        noted = service.save(self.db, {"id": created["id"], "remark": " 第一行\n第二行 "}, ordered_by="杨静")
        self.assertEqual(noted["remark"], "第一行\n第二行")
        self.assertEqual(noted["status"], service.STATUS_STORED)
        self.assertEqual(noted["ordered_by"], "杨静")
        self.assertEqual(noted["ordered_at"], created["ordered_at"])
        self.assertEqual(noted["synthesis_started_at"], "2026-12-09 08:00:00")
        self.assertEqual(noted["synthesis_ended_at"], "2026-12-09 18:00:00")
        self.assertEqual(noted["project_level"], "普通")
        listed = service.get_list(self.db, {})
        self.assertEqual(listed["items"][0]["remark"], "第一行\n第二行")
        long_ok = service.save(self.db, {"id": created["id"], "remark": "字" * 1000}, ordered_by="杨静")
        self.assertEqual(len(long_ok["remark"]), 1000)
        with self.assertRaisesRegex(ValueError, "备注不能超过 1000"):
            service.save(self.db, {
                "id": created["id"],
                "remark": "字" * 1001,
                "project_level": "加急",
            }, ordered_by="杨静")
        self.db.rollback()
        kept = self.db.query(MolecularReferenceDrug).filter_by(id=created["id"]).one()
        self.assertEqual(len(kept.remark), 1000)
        self.assertEqual(kept.project_level, "普通")
        self.assertEqual(kept.status, service.STATUS_STORED)
        self.assertEqual(kept.synthesis_started_at, datetime(2026, 12, 9, 8, 0, 0))
        self.assertEqual(kept.synthesis_ended_at, datetime(2026, 12, 9, 18, 0, 0))
        with self.assertRaisesRegex(ValueError, "靶点不能超过 128"):
            service.save(self.db, {
                "id": created["id"],
                "target_name": "靶" * 129,
                "remark": "不该落下",
            }, ordered_by="杨静")
        self.db.rollback()
        kept = self.db.query(MolecularReferenceDrug).filter_by(id=created["id"]).one()
        self.assertEqual(len(kept.remark), 1000)
        self.assertIsNone(kept.target_name)
        cleared = service.save(self.db, {"id": created["id"], "remark": "  \n  "}, ordered_by="杨静")
        self.assertIsNone(cleared["remark"])
        self.assertEqual(cleared["status"], service.STATUS_STORED)
        self.assertEqual(cleared["synthesis_started_at"], "2026-12-09 08:00:00")
        self.assertEqual(cleared["synthesis_ended_at"], "2026-12-09 18:00:00")
        self.assertEqual(cleared["ordered_by"], "杨静")
        self.assertEqual(cleared["project_level"], "普通")

        stored = MolecularReferenceDrug(
            ref_no="REF-251209-NOTE01",
            status=service.STATUS_STORED,
            ordered_by="旧人",
            ordered_at=datetime(2026, 12, 8, 9, 0, 0),
            synthesis_started_at=datetime(2026, 12, 1, 9, 0, 0),
            synthesis_ended_at=datetime(2026, 12, 2, 10, 0, 0),
            project_level="A",
            antibody_name="旧抗体",
        )
        self.db.add(stored)
        self.db.commit()
        only_note = service.save(self.db, {"id": stored.id, "remark": "入库后\n只改备注"}, ordered_by="王雅洁")
        self.assertEqual(only_note["status"], service.STATUS_STORED)
        self.assertEqual(only_note["remark"], "入库后\n只改备注")
        self.assertEqual(only_note["ordered_by"], "旧人")
        self.assertEqual(only_note["ordered_at"], "2026-12-08 09:00:00")
        self.assertEqual(only_note["synthesis_started_at"], "2026-12-01 09:00:00")
        self.assertEqual(only_note["synthesis_ended_at"], "2026-12-02 10:00:00")
        self.assertEqual(only_note["project_level"], "A")
        self.assertEqual(only_note["antibody_name"], "旧抗体")
        exported, _name = service.export_workbook(self.db, {"ids": [stored.id]})
        sheet_rows = list(load_workbook(exported).active.iter_rows(values_only=True))
        self.assertEqual(sheet_rows[0][-1], "备注")
        self.assertEqual(list(sheet_rows[0]), list(service.PAGE_HEADERS))
        self.assertNotIn("备注", service.TEMPLATE_HEADERS)
        self.assertEqual(sheet_rows[1][-1], "入库后\n只改备注")
        self.assertEqual(sheet_rows[1][12], service.STATUS_STORED)

    def test_remark_requires_manager_and_echo_is_not_a_change(self):
        created = service.save(self.db, {"antibody_name": "权限抗体"}, ordered_by="测试员")
        with self.assertRaisesRegex(ForbiddenError, "没有权限修改备注"):
            service.save(
                self.db,
                {"id": created["id"], "remark": "不行", "target_name": "被改"},
                can_manage_remark=False,
            )
        self.db.rollback()
        kept = self.db.query(MolecularReferenceDrug).filter_by(id=created["id"]).one()
        self.assertIsNone(kept.remark)
        self.assertIsNone(kept.target_name)
        service.save(self.db, {"id": created["id"], "remark": "可以"}, can_manage_remark=True)
        echoed = service.save(
            self.db,
            {"id": created["id"], "remark": "可以", "target_name": "PD-1"},
            can_manage_remark=False,
        )
        self.assertEqual(echoed["remark"], "可以")
        self.assertEqual(echoed["target_name"], "PD-1")

    def test_template_has_six_columns_and_upload_stores_rows(self):
        output, filename = service.template_workbook()
        self.assertEqual(filename, "对照药合成模板.xlsx")
        headers = [cell.value for cell in next(load_workbook(output).active.iter_rows(max_row=1))]
        self.assertEqual(headers, list(service.TEMPLATE_HEADERS))

        content = _workbook([
            service.TEMPLATE_HEADERS,
            ["VISTA", "Ab-1", "VH", "EVQL", "VL", "DIQM"],
            ["", "", "", "", "", ""],
            ["PD-1", "Ab-2", "VH2", "QVQL", "VL2", "EIVL"],
        ])
        result = service.import_workbook(self.db, content, "对照药.xlsx", ordered_by="杨静")
        self.assertEqual(result["created"], 2)
        rows = self.db.query(MolecularReferenceDrug).order_by(MolecularReferenceDrug.id).all()
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0].target_name, "VISTA")
        self.assertEqual(rows[0].antibody_name, "Ab-1")
        self.assertEqual(rows[0].heavy_chain_name, "VH")
        self.assertEqual(rows[0].heavy_chain_seq, "EVQL")
        self.assertEqual(rows[0].light_chain_name, "VL")
        self.assertEqual(rows[0].light_chain_seq, "DIQM")
        self.assertEqual(rows[0].ordered_by, "杨静")
        self.assertIsNotNone(rows[0].ordered_at)
        self.assertIsNone(rows[0].synthesis_started_at)
        self.assertIsNone(rows[0].synthesis_ended_at)
        self.assertIsNone(rows[0].project_level)
        self.assertEqual(rows[0].status, service.STATUS_WAITING)
        self.assertRegex(rows[0].ref_no, REF_RE)
        self.assertEqual(rows[1].antibody_name, "Ab-2")

        with self.assertRaisesRegex(ValueError, "请先勾选"):
            service.export_workbook(self.db, {})
        exported, _name = service.export_workbook(self.db, {"ids": [rows[1].id]})
        sheet_rows = list(load_workbook(exported).active.iter_rows(values_only=True))
        self.assertEqual(list(sheet_rows[0]), list(service.PAGE_HEADERS))
        self.assertEqual(len(sheet_rows), 2)
        self.assertEqual(sheet_rows[1][1], "PD-1")
        self.assertEqual(sheet_rows[1][2], "Ab-2")
        self.assertEqual(sheet_rows[1][12], service.STATUS_WAITING)
        self.assertIn(sheet_rows[1][9], (None, ""))
        self.assertIn(sheet_rows[1][11], (None, ""))
        both, _name = service.export_workbook(self.db, {"ids": [rows[0].id, rows[1].id, rows[1].id]})
        both_rows = list(load_workbook(both).active.iter_rows(values_only=True))
        self.assertEqual([row[2] for row in both_rows[1:]], ["Ab-2", "Ab-1"])

        with self.assertRaisesRegex(ValueError, "模板列必须是"):
            service.import_workbook(self.db, _workbook([
                [*service.TEMPLATE_HEADERS, "项目等级"],
                ["VISTA", "Ab-3", "VH", "EVQL", "VL", "DIQM", "A"],
            ]), "多一列.xlsx", ordered_by="杨静")

        closed = []

        class _NoActiveBook:
            active = None

            def close(self):
                closed.append("no_active")

        with patch.object(service, "load_workbook", return_value=_NoActiveBook()):
            with self.assertRaisesRegex(ValueError, "上传文件缺少工作表"):
                service.import_workbook(self.db, b"xlsx", "空表.xlsx", ordered_by="杨静")
        self.assertEqual(closed, ["no_active"])

        class _BrokenSheet:
            def iter_rows(self, **kwargs):
                self.kwargs = kwargs
                raise RuntimeError("broken xml")

        broken_sheet = _BrokenSheet()

        class _BrokenBook:
            active = broken_sheet

            def close(self):
                closed.append("broken")

        with patch.object(service, "load_workbook", return_value=_BrokenBook()):
            with self.assertRaisesRegex(ValueError, "Excel 读取失败"):
                service.import_workbook(self.db, b"xlsx", "损坏.xlsx", ordered_by="杨静")
        self.assertEqual(closed, ["no_active", "broken"])
        self.assertEqual(broken_sheet.kwargs, {"max_row": 2003, "max_col": 25, "values_only": True})

        too_many_rows = _workbook([
            service.TEMPLATE_HEADERS,
            *(["VISTA", f"Ab-{idx}", "VH", "EVQL", "VL", "DIQM"] for idx in range(2001)),
        ])
        with self.assertRaisesRegex(ValueError, "单次最多导入 2000 行数据，请分批上传"):
            service.import_workbook(self.db, too_many_rows, "超限.xlsx", ordered_by="杨静")
        self.assertEqual(self.db.query(MolecularReferenceDrug).count(), 2)

        formula_row = service.save(self.db, {
            "target_name": "@VISTA",
            "antibody_name": "+Ab",
            "heavy_chain_name": "-VH",
        }, ordered_by="杨静")
        service.save(self.db, {"id": formula_row["id"], "remark": "=1+1"}, ordered_by="杨静")
        formula_out, _ = service.export_workbook(self.db, {"ids": [formula_row["id"]]})
        import zipfile
        with zipfile.ZipFile(BytesIO(formula_out.getvalue())) as zf:
            sheet_xml = zf.read("xl/worksheets/sheet1.xml")
        self.assertNotIn(b"<f>", sheet_xml)
        formula_out.seek(0)
        formula_sheet = load_workbook(formula_out).active
        remark_cell = formula_sheet.cell(row=2, column=len(service.PAGE_HEADERS))
        target_cell = formula_sheet.cell(row=2, column=2)
        ab_cell = formula_sheet.cell(row=2, column=3)
        vh_cell = formula_sheet.cell(row=2, column=4)
        for cell, expected in ((remark_cell, "=1+1"), (target_cell, "@VISTA"), (ab_cell, "+Ab"), (vh_cell, "-VH")):
            self.assertIn(cell.data_type, ("s", "inlineStr"))
            self.assertNotEqual(cell.data_type, "f")
            self.assertEqual(cell.value, expected)

    def test_upload_does_not_call_external_systems(self):
        for token in ("requests", "httpx", "urllib", "PROTEIN_GENE", "ONE_DB", "biocytogen", "陈国峰"):
            self.assertNotIn(token, SERVICE_SOURCE)
        content = _workbook([
            service.TEMPLATE_HEADERS,
            ["CD3", "Ab-9", "H", "AAAA", "L", "CCCC"],
        ])
        with patch("urllib.request.urlopen", side_effect=AssertionError("不应访问外部系统")) as opened:
            result = service.import_workbook(self.db, content, "对照.xlsx", ordered_by="测试员")
        opened.assert_not_called()
        self.assertEqual(result["created"], 1)
        row = self.db.query(MolecularReferenceDrug).one()
        self.assertEqual(row.status, service.STATUS_WAITING)
        self.assertEqual(row.antibody_name, "Ab-9")
        self.assertIsNone(row.project_level)

    def test_service_guards_order_fields_and_creation(self):
        created = service.save(self.db, {"antibody_name": "对照", "target_name": "VISTA"}, ordered_by="测试员")
        self.assertEqual(service.get_list(self.db, {})["remark_limit"], service._remark_limit())
        with self.assertRaisesRegex(ForbiddenError, "没有权限下单"):
            service.save(self.db, {"antibody_name": "不行"}, ordered_by="测试员", can_edit=False)
        edited = service.save(self.db, {
            "id": created["id"],
            "target_name": " PD-1 ",
            "project_level": "普通",
        }, ordered_by="测试员", can_edit=False)
        self.assertEqual(edited["target_name"], "PD-1")
        self.assertEqual(edited["project_level"], "普通")
        self.assertEqual(edited["antibody_name"], "对照")
        self.assertEqual(edited["ordered_by"], "测试员")
        self.assertEqual(edited["status"], service.STATUS_WAITING)
        with self.assertRaisesRegex(ForbiddenError, "合成时间"):
            service.save(self.db, {
                "id": created["id"],
                "synthesis_started_at": "2026-12-09 09:00:00",
            }, ordered_by="测试员", can_edit=False)
        with self.assertRaisesRegex(ForbiddenError, "没有权限修改下单人"):
            service.save(self.db, {"id": created["id"], "ordered_by": "杨静"}, ordered_by="测试员")
        changed = service.save(self.db, {
            "id": created["id"],
            "ordered_by": "王雅洁",
            "ordered_at": "2026-12-09 08:00:00",
        }, ordered_by="杨静", can_edit=False, can_edit_order=True)
        self.assertEqual(changed["ordered_by"], "王雅洁")
        self.assertEqual(changed["ordered_at"], created["ordered_at"])
        self.assertNotEqual(changed["ordered_at"], "2026-12-09 08:00:00")
        self.assertEqual(changed["target_name"], "PD-1")
        again = service.save(
            self.db, {"id": created["id"], "ordered_by": "杨静"}, ordered_by="王雅洁", can_edit_order=True,
        )
        self.assertEqual(again["ordered_by"], "杨静")
        self.assertEqual(again["ordered_at"], created["ordered_at"])

    def test_ordered_at_is_written_on_create_and_kept_on_later_save(self):
        created = service.save(self.db, {
            "antibody_name": "锁时间",
            "ordered_at": "2020-01-01 00:00:00",
        }, ordered_by="杨静")
        self.assertTrue(created["ordered_at"])
        self.assertNotEqual(created["ordered_at"], "2020-01-01 00:00:00")
        saved = service.save(self.db, {
            "id": created["id"],
            "target_name": "VISTA",
            "ordered_at": "2026-12-09 08:00:00",
        }, ordered_by="测试员", can_edit=False)
        self.assertEqual(saved["target_name"], "VISTA")
        self.assertEqual(saved["antibody_name"], "锁时间")
        self.assertEqual(saved["ordered_by"], "杨静")
        self.assertEqual(saved["ordered_at"], created["ordered_at"])
        junk = service.save(self.db, {
            "id": created["id"],
            "antibody_name": "仍在",
            "ordered_at": "",
        }, ordered_by="杨静")
        self.assertEqual(junk["antibody_name"], "仍在")
        self.assertEqual(junk["ordered_at"], created["ordered_at"])
        self.assertEqual(junk["status"], service.STATUS_WAITING)

    def test_remark_when_column_exists(self):
        limit = service._remark_limit()
        column = MolecularReferenceDrug.__table__.columns.get("remark")
        if column is None:
            self.assertIsNone(limit)
            return
        self.assertEqual(column.comment, "备注")
        self.assertEqual(limit, column.type.length)
        created = service.save(self.db, {
            "antibody_name": "Ab",
            "project_level": "普通",
            "synthesis_started_at": "2026-12-09 08:00:00",
        }, ordered_by="杨静")
        saved = service.save(
            self.db,
            {"id": created["id"], "remark": "第一行\n第二行"},
            ordered_by="测试员",
            can_edit=False,
        )
        self.assertEqual(saved["remark"], "第一行\n第二行")
        self.assertEqual(saved["ordered_by"], "杨静")
        self.assertEqual(saved["ordered_at"], created["ordered_at"])
        self.assertEqual(saved["synthesis_started_at"], "2026-12-09 08:00:00")
        self.assertIsNone(saved["synthesis_ended_at"])
        self.assertEqual(saved["project_level"], "普通")
        self.assertEqual(saved["status"], service.STATUS_RUNNING)
        self.assertEqual(saved["antibody_name"], "Ab")
        renamed = service.save(
            self.db,
            {"id": created["id"], "antibody_name": "新"},
            ordered_by="测试员",
            can_edit=False,
        )
        self.assertEqual(renamed["remark"], "第一行\n第二行")
        self.assertEqual(renamed["antibody_name"], "新")
        self.assertEqual(renamed["status"], service.STATUS_RUNNING)
        cleared = service.save(
            self.db,
            {"id": created["id"], "remark": "  \n  "},
            ordered_by="测试员",
            can_edit=False,
        )
        self.assertIsNone(cleared["remark"])
        self.assertEqual(cleared["ordered_by"], "杨静")
        self.assertEqual(cleared["ordered_at"], created["ordered_at"])
        self.assertEqual(cleared["synthesis_started_at"], "2026-12-09 08:00:00")
        self.assertIsNone(cleared["synthesis_ended_at"])
        self.assertEqual(cleared["project_level"], "普通")
        self.assertEqual(cleared["status"], service.STATUS_RUNNING)
        with self.assertRaisesRegex(ValueError, "不能超过"):
            service.save(self.db, {"id": created["id"], "remark": "字" * (limit + 1)}, ordered_by="测试员")

    def test_delete_only_this_row(self):
        first = service.save(self.db, {"antibody_name": "删我", "target_name": "PD-1"}, ordered_by="杨静")
        second = service.save(self.db, {
            "antibody_name": "留下",
            "project_level": "加急",
            "synthesis_started_at": "2026-12-09 09:00:00",
        })
        removed = service.delete_row(self.db, first["id"])
        self.assertEqual(removed, {"id": first["id"]})
        self.assertIsNone(self.db.get(MolecularReferenceDrug, first["id"]))
        kept = self.db.get(MolecularReferenceDrug, second["id"])
        self.assertEqual(kept.antibody_name, "留下")
        self.assertEqual(kept.project_level, "加急")
        self.assertEqual(kept.status, service.STATUS_RUNNING)
        self.assertEqual(self.db.query(MolecularReferenceDrug).count(), 1)
        with self.assertRaises(NotFoundError):
            service.delete_row(self.db, first["id"])

    def test_single_save_checks_expected_and_preserves_compatibility(self):
        created = service.save(self.db, {
            "target_name": "PD-1",
            "antibody_name": "Ab-1",
            "heavy_chain_seq": "QVQL QV",
            "synthesis_started_at": "2026-12-09 10:00:00",
        }, ordered_by="杨静")
        row_id = created["id"]
        service.save(self.db, {"id": row_id, "remark": "第一行\n第二行"}, ordered_by="杨静")

        # 不传 _expected 保持兼容
        no_exp = service.save(self.db, {"id": row_id, "project_level": "普通"}, ordered_by="杨静")
        self.assertEqual(no_exp["project_level"], "普通")

        # 匹配的 _expected（空白/空串等价、序列去空白、CRLF、时间归一化、忽略未提交字段）允许保存
        matched = service.save(self.db, {
            "id": row_id,
            "target_name": "VISTA",
            "heavy_chain_seq": "EVQL",
            "remark": "新备注",
            "synthesis_started_at": "",
            "_expected": {
                "target_name": " PD-1 ",
                "heavy_chain_seq": "QVQL QV",
                "remark": "第一行\r\n第二行",
                "synthesis_started_at": "2026-12-09 10:00",
                "antibody_name": "无关过期值",
                "ref_no": "REF-OTHER",
            },
        }, ordered_by="杨静")
        self.assertEqual(matched["target_name"], "VISTA")
        self.assertEqual(matched["heavy_chain_seq"], "EVQL")
        self.assertEqual(matched["remark"], "新备注")
        self.assertIsNone(matched["synthesis_started_at"])
        self.assertEqual(matched["status"], service.STATUS_WAITING)

        # 过期 _expected 拒绝覆盖
        with self.assertRaisesRegex(ConflictError, "记录已被其他用户修改"):
            service.save(self.db, {
                "id": row_id,
                "target_name": "CD3",
                "_expected": {"target_name": "PD-1"},
            }, ordered_by="杨静")
        self.db.rollback()
        self.assertEqual(self.db.get(MolecularReferenceDrug, row_id).target_name, "VISTA")

        # 并发打点 / 写时间时，旧值为空而库里已有值时按 _expected 拒绝
        started = service.save(self.db, {
            "id": row_id,
            "synthesis_started_at": "2026-12-09 09:00:00",
            "_expected": {"synthesis_started_at": None},
        }, ordered_by="杨静")
        self.assertEqual(started["synthesis_started_at"], "2026-12-09 09:00:00")
        with self.assertRaisesRegex(ConflictError, "记录已被其他用户修改"):
            service.save(self.db, {
                "id": row_id,
                "mark_started": True,
                "_expected": {"synthesis_started_at": None},
            }, ordered_by="杨静")
        self.db.rollback()

        # 非法 _expected 结构报错
        with self.assertRaisesRegex(ValueError, "_expected"):
            service.save(self.db, {"id": row_id, "target_name": "X", "_expected": ["bad"]}, ordered_by="杨静")
        self.db.rollback()
        with self.assertRaisesRegex(ValueError, "_expected"):
            service.save(self.db, {"antibody_name": "NEW", "_expected": "bad"}, ordered_by="杨静")
        self.db.rollback()

    def test_batch_save_locks_once_preserves_order_and_rolls_back_atomically(self):
        first = service.save(self.db, {"target_name": "T1", "antibody_name": "Ab1"}, ordered_by="杨静")
        second = service.save(self.db, {"target_name": "T2", "antibody_name": "Ab2"}, ordered_by="杨静")
        service.save(self.db, {"id": second["id"], "remark": "原备注"}, ordered_by="杨静")
        stored = service.save(self.db, {
            "target_name": "T3",
            "synthesis_ended_at": "2026-12-09 18:00:00",
        }, ordered_by="杨静")

        items = [
            {
                "id": second["id"],
                "antibody_name": "Ab2-NEW",
                "remark": "原备注",
                "_expected": {"antibody_name": "Ab2", "target_name": "无关"},
            },
            {
                "id": first["id"],
                "project_level": "加急",
                "_expected": {"project_level": None},
            },
        ]
        with patch.object(service, "lock_rows_by_id", wraps=service.lock_rows_by_id) as lock, \
                patch.object(self.db, "commit", wraps=self.db.commit) as commit:
            result = service.batch_save(
                self.db,
                items,
                ordered_by="测试员",
                can_edit=True,
                can_manage_time=False,
                can_manage_remark=False,
            )
        lock.assert_called_once()
        commit.assert_called_once()
        returned = result["items"]
        self.assertEqual([row["id"] for row in returned], [second["id"], first["id"]])
        self.assertEqual(returned[0]["antibody_name"], "Ab2-NEW")
        self.assertEqual(returned[0]["remark"], "原备注")
        self.assertEqual(returned[1]["project_level"], "加急")
        self.assertEqual(returned[1]["target_name"], "T1")

        # 任一行失败整批回滚，第一行不落库且 session 不留脏对象
        ok_first = {"id": first["id"], "target_name": "SHOULD-NOT-WRITE"}
        cases = [
            ([ok_first, {"id": second["id"], "antibody_name": "X", "_expected": {"antibody_name": "过期"}}], {}, ConflictError),
            ([ok_first, {"id": stored["id"], "synthesis_started_at": "2026-12-09 09:00:00"}], {"can_manage_time": True}, ConflictError),
            ([ok_first, {"id": second["id"], "project_level": "S"}], {}, ValueError),
            ([ok_first, {"id": second["id"], "target_name": "靶" * 129}], {}, ValueError),
            ([ok_first, {"id": second["id"], "synthesis_started_at": "明天"}], {"can_manage_time": True}, ValueError),
            ([ok_first, {"id": second["id"], "ordered_by": "王雅洁"}], {"ordered_by": "测试员"}, ForbiddenError),
            ([ok_first, {"id": second["id"], "remark": "越权改备注"}], {"can_manage_remark": False}, ForbiddenError),
            ([ok_first, {"id": second["id"], "synthesis_started_at": "2026-12-09 09:00:00"}], {"can_manage_time": False}, ForbiddenError),
            ([{"id": first["id"], "remark": "管理改"}, {"id": second["id"], "target_name": "无编辑权"}], {"can_edit": False, "can_manage_remark": True}, ForbiddenError),
            ([ok_first, {"id": 99999, "target_name": "X"}], {}, NotFoundError),
            ([ok_first, {"id": first["id"], "antibody_name": "DUP"}], {}, ValueError),
            ([ok_first, {"antibody_name": "CREATE-FORBIDDEN"}], {}, ValueError),
            ([], {}, ValueError),
            ([ok_first, {"id": second["id"], "mark_started": True}], {"can_manage_time": True}, ValueError),
            ([ok_first, {"id": second["id"], "mark_finished": False}], {"can_manage_time": True}, ValueError),
            ([ok_first, {"id": second["id"], "ref_no": "REF-000000-HACK00"}], {}, ValueError),
            ([ok_first, {"id": second["id"], "ordered_at": "2026-12-09 08:00:00"}], {}, ValueError),
            ([ok_first, {"id": second["id"], "status": service.STATUS_STORED}], {}, ValueError),
            ([ok_first, {"id": second["id"], "created_by": "hack"}], {}, ValueError),
            ([ok_first, {"id": second["id"], "unknown_field": "x"}], {}, ValueError),
        ]
        for batch_items, kwargs, exc_type in cases:
            with self.subTest(batch_items=batch_items, kwargs=kwargs):
                with self.assertRaises(exc_type):
                    service.batch_save(self.db, batch_items, **kwargs)
                self.assertFalse(self.db.dirty)
                self.db.rollback()
                self.assertEqual(self.db.get(MolecularReferenceDrug, first["id"]).target_name, "T1")
                self.assertEqual(self.db.get(MolecularReferenceDrug, second["id"]).antibody_name, "Ab2-NEW")


def _user(permissions, display_name="测试员", job_no=None, *, is_superuser=False) -> UserContext:
    return UserContext(
        id=2,
        username="tester",
        display_name=display_name,
        roles=[],
        permissions=permissions,
        is_superuser=is_superuser,
        job_no=job_no,
    )


class ReferenceDrugHttpTests(DbTestCase):
    tables = (MolecularReferenceDrug, SysFeatureFlag)

    def _client(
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

    @mock_download_drm
    def test_page_can_read_and_edit_can_store(self):
        denied = self._client(set())
        self.assertEqual(denied.post("/api/molecular-cell/reference-drug/list", json={}).status_code, 403)
        self.assertEqual(denied.post("/api/molecular-cell/reference-drug/save", json={}).status_code, 403)
        self.assertEqual(denied.post("/api/molecular-cell/reference-drug/conclude", json={"id": 1}).status_code, 403)
        self.assertEqual(denied.get("/api/molecular-cell/reference-drug/template").status_code, 403)

        page = self._client({"molecular.page.reference_drug"})
        self.assertEqual(page.post("/api/molecular-cell/reference-drug/list", json={}).status_code, 200)
        template = page.get("/api/molecular-cell/reference-drug/template")
        self.assertEqual(template.status_code, 200, template.text)
        headers = [cell.value for cell in next(load_workbook(BytesIO(unpack_download(template.content))).active.iter_rows(max_row=1))]
        self.assertEqual(headers, list(service.TEMPLATE_HEADERS))
        self.assertEqual(page.post("/api/molecular-cell/reference-drug/export", json={}).status_code, 422)
        self.assertEqual(page.post("/api/molecular-cell/reference-drug/save", json={}).status_code, 403)
        self.assertEqual(page.post("/api/molecular-cell/reference-drug/conclude", json={"id": 1}).status_code, 403)

        edit = self._client({"molecular.reference_drug.edit"})
        saved = edit.post("/api/molecular-cell/reference-drug/save", json={"antibody_name": "手建"})
        self.assertEqual(saved.status_code, 200, saved.text)
        body = saved.json()["data"]
        self.assertEqual(body["status"], service.STATUS_WAITING)
        self.assertEqual(body["ordered_by"], "测试员")
        self.assertRegex(body["ref_no"], REF_RE)
        self.assertTrue(body["ordered_at"])
        listed = page.post("/api/molecular-cell/reference-drug/list", json={})
        self.assertEqual(listed.status_code, 200, listed.text)
        self.assertEqual(listed.json()["data"]["remark_limit"], service._remark_limit())
        self.assertEqual(page.post("/api/molecular-cell/reference-drug/save", json={
            "id": body["id"], "project_level": "加急",
        }).status_code, 403)
        named_viewer = self._client({"molecular.page.reference_drug"}, "杨静")
        self.assertEqual(named_viewer.post("/api/molecular-cell/reference-drug/save", json={
            "id": body["id"], "ordered_by": "王雅洁",
        }).status_code, 403)
        cell = edit.post("/api/molecular-cell/reference-drug/save", json={
            "id": body["id"],
            "target_name": "PD-1",
            "project_level": "加急",
        })
        self.assertEqual(cell.status_code, 200, cell.text)
        self.assertEqual(cell.json()["data"]["target_name"], "PD-1")
        self.assertEqual(cell.json()["data"]["project_level"], "加急")
        self.assertEqual(cell.json()["data"]["antibody_name"], "手建")
        self.assertEqual(cell.json()["data"]["status"], service.STATUS_WAITING)
        self.assertEqual(page.post("/api/molecular-cell/reference-drug/save", json={
            "id": body["id"],
            "synthesis_started_at": "2026-12-09 09:00:00",
        }).status_code, 403)
        self.assertEqual(edit.post("/api/molecular-cell/reference-drug/save", json={
            "id": body["id"],
            "synthesis_started_at": "2026-12-09 09:00:00",
        }).status_code, 403)
        manage = self._client({"molecular.reference_drug.edit", "molecular.reference_drug.manage"})
        self.assertEqual(page.post("/api/molecular-cell/reference-drug/save", json={
            "id": body["id"],
            "ordered_by": "杨静",
        }).status_code, 403)
        self.assertEqual(edit.post("/api/molecular-cell/reference-drug/save", json={
            "id": body["id"],
            "ordered_by": "杨静",
        }).status_code, 403)
        self.assertEqual(edit.post("/api/molecular-cell/reference-drug/save", json={
            "id": body["id"],
            "project_level": "S",
        }).status_code, 422)
        yang = self._client({"molecular.page.reference_drug", "molecular.reference_drug.edit", "molecular.total_admin"}, "杨静")
        renamed = yang.post("/api/molecular-cell/reference-drug/save", json={
            "id": body["id"],
            "ordered_by": "王雅洁",
            "ordered_at": "2026-12-09 08:00:00",
        })
        self.assertEqual(renamed.status_code, 200, renamed.text)
        self.assertEqual(renamed.json()["data"]["ordered_by"], "王雅洁")
        self.assertEqual(renamed.json()["data"]["ordered_at"], body["ordered_at"])
        self.assertNotEqual(renamed.json()["data"]["ordered_at"], "2026-12-09 08:00:00")
        self.assertEqual(renamed.json()["data"]["project_level"], "加急")
        running = manage.post("/api/molecular-cell/reference-drug/save", json={
            "id": body["id"],
            "synthesis_started_at": "2026-12-09 09:00:00",
        })
        self.assertEqual(running.status_code, 200, running.text)
        self.assertEqual(running.json()["data"]["status"], service.STATUS_RUNNING)
        self.assertEqual(edit.post("/api/molecular-cell/reference-drug/conclude", json={"id": body["id"]}).status_code, 403)
        concluded = manage.post("/api/molecular-cell/reference-drug/conclude", json={"id": body["id"]})
        self.assertEqual(concluded.status_code, 200, concluded.text)
        self.assertEqual(concluded.json()["data"]["status"], service.STATUS_STORED)
        self.assertEqual(concluded.json()["data"]["synthesis_started_at"], "2026-12-09 09:00:00")
        self.assertIsNone(concluded.json()["data"]["synthesis_ended_at"])
        fresh = edit.post("/api/molecular-cell/reference-drug/save", json={"antibody_name": "点完成"})
        self.assertEqual(fresh.status_code, 200, fresh.text)
        finished = manage.post("/api/molecular-cell/reference-drug/save", json={
            "id": fresh.json()["data"]["id"],
            "synthesis_ended_at": "2026-12-09 12:00:00",
        })
        self.assertEqual(finished.status_code, 200, finished.text)
        self.assertEqual(finished.json()["data"]["status"], service.STATUS_STORED)
        self.assertEqual(finished.json()["data"]["synthesis_ended_at"], "2026-12-09 12:00:00")
        self.assertIsNone(finished.json()["data"]["synthesis_started_at"])
        self.assertEqual(finished.json()["data"]["antibody_name"], "点完成")
        exported = page.post("/api/molecular-cell/reference-drug/export", json={"ids": [body["id"]]})
        self.assertEqual(exported.status_code, 200, exported.text)
        sheet_rows = list(load_workbook(BytesIO(unpack_download(exported.content))).active.iter_rows(values_only=True))
        self.assertEqual(list(sheet_rows[0]), list(service.PAGE_HEADERS))
        self.assertEqual(len(sheet_rows), 2)
        self.assertEqual(sheet_rows[1][2], "手建")
        self.assertEqual(sheet_rows[1][12], service.STATUS_STORED)
        content = _workbook([service.TEMPLATE_HEADERS, ["T", "上传抗体", "H", "QQQ", "L", "WWW"]])
        uploaded = edit.post(
            "/api/molecular-cell/reference-drug/import",
            files={"file": ("对照.xlsx", content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        )
        self.assertEqual(uploaded.status_code, 200, uploaded.text)
        self.assertEqual(uploaded.json()["data"]["created"], 1)

    def test_manager_without_edit_can_only_update_management_fields(self):
        created = service.save(self.db, {"project_level": "普通"}, ordered_by="测试员")
        manager = self._client({"molecular.page.reference_drug", "molecular.reference_drug.manage"}, "杨静")
        url = "/api/molecular-cell/reference-drug/save"
        for fields in (
            {"project_level": "加急"},
            {"remark": "备注", "project_level": "加急"},
            {"mark_started": True, "project_level": "加急"},
            {"mark_started": True, "ordered_by": "王雅洁"},
        ):
            with self.subTest(fields=fields):
                self.assertEqual(manager.post(url, json={"id": created["id"], **fields}).status_code, 403)
        self.assertEqual(manager.post(url, json={"remark": "新建"}).status_code, 403)
        note = manager.post(url, json={"id": created["id"], "remark": "备注"})
        self.assertEqual(note.status_code, 200, note.text)
        self.assertEqual(note.json()["data"]["remark"], "备注")
        self.assertIsNone(note.json()["data"]["synthesis_started_at"])
        started = manager.post(url, json={"id": created["id"], "mark_started": True})
        self.assertEqual(started.status_code, 200, started.text)
        self.assertTrue(started.json()["data"]["synthesis_started_at"])
        self.assertEqual(started.json()["data"]["project_level"], "普通")
        self.assertEqual(started.json()["data"]["ordered_by"], "测试员")

    def test_delete_requires_edit_and_removes_only_this_row(self):
        denied = self._client(set())
        page = self._client({"molecular.page.reference_drug"})
        edit = self._client({"molecular.reference_drug.edit"})
        manage = self._client({"molecular.reference_drug.edit", "molecular.reference_drug.manage"})
        for client in (denied, page, edit):
            self.assertEqual(client.post("/api/molecular-cell/reference-drug/delete", json={"id": 1}).status_code, 403)

        first = edit.post("/api/molecular-cell/reference-drug/save", json={"antibody_name": "删我", "target_name": "PD-1"})
        self.assertEqual(first.status_code, 200, first.text)
        first_id = first.json()["data"]["id"]
        second = edit.post("/api/molecular-cell/reference-drug/save", json={
            "antibody_name": "留下",
            "project_level": "普通",
        })
        self.assertEqual(second.status_code, 200, second.text)
        second_id = second.json()["data"]["id"]
        self.assertEqual(page.post("/api/molecular-cell/reference-drug/delete", json={"id": first_id}).status_code, 403)
        self.assertIsNotNone(self.db.get(MolecularReferenceDrug, first_id))

        removed = manage.post("/api/molecular-cell/reference-drug/delete", json={"id": first_id})
        self.assertEqual(removed.status_code, 200, removed.text)
        self.assertEqual(removed.json()["data"], {"id": first_id})
        self.assertIsNone(self.db.get(MolecularReferenceDrug, first_id))
        kept = self.db.get(MolecularReferenceDrug, second_id)
        self.assertEqual(kept.antibody_name, "留下")
        self.assertEqual(kept.project_level, "普通")
        self.assertEqual(kept.status, service.STATUS_WAITING)
        self.assertEqual(self.db.query(MolecularReferenceDrug).count(), 1)
        missing = manage.post("/api/molecular-cell/reference-drug/delete", json={"id": first_id})
        self.assertEqual(missing.status_code, 404)
        self.assertEqual(page.post("/api/molecular-cell/reference-drug/delete", json={"id": second_id}).status_code, 403)
        self.assertIsNotNone(self.db.get(MolecularReferenceDrug, second_id))

    def test_http_batch_save_permissions_conflicts_and_audit(self):
        route = next(r for r in routes.router.routes if r.path == "/batch_save")
        self.assertEqual(route_audit(route).actions[0].name, "批量保存对照药合成")

        denied = self._client(set())
        page = self._client({"molecular.page.reference_drug"})
        named_viewer = self._client({"molecular.page.reference_drug"}, "杨静")
        edit = self._client({"molecular.reference_drug.edit"}, "测试员")
        yang_edit = self._client({"molecular.reference_drug.edit"}, "杨静")
        manage_only = self._client({"molecular.reference_drug.manage"}, "杨静")
        jing_no_edit = self._client({"molecular.page.reference_drug", "molecular.total_admin"}, "杨静")
        both_yang = self._client({"molecular.reference_drug.edit", "molecular.reference_drug.manage"}, "杨静")
        superuser = self._client(set(), "测试员", is_superuser=True)

        first = service.save(self.db, {"target_name": "PD-1", "antibody_name": "Ab1"}, ordered_by="杨静")
        second = service.save(self.db, {"target_name": "VISTA", "antibody_name": "Ab2"}, ordered_by="杨静")
        stored = service.save(self.db, {
            "target_name": "CD3",
            "synthesis_ended_at": "2026-12-09 18:00:00",
        }, ordered_by="杨静")

        url = "/api/molecular-cell/reference-drug/batch_save"
        save_url = "/api/molecular-cell/reference-drug/save"

        # 无权限、仅页面权限（即使叫杨静但无 BJ1404）均拒绝
        for client in (denied, page, named_viewer):
            self.assertEqual(client.post(url, json={"items": [{"id": first["id"], "target_name": "X"}]}).status_code, 403)

        # 单行 /save 接入 _expected，且 _expected 不破坏仅管理码保存备注/合成时间
        note_ok = manage_only.post(save_url, json={
            "id": first["id"],
            "remark": "管理备注",
            "_expected": {"remark": None},
        })
        self.assertEqual(note_ok.status_code, 200, note_ok.text)
        self.assertEqual(note_ok.json()["data"]["remark"], "管理备注")
        note_stale = manage_only.post(save_url, json={
            "id": first["id"],
            "remark": "覆盖",
            "_expected": {"remark": None},
        })
        self.assertEqual(note_stale.status_code, 409, note_stale.text)
        self.db.rollback()
        self.assertEqual(self.db.get(MolecularReferenceDrug, first["id"]).remark, "管理备注")

        # 仅管理码 / 总管理无编辑码：可批量改合成时间和备注（含 _expected），不可夹带普通列或下单人
        with patch.object(routes, "forget_now") as forget:
            stale_batch = manage_only.post(url, json={"items": [
                {"id": first["id"], "synthesis_started_at": "2026-12-09 09:00:00", "_expected": {"synthesis_started_at": None}},
                {"id": second["id"], "remark": "新备注", "_expected": {"remark": "过期"}},
            ]})
            self.assertEqual(stale_batch.status_code, 409, stale_batch.text)
            forget.assert_not_called()
            self.db.rollback()
            self.assertIsNone(self.db.get(MolecularReferenceDrug, first["id"]).synthesis_started_at)

            ok_batch = jing_no_edit.post(url, json={"items": [
                {"id": first["id"], "synthesis_started_at": "2026-12-09 09:00:00", "_expected": {"synthesis_started_at": None}},
                {"id": second["id"], "remark": "总管理备注", "_expected": {"remark": None}},
            ]})
            self.assertEqual(ok_batch.status_code, 200, ok_batch.text)
            forget.assert_called_once_with(self.db, "reference_drug", [first["id"]], commit=False)
        rows = ok_batch.json()["data"]["items"]
        self.assertEqual(rows[0]["synthesis_started_at"], "2026-12-09 09:00:00")
        self.assertEqual(rows[0]["status"], service.STATUS_RUNNING)
        self.assertEqual(rows[1]["remark"], "总管理备注")

        for client in (manage_only, jing_no_edit):
            for bad_second in ({"project_level": "加急"}, {"ordered_by": "王雅洁"}):
                with self.subTest(client=client, bad_second=bad_second):
                    blocked = client.post(url, json={"items": [
                        {"id": first["id"], "remark": "不该落库"},
                        {"id": second["id"], **bad_second},
                    ]})
                    self.assertEqual(blocked.status_code, 403, blocked.text)
                    self.db.rollback()
                    self.assertEqual(self.db.get(MolecularReferenceDrug, first["id"]).remark, "管理备注")

        # 编辑码（普通人）：可批量改普通字段及回显未改备注，不能改下单人、合成时间或备注
        edit_ok = edit.post(url, json={"items": [
            {"id": second["id"], "target_name": "VISTA-2", "remark": "总管理备注", "_expected": {"target_name": "VISTA"}},
            {"id": first["id"], "project_level": "加急", "_expected": {"project_level": None}},
        ]})
        self.assertEqual(edit_ok.status_code, 200, edit_ok.text)
        self.assertEqual([r["id"] for r in edit_ok.json()["data"]["items"]], [second["id"], first["id"]])

        for client in (edit, superuser):
            for bad_second in (
                {"ordered_by": "王雅洁"},
                {"synthesis_started_at": "2026-12-09 10:00:00"},
                {"synthesis_ended_at": "2026-12-09 18:00:00"},
                {"remark": "越权"},
            ):
                with self.subTest(client=client, bad_second=bad_second):
                    res = client.post(url, json={"items": [
                        {"id": first["id"], "target_name": "NO-WRITE"},
                        {"id": second["id"], **bad_second},
                    ]})
                    self.assertEqual(res.status_code, 403, res.text)
                    self.db.rollback()
                    self.assertEqual(self.db.get(MolecularReferenceDrug, first["id"]).target_name, "PD-1")

        # 有编辑码且同时具备管理权限：可批量改下单人 + 普通字段，无管理权限仅叫杨静不能改下单人
        self.assertEqual(
            yang_edit.post(url, json={"items": [
                {"id": first["id"], "ordered_by": "王雅洁", "_expected": {"ordered_by": "杨静"}},
            ]}).status_code,
            403,
        )
        renamed = both_yang.post(url, json={"items": [
            {"id": first["id"], "ordered_by": "王雅洁", "_expected": {"ordered_by": "杨静"}},
            {"id": second["id"], "antibody_name": "Ab2-Y", "_expected": {"antibody_name": "Ab2"}},
        ]})
        self.assertEqual(renamed.status_code, 200, renamed.text)
        self.assertEqual(renamed.json()["data"]["items"][0]["ordered_by"], "王雅洁")
        self.db.rollback()
        self.assertEqual(self.db.get(MolecularReferenceDrug, first["id"]).ordered_by, "王雅洁")

        # 终态行拒绝再填开始时间，整批回滚且不消未读
        with patch.object(routes, "forget_now") as forget:
            term = both_yang.post(url, json={"items": [
                {"id": second["id"], "synthesis_started_at": "2026-12-09 10:00:00"},
                {"id": stored["id"], "synthesis_started_at": "2026-12-09 10:00:00"},
            ]})
            self.assertEqual(term.status_code, 409, term.text)
            forget.assert_not_called()
            self.db.rollback()
            self.assertIsNone(self.db.get(MolecularReferenceDrug, second["id"]).synthesis_started_at)

        # 不允许新建、打点、改只读字段、空批、重复 ID、缺失行
        for payload, expected_status in (
            ({"items": [{"antibody_name": "NEW"}]}, 422),
            ({"items": [{"id": first["id"], "target_name": "X"}]}, 422),
            ({"items": [{"id": first["id"], "target_name": "X", "_expected": {"remark": None}}]}, 422),
            ({"items": [{"id": first["id"], "target_name": "X"}, {"id": second["id"], "mark_started": True}]}, 422),
            ({"items": [{"id": first["id"], "target_name": "X"}, {"id": second["id"], "mark_finished": True}]}, 422),
            ({"items": [{"id": first["id"], "target_name": "X"}, {"id": second["id"], "ref_no": "REF-000000-HACK00"}]}, 422),
            ({"items": [{"id": first["id"], "target_name": "X"}, {"id": second["id"], "ordered_at": "2026-12-09 08:00:00"}]}, 422),
            ({"items": [{"id": first["id"], "target_name": "X"}, {"id": second["id"], "status": service.STATUS_STORED}]}, 422),
            ({"items": [{"id": first["id"], "target_name": "X"}, {"id": second["id"], "created_by": "hack"}]}, 422),
            ({"items": []}, 422),
            ({"items": [{"id": first["id"], "target_name": "A"}, {"id": first["id"], "target_name": "B"}]}, 422),
            ({"items": [{"id": first["id"], "target_name": "A"}, {"id": 99999, "target_name": "B"}]}, 404),
        ):
            with self.subTest(payload=payload):
                res = both_yang.post(url, json=payload)
                self.assertEqual(res.status_code, expected_status, res.text)
                self.db.rollback()
                self.assertEqual(self.db.get(MolecularReferenceDrug, first["id"]).target_name, "PD-1")


if __name__ == "__main__":
    unittest.main()
