"""发现合成与验证进度：状态机、权限认领、列表筛选与排队并发。"""

import io
import struct
import tempfile
import unittest
import zipfile
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException
from openpyxl import load_workbook

from sqlalchemy import event, func, select, update

from core.config import get_settings
from core.errors import ConflictError, ForbiddenError, NotFoundError
from db.session import get_db
from main import create_app
from models.discovery import DiscoverySynthesisFile, DiscoverySynthesisOrder
from models.supernatant import SynthesisSupernatantWell
from models.system import SysFeatureFlag
from models.target import Target
from modules.auth.dependencies import get_current_user
from modules.auth.permissions import PermissionRequirement, UserContext, get_user_context
from modules.discovery.synthesis_progress import affinity_files, one_sync, positive_rate, routes, service
from modules.discovery.synthesis_progress.constants import AFFINITY_RESULT_ALL_NEG
from support import DbTestCase, mock_download_drm, unpack_download

TABLES = (Target, DiscoverySynthesisOrder, DiscoverySynthesisFile, SynthesisSupernatantWell)
FIXED_NOW = datetime(2026, 11, 17, 10, 0, 0)


class SynthesisStatusMachineTests(DbTestCase):
    tables = TABLES

    def _completed_secreted_order(self):
        row = service.save(
            self.db,
            {
                "target_name": "IL-2",
                "target_type": "分泌型",
                "order_no": "CN2602120001585",
                "arrival_date": "2026-03-17",
                "affinity_date": "2026-03-26",
            },
            created_by="测试员",
        )
        self.assertEqual(row["flow_status"], "流式不适用")
        self.assertEqual(row["status"], "已完成")
        return row

    def test_group_a_pipeline_statuses_stay_put_and_old_statuses_still_derive(self):
        held = DiscoverySynthesisOrder(
            synthesis_order_id="SYN-HOLD",
            status="待构建",
            priority="正常",
            order_kind="改造",
            supply_mode="合成到货",
            order_no="CN-HOLD",
        )
        for status in ("待构建", "构建中", "构建完成", "待转染", "转染中"):
            held.status = status
            held.affinity_status = "亲和力待检测"
            held.flow_status = "流式待检测"
            self.assertEqual(one_sync.sync_derived_statuses(held, changed_fields={"order_no"}), status)
            self.assertEqual(held.affinity_status, "亲和力待检测")
            self.assertEqual(held.flow_status, "流式待检测")
        held.status = "待检测"
        held.affinity_status = None
        held.flow_status = None
        held.arrival_date = None
        held.affinity_owner = None
        held.affinity_date = None
        held.report_reason = None
        held.flow_date = None
        self.assertEqual(one_sync.sync_derived_statuses(held, changed_fields={"order_no"}), "合成中")
        plain = DiscoverySynthesisOrder(
            synthesis_order_id="SYN-PLAIN",
            status="待下单",
            priority="正常",
            order_kind="常规合成",
            supply_mode="合成到货",
        )
        self.assertEqual(one_sync.sync_derived_statuses(plain), "待下单")
        plain.order_no = "CN-PLAIN"
        self.assertEqual(one_sync.sync_derived_statuses(plain, changed_fields={"order_no"}), "合成中")
        self.assertNotIn(plain.status, {"待构建", "构建中", "构建完成", "待转染", "转染中"})

        saved = service.save(
            self.db,
            {"target_name": "PD1", "mouse_strain": "RN", "pm": "李四"},
            created_by="测试员",
        )
        row = self.db.get(DiscoverySynthesisOrder, saved["id"])
        row.status = "构建中"
        self.db.commit()
        again = service.save(self.db, {"id": saved["id"], "order_no": "CN-KEEP"})
        self.assertEqual(again["status"], "构建中")
        self.assertEqual(again["order_no"], "CN-KEEP")
        self.assertIsNone(again["affinity_status"])
        row.status = "构建完成"
        self.db.commit()
        kept = service.save(self.db, {"id": saved["id"], "order_no": "CN-DONE"})
        self.assertEqual(kept["status"], "构建完成")
        self.assertEqual(kept["order_no"], "CN-DONE")

    def test_assay_only_skips_one_side_without_marking_not_required(self):
        flow_only = DiscoverySynthesisOrder(
            synthesis_order_id="SYN-FLOW",
            status="待检测",
            priority="正常",
            order_kind="常规合成",
            supply_mode="内部转染",
            target_type="I型跨膜",
            assay_only="流式",
            arrival_date="2026-12-01",
            affinity_status="亲和力待检测",
            flow_status="流式待检测",
        )
        self.assertEqual(one_sync.sync_derived_statuses(flow_only, changed_fields={"arrival_date"}), "待检测")
        self.assertIsNone(flow_only.affinity_status)
        self.assertEqual(flow_only.flow_status, "流式待检测")
        flow_only.flow_date = "2026-12-02"
        self.assertEqual(one_sync.sync_derived_statuses(flow_only, changed_fields={"flow_date"}), "已完成")
        self.assertIsNone(flow_only.affinity_status)
        self.assertNotEqual(flow_only.affinity_status, "亲和力不适用")

        affinity_only = DiscoverySynthesisOrder(
            synthesis_order_id="SYN-AFF",
            status="待检测",
            priority="正常",
            order_kind="常规合成",
            supply_mode="内部转染",
            target_type="I型跨膜",
            assay_only="亲和力",
            arrival_date="2026-12-01",
            affinity_status="亲和力待检测",
            flow_status="流式待检测",
        )
        self.assertEqual(one_sync.sync_derived_statuses(affinity_only, changed_fields={"arrival_date"}), "待检测")
        self.assertIsNone(affinity_only.flow_status)
        self.assertEqual(affinity_only.affinity_status, "亲和力待检测")
        affinity_only.affinity_date = "2026-12-02"
        self.assertEqual(one_sync.sync_derived_statuses(affinity_only, changed_fields={"affinity_date"}), "已完成")
        self.assertIsNone(affinity_only.flow_status)
        self.assertNotEqual(affinity_only.flow_status, "流式不适用")

        plain = DiscoverySynthesisOrder(
            synthesis_order_id="SYN-BOTH",
            status="待检测",
            priority="正常",
            order_kind="常规合成",
            supply_mode="内部转染",
            target_type="I型跨膜",
            arrival_date="2026-12-01",
            affinity_status="亲和力待检测",
            flow_status="流式待检测",
        )
        self.assertEqual(one_sync.sync_derived_statuses(plain, changed_fields={"arrival_date"}), "待检测")
        self.assertEqual((plain.affinity_status, plain.flow_status), ("亲和力待检测", "流式待检测"))

        secreted = DiscoverySynthesisOrder(
            synthesis_order_id="SYN-SEC",
            status="待检测",
            priority="正常",
            order_kind="常规合成",
            supply_mode="内部转染",
            target_type="分泌型",
            assay_only="流式",
            arrival_date="2026-12-01",
        )
        self.assertEqual(one_sync.sync_derived_statuses(secreted, changed_fields={"arrival_date"}), "待检测")
        self.assertEqual(secreted.flow_status, "流式不适用")
        self.assertEqual(secreted.affinity_status, "亲和力待检测")

        multipass = DiscoverySynthesisOrder(
            synthesis_order_id="SYN-MP",
            status="待检测",
            priority="正常",
            order_kind="常规合成",
            supply_mode="内部转染",
            target_type="多次穿膜",
            assay_only="亲和力",
            arrival_date="2026-12-01",
        )
        self.assertEqual(one_sync.sync_derived_statuses(multipass, changed_fields={"arrival_date"}), "待检测")
        self.assertEqual(multipass.affinity_status, "亲和力不适用")
        self.assertEqual(multipass.flow_status, "流式待检测")

    def test_create_and_auto_advance_through_arrival_and_assays(self):
        row = service.save(
            self.db,
            {
                "target_name": "B7-H4",
                "target_codes": ["20R015"],
                "mouse_strain": ["RNKO", "RN"],
                "synthesis_code": "20R015_RNBK01",
                "synthetic_count": "118",
                "synthetic_date": "2026-02-12",
            },
            created_by="测试员",
        )
        self.assertEqual(row["status"], "待下单")
        self.assertEqual(row["target_name"], "B7-H4")
        self.assertEqual(row["target_codes"], ["20R015"])
        self.assertEqual(row["mouse_strain"], "RN、RNKO")
        self.assertIsNone(row["owner"])
        self.assertEqual(row["synthetic_count"], 118)
        self.assertEqual(row["synthetic_date"], "2026-02-12")

        row = service.save(self.db, {"id": row["id"], "order_no": "CN2602120001585"})
        self.assertEqual(row["status"], "合成中")

        row = service.save(
            self.db,
            {"id": row["id"], "arrival_count": 113, "arrival_date": "2026-03-17"},
        )
        self.assertEqual(row["status"], "待检测")
        self.assertEqual(row["affinity_status"], "亲和力待检测")
        self.assertEqual(row["flow_status"], "流式待检测")

        row = service.save(
            self.db,
            {"id": row["id"], "affinity_status": "亲和力检测中"},
            created_by="张赞 Zan Zhang",
            scopes=frozenset({"affinity"}),
        )
        self.assertEqual(row["status"], "检测中")
        self.assertEqual(row["affinity_status"], "亲和力检测中")
        self.assertEqual(row["affinity_owner"], "张赞")

        row = service.save(
            self.db,
            {
                "id": row["id"],
                "affinity_date": "2026-03-25",
                "report_reason": "抗原重检",
                "selection_method": ["JX_P", "补挑"],
            },
        )
        self.assertEqual((row["selection_method"], row["is_rechoose"]), ("JX_P", "是"))
        self.assertEqual(row["status"], "待检测")
        self.assertEqual(row["affinity_status"], "亲和力待检测")
        self.assertEqual(row["affinity_owner"], "张赞")

        row = service.save(
            self.db,
            {"id": row["id"], "report_reason": None, "affinity_date": "2026-03-26"},
        )
        self.assertEqual(row["status"], "检测中")
        self.assertEqual(row["affinity_status"], "亲和力已完成")
        self.assertEqual(row["flow_status"], "流式待检测")
        self.assertIsNone(row["affinity_result"])

        row = service.save(self.db, {"id": row["id"], "flow_date": "2026-03-28"})
        self.assertEqual(row["flow_status"], "已完成")
        self.assertEqual(row["status"], "已完成")

    def test_manual_assay_completion_without_dates_keeps_completed(self):
        row = service.save(
            self.db,
            {"target_name": "CD6", "eng_requirement": "提高Tm"},
            created_by="兰维秋",
            scopes=frozenset({"pm"}),
        )
        manual = service.save(
            self.db,
            {"id": row["id"], "affinity_status": "亲和力已完成", "flow_status": "流式已完成"},
            created_by="兰维秋",
            scopes=frozenset({"affinity", "flow"}),
        )
        self.assertEqual(manual["status"], "已完成")
        manual = service.save(self.db, {"id": row["id"], "remark": "手工状态保持"})
        self.assertEqual(manual["status"], "已完成")

    def test_target_type_change_reopens_or_completes_order(self):
        row = self._completed_secreted_order()
        # 改成非分泌型后要补流式，已完成不能再保留
        row = service.save(self.db, {"id": row["id"], "target_type": "I型跨膜"})
        self.assertEqual(row["flow_status"], "流式待检测")
        self.assertEqual(row["status"], "检测中")
        self.assertIsNotNone(row["sort_order"])

        row = service.save(self.db, {"id": row["id"], "target_type": "分泌型"})
        self.assertEqual(row["flow_status"], "流式不适用")
        self.assertEqual(row["status"], "已完成")

        # 同值回写不算靶点类型变化，已完成保持
        row = service.save(self.db, {"id": row["id"], "target_type": "分泌型", "remark": "复核"})
        self.assertEqual(row["status"], "已完成")

    def test_assay_status_checks_use_values_from_same_payload(self):
        row = service.save(
            self.db,
            {"target_name": "B7-H4", "order_no": "CN1", "arrival_date": "2026-03-17", "report_reason": "抗原重检"},
            created_by="测试员",
        )
        with self.assertRaisesRegex(ValueError, "请先清除未出报告原因"):
            service.save(self.db, {"id": row["id"], "affinity_status": "亲和力检测中"}, created_by="张赞")

        row = service.save(
            self.db,
            {"id": row["id"], "report_reason": None, "affinity_status": "亲和力检测中"},
            created_by="张赞",
        )
        self.assertEqual(row["affinity_status"], "亲和力检测中")
        self.assertIsNone(row["affinity_owner"])

        with self.assertRaisesRegex(ValueError, "分泌型靶点不需要流式实验"):
            service.save(self.db, {"id": row["id"], "target_type": "分泌型", "flow_status": "流式待检测"})

    def test_multipass_skips_affinity_and_completes_when_flow_finishes(self):
        row = service.save(
            self.db,
            {
                "target_name": "CD20",
                "target_type": "多次穿膜",
                "order_no": "CN20",
                "arrival_date": "2026-03-17",
            },
        )
        self.assertEqual((row["affinity_status"], row["flow_status"], row["status"]), ("亲和力不适用", "流式待检测", "待检测"))
        with self.assertRaisesRegex(ValueError, "多次穿膜靶点不需要亲和力实验"):
            service.save(self.db, {"id": row["id"], "affinity_status": "亲和力待检测"})
        with self.assertRaisesRegex(ValueError, "亲和力不适用只用于多次穿膜靶点"):
            service.save(self.db, {"id": row["id"], "target_type": "I型跨膜", "affinity_status": "亲和力不适用"})

        # 还没到货时只填流式日期，停在检测中
        early = service.save(self.db, {"target_name": "CD22", "target_type": "多次穿膜", "order_no": "CN22"})
        early = service.save(self.db, {"id": early["id"], "flow_date": "2026-11-01"})
        self.assertEqual((early["status"], early["flow_status"], early["affinity_status"]), ("检测中", "已完成", "亲和力不适用"))
        early = service.save(self.db, {"id": early["id"], "arrival_date": "2026-10-30"})
        self.assertEqual(early["status"], "已完成")

        row = service.save(self.db, {"id": row["id"], "flow_status": "流式已完成"})
        self.assertEqual((row["flow_status"], row["affinity_status"], row["status"]), ("流式已完成", "亲和力不适用", "已完成"))

        # 改去其他类型要补亲和力；改回多次穿膜后流式已完成，整单再完成
        row = service.save(self.db, {"id": row["id"], "target_type": "I型跨膜"})
        self.assertEqual((row["affinity_status"], row["flow_status"], row["status"]), ("亲和力待检测", "流式已完成", "检测中"))
        row = service.save(self.db, {"id": row["id"], "target_type": "多次穿膜"})
        self.assertEqual((row["affinity_status"], row["status"]), ("亲和力不适用", "已完成"))

        row = service.save(self.db, {"id": row["id"], "status": "待检测"})
        self.assertEqual((row["affinity_status"], row["flow_status"], row["status"]), ("亲和力不适用", "流式待检测", "待检测"))

        # 已完成的分泌型改成多次穿膜后要做流式
        secreted = self._completed_secreted_order()
        secreted = service.save(self.db, {"id": secreted["id"], "target_type": "多次穿膜"})
        self.assertEqual((secreted["affinity_status"], secreted["flow_status"], secreted["status"]), ("亲和力不适用", "流式待检测", "待检测"))

    def test_manual_flow_skip_survives_cellular_type_change(self):
        rid = service.save(
            self.db,
            {"target_name": "CD9", "order_no": "CN9", "arrival_date": "2026-03-17", "target_type": "I型跨膜"},
        )["id"]
        # 细胞型之间换类型保留手动流式不适用，切去分泌型再切回才重新判断
        row = service.save(self.db, {"id": rid, "flow_status": "流式不适用"})
        self.assertEqual(row["flow_status"], "流式不适用")
        row = service.save(self.db, {"id": rid, "target_type": "II型跨膜"})
        self.assertEqual(row["flow_status"], "流式不适用")
        service.save(self.db, {"id": rid, "target_type": "分泌型"})
        row = service.save(self.db, {"id": rid, "target_type": "I型跨膜"})
        self.assertEqual(row["flow_status"], "流式待检测")

    def test_clearing_affinity_date_or_adding_reason_reverts_affinity_status(self):
        rid = service.save(
            self.db,
            {"target_name": "CD9", "order_no": "CN9", "arrival_date": "2026-03-17", "target_type": "I型跨膜"},
        )["id"]
        row = service.save(self.db, {"id": rid, "affinity_date": "2026-03-20"})
        self.assertEqual((row["affinity_status"], row["status"]), ("亲和力已完成", "检测中"))
        row = service.save(self.db, {"id": rid, "affinity_date": None})
        self.assertEqual((row["affinity_status"], row["status"]), ("亲和力待检测", "待检测"))

        service.save(self.db, {"id": rid, "affinity_date": "2026-03-21"})
        row = service.save(self.db, {"id": rid, "report_reason": "抗原重检"}, scopes=frozenset({"affinity"}))
        self.assertEqual(row["affinity_status"], "亲和力待检测")

    def test_manual_assay_stage_initializes_badges_and_resists_order_edits(self):
        rid = service.save(self.db, {"target_name": "CD1"})["id"]
        row = service.save(self.db, {"id": rid, "status": "待检测"})
        self.assertEqual((row["affinity_status"], row["flow_status"]), ("亲和力待检测", "流式待检测"))

        # 改订单号、One 回填订单号都不会退回合成阶段；清空到货日期才回去
        row = service.save(self.db, {"id": rid, "order_no": "CN100"})
        self.assertEqual(row["status"], "待检测")
        obj = self.db.get(DiscoverySynthesisOrder, rid)
        one_sync.apply_remote_snapshot_to_row(obj, {"order_no": "CN200"})
        self.assertEqual(obj.status, "待检测")
        row = service.save(self.db, {"id": rid, "arrival_date": None})
        self.assertEqual((row["status"], row["affinity_status"]), ("合成中", None))

        secreted = service.save(self.db, {"target_name": "IL2", "target_type": "分泌型"})["id"]
        row = service.save(self.db, {"id": secreted, "status": "检测中"})
        self.assertEqual((row["status"], row["flow_status"]), ("检测中", "流式不适用"))

    def test_reopening_completed_order_to_assaying_resets_both_assays(self):
        rid = service.save(self.db, {"target_name": "CD1"})["id"]
        service.save(self.db, {"id": rid, "status": "检测中"})
        service.save(self.db, {"id": rid, "affinity_status": "亲和力已完成"})
        row = service.save(self.db, {"id": rid, "flow_status": "流式已完成"})
        self.assertEqual(row["status"], "已完成")

        row = service.save(self.db, {"id": rid, "status": "检测中"})
        self.assertEqual((row["affinity_status"], row["flow_status"]), ("亲和力待检测", "流式待检测"))

    def test_pre_arrival_assay_data_undo_and_post_arrival_fallback(self):
        aff = frozenset({"affinity"})
        rid = service.save(self.db, {"target_name": "CD9", "order_no": "CN9", "target_type": "I型跨膜"})["id"]
        row = service.save(self.db, {"id": rid, "affinity_owner": "张赞"}, scopes=aff, created_by="张赞")
        self.assertEqual((row["status"], row["affinity_status"]), ("检测中", "亲和力检测中"))
        row = service.save(self.db, {"id": rid, "affinity_owner": None}, scopes=aff, created_by="张赞")
        self.assertEqual((row["status"], row["affinity_status"], row["flow_status"]), ("合成中", None, None))

        # 填日期会补上本人，删掉日期还剩人员，再删人员才退回合成中
        service.save(self.db, {"id": rid, "affinity_date": "2026-11-01"}, scopes=aff, created_by="张赞")
        row = service.save(self.db, {"id": rid, "affinity_date": None}, scopes=aff, created_by="张赞")
        self.assertEqual((row["status"], row["affinity_status"]), ("检测中", "亲和力检测中"))
        row = service.save(self.db, {"id": rid, "affinity_owner": None}, scopes=aff, created_by="张赞")
        self.assertEqual(row["status"], "合成中")

        # 已到货时清掉人员，检测中退回待检测
        service.save(self.db, {"id": rid, "arrival_date": "2026-11-02"})
        service.save(self.db, {"id": rid, "affinity_owner": "张赞"}, scopes=aff, created_by="张赞")
        row = service.save(self.db, {"id": rid, "affinity_owner": None}, scopes=aff, created_by="张赞")
        self.assertEqual((row["status"], row["affinity_status"]), ("待检测", "亲和力待检测"))

        # 内部转染手动推进的待检测不因删掉误填的日期退回
        internal = service.save(db=self.db, data={"target_name": "CD7", "supply_mode": "内部转染"})["id"]
        service.save(self.db, {"id": internal, "status": "待检测"})
        service.save(self.db, {"id": internal, "flow_date": "2026-11-03"})
        row = service.save(self.db, {"id": internal, "flow_date": None})
        self.assertEqual((row["status"], row["flow_status"]), ("待检测", "未检测"))

    def test_secreted_pre_arrival_assay_waits_for_arrival_to_complete(self):
        aff = frozenset({"affinity"})
        secreted = service.save(self.db, {"target_name": "IL2", "order_no": "CN2", "target_type": "分泌型"})["id"]
        row = service.save(self.db, {"id": secreted, "affinity_date": "2026-11-01"}, scopes=aff, created_by="张赞")
        self.assertEqual((row["status"], row["affinity_status"]), ("检测中", "亲和力已完成"))
        service.save(self.db, {"id": secreted, "affinity_date": None}, scopes=aff, created_by="张赞")
        row = service.save(self.db, {"id": secreted, "affinity_owner": None}, scopes=aff, created_by="张赞")
        self.assertEqual(row["status"], "合成中")

        service.save(self.db, {"id": secreted, "affinity_date": "2026-11-01"}, scopes=aff, created_by="张赞")
        row = service.save(self.db, {"id": secreted, "arrival_date": "2026-10-30"}, confirm_complete=True)
        self.assertEqual(row["status"], "已完成")

    def test_completion_requires_confirm(self):
        affinity = frozenset({"affinity"})
        rid = service.save(self.db, {"target_name": "CD8", "order_no": "CN3", "arrival_date": "2026-03-17"})["id"]
        service.save(self.db, {"id": rid, "flow_date": "2026-03-19"})
        payload = {"id": rid, "affinity_date": "2026-03-20"}
        with self.assertRaisesRegex(service.CompletionConfirmRequired, "CD8 · CN3.*完成后你将不能再改回"):
            service.save(self.db, dict(payload), scopes=affinity, confirm_complete=False)
        self.db.rollback()
        self.assertEqual(self.db.get(DiscoverySynthesisOrder, rid).status, "检测中")

        row = service.save(self.db, dict(payload), scopes=affinity)
        self.assertEqual(row["status"], "已完成")
        row = service.save(self.db, {"id": rid, "affinity_owner": "张赞"}, scopes=affinity, confirm_complete=False)
        self.assertEqual(row["status"], "已完成")

        # 手动选主状态已完成是明确操作，不再二次确认
        other = service.save(self.db, {"target_name": "CD10", "order_no": "CN4"})["id"]
        row = service.save(self.db, {"id": other, "status": "已完成"}, confirm_complete=False)
        self.assertEqual(row["status"], "已完成")

    def test_create_requires_fields(self):
        pm = frozenset({"pm"})
        base = {"order_kind": "改造", "supply_mode": "合成到货", "mouse_strain": "RM", "target_name": "CD6"}
        eng = {"eng_type": "Tm", "eng_method": "AI", "eng_parent_seq": "VH1", "eng_requirement": "提高Tm"}
        with self.assertRaisesRegex(ValueError, "订单性质、供应方式、小鼠品系、PM、靶点$"):
            service.save(self.db, {}, require_fields=True)
        self.db.rollback()
        with self.assertRaisesRegex(ValueError, "改造类型、改造方式、母本序列、改造要求$"):
            service.save(self.db, base, created_by="兰维秋", scopes=pm, require_fields=True)
        self.db.rollback()
        row = service.save(self.db, {**base, **eng}, created_by="兰维秋", scopes=pm, require_fields=True)
        self.assertEqual(row["pm"], "兰维秋")

    def test_engineering_order_normalizes_multi_values_and_fills_pm(self):
        row = service.save(
            self.db,
            {
                "order_kind": "改造",
                "priority": "加急",
                "target_name": "SLC3A2",
                "target_codes": ["20R389"],
                "order_no": "BAO0000575",
                "eng_type": ["Tm", "亲和力"],
                "eng_method": "NGS姐妹克隆 + AI",
                "eng_parent_seq": "Vh1$0-20R389_RNBK01AACCHS",
                "eng_requirement": "改造提高亲和力",
                "flow_note": "缺孔还未补",
            },
            created_by="王子豪 Zihao Wang",
        )
        self.assertEqual(row["target_name"], "SLC3A2")
        self.assertEqual(row["target_codes"], ["20R389"])
        self.assertEqual(row["status"], "合成中")
        self.assertEqual(row["priority"], "加急")
        self.assertEqual(row["eng_type"], "亲和力、Tm")
        self.assertEqual(row["eng_method"], "AI、NGS姐妹克隆")
        self.assertIsNone(row["owner"])
        self.assertEqual(row["pm"], "王子豪")

    def test_vhh_sequence_eng_status_choices_are_limited(self):
        self.assertTrue(service.is_vhh_sequence_eng("VHH序列改造"))
        self.assertTrue(service.is_vhh_sequence_eng("人源化、VHH序列改造"))
        self.assertTrue(service.is_vhh_sequence_eng("人源化；VHH序列改造"))
        self.assertTrue(service.is_vhh_sequence_eng("人源化,前VHH序列改造后"))
        self.assertFalse(service.is_vhh_sequence_eng("VHH亲和力"))
        self.assertFalse(service.is_vhh_sequence_eng("Tm"))

        def make(eng_type, name):
            return service.save(
                self.db,
                {
                    "order_kind": "改造",
                    "supply_mode": "内部转染",
                    "target_name": name,
                    "eng_type": eng_type,
                    "eng_method": "AI",
                    "eng_parent_seq": "VHH1",
                    "eng_requirement": "缩短",
                },
                created_by="测试员",
            )

        row = make("VHH序列改造", "CD19")
        self.assertEqual(row["status"], "合成中")
        self.assertIsNone(row["affinity_status"])
        self.assertIsNone(row["flow_status"])

        row = service.save(self.db, {"id": row["id"], "status": "待检测"})
        self.assertEqual((row["status"], row["affinity_status"], row["flow_status"]), ("待检测", None, None))

        row = service.save(
            self.db,
            {"id": row["id"], "flow_status": "流式待检测"},
            scopes=frozenset({"flow"}),
        )
        self.assertEqual((row["status"], row["flow_status"], row["affinity_status"]), ("待检测", "流式待检测", None))

        row = service.save(
            self.db,
            {"id": row["id"], "affinity_status": "亲和力不适用"},
            scopes=frozenset({"affinity"}),
        )
        self.assertEqual(
            (row["status"], row["affinity_status"], row["flow_status"]),
            ("待检测", "亲和力不适用", "流式待检测"),
        )

        with self.assertRaises(ValueError) as done:
            service.save(self.db, {"id": row["id"], "status": "已完成"})
        self.assertIn("只能改为待检测", str(done.exception))
        with self.assertRaises(ValueError) as affinity:
            service.save(self.db, {"id": row["id"], "affinity_status": "亲和力已完成"})
        self.assertIn("亲和力不适用", str(affinity.exception))
        with self.assertRaises(ValueError) as flow:
            service.save(self.db, {"id": row["id"], "flow_status": "流式已完成"})
        self.assertIn("流式待检测", str(flow.exception))

        kept = service.save(self.db, {"id": row["id"], "remark": "只改备注"})
        self.assertEqual(kept["remark"], "只改备注")
        self.assertEqual(
            (kept["status"], kept["affinity_status"], kept["flow_status"]),
            ("待检测", "亲和力不适用", "流式待检测"),
        )
        same = service.save(self.db, {"id": row["id"], "status": "待检测", "flow_status": "流式待检测"})
        self.assertEqual(same["status"], "待检测")
        self.assertEqual(same["flow_status"], "流式待检测")

        done_row = make("Tm", "CD22")
        done_row = service.save(
            self.db,
            {
                "id": done_row["id"],
                "status": "已完成",
                "affinity_status": "亲和力已完成",
                "flow_status": "流式不适用",
            },
        )
        self.assertEqual(done_row["status"], "已完成")
        done_row = service.save(self.db, {"id": done_row["id"], "eng_type": "Tm、VHH序列改造"})
        self.assertEqual(done_row["status"], "已完成")
        self.assertEqual(done_row["affinity_status"], "亲和力已完成")
        untouched = service.save(self.db, {"id": done_row["id"], "status": "已完成", "remark": "状态没变"})
        self.assertEqual(untouched["status"], "已完成")
        self.assertEqual(untouched["flow_status"], "流式不适用")
        back = service.save(self.db, {"id": done_row["id"], "status": "待检测"})
        self.assertEqual(back["status"], "待检测")
        self.assertEqual(back["affinity_status"], "亲和力已完成")
        self.assertEqual(back["flow_status"], "流式不适用")

        flowed_src = make("Tm", "CD20")
        flowed_src = service.save(
            self.db,
            {
                "id": flowed_src["id"],
                "status": "已完成",
                "affinity_status": "亲和力已完成",
                "flow_status": "流式不适用",
            },
        )
        flowed_src = service.save(self.db, {"id": flowed_src["id"], "eng_type": "亲和力；VHH序列改造"})
        flowed = service.save(
            self.db,
            {"id": flowed_src["id"], "flow_status": "流式待检测"},
            scopes=frozenset({"flow"}),
        )
        self.assertEqual(flowed["status"], "待检测")
        self.assertEqual(flowed["flow_status"], "流式待检测")
        self.assertEqual(flowed["affinity_status"], "亲和力已完成")

        other = make("人源化", "CD3")
        other = service.save(self.db, {"id": other["id"], "status": "已完成"})
        self.assertEqual(other["status"], "已完成")

        plain = make("Tm", "HER2")
        plain = service.save(
            self.db,
            {
                "id": plain["id"],
                "status": "已完成",
                "affinity_status": "亲和力已完成",
                "flow_status": "流式已完成",
            },
        )
        plain = service.save(self.db, {"id": plain["id"], "status": "待检测"})
        self.assertEqual((plain["affinity_status"], plain["flow_status"]), ("亲和力待检测", "流式待检测"))

        already = make("VHH序列改造", "PD1")
        stored = self.db.get(DiscoverySynthesisOrder, already["id"])
        stored.status = "已完成"
        stored.affinity_status = "亲和力不适用"
        stored.flow_status = "流式待检测"
        self.db.commit()
        already = service.save(self.db, {"id": already["id"], "affinity_status": "亲和力不适用"})
        self.assertEqual(already["status"], "待检测")
        self.assertEqual(already["affinity_status"], "亲和力不适用")
        self.assertEqual(already["flow_status"], "流式待检测")
        again = service.save(self.db, {"id": already["id"], "order_no": "BAO-VHH-1"})
        self.assertEqual(again["status"], "待检测")
        self.assertEqual(again["affinity_status"], "亲和力不适用")
        self.assertEqual(again["flow_status"], "流式待检测")

        fresh = make("VHH序列改造", "CLDN6")
        fresh = service.save(self.db, {"id": fresh["id"], "flow_status": "流式待检测"})
        self.assertIsNone(fresh["affinity_status"])
        self.assertEqual(fresh["status"], "待检测")
        fresh = service.save(self.db, {"id": fresh["id"], "order_no": "BAO-VHH-2"})
        self.assertIsNone(fresh["affinity_status"])
        self.assertEqual(fresh["flow_status"], "流式待检测")
        self.assertEqual(fresh["status"], "待检测")

        waiting = make("VHH序列改造", "TROP2")
        waiting = service.save(self.db, {"id": waiting["id"], "status": "待检测"})
        self.assertIsNone(waiting["affinity_status"])
        self.assertIsNone(waiting["flow_status"])
        waiting = service.save(self.db, {"id": waiting["id"], "order_no": "BAO-VHH-3"})
        self.assertEqual(waiting["status"], "待检测")
        self.assertIsNone(waiting["affinity_status"])
        self.assertIsNone(waiting["flow_status"])
        dated = service.save(self.db, {"id": waiting["id"], "affinity_date": "2026-12-01"})
        self.assertEqual(dated["affinity_status"], "亲和力已完成")
        self.assertIsNone(dated["flow_status"])

        flow_dated = make("VHH序列改造", "CD19-flow")
        flow_dated = service.save(self.db, {"id": flow_dated["id"], "status": "待检测"})
        flow_dated = service.save(self.db, {"id": flow_dated["id"], "flow_date": "2026-12-02"})
        self.assertEqual(flow_dated["flow_status"], "已完成")
        self.assertIsNone(flow_dated["affinity_status"])

        cleared = make("VHH序列改造", "EGFR")
        cleared = service.save(self.db, {"id": cleared["id"], "status": "待检测"})
        cleared = service.save(self.db, {"id": cleared["id"], "arrival_date": "2026-12-01"})
        self.assertEqual(cleared["status"], "待检测")
        cleared = service.save(self.db, {"id": cleared["id"], "arrival_date": None})
        self.assertEqual(cleared["status"], "合成中")


class SynthesisScopePermissionTests(DbTestCase):
    tables = TABLES

    def _completed_secreted_order(self):
        return service.save(
            self.db,
            {
                "target_name": "IL-2",
                "target_type": "分泌型",
                "order_no": "CN2602120001585",
                "arrival_date": "2026-03-17",
                "affinity_date": "2026-03-26",
            },
            created_by="测试员",
        )

    def test_pm_create_autofills_pm_and_leaves_owner_empty(self):
        row = service.save(
            self.db,
            {"target_name": "CD6", "eng_requirement": "提高Tm"},
            created_by="兰维秋",
            scopes=frozenset({"pm"}),
        )
        self.assertEqual((row["pm"], row["owner"]), ("兰维秋", None))

    def test_assay_scopes_close_with_reason_and_post_complete_edits(self):
        both = frozenset({"affinity", "flow"})
        rid = service.save(self.db, {"target_name": "CD6", "order_no": "CN1", "arrival_date": "2026-03-17"})["id"]
        row = service.save(self.db, {"id": rid, "report_reason": "3个克隆以下"}, created_by="张赞")
        self.assertEqual((row["affinity_status"], row["status"]), ("亲和力待检测", "待检测"))

        with self.assertRaisesRegex(ValueError, "请先清除未出报告原因"):
            service.save(self.db, {"id": rid, "affinity_status": "亲和力已完成"}, scopes=frozenset({"affinity"}))
        with self.assertRaisesRegex(ValueError, "请先清除未出报告原因"):
            service.save(self.db, {"id": rid, "affinity_status": "亲和力检测中"}, created_by="张赞")

        # 双实验员可带原因结案，改原因文字不影响；流式标不适用后整单自动完成
        row = service.save(self.db, {"id": rid, "affinity_status": "亲和力已完成"}, scopes=both)
        self.assertEqual((row["affinity_status"], row["status"]), ("亲和力已完成", "检测中"))
        row = service.save(self.db, {"id": rid, "report_reason": "3个克隆以下（复核）"}, scopes=both)
        self.assertEqual(row["affinity_status"], "亲和力已完成")
        row = service.save(self.db, {"id": rid, "flow_status": "流式不适用"}, scopes=both)
        self.assertEqual((row["flow_status"], row["status"]), ("流式不适用", "已完成"))

        # 已完成后改日期、原因不回退；实验状态要先打回才能改
        row = service.save(self.db, {"id": rid, "arrival_date": "2026-03-18"})
        row = service.save(self.db, {"id": rid, "report_reason": "全阴"}, scopes=frozenset({"affinity"}))
        self.assertEqual((row["status"], row["affinity_status"]), ("已完成", "亲和力已完成"))
        with self.assertRaisesRegex(ValueError, "先打回待检测"):
            service.save(self.db, {"id": rid, "flow_status": "流式待检测"}, scopes=both)
        for scopes in (frozenset({"affinity"}), frozenset({"full"})):
            with self.subTest(scopes=scopes), self.assertRaisesRegex(ValueError, "先打回待检测"):
                service.save(self.db, {"id": rid, "affinity_status": "亲和力检测中"}, created_by="张赞", scopes=scopes)

    def test_assay_scopes_main_status_transitions_and_reopen(self):
        both = frozenset({"affinity", "flow"})
        msg = "实验员只能把已完成的工单打回待检测，或把工单改为已取消"
        rid = service.save(self.db, {"target_name": "CD6", "order_no": "CN1", "arrival_date": "2026-03-17"})["id"]

        with self.assertRaisesRegex(ForbiddenError, "不可修改该字段"):
            service.save(self.db, {"id": rid, "status": "已完成"}, scopes=frozenset({"affinity"}))
        with self.assertRaisesRegex(ForbiddenError, msg):
            service.save(self.db, {"id": rid, "status": "已完成"}, scopes=both)

        service.save(self.db, {"id": rid, "affinity_status": "亲和力已完成"}, scopes=both)
        service.save(self.db, {"id": rid, "flow_status": "流式不适用"}, scopes=both)
        with self.assertRaisesRegex(ForbiddenError, msg):
            service.save(self.db, {"id": rid, "status": "检测中"}, scopes=both)
        with self.assertRaises(ForbiddenError):
            service.save(self.db, {"id": rid, "status": "待检测"}, scopes=frozenset({"flow"}))

        row = service.save(self.db, {"id": rid, "status": "待检测"}, scopes=both)
        self.assertEqual((row["status"], row["affinity_status"], row["flow_status"]), ("待检测", "亲和力待检测", "流式不适用"))

        service.save(self.db, {"id": rid, "affinity_status": "亲和力检测中"}, created_by="张赞")
        reopened = service.save(self.db, {"id": rid, "flow_status": "流式已完成"})
        self.assertEqual(reopened["status"], "检测中")
        self.assertEqual(service.get_list(self.db, {"status": ["亲和力检测中", "流式已完成"]})["total"], 1)

        pending = service.save(self.db, {"target_name": "CD7", "order_no": "CN2"})
        with self.assertRaisesRegex(ForbiddenError, msg):
            service.save(self.db, {"id": pending["id"], "status": "已完成"}, scopes=both)

    def test_assay_staff_with_both_scopes_can_cancel_but_not_restore(self):
        both = frozenset({"affinity", "flow"})
        msg = "实验员只能把已完成的工单打回待检测，或把工单改为已取消"
        pending = service.save(self.db, {"target_name": "CD8", "order_no": "CN3"})
        assaying = service.save(self.db, {"target_name": "CD9", "order_no": "CN4", "arrival_date": "2026-03-17"})
        completed = self._completed_secreted_order()
        self.assertEqual(assaying["status"], "待检测")

        with self.assertRaisesRegex(ForbiddenError, "不可修改该字段"):
            service.save(self.db, {"id": pending["id"], "status": "已取消"}, scopes=frozenset({"affinity"}))

        for row in (pending, assaying, completed):
            saved = service.save(self.db, {"id": row["id"], "status": "已取消"}, scopes=both)
            self.assertEqual(saved["status"], "已取消")
            self.assertIsNone(saved["sort_order"])

        for status in ("待下单", "待检测", "已取消"):
            with self.subTest(status=status), self.assertRaisesRegex(ForbiddenError, msg):
                service.save(self.db, {"id": pending["id"], "status": status}, scopes=both)

    def test_claim_lifecycle_and_seven_day_return_window(self):
        pm = frozenset({"pm"})
        rid = service.save(self.db, {"target_name": "CD6", "pm": "兰维秋"})["id"]

        with self.assertRaisesRegex(ValueError, "尚未开放认领"):
            service.claim_order(self.db, rid, "张赞", scopes=pm)
        self.assertEqual(service.claim_order(self.db, rid, None)["owner"], "无人问津")

        with patch("modules.discovery.synthesis_progress.service.now_local", return_value=FIXED_NOW):
            self.assertEqual(service.claim_order(self.db, rid, "张赞", scopes=pm)["owner"], "张赞")
            with self.assertRaisesRegex(ValueError, "不可重复认领"):
                service.claim_order(self.db, rid, "兰维秋", scopes=pm)
            self.assertEqual(service.claim_order(self.db, rid, "张赞", scopes=pm)["owner"], "无人问津")
            service.claim_order(self.db, rid, "张赞", scopes=pm)

        with patch("modules.discovery.synthesis_progress.service.now_local", return_value=FIXED_NOW + timedelta(days=8)):
            with self.assertRaisesRegex(ValueError, "超过 7 天"):
                service.claim_order(self.db, rid, "张赞", scopes=pm)
            with self.assertRaisesRegex(ForbiddenError, "超过 7 天"):
                service.save(self.db, {"id": rid, "owner": "无人问津"}, created_by="张赞", scopes=pm)
            with self.assertRaisesRegex(ForbiddenError, "只能认领"):
                service.save(self.db, {"id": rid, "owner": "兰维秋"}, created_by="张赞", scopes=pm)
            with self.assertRaisesRegex(ValueError, "已由 张赞 负责"):
                service.claim_order(self.db, rid, None)

    def test_pm_claims_order_without_pm_or_owner_as_pm(self):
        pm = frozenset({"pm"})
        rid = service.save(self.db, {"target_name": "CD7"})["id"]

        saved = service.claim_order(self.db, rid, "张赞", scopes=pm)
        self.assertEqual(saved["pm"], "张赞")
        self.assertFalse(saved["owner"])
        service.save(self.db, {"id": rid, "remark": "x"}, created_by="张赞", scopes=pm)
        with self.assertRaisesRegex(ValueError, "尚未开放认领"):
            service.claim_order(self.db, rid, "兰维秋", scopes=pm)
        with self.assertRaisesRegex(ForbiddenError, "不可修改该字段"):
            service.save(self.db, {"id": rid, "pm": "兰维秋"}, created_by="张赞", scopes=pm)

    def test_pm_ownership_and_field_restrictions(self):
        pm = frozenset({"pm"})
        rid = service.save(self.db, {"target_name": "CD6", "pm": "兰维秋"})["id"]
        service.claim_order(self.db, rid, None)
        service.claim_order(self.db, rid, "张赞", scopes=pm)

        # 已认领的工单只归负责人，PM 本人也不能改或删
        with self.assertRaisesRegex(ForbiddenError, "只有负责人"):
            service.save(self.db, {"id": rid, "remark": "x"}, created_by="兰维秋", scopes=pm)
        with self.assertRaisesRegex(ForbiddenError, "只有负责人"):
            service.delete(self.db, rid, scopes=pm, actor_name="兰维秋")

        service.save(self.db, {"id": rid, "remark": "x"}, created_by="张赞", scopes=pm)
        for field in ("pm", "target_type", "experiment_id"):
            with self.subTest(field=field), self.assertRaisesRegex(ForbiddenError, "不可修改该字段"):
                service.save(self.db, {"id": rid, field: "x"}, created_by="张赞", scopes=pm)
        with self.assertRaisesRegex(ForbiddenError, "需通过认领"):
            service.save(self.db, {"target_name": "CD7", "owner": "兰维秋"}, created_by="兰维秋", scopes=pm)

        # 没有负责人时归 PM
        other = service.save(self.db, {"target_name": "CD7", "pm": "兰维秋"})["id"]
        with self.assertRaisesRegex(ForbiddenError, "只有本人是 PM"):
            service.save(self.db, {"id": other, "remark": "x"}, created_by="张赞", scopes=pm)
        service.save(self.db, {"id": other, "remark": "x"}, created_by="兰维秋", scopes=pm)

    def test_assay_scope_field_isolation_and_owner_autofill(self):
        rid = service.save(self.db, {"target_name": "CD6", "pm": "兰维秋"})["id"]
        with self.assertRaises(ForbiddenError):
            service.save(self.db, {"id": rid, "flow_note": "x"}, scopes=frozenset({"affinity"}))
        with self.assertRaises(ForbiddenError):
            service.save(self.db, {"id": rid, "affinity_result": "x"}, scopes=frozenset({"flow"}))

        affinity = frozenset({"affinity"})
        row = service.save(self.db, {"id": rid, "affinity_date": "2026-11-03"}, created_by="张赞 Zan", scopes=affinity)
        self.assertEqual(row["affinity_owner"], "张赞")
        row = service.save(self.db, {"id": rid, "affinity_date": "2026-11-04"}, created_by="兰维秋", scopes=affinity)
        self.assertEqual(row["affinity_owner"], "张赞")

    def test_affinity_owner_multi_autofill_and_options_filter(self):
        affinity = frozenset({"affinity"})
        rid = service.save(self.db, {"target_name": "CD8", "order_no": "CN8", "arrival_date": "2026-11-01"})["id"]
        row = service.save(self.db, {"id": rid, "affinity_owner": ["张赞", "黄志诚", "张赞"]})
        self.assertEqual(row["affinity_owner"], "张赞、黄志诚")

        row = service.save(self.db, {"id": rid, "affinity_status": "亲和力检测中"}, created_by="兰维秋", scopes=affinity)
        self.assertEqual(row["affinity_owner"], "张赞、黄志诚")
        row = service.save(self.db, {"id": rid, "affinity_status": "亲和力待检测"})
        self.assertEqual(row["affinity_owner"], "张赞、黄志诚")

        # 管理员改检测中不填本人，实验员在为空时填本人
        service.save(self.db, {"id": rid, "affinity_owner": None})
        row = service.save(self.db, {"id": rid, "affinity_status": "亲和力检测中"}, created_by="管理员")
        self.assertIsNone(row["affinity_owner"])
        service.save(self.db, {"id": rid, "affinity_status": "亲和力待检测"})
        row = service.save(self.db, {"id": rid, "affinity_status": "亲和力检测中"}, created_by="兰维秋", scopes=affinity)
        self.assertEqual(row["affinity_owner"], "兰维秋")

        self.assertEqual(service.get_options(self.db)["affinity_owners"], ["兰维秋"])
        values = service.get_column_values(self.db, {"field": "affinity_owner"})["items"]
        self.assertEqual([item["value"] for item in values], ["兰维秋"])
        service.save(self.db, {"id": rid, "affinity_owner": "张赞+黄志诚"})
        found = service.get_list(self.db, {"field_filters": [{"field": "affinity_owner", "values": ["黄志诚"]}]})
        self.assertEqual([item["id"] for item in found["items"]], [rid])

    def test_engineering_scope_create_edit_and_delete_permissions(self):
        eng = frozenset({"eng"})
        need = {"order_kind": "常规合成", "mouse_strain": "RM", "target_name": "CD6"}
        with self.assertRaisesRegex(ForbiddenError, "只能操作改造"):
            service.save(self.db, {**need, "supply_mode": "合成到货"}, created_by="李四 Li Si", scopes=eng, require_fields=True)
        self.db.rollback()

        row = service.save(self.db, {**need, "supply_mode": "内部转染"}, created_by="李四 Li Si", scopes=eng, require_fields=True)
        self.assertEqual((row["pm"], row["order_sender"], row["synthetic_corp"]), ("李四", "李四 Li Si", "内部"))
        rid = row["id"]

        saved = service.save(
            self.db, {"id": rid, "pm": "张赞", "arrival_date": "2026-11-03", "synthetic_corp": "擎科"}, scopes=eng
        )
        self.assertEqual((saved["pm"], saved["synthetic_corp"]), ("张赞", "擎科"))
        for field in ("owner", "flow_note", "affinity_result"):
            with self.subTest(field=field), self.assertRaisesRegex(ForbiddenError, "不可修改该字段"):
                service.save(self.db, {"id": rid, field: "x"}, created_by="李四", scopes=eng)
            self.db.rollback()
        with self.assertRaisesRegex(ForbiddenError, "只能操作改造"):
            service.save(self.db, {"id": rid, "supply_mode": "合成到货"}, created_by="李四", scopes=eng)
        self.db.rollback()

        normal = service.save(self.db, {"target_name": "CD7"})["id"]
        with self.assertRaisesRegex(ForbiddenError, "只能操作改造"):
            service.save(self.db, {"id": normal, "remark": "x"}, created_by="李四", scopes=eng)
        self.db.rollback()
        with self.assertRaisesRegex(ForbiddenError, "只能操作改造"):
            service.delete(self.db, normal, scopes=eng, actor_name="李四")
        self.db.rollback()

        service.save(self.db, {"id": rid, "status": "已取消"}, scopes=eng)
        service.delete(self.db, rid, scopes=eng, actor_name="李四")
        self.assertIsNone(self.db.get(DiscoverySynthesisOrder, rid))

    def test_engineering_corp_default_and_reclassify_with_pm_scope(self):
        eng = frozenset({"eng"})
        arrival = service.save(self.db, {"order_kind": "改造", "target_name": "CD8"}, created_by="李四", scopes=eng)
        self.assertEqual(arrival["synthetic_corp"], "内部")
        linked = self.db.get(DiscoverySynthesisOrder, arrival["id"])
        one_sync.apply_remote_snapshot_to_row(linked, {"order_no": "CN1", "synthetic_corp": "君跻"})
        self.assertEqual(linked.synthetic_corp, "君跻")

        saved = service.save(
            self.db, {"id": arrival["id"], "order_kind": "常规合成"}, created_by="李四", scopes=frozenset({"pm", "eng"})
        )
        self.assertEqual(saved["order_kind"], "常规合成")

    def test_corp_hidden_without_full_edit(self):
        drift = {"field": "synthetic_corp", "current": "擎科", "remote": "金斯瑞"}
        row = {"synthetic_corp": "擎科", "source_snapshot": {"synthetic_corp": "擎科"}, "drift_fields": [drift]}
        masked = service.mask_synthetic_corp({"items": [row, {"synthetic_corp": None}]})["items"]
        self.assertEqual(masked[0]["synthetic_corp"], "***")
        self.assertEqual(masked[0]["source_snapshot"]["synthetic_corp"], "***")
        self.assertEqual((masked[0]["drift_fields"][0]["current"], masked[0]["drift_fields"][0]["remote"]), ("***", "***"))
        self.assertIsNone(masked[1]["synthetic_corp"])

        rows = [
            {"order_kind": "常规合成", "supply_mode": "合成到货", "synthetic_corp": "擎科"},
            {"order_kind": "常规合成", "supply_mode": "改亚型", "synthetic_corp": "内部"},
        ]
        kept = service.mask_synthetic_corp(rows, keep_engineering_rows=True)
        self.assertEqual([item["synthetic_corp"] for item in kept], ["***", "内部"])

        query = service.without_corp_query({
            "synthetic_corp": "擎科",
            "sort_field": "synthetic_corp",
            "field_filters": [{"field": "synthetic_corp", "values": ["擎科"]}, {"field": "owner", "values": ["张赞"]}],
        })
        self.assertEqual(query, {"field_filters": [{"field": "owner", "values": ["张赞"]}]})


class SynthesisOptionsAndListTests(DbTestCase):
    tables = TABLES

    def test_person_options_use_own_field_by_frequency(self):
        for pm, affinity_owner in (("兰维秋", "赵雨蕾"), ("安高", "黄志诚"), ("安高", "黄志诚")):
            service.save(self.db, {"target_name": "CD1", "pm": pm, "affinity_owner": affinity_owner})
        options = service.get_options(self.db)
        self.assertEqual(options["affinity_owners"], ["黄志诚", "赵雨蕾"])
        self.assertEqual(options["pms"], ["安高", "兰维秋"])
        self.assertEqual(options["owners"], ["无人问津"])

    def test_default_groups_targets_but_queue_puts_completed_out_of_queue(self):
        completed = service.save(
            self.db,
            {
                "target_name": "IL-2",
                "target_type": "分泌型",
                "order_no": "CN1",
                "arrival_date": "2026-03-17",
                "affinity_date": "2026-03-26",
            },
            created_by="测试员",
        )
        active = service.save(self.db, {"target_name": "SLC3A2", "order_no": "BAO1"}, created_by="测试员")

        default_list = service.get_list(self.db, {})["items"]
        self.assertEqual([item["id"] for item in default_list], [completed["id"], active["id"]])
        queue_list = service.get_list(self.db, {"sort_field": "sort_order"})["items"]
        self.assertEqual(queue_list[0]["id"], active["id"])
        self.assertEqual(queue_list[0]["sort_order"], 1)
        self.assertIsNone(queue_list[1]["sort_order"])

    def test_quick_filter_has_drift_matches_source_difference(self):
        service.save(self.db, {"target_name": "CD3", "order_no": "CN1", "flow_note": "有说明", "report_reason": "异常"})
        drifted = service.save(
            self.db,
            {
                "target_name": "CD4",
                "order_no": "CN2",
                "synthetic_count": 10,
                "synthetic_date": "2026-04-02",
                "arrival_count": 8,
                "arrival_date": "2026-04-17",
            },
        )
        self.db.get(DiscoverySynthesisOrder, drifted["id"]).source_snapshot = {
            "order_no": "GS2",
            "synthetic_count": 12,
            "synthetic_date": "2026-04-01",
            "arrival_count": 9,
            "arrival_date": "2026-04-15",
        }
        alias = service.save(self.db, {"target_name": "CD5", "order_no": "CN3", "synthetic_count": 5})
        self.db.get(DiscoverySynthesisOrder, alias["id"]).source_snapshot = {"order_no": "GS3", "synthetic_count": 5}
        empty_local = service.save(self.db, {"target_name": "CD6", "order_no": "CN4"})
        self.db.get(DiscoverySynthesisOrder, empty_local["id"]).source_snapshot = {
            "synthetic_count": 3,
            "arrival_date": "2026-05-01",
        }
        other = service.save(self.db, {"target_name": "CD8", "order_no": "BAO1", "is_rechoose": "否"})
        self.db.get(DiscoverySynthesisOrder, other["id"]).source_snapshot = {"is_rechoose": "是"}
        self.db.commit()

        data = service.get_list(self.db, {"quick_filter": "has_drift", "limit": 50})
        self.assertEqual({item["target_name"] for item in data["items"]}, {"CD4", "CD8"})
        self.assertEqual(data["total"], 2)
        self.assertEqual(data["stats"]["has_drift"], 2)
        self.assertEqual(data["stats"]["all"], 5)


class SynthesisHeaderFilterTests(DbTestCase):
    tables = TABLES
    ROWS = [
        dict(status="待下单", owner="甲", target_name="PD-L1", target_codes=["20R001"],
             mouse_strain="RN、RNKO", synthesis_code="S001", synthetic_count=10,
             synthetic_date="2026-01-05", remark="首批", target_color="red"),
        dict(status="合成中", owner="乙", target_name="CD274", target_codes=["20R001"],
             mouse_strain="RN", synthesis_code="S002", synthetic_count=50,
             synthetic_date="2026-02-10", remark=None),
        dict(status="已完成", owner=None, target_name="HER2", target_codes=["20R002"],
             mouse_strain="RNKO", synthesis_code="S003", synthetic_count=None,
             synthetic_date=None, remark="补做 100%"),
        dict(status="合成中", owner="甲", target_name="PD-L1&HER2", target_codes=["20R001", "20R002"],
             mouse_strain=None, synthesis_code="S004", synthetic_count=80,
             synthetic_date="2026-03-01", remark=""),
    ]

    def setUp(self):
        super().setUp()
        for index, row in enumerate(self.ROWS, start=1):
            self.db.add(DiscoverySynthesisOrder(
                synthesis_order_id=f"SO{index:03d}",
                order_kind="常规",
                supply_mode="自合成",
                **row,
            ))
        self.db.commit()

    def codes(self, *field_filters, **extra):
        data = {"limit": 50, "field_filters": list(field_filters), **extra}
        return sorted(item["synthesis_code"] for item in service.get_list(self.db, data)["items"])

    def values(self, field, **extra):
        return service.get_column_values(self.db, {"field": field, **extra})

    def test_values_and_exclude_handle_blank(self):
        self.assertEqual(self.codes({"field": "owner", "values": ["甲"]}), ["S001", "S004"])
        self.assertEqual(self.codes({"field": "owner", "values": ["乙", ""]}), ["S002", "S003"])
        self.assertEqual(self.codes({"field": "owner", "exclude": ["甲"]}), ["S002", "S003"])
        self.assertEqual(self.codes({"field": "owner", "exclude": ["甲", ""]}), ["S002"])
        self.assertEqual(self.codes({"field": "remark", "exclude": [""]}), ["S001", "S003"])

    def test_conditions(self):
        self.assertEqual(self.codes({"field": "remark", "condition": {"op": "contains", "value": "100%"}}), ["S003"])
        self.assertEqual(
            self.codes({"field": "remark", "condition": {"op": "not_contains", "value": "首"}}),
            ["S002", "S003", "S004"],
        )
        self.assertEqual(self.codes({"field": "synthetic_count", "condition": {"op": "gte", "value": "50"}}), ["S002", "S004"])
        self.assertEqual(
            self.codes({"field": "synthetic_date", "condition": {"op": "between", "value": "2026-02-01", "value2": "2026-03-31"}}),
            ["S002", "S004"],
        )
        self.assertEqual(self.codes({"field": "synthetic_date", "condition": {"op": "blank"}}), ["S003"])
        self.assertEqual(
            self.codes({"field": "eng_result", "condition": {"op": "blank"}}),
            ["S001", "S002", "S003", "S004"],
        )
        self.assertEqual(
            self.codes({"field": "synthetic_date", "condition": {"op": "between", "value": "2026/2/1", "value2": "2026.3.31"}}),
            ["S002", "S004"],
        )
        for bad_filter in (
            {"field": "synthetic_date", "condition": {"op": "gte", "value": "2026-13-01"}},
            {"field": "synthetic_date", "condition": {"op": "gte", "value": "01/01/2026"}},
            {"field": "sort_order", "values": ["1"]},
        ):
            with self.subTest(bad_filter=bad_filter), self.assertRaises(ValueError):
                self.codes(bad_filter)

    def test_mouse_strain_csv_filter_and_values(self):
        self.assertEqual(self.codes({"field": "mouse_strain", "values": ["RN"]}), ["S001", "S002"])
        self.assertEqual(self.codes({"field": "mouse_strain", "exclude": ["RN"]}), ["S003", "S004"])
        strains = self.values("mouse_strain")["items"]
        self.assertEqual({item["value"]: item["count"] for item in strains}, {"RN": 2, "RNKO": 2, "": 1})

    def test_target_name_aliases_and_color_filter(self):
        self.assertEqual(self.codes({"field": "target_name", "values": ["PD-L1"]}), ["S001", "S002", "S004"])
        self.assertEqual(self.codes({"field": "target_name", "exclude": ["HER2"]}), ["S001", "S002"])
        targets = self.values("target_name")["items"]

        def group_count(name):
            hits = [item for item in targets if name in (item["value"], *item["aliases"])]
            self.assertEqual(len(hits), 1, name)
            return hits[0]["count"]

        self.assertEqual(group_count("PD-L1"), 3)
        self.assertEqual(group_count("CD274"), 3)
        self.assertEqual(group_count("HER2"), 2)
        self.assertEqual(group_count("PD-L1&HER2"), 1)

        searched = self.values("target_name", value_keyword="cd274")["items"]
        self.assertEqual(len(searched), 1)
        self.assertIn("PD-L1", (searched[0]["value"], *searched[0]["aliases"]))
        self.assertEqual(self.codes({"field": "target_name", "values": [searched[0]["value"]]}), ["S001", "S002", "S004"])
        self.assertEqual(self.codes({"field": "target_name", "colors": ["red"]}), ["S001"])

    def test_target_codes_json_filter_and_values(self):
        self.assertEqual(self.codes({"field": "target_codes", "values": ["20R002"]}), ["S003", "S004"])
        self.assertEqual(self.codes({"field": "target_codes", "exclude": ["20R001"]}), ["S003"])
        listed = self.values("target_codes")["items"]
        self.assertEqual({item["value"]: item["count"] for item in listed}, {"20R001": 3, "20R002": 2})

    def test_sender_affinity_owner_and_rechoose_filters(self):
        self.db.execute(
            update(DiscoverySynthesisOrder)
            .where(DiscoverySynthesisOrder.synthesis_code == "S001")
            .values(order_sender="任鸿滨", affinity_owner="张三、李四")
        )
        self.db.execute(
            update(DiscoverySynthesisOrder)
            .where(DiscoverySynthesisOrder.synthesis_code == "S002")
            .values(is_rechoose="是")
        )
        self.db.commit()
        self.assertEqual(self.codes({"field": "order_sender", "values": ["任鸿滨"]}), ["S001"])
        self.assertEqual(self.codes(order_sender="任鸿滨"), ["S001"])
        self.assertEqual(self.codes(affinity_owner=["李四"]), ["S001"])
        self.assertEqual(self.codes(is_rechoose="是"), ["S002"])
        self.assertEqual(self.values("order_sender")["items"], [{"value": "任鸿滨", "count": 1}, {"value": "", "count": 3}])

    def test_status_header_includes_assay_sub_statuses(self):
        for code, status, affinity, flow in (
            ("S005", "检测中", "亲和力已完成", "流式待检测"),
            ("S006", "待检测", "亲和力待检测", "流式待检测"),
            ("S007", "已完成", "亲和力已完成", "流式已完成"),
        ):
            self.db.add(DiscoverySynthesisOrder(
                synthesis_order_id=f"SO{code}", order_kind="常规", supply_mode="自合成",
                synthesis_code=code, status=status, affinity_status=affinity, flow_status=flow,
            ))
        self.db.commit()

        listed = [(item["value"], item["count"]) for item in self.values("status")["items"]]
        self.assertEqual(listed, [
            ("待下单", 1), ("合成中", 2), ("待检测", 1), ("检测中", 1), ("已完成", 2),
            ("亲和力待检测", 1), ("亲和力已完成", 1), ("流-待测", 2),
        ])
        # 已完成行的子状态不计入，也不被子状态筛中
        self.assertEqual(self.codes({"field": "status", "values": ["亲和力已完成"]}), ["S005"])
        self.assertEqual(self.codes({"field": "status", "values": ["亲和力已完成", "流式待检测"]}), ["S005"])
        self.assertEqual(self.codes({"field": "status", "values": ["待下单", "流式待检测"]}), ["S001", "S005", "S006"])
        self.assertEqual(
            self.codes({"field": "status", "exclude": ["流式待检测"]}),
            ["S001", "S002", "S003", "S004", "S007"],
        )
        self.assertEqual(self.codes(status="亲和力待检测"), ["S006"])
        self.assertEqual(self.codes(status="流-待测"), ["S005", "S006"])
        self.assertEqual(self.codes({"field": "status", "values": ["流-待测"]}), ["S005", "S006"])

        # 组合项两项都要满足，多个组合之间取或；状态列取值不列组合，子弹窗的取值才列
        self.assertEqual(self.codes(status="亲和力已完成且流式待检测"), ["S005"])
        self.assertEqual(self.codes(status=["亲和力已完成且流式待检测", "亲和力待检测且流式待检测"]), ["S005", "S006"])
        self.assertEqual(self.codes(status=["亲和力已完成且流式已完成", "待下单"]), ["S001"])
        breakdown = self.values("status_breakdown", field_filters=[{"field": "status", "values": ["合成中"]}])
        self.assertEqual([(item["value"], item["count"]) for item in breakdown["items"]], [
            *listed, ("亲和力待检测且流-待测", 1), ("亲和力已完成且流-待测", 1),
        ])

    def test_status_breakdown_matches_list_for_each_display_group(self):
        groups = {
            "流-待测": ["未检测", "流式待检测", "待检测"],
            "流-测中": ["检测中"],
            "流-PPTing": ["待做PPT"],
            "流-重测": ["需重检", "未检测（重检）"],
            "流-完成": ["已完成", "流式已完成"],
            "流·不做": ["流式不适用"],
        }
        for i, value in enumerate([v for values in groups.values() for v in values]):
            self.db.add(DiscoverySynthesisOrder(
                synthesis_order_id=f"SO-B{i}", synthesis_code=f"B{i}", owner="甲",
                order_kind="常规", supply_mode="自合成", status="检测中",
                affinity_status="亲和力已完成", flow_status=value,
            ))
        self.db.add(DiscoverySynthesisOrder(
            synthesis_order_id="SO-C0", synthesis_code="C0", owner="乙", order_kind="常规",
            supply_mode="自合成", status="待检测", affinity_status="亲和力已完成", flow_status="检测中",
        ))
        self.db.commit()

        owner = {"field": "owner", "values": ["甲"]}
        for pending in (False, True):
            scope = {"view_group": "assay", "flow_pending": pending}
            items = self.values("status_breakdown", status="已完成", **scope,
                                field_filters=[owner, {"field": "status", "values": ["合成中"]}])["items"]
            counts = {item["value"]: item["count"] for item in items}
            self.assertEqual(counts["检测中"], len(self.codes(owner, **scope)))
            self.assertNotIn("待检测", counts)
            self.assertEqual(sum(counts.get(label, 0) for label in groups), counts["检测中"])
            for label, stored in groups.items():
                combo = f"亲和力已完成且{label}"
                if not pending:
                    self.assertEqual(counts[label], len(stored))
                self.assertEqual(counts.get(label), counts.get(combo))
                self.assertEqual(counts.get(combo, 0), len(self.codes(owner, status=combo, **scope)))
                self.assertEqual(self.codes(owner, status=label, **scope), self.codes(owner, status=combo, **scope))
        self.assertEqual(self.codes(status="亲和力已完成且流式待检测"), ["B1"])
        self.assertEqual(self.codes(status=["亲和力已完成且流-完成", "亲和力已完成且流-重测"]),
                         ["B5", "B6", "B7", "B8"])

    def test_value_list_ignores_own_header_filter_and_keeps_others(self):
        own = {"field": "owner", "values": ["甲"]}
        listed = self.values("owner", field_filters=[own])["items"]
        self.assertEqual({item["value"] for item in listed}, {"甲", "乙", ""})
        other = {"field": "status", "values": ["合成中"]}
        listed = self.values("owner", field_filters=[other])["items"]
        self.assertEqual({item["value"]: item["count"] for item in listed}, {"甲": 1, "乙": 1})

    def test_value_orders_and_truncation(self):
        recent = self.values("synthesis_code", value_order="recent", value_limit=2)
        self.assertEqual([item["value"] for item in recent["items"]], ["S004", "S003"])
        self.assertTrue(recent["truncated"])
        dates = self.values("synthetic_date", value_order="value_desc")["items"]
        self.assertEqual(dates[0]["value"], "2026-03-01")
        self.assertEqual(dates[-1], {"value": "", "count": 1})
        statuses = [item["value"] for item in self.values("status")["items"]]
        self.assertEqual(statuses, ["待下单", "合成中", "已完成"])

    def test_header_sort_uses_business_order_and_blanks_last(self):
        rows = service.get_list(self.db, {"limit": 50, "sort_field": "status", "sort_dir": "desc"})["items"]
        self.assertEqual([row["status"] for row in rows], ["已完成", "合成中", "合成中", "待下单"])
        rows = service.get_list(self.db, {"limit": 50, "sort_field": "owner", "sort_dir": "asc"})["items"]
        self.assertEqual([row["owner"] for row in rows], ["乙", "甲", "甲", None])
        rows = service.get_list(self.db, {"limit": 50, "sort_field": "owner", "sort_dir": "desc"})["items"]
        self.assertEqual([row["owner"] for row in rows], ["甲", "甲", "乙", None])

    def test_stats_and_export_follow_header_filters(self):
        header = [{"field": "status", "exclude": ["合成中"]}]
        data = service.get_list(self.db, {"limit": 50, "field_filters": header})
        self.assertEqual(data["total"], 2)
        self.assertEqual(data["stats"]["all"], 2)
        self.assertEqual(data["stats"]["synthesizing"], 0)
        with patch.object(service, "build_list_workbook", side_effect=lambda **kw: kw) as built:
            service.export_list_workbook(self.db, {
                "field_filters": header, "sort_field": "synthesis_code", "sort_dir": "desc",
            })
        rows = built.call_args.kwargs["rows"]
        code_at = [h for h, _ in service.EXPORT_COLUMNS].index("送测转码")
        self.assertEqual([row[code_at] for row in rows], ["S003", "S001"])
        self.assertIn(("亲和力总结", "affinity_result"), service.EXPORT_COLUMNS)
        self.assertNotIn("亲和力结果", [header for header, _ in service.EXPORT_COLUMNS])

    def test_value_search_keeps_list_keyword_and_text_search(self):
        found = self.values("remark", value_keyword="补做", value_order="recent")["items"]
        self.assertEqual(found, [{"value": "补做 100%", "count": 1}])
        listed = self.values("owner", keyword="S00")["items"]
        self.assertEqual({item["value"]: item["count"] for item in listed}, {"甲": 2, "乙": 1, "": 1})
        listed = self.values("owner", keyword="PD-L1", value_keyword="甲")["items"]
        self.assertEqual(listed, [{"value": "甲", "count": 2}])


class SynthesisQueueTests(DbTestCase):
    tables = TABLES

    def _sorts(self, *row_ids: int) -> list[int | None]:
        self.db.expire_all()
        return [self.db.get(DiscoverySynthesisOrder, rid).sort_order for rid in row_ids]

    def test_queue_placement_priority_reorder_terminal_and_delete(self):
        r1 = service.save(self.db, {"target_name": "T1"}, created_by="测试员")
        r2 = service.save(self.db, {"target_name": "T2"}, created_by="测试员")
        r3 = service.save(self.db, {"target_name": "T3", "priority": "加急"}, created_by="测试员")
        self.assertEqual(self._sorts(r1["id"], r2["id"], r3["id"]), [2, 3, 1])

        service.save(self.db, {"id": r2["id"], "priority": "加急"})
        self.assertEqual(self._sorts(r1["id"], r2["id"], r3["id"]), [3, 2, 1])
        service.save(self.db, {"id": r3["id"], "priority": "正常"})
        self.assertEqual(self._sorts(r1["id"], r2["id"], r3["id"]), [3, 1, 2])

        service.reorder(self.db, r1["id"], r3["id"])
        self.assertEqual(self._sorts(r2["id"], r1["id"], r3["id"]), [1, 2, 3])
        same = service.reorder(self.db, r1["id"], r1["id"])
        self.assertEqual([item["id"] for item in same["items"]], [r1["id"]])

        r4 = service.save(self.db, {"target_name": "T4", "sort_order": 2}, created_by="测试员")
        self.assertEqual(self._sorts(r2["id"], r4["id"], r1["id"], r3["id"]), [1, 2, 3, 4])

        service.save(self.db, {"id": r4["id"], "status": "已取消"})
        self.assertEqual(self._sorts(r2["id"], r4["id"], r1["id"], r3["id"]), [1, None, 2, 3])
        with self.assertRaisesRegex(ValueError, "终态记录不参与排序"):
            service.reorder(self.db, r4["id"], r1["id"])

        service.delete(self.db, r1["id"])
        self.assertEqual(self._sorts(r2["id"], r3["id"]), [1, 2])

    def test_queue_shift_update_count_stays_constant_as_rows_grow(self):
        def measure(count: int) -> int:
            with self.Session() as db:
                ids = [service.save(db, {"target_name": f"T{i}"}, created_by="测试员")["id"] for i in range(count)]
                updates = 0

                def capture(_conn, _cursor, statement, _parameters, _context, _executemany):
                    nonlocal updates
                    if statement.lstrip().upper().startswith("UPDATE DISCOVERY_SYNTHESIS_ORDER"):
                        updates += 1

                event.listen(self.engine, "before_cursor_execute", capture)
                try:
                    service.save(db, {"id": ids[0], "status": "已取消"})
                finally:
                    event.remove(self.engine, "before_cursor_execute", capture)
                orders = dict(db.execute(select(DiscoverySynthesisOrder.id, DiscoverySynthesisOrder.sort_order)).all())
                self.assertEqual([orders[i] for i in ids], [None, *range(1, count)])
                return updates

        small_updates = measure(4)
        self.db.execute(DiscoverySynthesisOrder.__table__.delete())
        self.db.commit()
        large_updates = measure(40)
        self.assertEqual(small_updates, large_updates)
        self.assertLessEqual(large_updates, 2)

    def test_terminal_rows_leave_queue_in_same_transaction(self):
        def add_row(code, sort_order):
            row = DiscoverySynthesisOrder(
                synthesis_order_id=code,
                status=service.STATUS_WAIT_ORDER,
                order_kind=service.ORDER_KIND_NORMAL,
                supply_mode=service.SUPPLY_MODE_ARRIVAL,
                priority="正常",
                sort_order=sort_order,
            )
            self.db.add(row)
            return row

        first, done, last = add_row("S1", 1), add_row("S2", 2), add_row("S3", 3)
        self.db.commit()

        done.status = service.STATUS_COMPLETED
        service.settle_queue_after_sync(self.db)
        self.db.commit()
        self.assertEqual((first.sort_order, done.sort_order, last.sort_order), (1, None, 2))

    def test_expected_conflict_detection_single_and_batch(self):
        r1 = service.save(
            self.db,
            {"target_name": "CD3", "synthetic_corp": "金斯瑞", "synthetic_count": 10},
            created_by="测试员",
        )
        r2 = service.save(self.db, {"target_name": "CD4", "remark": "初版"}, created_by="测试员")

        with self.assertRaises(ConflictError):
            service.save_batch(
                self.db,
                {
                    "items": [
                        {"id": r1["id"], "remark": "不应写入", "_expected": {"target_name": "CD3"}},
                        {"id": r2["id"], "remark": "新版", "_expected": {"remark": "过期"}},
                    ]
                },
            )
        self.db.rollback()
        self.assertIsNone(self.db.get(DiscoverySynthesisOrder, r1["id"]).remark)

        updated = service.save_batch(
            self.db,
            {
                "items": [
                    {
                        "id": r1["id"],
                        "remark": "已改",
                        "_expected": {
                            "target_name": "CD3",
                            "synthetic_count": 10.0,
                            "remark": "",
                            "sort_order": 999,
                            "synthesis_order_id": "IGNORED",
                        },
                    }
                ]
            },
        )
        self.assertEqual(updated["items"][0]["remark"], "已改")

        # 非全权限用户基线里的脱敏 *** 合成公司不应触发误冲突
        aff_updated = service.save(
            self.db,
            {
                "id": r1["id"],
                "affinity_result": "正常",
                "_expected": {"synthetic_corp": "***", "remark": "已改"},
            },
            scopes=frozenset({"affinity"}),
        )
        self.assertEqual(aff_updated["affinity_result"], "正常")

        with self.assertRaises(ConflictError):
            service.save(self.db, {"id": r1["id"], "remark": "冲突", "_expected": {"remark": "过期"}})
        self.db.rollback()
        plain = service.save(self.db, {"id": r1["id"], "remark": "无基线覆盖"})
        self.assertEqual(plain["remark"], "无基线覆盖")

    def test_list_rows_round_trip_as_expected(self):
        service.save(
            self.db,
            {
                "target_name": "CD3",
                "mouse_strain": ["RN", "RNKO"],
                "synthetic_count": 10,
                "synthetic_date": "2026/1/5",
                "remark": "第一行\n第二行",
            },
            created_by="测试员",
        )
        service.save(self.db, {"target_name": "CD4"}, created_by="测试员")
        items = service.get_list(self.db, {})["items"]
        for item in items:
            saved = service.save(self.db, {"id": item["id"], "remark": "单条", "_expected": dict(item)})
            self.assertEqual(saved["remark"], "单条")
        items = service.get_list(self.db, {})["items"]
        saved = service.save_batch(
            self.db,
            {"items": [{"id": item["id"], "remark": "批量", "_expected": dict(item)} for item in items]},
        )
        self.assertEqual([row["remark"] for row in saved["items"]], ["批量", "批量"])


class CancelledVisibilityTests(DbTestCase):
    tables = TABLES

    def setUp(self):
        super().setUp()
        service.save(self.db, {"target_name": "OPEN"}, created_by="测试员")
        cancelled = service.save(self.db, {"target_name": "GONE"}, created_by="测试员")
        service.save(self.db, {"id": cancelled["id"], "status": "已取消"})

    def test_explicit_cancellation_filters_match_across_list_stats_columns_and_export(self):
        def header(**state):
            return {"field_filters": [{"field": "status", **state}]}

        for query, expected in (
            ({}, ["OPEN"]),
            (header(exclude=["已完成"]), ["OPEN"]),
            (header(exclude=["已取消"]), ["OPEN"]),
            (header(exclude=["待下单"]), []),
            (header(include=["已取消"], exclude=["待下单"]), ["GONE"]),
            (header(include=["已取消"], exclude=["已取消"]), ["OPEN"]),
            (header(include=["已取消"]), ["OPEN", "GONE"]),
            (header(values=["已取消"]), ["GONE"]),
            ({"status": "已取消"}, ["GONE"]),
            ({"status": ["已取消", "待下单"]}, ["OPEN", "GONE"]),
            ({"view_group": "cancelled"}, ["GONE"]),
            ({"view_group": "cancelled", "keyword": "OPEN"}, []),
        ):
            with self.subTest(query=query):
                data = service.get_list(self.db, query)
                self.assertCountEqual([item["target_name"] for item in data["items"]], expected)
                self.assertEqual(data["total"], len(expected))
                self.assertEqual(data["stats"]["all"], len(expected))
                self.assertEqual(data["stats"]["cancelled"], expected.count("GONE"))
                values = service.get_column_values(self.db, {**query, "field": "target_name"})
                self.assertCountEqual([item["value"] for item in values["items"]], expected)
                with patch.object(service, "build_list_workbook", side_effect=lambda **kw: kw) as built:
                    service.export_list_workbook(self.db, query)
                    name_at = built.call_args.kwargs["headers"].index("靶点名称")
                    self.assertCountEqual([row[name_at] for row in built.call_args.kwargs["rows"]], expected)

    def test_status_candidates_pagination_and_fixed_views(self):
        status_values = service.get_column_values(self.db, {"field": "status"})["items"]
        cancelled_value = next(item for item in status_values if item["value"] == "已取消")
        self.assertEqual(cancelled_value["count"], 1)
        query = {"field_filters": [{"field": "status", "include": ["已取消"]}], "limit": 1}
        pages = [service.get_list(self.db, {**query, "page": page}) for page in (1, 2)]
        self.assertEqual([page["total"] for page in pages], [2, 2])
        self.assertCountEqual([page["items"][0]["target_name"] for page in pages], ["OPEN", "GONE"])
        for locked in ({"view_group": "assay"}, {"quick_filter": "unassigned"}, {"flow_pending": True}):
            payload = {"status": "已取消", **locked}
            self.assertEqual(service.get_list(self.db, payload)["total"], 0)
            self.assertEqual(service.get_column_values(self.db, {**payload, "field": "status"})["items"], [])


class SynthesisProgressHttpPermissionTests(DbTestCase):
    tables = (*TABLES, SysFeatureFlag)

    def _make_client(self, permissions: set[str], *, is_superuser: bool = False):
        from fastapi.testclient import TestClient
        def _override_db():
            yield self.db

        def _override_user():
            return SimpleNamespace(id=2, username="tester", display_name="测试员", is_superuser=is_superuser)

        def _override_ctx():
            return UserContext(
                id=2,
                username="tester",
                display_name="测试员",
                roles=[],
                permissions=permissions,
                is_superuser=is_superuser,
            )

        app = create_app()
        app.dependency_overrides[get_db] = _override_db
        app.dependency_overrides[get_current_user] = _override_user
        app.dependency_overrides[get_user_context] = _override_ctx
        return TestClient(app)

    @mock_download_drm
    def test_cancelled_reads_require_only_page_access_and_keep_field_masks(self):
        order = service.save(self.db, {"target_name": "GONE", "synthetic_corp": "private"})
        service.save(self.db, {"id": order["id"], "status": "已取消"})
        base = "/api/discovery/synthesis-progress/"
        query = {"status": "已取消"}
        denied = self._make_client(set())
        for endpoint in ("list", "column_values", "export_list"):
            self.assertEqual(denied.post(base + endpoint, json={**query, "field": "status"}).status_code, 403)
        viewer = self._make_client({routes.SYNTHESIS_VIEW_PERMISSION})
        for client in (viewer, self._make_client(set(), is_superuser=True)):
            self.assertEqual(client.post(base + "list", json={}).json()["data"]["total"], 0)
            item, = client.post(base + "list", json=query).json()["data"]["items"]
            self.assertEqual(item["id"], order["id"])
            self.assertNotIn("affinity_positive_rate", item)
            values = client.post(base + "column_values", json={"field": "status"}).json()["data"]["items"]
            self.assertEqual([value["value"] for value in values], ["已取消"])
            exported = client.post(base + "export_list", json=query)
            rows = list(load_workbook(io.BytesIO(unpack_download(exported.content))).active.values)
            self.assertEqual([row[rows[0].index("靶点名称")] for row in rows[1:]], ["GONE"])
            if client is viewer:
                self.assertEqual(item["synthetic_corp"], "***")
                self.assertEqual(rows[1][rows[0].index("合成公司")], "***")
        for endpoint in ("save", "delete"):
            self.assertEqual(viewer.post(base + endpoint, json={"id": order["id"], **query}).status_code, 403)

    def test_synthesis_routes_enforce_403_and_scoped_permissions(self):
        no_perm = self._make_client(set())
        for method, path, body in (
            ("POST", "/api/discovery/synthesis-progress/list", {}),
            ("GET", "/api/discovery/synthesis-progress/options", None),
            ("GET", "/api/discovery/synthesis-progress/recorded_targets", None),
            ("POST", "/api/discovery/synthesis-progress/save", {"target_name": "CD3"}),
            ("POST", "/api/discovery/synthesis-progress/claim", {"id": 1}),
            ("POST", "/api/discovery/synthesis-progress/reorder", {"moved_id": 1, "target_id": 2}),
            ("POST", "/api/discovery/synthesis-progress/delete", {"id": 1}),
            ("POST", "/api/discovery/synthesis-progress/adopt_source", {"id": 1}),
            ("POST", "/api/discovery/synthesis-progress/sync_now", {}),
        ):
            self.assertEqual(no_perm.request(method, path, json=body).status_code, 403, f"{method} {path}")

        # 仅页面查看权限：可查列表与选项，但看 synthetic_corp 筛选值报 403，且选项里隐藏合成公司。
        # 新建和改其它格子仍 403；只写合成备注见 SynthesisRemarkFieldTests。
        viewer = self._make_client({"discovery.page.synthesis_progress"})
        self.assertEqual(viewer.post("/api/discovery/synthesis-progress/list", json={}).status_code, 200)
        opts_resp = viewer.get("/api/discovery/synthesis-progress/options")
        self.assertEqual(opts_resp.status_code, 200)
        self.assertEqual(opts_resp.json()["data"]["synthetic_corps"], [])
        self.assertEqual(
            viewer.post(
                "/api/discovery/synthesis-progress/column_values",
                json={"field": "synthetic_corp"},
            ).status_code,
            403,
        )
        self.assertEqual(viewer.post("/api/discovery/synthesis-progress/save", json={"target_name": "CD3"}).status_code, 403)
        self.assertEqual(viewer.post("/api/discovery/synthesis-progress/claim", json={"id": 1}).status_code, 403)

        # 亲和力/流式局部编辑权限：无权认领、排序、删除、外部同步
        affinity_only = self._make_client({"discovery.synthesis_progress.affinity_edit"})
        self.assertEqual(affinity_only.post("/api/discovery/synthesis-progress/claim", json={"id": 1}).status_code, 403)
        self.assertEqual(
            affinity_only.post("/api/discovery/synthesis-progress/reorder", json={"moved_id": 1, "target_id": 2}).status_code,
            403,
        )
        self.assertEqual(affinity_only.post("/api/discovery/synthesis-progress/delete", json={"id": 1}).status_code, 403)
        self.assertEqual(affinity_only.post("/api/discovery/synthesis-progress/sync_now", json={}).status_code, 403)

        # PM 编辑权限：无权 adopt_source / sync_now（仅 full edit 可调）
        pm_only = self._make_client({"discovery.synthesis_progress.pm_edit"})
        self.assertEqual(pm_only.post("/api/discovery/synthesis-progress/adopt_source", json={"id": 1}).status_code, 403)
        self.assertEqual(pm_only.post("/api/discovery/synthesis-progress/sync_now", json={}).status_code, 403)

        # 完整编辑权限：可查 synthetic_corp 筛选值并新建记录
        full_editor = self._make_client({"discovery.page.synthesis_progress", "discovery.synthesis_progress.edit"})
        self.assertEqual(
            full_editor.post(
                "/api/discovery/synthesis-progress/column_values",
                json={"field": "synthetic_corp"},
            ).status_code,
            200,
        )
        created = full_editor.post(
            "/api/discovery/synthesis-progress/save",
            json={"target_name": "PD-1"},
        )
        self.assertNotEqual(created.status_code, 403)

    def test_list_hides_positive_rates_without_personal_permission(self):
        service.save(self.db, {"target_name": "CD19"}, created_by="测试员")
        page = "discovery.page.synthesis_progress"
        rate = "discovery.synthesis_progress.view_positive_rate"

        def listed(client):
            response = client.post("/api/discovery/synthesis-progress/list", json={})
            self.assertEqual(response.status_code, 200)
            body = response.json()
            items = body["data"]["items"]
            self.assertEqual(len(items), 1)
            return items[0]

        hidden = listed(self._make_client({page}))
        self.assertNotIn("affinity_positive_rate", hidden)
        self.assertNotIn("flow_positive_rate", hidden)

        shown = listed(self._make_client({page, rate}))
        self.assertEqual(shown["affinity_positive_rate"], "")
        self.assertEqual(shown["flow_positive_rate"], "")

        # 路由使用鉴权层下发的有效码；明确禁止时即使超管也不会收到字段。
        super_shown = listed(self._make_client({page, rate}, is_superuser=True))
        self.assertIn("affinity_positive_rate", super_shown)
        self.assertIn("flow_positive_rate", super_shown)
        super_hidden = listed(self._make_client({page}, is_superuser=True))
        self.assertNotIn("affinity_positive_rate", super_hidden)
        self.assertNotIn("flow_positive_rate", super_hidden)

        via_service = next(item for item in service.get_list(self.db, {})["items"] if item["target_name"] == "CD19")
        self.assertEqual(via_service["affinity_positive_rate"], "")
        self.assertEqual(via_service["flow_positive_rate"], "")

    def test_empty_affinity_date_list_returns_200(self):
        saved = service.save(self.db, {"target_name": "空白亲和力日期"}, created_by="测试员")
        row = self.db.get(DiscoverySynthesisOrder, saved["id"])
        self.assertIsNone(row.affinity_date)
        viewer = self._make_client({"discovery.page.synthesis_progress"})
        response = viewer.post("/api/discovery/synthesis-progress/list", json={})
        self.assertEqual(response.status_code, 200)
        items = response.json()["data"]["items"]
        self.assertEqual([item["target_name"] for item in items], ["空白亲和力日期"])
        self.assertFalse(items[0]["affinity_date"])

        from sqlalchemy.dialects import mysql

        sql = str(
            select(DiscoverySynthesisOrder.id)
            .order_by(*service._affinity_recency_clauses())
            .compile(dialect=mysql.dialect(), compile_kwargs={"literal_binds": True})
        )
        self.assertNotIn("affinity_date !=", sql)


def _zip_bytes(members: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, payload in members.items():
            archive.writestr(name, payload)
    return buffer.getvalue()


def _file_requirement(path: str) -> PermissionRequirement:
    for route in routes.router.routes:
        if route.path == path:
            for dependency in route.dependencies:
                if isinstance(dependency.dependency, PermissionRequirement):
                    return dependency.dependency
    raise AssertionError(path)


class SynthesisAffinityFileTests(DbTestCase):
    tables = TABLES

    def _order(self):
        saved = service.save(self.db, {"target_name": "PD1", "affinity_date": "2026-12-01"}, created_by="测试员")
        return self.db.get(DiscoverySynthesisOrder, saved["id"])

    def test_upload_keeps_previous_and_kinds_are_filled(self):
        row = self._order()
        before_status = row.status
        content = _zip_bytes({
            "dir/read.ab1": b"ABI",
            "read.fastq": b"FAST",
            "sheet.xlsx": b"XLSX",
            "asm.clc": b"CLC",
            "report.pdf": b"%PDF",
            "__MACOSX/._read.ab1": b"JUNK",
            ".DS_Store": b"STORE",
        })
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch.object(get_settings(), "repository_root", temp_dir):
                saved = affinity_files.add_archive(self.db, row.id, "reads.zip", content, uploaded_by="张三")
                files = {item["original_name"]: item for item in saved}
                self.assertEqual(files["reads.zip"]["file_kind"], affinity_files.ARCHIVE_KIND)
                self.assertEqual(files["read.ab1"]["file_kind"], "abi")
                self.assertEqual(files["read.fastq"]["file_kind"], "fast")
                self.assertEqual(files["sheet.xlsx"]["file_kind"], "table")
                self.assertEqual(files["asm.clc"]["file_kind"], "clc")
                self.assertEqual(files["report.pdf"]["file_kind"], "other")
                self.assertTrue(all(item["file_kind"] for item in saved))
                self.assertNotIn("._read.ab1", files)
                path, name = affinity_files.file_download(self.db, files["read.ab1"]["id"])
                self.assertEqual((name, Path(path).read_bytes()), ("read.ab1", b"ABI"))
                second = _zip_bytes({"only.csv": b"CSV"})
                both = affinity_files.add_archive(self.db, row.id, "next.zip", second, uploaded_by="李四")
                names = {item["original_name"] for item in both}
                self.assertIn("reads.zip", names)
                self.assertIn("next.zip", names)
                self.assertIn("only.csv", names)
                by_name = {item["original_name"]: item for item in both}
                kept = affinity_files.delete_file(self.db, by_name["only.csv"]["id"])
                self.assertIn("next.zip", {item["original_name"] for item in kept})
                self.assertNotIn("only.csv", {item["original_name"] for item in kept})
                cleared = affinity_files.delete_file(self.db, by_name["next.zip"]["id"])
                self.assertNotIn("only.csv", {item["original_name"] for item in cleared})
                self.assertIn("reads.zip", {item["original_name"] for item in cleared})
                loose = affinity_files.add_archive(self.db, row.id, "notes.txt", b"PLAIN", uploaded_by="张三")
                loose_files = {item["original_name"]: item for item in loose}
                self.assertEqual(loose_files["notes.txt"]["file_kind"], "other")
                with self.assertRaisesRegex(ValueError, "文件内容为空"):
                    affinity_files.add_archive(self.db, row.id, "empty.pdf", b"")
                self.db.refresh(row)
                self.assertEqual(row.status, before_status)
                self.assertEqual(str(row.affinity_date), "2026-12-01")
                service.delete(self.db, row.id)
                self.assertEqual(
                    int(self.db.scalar(select(func.count()).select_from(DiscoverySynthesisFile)) or 0),
                    0,
                )

    def test_file_routes_allow_result_editors_and_keep_reads_page_only(self):
        upload = _file_requirement("/files/upload")
        delete = _file_requirement("/files/delete")
        listing = _file_requirement("/files/list")
        download = _file_requirement("/files/{file_id}")
        raw_folder = _file_requirement("/files/raw-folder/{file_id}")
        allowed = {
            "discovery.synthesis_progress.edit",
            "discovery.synthesis_progress.pm_edit",
            "discovery.synthesis_progress.affinity_edit",
            "discovery.synthesis_progress.flow_edit",
        }
        self.assertEqual(set(upload.codes), allowed)
        self.assertEqual(set(delete.codes), allowed)
        self.assertEqual(upload.audit, "上传合成验证文件")
        self.assertEqual(delete.audit, "删除合成验证文件")
        self.assertEqual(listing.codes, ("discovery.page.synthesis_progress",))
        self.assertEqual(download.codes, ("discovery.page.synthesis_progress",))
        self.assertEqual(raw_folder.codes, ("discovery.page.synthesis_progress",))
        self.assertIsNone(listing.audit)
        self.assertIsNone(download.audit)
        self.assertIsNone(raw_folder.audit)
        upload_route = next(route for route in routes.router.routes if getattr(route, "path", "") == "/files/upload")
        self.assertEqual(upload_route.endpoint.__name__, "upload_affinity_file")

    def test_result_channels_stay_apart_from_drawer_files(self):
        row = self._order()
        for kind in ("flow_ppt", "flow_excel", "func_exp", "affinity_bulk", "affinity_small", "affinity_excel"):
            self.assertLessEqual(len(kind), 16)
            self.assertNotIn(kind, {"abi", "fast", "table", "clc", "zip", "other"})
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch.object(get_settings(), "repository_root", temp_dir):
                affinity_files.add_archive(self.db, row.id, "notes.txt", b"PLAIN", uploaded_by="张三")
                packed = affinity_files.add_archive(
                    self.db,
                    row.id,
                    "exp.zip",
                    _zip_bytes({"read.ab1": b"ABI", "sheet.xlsx": b"XLSX"}),
                    uploaded_by="张三",
                    channel="func_exp",
                )
                zip_row = next(item for item in packed if item["original_name"] == "exp.zip")
                self.assertEqual(zip_row["file_kind"], "func_exp")
                self.assertFalse(any(item["file_kind"] == "abi" for item in packed))
                affinity_files.add_archive(self.db, row.id, "flow.pptx", b"PPT", channel="flow_ppt")
                first = affinity_files.add_archive(self.db, row.id, "flow.xlsx", _result_xlsx("人结合", ["√"]), channel="flow_excel")
                both = affinity_files.add_archive(self.db, row.id, "flow-2.xlsx", _result_xlsx("人结合", ["否"]), channel="flow_excel")
                self.assertEqual(sum(item["file_kind"] == "flow_excel" for item in both), 2)
                self.assertIn(next(item["id"] for item in first if item["file_kind"] == "flow_excel"), {item["id"] for item in both})
                affinity_files.add_archive(self.db, row.id, "aff.xlsx", _result_xlsx("人的亲和力", ["positive"]), channel="affinity_excel")
                affinity_files.add_archive(self.db, row.id, "bulk.pdf", b"%PDF", channel="affinity_bulk")
                affinity_files.add_archive(self.db, row.id, "small.txt", b"SMALL", channel="affinity_small")
                with self.assertRaisesRegex(ValueError, "流式PPT只收 ppt、pptx"):
                    affinity_files.add_archive(self.db, row.id, "bad.xlsx", b"PK", channel="flow_ppt")
                with self.assertRaisesRegex(ValueError, "流式Excel只收 xls、xlsx"):
                    affinity_files.add_archive(self.db, row.id, "bad.pptx", b"PPT", channel="flow_excel")
                with self.assertRaisesRegex(ValueError, "亲和力结果只收 xls、xlsx"):
                    affinity_files.add_archive(self.db, row.id, "bad.txt", b"TXT", channel="affinity_excel")
                kept = affinity_files.delete_file(self.db, zip_row["id"])
                kinds = {item["file_kind"] for item in kept}
                self.assertIn("other", kinds)
                self.assertNotIn("func_exp", kinds)
                self.assertIn("flow_excel", kinds)
        affinity = UserContext(1, "aff", "亲和力", [], ["discovery.synthesis_progress.affinity_edit"])
        full = UserContext(2, "edit", "全部", [], ["discovery.synthesis_progress.edit"])
        flow = UserContext(3, "flow", "流式", [], ["discovery.synthesis_progress.flow_edit"])
        pm = UserContext(4, "pm", "PM", [], ["discovery.synthesis_progress.pm_edit"])
        eng = UserContext(5, "eng", "改造", [], ["discovery.synthesis_progress.eng_edit"])
        viewer = UserContext(6, "view", "只读", [], ["discovery.page.synthesis_progress"])
        for kind in ("func_exp", "affinity_bulk", "affinity_small"):
            for context in (full, pm, affinity, flow):
                routes._require_channel_edit(context, kind)
            for context in (eng, viewer):
                with self.assertRaises(HTTPException) as denied:
                    routes._require_channel_edit(context, kind)
                self.assertEqual(denied.exception.status_code, 403)
        for kind in ("flow_ppt", "flow_excel", "affinity_excel", "affinity_raw", None, "zip"):
            with self.assertRaises(HTTPException):
                routes._require_channel_edit(pm, kind)
        with self.assertRaises(HTTPException):
            routes._require_channel_edit(affinity, "flow_excel")
        routes._require_channel_edit(affinity, "affinity_excel")
        routes._require_channel_edit(affinity, "affinity_raw")
        routes._require_channel_edit(affinity, None)
        routes._require_channel_edit(full, "flow_ppt")
        routes._require_channel_edit(flow, "flow_ppt")
        routes._require_channel_edit(flow, "flow_excel")
        with self.assertRaises(HTTPException):
            routes._require_channel_edit(flow, "affinity_excel")
        with self.assertRaises(HTTPException):
            routes._require_channel_edit(flow, "affinity_raw")
        with self.assertRaises(HTTPException):
            routes._require_channel_edit(flow, None)
        self.assertTrue(affinity_files.is_flow_result("flow_ppt"))
        self.assertTrue(affinity_files.is_flow_result("flow_excel"))
        self.assertFalse(affinity_files.is_flow_result("func_exp"))

    def test_empty_dates_follow_latest_result_file_and_func_exp_keeps_every_file(self):
        saved = service.save(self.db, {"target_name": "PD1"}, created_by="测试员")
        row = self.db.get(DiscoverySynthesisOrder, saved["id"])
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch.object(get_settings(), "repository_root", temp_dir):
                affinity_files.add_archive(self.db, row.id, "early.xlsx", _result_xlsx("人的亲和力", ["positive"]), channel="affinity_excel")
                affinity_files.add_archive(self.db, row.id, "late.xlsx", _result_xlsx("人的亲和力", ["no"]), channel="affinity_excel")
                excel = self.db.scalars(
                    select(DiscoverySynthesisFile)
                    .where(DiscoverySynthesisFile.order_id == row.id, DiscoverySynthesisFile.file_kind == "affinity_excel")
                    .order_by(DiscoverySynthesisFile.id)
                ).all()
                excel[0].created_at = datetime(2026, 1, 2, 8, 0, 0)
                excel[1].created_at = datetime(2026, 6, 7, 8, 0, 0)
                row.affinity_date = None
                self.db.commit()
                affinity_files.apply_upload_dates(self.db, [row], commit=True)
                self.db.refresh(row)
                self.assertEqual(row.affinity_date, "2026-06-07")
                row.affinity_date = "2024-05-06"
                self.db.commit()
                affinity_files.apply_upload_dates(self.db, [row], commit=True)
                self.db.refresh(row)
                self.assertEqual(row.affinity_date, "2024-05-06")
                row.affinity_date = "2026-01-02"
                self.db.commit()
                affinity_files.apply_upload_dates(self.db, [row], commit=True)
                self.db.refresh(row)
                self.assertEqual(row.affinity_date, "2026-06-07")
                affinity_files.add_archive(self.db, row.id, "deck.pptx", b"PPT", channel="flow_ppt")
                affinity_files.add_archive(self.db, row.id, "flow.xlsx", _result_xlsx("人", ["√", "×"]), channel="flow_excel")
                flow = self.db.scalars(
                    select(DiscoverySynthesisFile)
                    .where(
                        DiscoverySynthesisFile.order_id == row.id,
                        DiscoverySynthesisFile.file_kind.in_(["flow_ppt", "flow_excel"]),
                    )
                ).all()
                for item in flow:
                    item.created_at = datetime(2026, 2, 2, 8, 0, 0) if item.file_kind == "flow_ppt" else datetime(2026, 8, 9, 8, 0, 0)
                row.flow_date = None
                self.db.commit()
                affinity_files.apply_upload_dates(self.db, [row], commit=True)
                self.db.refresh(row)
                self.assertEqual(row.flow_date, "2026-08-09")
                first = affinity_files.add_archive(self.db, row.id, "note.txt", b"A", channel="func_exp")
                both = affinity_files.add_archive(self.db, row.id, "sheet.xlsx", b"PK\x03\x04xlsx", channel="func_exp")
                names = {item["original_name"] for item in both if item["file_kind"] == "func_exp"}
                self.assertEqual(names, {"note.txt", "sheet.xlsx"})
                self.assertIn(next(item["id"] for item in first if item["original_name"] == "note.txt"), {item["id"] for item in both})
                affinity_files.add_archive(self.db, row.id, "raw.txt", b"R", channel="affinity_raw", batch="ab" * 8, folder_name="原始")
                affinity_files.add_archive(self.db, row.id, "bulk.pdf", b"%PDF", channel="affinity_bulk")
                other = service.save(self.db, {"target_name": "CD19"}, created_by="测试员")
                other_row = self.db.get(DiscoverySynthesisOrder, other["id"])
                affinity_files.add_archive(self.db, other_row.id, "only.txt", b"F", channel="func_exp")
                self.db.refresh(other_row)
                self.assertFalse(other_row.affinity_date)
                self.assertFalse(other_row.flow_date)
                listed = next(item for item in service.get_list(self.db, {})["items"] if item["id"] == row.id)
                self.assertEqual(listed["func_exp_file"]["original_name"], "sheet.xlsx")
                self.assertEqual(listed["affinity_date"], "2026-06-07")
                self.assertEqual(listed["flow_date"], "2026-08-09")

    def test_positive_rates_use_latest_excel_and_leave_blank_when_unknown(self):
        row = self._order()
        row.order_no = "CN-FLOW-1"
        self.db.add(SynthesisSupernatantWell(
            order_no="CN-FLOW-1", corp_name="擎科", plate_no="P1", well_no="A01",
            sample_name=" 20R045_RMBWB01B01.1_h1.0 ",
        ))
        self.db.add(SynthesisSupernatantWell(
            order_no="CN-FLOW-1", corp_name="擎科", plate_no="P1", well_no="A02",
            sample_name="\\",
        ))
        self.db.add(SynthesisSupernatantWell(
            order_no="CN-FLOW-1", corp_name="擎科", plate_no="P1", well_no="A03",
            sample_name="   ",
        ))
        self.db.add(SynthesisSupernatantWell(
            order_no="CN-FLOW-1", corp_name="擎科", sample_name="未上板", not_synthesized=True,
        ))
        self.db.commit()
        old_flow = _result_book([
            ("最终结果", [
                ["抗体名称", "人"],
                ["20R045_RMBWB01B01.1_h1.0", "×"],
            ]),
        ])
        flow = _result_book([
            ("封面", [
                ["抗体名称", "人"],
                ["20R045_RMBWB01B01.1_h1.0", "×"],
            ]),
            ("最终结果", [
                ["抗体名称", "人结合 "],
                ["20R045_RMBWB01B01.1_h1.0", "√"],
                ["别的", " ✓ "],
                ["别的2", "否"],
                ["别的3", "✔"],
                ["别的4", "☑"],
                ["别的5", "✅"],
                ["别的6", "√√"],
                ["20R045_RMBWB01B01_h1.N", "×"],
            ]),
        ])
        affinity = _result_book([
            ("结果", [
                ["板", "孔", "孔位", "Sample ID", "判定"],
                ["1", "A1", "C1", "h41BB-His", "Positive"],
                ["2", "A2", "C2", "h2", "positive"],
                ["3", "A3", "C3", "h3", "no"],
                ["4", "A4", "C4", "h4", "POSITIVE"],
                ["5", "A5", "C5", "h5", " positive "],
                ["6", "A6", "C6", "m6", "positive"],
                ["7", "A7", "C7", "positive", "positive"],
                ["8", "A8", "C8", "", "positive"],
            ]),
        ])
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch.object(get_settings(), "repository_root", temp_dir):
                affinity_files.add_archive(self.db, row.id, "old.xlsx", old_flow, channel="flow_excel")
                affinity_files.add_archive(self.db, row.id, "flow.xlsx", flow, channel="flow_excel")
                affinity_files.add_archive(self.db, row.id, "aff.xlsx", affinity, channel="affinity_excel")
                affinity_files.add_archive(self.db, row.id, "bad.xlsx", b"PK\x03\x04not-a-workbook", channel="affinity_excel")
                listed = next(item for item in service.get_list(self.db, {})["items"] if item["id"] == row.id)
                self.assertEqual(
                    (listed["flow_positive_rate"], listed["affinity_positive_rate"]),
                    ("1/1（100.0%）", ""),
                )
                self.assertNotIn("flow_positive_rate", [field for _, field in service.EXPORT_COLUMNS])
                self.assertNotIn("affinity_positive_rate", [field for _, field in service.EXPORT_COLUMNS])
                missing = self._order()
                affinity_files.add_archive(self.db, missing.id, "flow.xlsx", flow, channel="flow_excel")
                empty = next(item for item in service.get_list(self.db, {})["items"] if item["id"] == missing.id)
                self.assertEqual(empty["flow_positive_rate"], "")
                self.assertEqual(empty["affinity_positive_rate"], "")
                self.assertIsNone(empty["affinity_excel_file"])
                self.assertEqual(listed["affinity_excel_file"]["original_name"], "bad.xlsx")
                self.assertNotIn("affinity_excel_file", [field for _, field in service.EXPORT_COLUMNS])
        plate = ["20R045_RMBWB01B01.1_h1.0"]
        self.assertEqual(positive_rate.rate_for_bytes(flow, ".xlsx", "flow_excel"), "")
        self.assertEqual(positive_rate.rate_for_bytes(flow, ".xlsx", "flow_excel", plate), "1/1（100.0%）")
        self.assertEqual(
            positive_rate.rate_for_bytes(
                flow, ".xlsx", "flow_excel", ["20R045_RMBWB01B01.1_h1.0", "20R045_RMBWB01B01_h1.N"],
            ),
            "1/2（50.0%）",
        )
        self.assertEqual(positive_rate.rate_for_bytes(affinity, ".xlsx", "affinity_excel"), "4/5（80.0%）")
        self.assertEqual(
            positive_rate.rate_for_bytes(_result_xlsx("人结合 ", ["√"]), ".xlsx", "flow_excel", ["Ab"]),
            "",
        )
        self.assertEqual(positive_rate.rate_for_bytes(_result_xlsx("别的列", ["√"]), ".xlsx", "flow_excel", ["Ab"]), "")
        self.assertEqual(
            positive_rate.rate_for_bytes(_result_xlsx("人结合", ["", "  "]), ".xlsx", "flow_excel", ["Ab"]),
            "",
        )
        self.assertEqual(positive_rate.rate_for_bytes(b"not-a-workbook", ".xlsx", "flow_excel", ["Ab"]), "")
        xls = _xls_workbook([
            ["抗体名称", "人结合"],
            ["Ab1", "√"],
            ["Ab2", "否"],
            ["Ab3", "✓"],
        ])
        self.assertEqual(positive_rate.rate_for_bytes(xls, ".xls", "flow_excel"), "")
        self.assertEqual(
            positive_rate.rate_for_bytes(xls, ".xls", "flow_excel", ["Ab1", "Ab2", "Ab3"]),
            "1/3（33.3%）",
        )
        self.assertEqual(
            positive_rate.rate_for_bytes(
                _result_book([
                    ("数据", [
                        ["抗体名称", "人", "positive"],
                        ["N1", "√", "no"],
                        ["N2", "×", "positive"],
                        ["N3", "×", "positive"],
                        ["N4", "阳性", "positive"],
                    ]),
                ]),
                ".xlsx",
                "flow_excel",
                ["N1", "N2", "N3"],
            ),
            "1/3（33.3%）",
        )
        self.assertEqual(
            positive_rate.rate_for_bytes(
                _result_book([
                    ("封面", [["别的列", "备注"], ["√", "a"]]),
                    ("数据", [
                        ["抗体名称", "人结合", "人"],
                        ["S1", "×", "√"],
                        ["S2", "√", "×"],
                        ["S3", "否", "√"],
                    ]),
                ]),
                ".xlsx",
                "flow_excel",
                ["S1", "S2", "S3"],
            ),
            "2/3（66.7%）",
        )
        layout = _result_book([
            ("结果", [
                ["抗体名称", "人", "positive"],
                ["Ab1", "√", "no"],
                ["Ab2", "√", "positive"],
                ["Ab3", "×", "positive"],
                ["AbExtra", "√", "positive"],
            ]),
        ])
        self.assertEqual(
            positive_rate.rate_for_bytes(layout, ".xlsx", "flow_excel", ["Ab1", "Ab2", "Ab3"]),
            "2/3（66.7%）",
        )
        self.assertEqual(positive_rate.rate_for_bytes(layout, ".xlsx", "flow_excel"), "")
        self.assertEqual(
            positive_rate.rate_for_bytes(layout, ".xlsx", "flow_excel", ["Ab1", "没有这孔", "Ab3"]),
            "1/3（33.3%）",
        )
        self.assertEqual(positive_rate.rate_for_bytes(layout, ".xlsx", "flow_excel", ["没有这孔"]), "")
        self.assertEqual(
            positive_rate.rate_for_bytes(
                _result_book([
                    ("甲", [["抗体名称", "人"], ["S1", "√"], ["S2", "√"], ["S3", "√"]]),
                    ("最终结果", [["抗体名称", "人"], ["S1", "√"], ["S2", "×"], ["S3", "×"]]),
                ]),
                ".xlsx",
                "flow_excel",
                ["S1", "S2", "S3"],
            ),
            "1/3（33.3%）",
        )
        self.assertEqual(
            positive_rate.rate_for_bytes(
                _result_book([
                    ("甲", [["抗体名称", "人"], ["S1", "√"]]),
                    ("乙", [["抗体名称", "人"], ["S2", "√"], ["S3", "√"]]),
                ]),
                ".xlsx",
                "flow_excel",
                ["S1", "S2", "S3"],
            ),
            "1/3（33.3%）",
        )
        self.assertEqual(
            positive_rate.rate_for_bytes(
                _result_book([
                    ("数据", [
                        ["抗体名称", "人"],
                        ["Ab1", "×"],
                        ["Ab1", "√"],
                    ]),
                ]),
                ".xlsx",
                "flow_excel",
                ["Ab1", "Ab1"],
            ),
            "2/2（100.0%）",
        )
        self.assertEqual(
            positive_rate.rate_for_bytes(_result_xlsx("人的亲和力", ["positive", "no"]), ".xlsx", "affinity_excel"),
            "",
        )
        self.assertEqual(
            positive_rate.rate_for_bytes(b"not-a-workbook", ".xlsx", "affinity_excel"),
            "",
        )
        self.assertEqual(
            positive_rate.rate_for_bytes(
                _result_book([
                    ("封面", [["说明"], ["没有表头"]]),
                    ("第一板", [
                        ["备注"],
                        ["Sample ID", "结论"],
                        ["h41BB-His", "positive"],
                        ["m22", "positive"],
                        [" H9-His ", "Negative"],
                    ]),
                    ("第二板", [
                        ["孔", "Sample ID", "判定", "复核"],
                        ["A1", "h3", "Positive", "positive"],
                        ["A2", "protein", "positive", "x"],
                        ["A3", "h4", "no", ""],
                    ]),
                ]),
                ".xlsx",
                "affinity_excel",
            ),
            "2/4（50.0%）",
        )
        self.assertEqual(
            positive_rate.rate_for_bytes(
                _result_book([
                    ("空号", [["Sample ID", "判定"], ["m1", "positive"], ["protein", "positive"]]),
                ]),
                ".xlsx",
                "affinity_excel",
            ),
            "",
        )
        self.assertEqual(
            positive_rate.rate_for_bytes(
                _result_book([
                    ("结果", [
                        ["Sample ID", "判定"],
                        ["h1", "weak"],
                        ["h2", "Weak"],
                        ["h3", "positive"],
                        ["h4", "no"],
                        ["m5", "weak"],
                    ]),
                ]),
                ".xlsx",
                "affinity_excel",
            ),
            "3/4（75.0%）",
        )
        split = "人结合".encode("utf-16le")
        head = struct.pack("<II", 1, 1) + struct.pack("<HB", 3, 1) + split[:2]
        self.assertEqual(positive_rate._parse_sst([head, bytes([1]) + split[2:]]), ["人结合"])

    def test_affinity_rate_uses_analyte_set_name_only_when_sample_id_is_absent(self):
        analyte_only = _result_book([
            ("结果", [
                [" Analyte Set Name ", "判定"],
                [" h1 ", " positive "],
                ["h2", "Weak"],
                ["h3", "no"],
                ["cyno1", "positive"],
                ["m4", "positive"],
            ]),
        ])
        self.assertEqual(positive_rate.rate_for_bytes(analyte_only, ".xlsx", "affinity_excel"), "2/3（66.7%）")
        both = _result_book([
            ("结果", [
                ["Sample ID", "Analyte Set Name", "判定"],
                ["h1", "h9", "positive"],
                ["h2", "h8", "no"],
                ["m3", "h7", "positive"],
            ]),
        ])
        sample_only = _result_book([
            ("结果", [
                ["Sample ID", "判定"],
                ["h1", "positive"],
                ["h2", "no"],
                ["m3", "positive"],
            ]),
        ])
        both_rate = positive_rate.rate_for_bytes(both, ".xlsx", "affinity_excel")
        self.assertEqual(both_rate, positive_rate.rate_for_bytes(sample_only, ".xlsx", "affinity_excel"))
        self.assertEqual(both_rate, "1/2（50.0%）")
        sample_header_without_h = _result_book([
            ("结果", [
                ["Sample ID", "Analyte Set Name", "判定"],
                ["m1", "h1", "positive"],
                ["protein", "h2", "weak"],
            ]),
        ])
        self.assertEqual(positive_rate.rate_for_bytes(sample_header_without_h, ".xlsx", "affinity_excel"), "")
        mixed = _result_book([
            ("甲", [
                ["Sample ID", "判定"],
                ["h1", "positive"],
                ["h2", "no"],
            ]),
            ("乙", [["说明"], ["没有样品列"]]),
            ("丙", [
                ["Analyte Set Name", "判定"],
                ["H3", "weak"],
                ["cyno", "positive"],
            ]),
        ])
        self.assertEqual(positive_rate.rate_for_bytes(mixed, ".xlsx", "affinity_excel"), "2/3（66.7%）")
        wrong_case = _result_book([
            ("结果", [["Analyte set name", "判定"], ["h1", "positive"]]),
        ])
        self.assertEqual(positive_rate.rate_for_bytes(wrong_case, ".xlsx", "affinity_excel"), "")
        self.assertEqual(positive_rate.rate_for_bytes(analyte_only, ".xlsx", "flow_excel"), "")

    def test_affinity_excel_is_stored_after_decrypt_and_points_at_latest(self):
        row = self._order()
        plain = _result_book([
            ("结果", [
                ["序号", "孔", "备注", "Sample ID", "判定"],
                ["1", "A1", "", "h41BB-His", "positive"],
                ["2", "A2", "", "m22", "positive"],
                ["3", "A3", "", "H9", "no"],
            ]),
        ])
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch.object(get_settings(), "repository_root", temp_dir):
                def _rewrite(_db, path, decrypt_user_id=None):
                    Path(path).write_bytes(plain)
                    return True

                with patch(
                    "modules.discovery.synthesis_progress.affinity_files.decrypt_upload_file_if_available",
                    side_effect=_rewrite,
                ):
                    saved = affinity_files.add_archive(self.db, row.id, "secret.xlsx", b"encrypted", channel="affinity_excel")
                record = next(item for item in saved if item["original_name"] == "secret.xlsx")
                self.assertEqual(record["byte_size"], len(plain))
                stored, _name = affinity_files.file_download(self.db, record["id"])
                self.assertEqual(stored.read_bytes(), plain)
                with patch(
                    "modules.discovery.synthesis_progress.affinity_files.decrypt_upload_file_if_available",
                ) as flow_decrypt:
                    affinity_files.add_archive(
                        self.db,
                        row.id,
                        "flow.xlsx",
                        _result_xlsx("人结合", ["√"]),
                        channel="flow_excel",
                    )
                flow_decrypt.assert_called()
                with patch(
                    "modules.discovery.synthesis_progress.affinity_files.decrypt_upload_file_if_available",
                    return_value=False,
                ) as skipped:
                    kept = affinity_files.add_archive(self.db, row.id, "plain.xlsx", plain, channel="affinity_excel")
                skipped.assert_called_once()
                latest = next(item for item in kept if item["original_name"] == "plain.xlsx")
                kept_path, _name = affinity_files.file_download(self.db, latest["id"])
                self.assertEqual(kept_path.read_bytes(), plain)
                listed = next(item for item in service.get_list(self.db, {})["items"] if item["id"] == row.id)
                self.assertEqual(listed["affinity_excel_file"]["id"], latest["id"])
                self.assertEqual(listed["affinity_excel_file"]["original_name"], "plain.xlsx")
                self.assertEqual(listed["affinity_positive_rate"], "1/2（50.0%）")

    def test_encrypted_excel_is_not_stored_and_raw_folders_stay_apart(self):
        row = self._order()
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch.object(get_settings(), "repository_root", temp_dir):
                with patch(
                    "modules.discovery.synthesis_progress.affinity_files.decrypt_upload_file_if_available",
                    return_value=False,
                ), patch(
                    "modules.discovery.synthesis_progress.affinity_files.office_still_encrypted",
                    return_value=True,
                ):
                    with self.assertRaisesRegex(ValueError, "解密没有成功"):
                        affinity_files.add_archive(self.db, row.id, "secret.xlsx", b"encrypted", channel="affinity_excel")
                    with self.assertRaisesRegex(ValueError, "解密没有成功"):
                        affinity_files.add_archive(self.db, row.id, "flow.xlsx", b"encrypted", channel="flow_excel")
                    kept = affinity_files.add_archive(self.db, row.id, "deck.pptx", b"PPT", channel="flow_ppt")
                self.assertEqual([item["file_kind"] for item in kept], ["flow_ppt"])
                first = affinity_files.add_archive(
                    self.db, row.id, "a.txt", b"A", channel="affinity_raw", batch="ab" * 8, folder_name="第一批",
                )
                second = affinity_files.add_archive(
                    self.db, row.id, "b.txt", b"B", channel="affinity_raw", batch="cd" * 8, folder_name="第二批",
                )
                paths = [item["storage_path"] for item in second if item["file_kind"] == "affinity_raw"]
                self.assertTrue(any("第一批" in path for path in paths))
                self.assertTrue(any("第二批" in path for path in paths))
                self.assertIn(next(item["id"] for item in first if item["original_name"] == "a.txt"), {item["id"] for item in second})
                listed = next(item for item in service.get_list(self.db, {})["items"] if item["id"] == row.id)
                self.assertEqual(listed["affinity_raw_file"]["original_name"], "b.txt")
                self.assertIsNone(listed["affinity_excel_file"])
                self.assertEqual(listed["flow_positive_rate"], "")

    def test_raw_folder_downloads_as_one_zip_and_delete_removes_that_folder(self):
        row = self._order()
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch.object(get_settings(), "repository_root", temp_dir):
                affinity_files.add_archive(
                    self.db, row.id, "a.csv", b"A-csv", channel="affinity_raw", batch="ab" * 8, folder_name="Assay",
                )
                affinity_files.add_archive(
                    self.db, row.id, "b.csv", b"B-csv", channel="affinity_raw", batch="ab" * 8, folder_name="Assay",
                )
                affinity_files.add_archive(
                    self.db, row.id, "c.csv", b"C-csv", channel="affinity_raw", batch="cd" * 8, folder_name="Other",
                )
                stored = self.db.scalars(
                    select(DiscoverySynthesisFile)
                    .where(
                        DiscoverySynthesisFile.order_id == row.id,
                        DiscoverySynthesisFile.file_kind == "affinity_raw",
                    )
                    .order_by(DiscoverySynthesisFile.id)
                ).all()
                before = [(item.id, item.original_name, item.storage_path) for item in stored]
                anchor = next(item for item in stored if item.original_name == "a.csv")
                content, name = affinity_files.raw_folder_zip(self.db, anchor.id)
                self.assertEqual(name, "Assay.zip")
                with zipfile.ZipFile(io.BytesIO(content)) as archive:
                    self.assertEqual(set(archive.namelist()), {"a.csv", "b.csv"})
                    self.assertEqual(archive.read("a.csv"), b"A-csv")
                    self.assertEqual(archive.read("b.csv"), b"B-csv")
                other = next(item for item in stored if item.original_name == "c.csv")
                other_bytes, other_name = affinity_files.raw_folder_zip(self.db, other.id)
                self.assertEqual(other_name, "Other.zip")
                with zipfile.ZipFile(io.BytesIO(other_bytes)) as archive:
                    self.assertEqual(archive.namelist(), ["c.csv"])
                    self.assertEqual(archive.read("c.csv"), b"C-csv")
                after = self.db.scalars(
                    select(DiscoverySynthesisFile)
                    .where(
                        DiscoverySynthesisFile.order_id == row.id,
                        DiscoverySynthesisFile.file_kind == "affinity_raw",
                    )
                    .order_by(DiscoverySynthesisFile.id)
                ).all()
                self.assertEqual([(item.id, item.original_name, item.storage_path) for item in after], before)
                kept = affinity_files.delete_file(self.db, anchor.id)
                names = [item["original_name"] for item in kept if item["file_kind"] == "affinity_raw"]
                self.assertEqual(names, ["c.csv"])
                self.assertEqual(next(item["id"] for item in kept if item["original_name"] == "c.csv"), other.id)

    def test_new_affinity_report_without_raw_data_only_reminds_the_uploader(self):
        row = self._order()
        book = _result_xlsx("Sample ID", ["h1"])
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch.object(get_settings(), "repository_root", temp_dir):
                saved = affinity_files.add_archive(
                    self.db, row.id, "aff.xlsx", book, uploaded_by="谢名姣", channel="affinity_excel",
                )
                self.assertTrue(any(
                    item["file_kind"] == "affinity_excel" and item["original_name"] == "aff.xlsx"
                    for item in saved
                ))
                payload = affinity_files.with_raw_data_notice(
                    {"files": saved}, self.db, row.id, "affinity_excel",
                )
                self.assertEqual(payload["raw_data_notice"], affinity_files.RAW_DATA_NOTICE)
                kept = self.db.scalar(
                    select(func.count())
                    .select_from(DiscoverySynthesisFile)
                    .where(
                        DiscoverySynthesisFile.order_id == row.id,
                        DiscoverySynthesisFile.file_kind == "affinity_excel",
                    )
                )
                self.assertEqual(int(kept or 0), 1)
                affinity_files.add_archive(
                    self.db,
                    row.id,
                    "raw.txt",
                    b"R",
                    channel="affinity_raw",
                    batch="ab" * 8,
                    folder_name="原始",
                )
                quiet = affinity_files.with_raw_data_notice(
                    {"files": saved}, self.db, row.id, "affinity_excel",
                )
                self.assertNotIn("raw_data_notice", quiet)
                self.assertIsNone(affinity_files.affinity_report_raw_notice(self.db, row.id, "flow_excel"))
                self.assertIsNone(affinity_files.affinity_report_raw_notice(self.db, row.id, None))

        old = self._order()
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch.object(get_settings(), "repository_root", temp_dir):
                affinity_files.add_archive(
                    self.db, old.id, "old.xlsx", book, uploaded_by="旧人", channel="affinity_excel",
                )
                record = self.db.scalar(
                    select(DiscoverySynthesisFile).where(
                        DiscoverySynthesisFile.order_id == old.id,
                        DiscoverySynthesisFile.file_kind == "affinity_excel",
                    )
                )
                record.created_at = datetime(2026, 12, 10, 18, 0, 0)
                self.db.commit()
                listed_files = affinity_files.list_files(self.db, old.id)
                self.assertTrue(listed_files)
                self.assertTrue(all("raw_data_notice" not in item for item in listed_files))
                edited = service.save(self.db, {"id": old.id, "remark": "只改备注"}, created_by="测试员")
                self.assertNotIn("raw_data_notice", edited)
                self.assertEqual(edited["remark"], "只改备注")
                self.db.refresh(record)
                self.assertEqual(record.created_at, datetime(2026, 12, 10, 18, 0, 0))
                before = affinity_files.with_raw_data_notice(
                    {}, self.db, old.id, "affinity_excel", on=date(2026, 12, 10),
                )
                self.assertNotIn("raw_data_notice", before)
                again = affinity_files.add_archive(
                    self.db, old.id, "new.xlsx", book, uploaded_by="谢名姣", channel="affinity_excel",
                )
                reminded = affinity_files.with_raw_data_notice(
                    {"files": again}, self.db, old.id, "affinity_excel", on=date(2026, 12, 11),
                )
                self.assertEqual(reminded["raw_data_notice"], affinity_files.RAW_DATA_NOTICE)
                names = {item["original_name"] for item in again}
                self.assertIn("old.xlsx", names)
                self.assertIn("new.xlsx", names)


def _result_xlsx(header: str, values: list[str]) -> bytes:
    from openpyxl import Workbook

    book = Workbook()
    sheet = book.active
    sheet.append([header])
    for value in values:
        sheet.append([value])
    output = io.BytesIO()
    book.save(output)
    return output.getvalue()


def _result_book(sheets: list[tuple[str, list[list[str]]]]) -> bytes:
    from openpyxl import Workbook

    book = Workbook()
    for index, (name, rows) in enumerate(sheets):
        sheet = book.active if index == 0 else book.create_sheet()
        sheet.title = name
        for row in rows:
            sheet.append(row)
    output = io.BytesIO()
    book.save(output)
    return output.getvalue()


def _biff_record(kind: int, data: bytes = b"") -> bytes:
    return struct.pack("<HH", kind, len(data)) + data


def _xls_workbook(rows: list[list[str]]) -> bytes:
    labels = b""
    for row_index, row in enumerate(rows):
        for col_index, text in enumerate(row):
            encoded = text.encode("utf-16le")
            body = struct.pack("<HHH", row_index, col_index, 0) + struct.pack("<HB", len(text), 1) + encoded
            labels += _biff_record(0x0204, body)
    workbook = (
        _biff_record(0x0809, struct.pack("<HHHHII", 0x0600, 0x0005, 0x0DBB, 0x07CC, 0, 6))
        + _biff_record(0x000A)
        + _biff_record(0x0809, struct.pack("<HHHHII", 0x0600, 0x0010, 0x0DBB, 0x07CC, 0, 6))
        + labels
        + _biff_record(0x000A)
    )
    return _ole_workbook(workbook)


def _ole_entry(name: str, kind: int, start: int, size: int, child: int = -1) -> bytes:
    entry = bytearray(128)
    encoded = (name + "\x00").encode("utf-16le")
    entry[: len(encoded)] = encoded
    struct.pack_into("<H", entry, 0x40, len(encoded))
    entry[0x42] = kind
    entry[0x43] = 1
    struct.pack_into("<iii", entry, 0x44, -1, -1, child)
    struct.pack_into("<I", entry, 0x74, start if start >= 0 else 0xFFFFFFFE)
    struct.pack_into("<I", entry, 0x78, size)
    return bytes(entry)


def _ole_workbook(workbook: bytes) -> bytes:
    sector = 512
    mini = 64

    def pad(data: bytes, size: int) -> bytes:
        extra = (size - len(data) % size) % size
        return data + b"\x00" * extra

    header = bytearray(512)
    header[:8] = bytes.fromhex("D0CF11E0A1B11AE1")
    struct.pack_into("<HH", header, 0x18, 0x003E, 0x0003)
    struct.pack_into("<H", header, 0x1C, 0xFFFE)
    struct.pack_into("<HH", header, 0x1E, 9, 6)
    struct.pack_into("<I", header, 0x2C, 1)
    struct.pack_into("<I", header, 0x30, 1)
    struct.pack_into("<I", header, 0x38, 4096)
    struct.pack_into("<I", header, 0x44, 0xFFFFFFFE)
    for index in range(109):
        struct.pack_into("<I", header, 0x4C + index * 4, 0xFFFFFFFF)
    struct.pack_into("<I", header, 0x4C, 0)
    if len(workbook) < 4096:
        mini_stream = pad(workbook, mini)
        count = len(mini_stream) // mini
        chain = [index + 1 for index in range(count - 1)] + [0xFFFFFFFE]
        mini_fat = pad(b"".join(struct.pack("<I", item) for item in chain), sector)
        directory = pad(
            _ole_entry("Root Entry", 5, 3, len(mini_stream), child=1) + _ole_entry("Workbook", 2, 0, len(workbook)),
            sector,
        )
        fat = [0xFFFFFFFD, 0xFFFFFFFE, 0xFFFFFFFE, 0xFFFFFFFE] + [0xFFFFFFFF] * 124
        struct.pack_into("<II", header, 0x3C, 2, 1)
        body = b"".join(struct.pack("<I", item) for item in fat) + directory + mini_fat + pad(mini_stream, sector)
    else:
        data = pad(workbook, sector)
        count = len(data) // sector
        fat = [0xFFFFFFFD, 0xFFFFFFFE]
        for index in range(count):
            fat.append(0xFFFFFFFE if index == count - 1 else 3 + index)
        fat.extend([0xFFFFFFFF] * (128 - len(fat)))
        directory = pad(
            _ole_entry("Root Entry", 5, -1, 0, child=1) + _ole_entry("Workbook", 2, 2, len(workbook)),
            sector,
        )
        struct.pack_into("<II", header, 0x3C, 0xFFFFFFFE, 0)
        body = b"".join(struct.pack("<I", item) for item in fat) + directory + data
    return bytes(header) + body


class FlowPendingListTests(DbTestCase):
    """流式待检测页只出流式相关状态，流式不适用不进，不走「只看待检测/检测中」那条旧筛选。"""

    tables = TABLES

    def setUp(self):
        super().setUp()
        self._plant("锁内合成中", "合成中", "流式待检测")
        self._plant("锁内待检测", "待检测", "流式待检测")
        self._plant("流式已完成", "待检测", "流式已完成")
        self._plant("流式不适用", "待检测", "流式不适用")
        self.db.commit()

    def _plant(self, name, status, flow):
        saved = service.save(self.db, {"target_name": name})
        row = self.db.get(DiscoverySynthesisOrder, saved["id"])
        row.status = status
        row.flow_status = flow
        return row

    def names(self, **payload):
        data = service.get_list(self.db, {"limit": 50, **payload})
        return {item["target_name"] for item in data["items"]}, data

    def test_lock_keeps_flow_work_and_drops_not_applicable(self):
        locked_names, locked = self.names(flow_pending=True)
        self.assertEqual(locked_names, {"锁内合成中", "锁内待检测", "流式已完成"})
        self.assertEqual(locked["total"], 3)
        self.assertEqual(locked["stats"]["all"], 3)
        locked_by_name = {item["target_name"]: item for item in locked["items"]}
        self.assertEqual(locked_by_name["锁内待检测"]["affinity_status"], None)
        self.assertIn("affinity_status", locked_by_name["锁内待检测"])

        old_names, _old = self.names(flow_status="流式待检测")
        self.assertEqual(old_names, {"锁内待检测"})

        fought_names, fought = self.names(flow_pending=True, status="流式已完成")
        self.assertEqual(fought_names, {"流式已完成"})
        self.assertEqual(fought["total"], 1)

        header_names, _header = self.names(
            flow_pending=True,
            field_filters=[{"field": "status", "values": ["流式已完成"]}],
        )
        self.assertEqual(header_names, {"流式已完成"})

        plain_names, plain = self.names(flow_pending=False)
        self.assertEqual(plain_names, {"锁内合成中", "锁内待检测", "流式已完成", "流式不适用"})
        self.assertEqual(plain["total"], 4)

        values = service.get_column_values(self.db, {"field": "target_name", "flow_pending": True})
        self.assertEqual({item["value"] for item in values["items"]}, {"锁内合成中", "锁内待检测", "流式已完成"})

    def test_export_uses_the_same_lock_and_drops_affinity_columns(self):
        output, filename = service.export_list_workbook(self.db, {"flow_pending": True})
        self.assertIn("流式待检测", filename)
        sheet = load_workbook(output).active
        headers = [cell.value for cell in next(sheet.iter_rows(max_row=1))]
        self.assertNotIn("亲和力日期", headers)
        self.assertNotIn("亲和力总结", headers)
        self.assertNotIn("亲和力人员", headers)
        self.assertNotIn("亲和力状态", headers)
        self.assertNotIn("负责人", headers)
        self.assertIn("流式日期", headers)
        self.assertIn("流式状态", headers)
        self.assertIn("重检", headers)
        self.assertIn("备注", headers)
        self.assertIn("检测项目", headers)
        self.assertIn("肿瘤细胞系", headers)
        self.assertIn("是否有细胞", headers)
        self.assertIn("计划检测日期", headers)
        self.assertLess(headers.index("是否有细胞"), headers.index("计划检测日期"))
        body = list(sheet.iter_rows(min_row=2, values_only=True))
        name_at = headers.index("靶点名称")
        status_at = headers.index("流式状态")
        self.assertEqual({row[name_at] for row in body}, {"锁内合成中", "锁内待检测", "流式已完成"})
        shown = {row[name_at]: row[status_at] for row in body}
        self.assertEqual(shown["锁内待检测"], "未检测")
        self.assertEqual(shown["流式已完成"], "已完成")

        full_output, full_name = service.export_list_workbook(self.db, {})
        self.assertIn("合成与验证", full_name)
        full_headers = [cell.value for cell in next(load_workbook(full_output).active.iter_rows(max_row=1))]
        self.assertIn("亲和力日期", full_headers)
        self.assertIn("亲和力状态", full_headers)
        self.assertIn("负责人", full_headers)
        self.assertNotIn("重检", full_headers)
        self.assertNotIn("检测项目", full_headers)
        self.assertNotIn("是否有细胞", full_headers)


class AffinityRecencyOrderTests(DbTestCase):
    """近作时间仍按上传和新写日期排。合成列表默认按合成日期，不看这份时间。"""

    tables = TABLES

    def names(self, **payload):
        data = service.get_list(self.db, {"limit": 50, **payload})
        return [item["target_name"] for item in data["items"]]

    def recency_names(self):
        rows = self.db.scalars(
            select(DiscoverySynthesisOrder).order_by(*service._affinity_recency_clauses())
        ).all()
        return [row.target_name for row in rows]

    def forget_touch(self, order_id):
        rows = self.db.scalars(
            select(DiscoverySynthesisFile).where(
                DiscoverySynthesisFile.order_id == order_id,
                DiscoverySynthesisFile.file_kind == affinity_files.AFFINITY_TOUCH_KIND,
            )
        ).all()
        for row in rows:
            self.db.delete(row)
        self.db.commit()

    def plant_excel(self, order_id, when):
        self.db.add(
            DiscoverySynthesisFile(
                order_id=order_id,
                file_kind="affinity_excel",
                original_name="aff.xlsx",
                storage_path=f"orders/{order_id}/aff.xlsx",
                byte_size=4,
                created_at=when,
            )
        )
        self.db.commit()

    def test_new_affinity_action_stays_in_front_until_a_newer_one(self):
        dated_m = service.save(self.db, {"target_name": "M", "affinity_date": "2026-06-01"})
        dated_z = service.save(self.db, {"target_name": "Z", "affinity_date": "2026-08-01"})
        service.save(self.db, {"target_name": "A"})
        file_only = service.save(self.db, {"target_name": "F"})
        self.forget_touch(dated_m["id"])
        self.forget_touch(dated_z["id"])
        self.plant_excel(file_only["id"], datetime(2026, 1, 15, 9, 0, 0))
        # 近作时间与主列表的靶点顺序互不影响。
        grouped = ["A", "F", "M", "Z"]
        self.assertEqual(self.recency_names(), ["Z", "M", "F", "A"])
        self.assertEqual(self.names(), grouped)

        self.plant_excel(dated_m["id"], datetime(2026, 12, 1, 8, 0, 0))
        self.assertEqual(self.recency_names(), ["M", "Z", "F", "A"])
        self.assertEqual(self.names(), grouped)

        # 新写上的日期比日历上的旧，近作时间仍把这张排到第一。
        # 列表补齐日期、改备注都不应打散靶点。
        service.save(self.db, {"id": dated_z["id"], "affinity_date": "2020-01-01"})
        self.assertEqual(self.recency_names(), ["Z", "M", "F", "A"])
        self.assertEqual(self.names(), grouped)
        service.save(self.db, {"id": dated_m["id"], "remark": "只改备注"})
        self.assertEqual(self.recency_names(), ["Z", "M", "F", "A"])
        self.assertEqual(self.names(), grouped)

        self.plant_excel(file_only["id"], datetime(2099, 1, 1, 0, 0, 0))
        self.assertEqual(self.recency_names(), ["F", "Z", "M", "A"])
        self.assertEqual(self.names(), grouped)

        self.assertEqual(
            self.names(sort_field="target_name", sort_dir="asc"),
            ["A", "F", "M", "Z"],
        )
        self.assertEqual(self.names(), grouped)

        for name in ("F", "Z", "M", "A"):
            row = self.db.scalar(select(DiscoverySynthesisOrder).where(DiscoverySynthesisOrder.target_name == name))
            row.flow_status = "流式待检测"
        self.db.commit()
        self.assertEqual(self.names(flow_pending=True), ["A", "F", "M", "Z"])
        self.assertEqual(
            self.names(flow_pending=True, sort_field="target_name", sort_dir="asc"),
            ["A", "F", "M", "Z"],
        )
        self.assertEqual(self.names(flow_pending=True), ["A", "F", "M", "Z"])

        output, _filename = service.export_list_workbook(self.db, {})
        sheet = load_workbook(output).active
        headers = [cell.value for cell in next(sheet.iter_rows(max_row=1))]
        name_at = headers.index("靶点名称")
        exported = [row[name_at] for row in sheet.iter_rows(min_row=2, values_only=True)]
        self.assertEqual(exported, grouped)

        flow_output, _flow_name = service.export_list_workbook(self.db, {"flow_pending": True})
        flow_sheet = load_workbook(flow_output).active
        flow_headers = [cell.value for cell in next(flow_sheet.iter_rows(max_row=1))]
        flow_name_at = flow_headers.index("靶点名称")
        flow_exported = [row[flow_name_at] for row in flow_sheet.iter_rows(min_row=2, values_only=True)]
        self.assertEqual(flow_exported, ["A", "F", "M", "Z"])

        listed = affinity_files.list_files(self.db, dated_z["id"])
        self.assertNotIn(affinity_files.AFFINITY_TOUCH_KIND, {item["file_kind"] for item in listed})
        touch = self.db.scalar(
            select(DiscoverySynthesisFile).where(
                DiscoverySynthesisFile.order_id == dated_z["id"],
                DiscoverySynthesisFile.file_kind == affinity_files.AFFINITY_TOUCH_KIND,
            )
        )
        self.assertIsNotNone(touch)
        with self.assertRaises(NotFoundError):
            affinity_files.load_file(self.db, touch.id)


class SyntheticDateOrderTests(DbTestCase):
    """主列表先聚拢靶点，点日期表头时才全表按日期排。"""

    tables = TABLES

    def rows(self, **payload):
        data = service.get_list(self.db, {"limit": 50, **payload})
        return [(item["id"], item["synthetic_date"]) for item in data["items"]]

    def plant(self, name, synthetic=None):
        payload = {"target_name": name}
        if synthetic:
            payload["synthetic_date"] = synthetic
        return service.save(self.db, payload)

    def test_target_groups_and_explicit_synthetic_date_sort(self):
        blank_early = self.plant("A")["id"]
        old = self.plant("M", "2026-01-01")["id"]
        same_early = self.plant("M", "2026-03-01")["id"]
        newest = self.plant("Z", "2026-06-01")["id"]
        blank_late = self.plant("A")["id"]
        same_late = self.plant("Z", "2026-03-01")["id"]
        date_order = [
            (newest, "2026-06-01"),
            (same_late, "2026-03-01"),
            (same_early, "2026-03-01"),
            (old, "2026-01-01"),
            (blank_late, None),
            (blank_early, None),
        ]
        self.assertLess(same_early, same_late)
        self.assertLess(blank_early, blank_late)
        expected = [
            (blank_late, None),
            (blank_early, None),
            (same_early, "2026-03-01"),
            (old, "2026-01-01"),
            (newest, "2026-06-01"),
            (same_late, "2026-03-01"),
        ]
        self.assertEqual(self.rows(), expected)

        by_name = service.get_list(self.db, {"limit": 50, "sort_field": "target_name", "sort_dir": "desc"})
        self.assertEqual(by_name["items"][0]["target_name"], "Z")
        self.assertEqual(self.rows(), expected)

        explicit = self.rows(sort_field="synthetic_date", sort_dir="desc")
        self.assertEqual(explicit, date_order)

        output, _filename = service.export_list_workbook(self.db, {})
        sheet = load_workbook(output).active
        headers = [cell.value for cell in next(sheet.iter_rows(max_row=1))]
        date_at = headers.index("合成日期")
        exported = [row[date_at] for row in sheet.iter_rows(min_row=2, values_only=True)]
        self.assertEqual(exported, [item[1] for item in expected])
        self.assertEqual(headers[headers.index("检测备注") + 1], "瞬转细胞系")
        self.assertEqual(headers[headers.index("瞬转细胞系") + 1], "肿瘤细胞系")
        self.assertEqual(headers[headers.index("肿瘤细胞系") + 1], "计划检测日期")

        flow_output, _flow_name = service.export_list_workbook(self.db, {"flow_pending": True})
        flow_headers = [cell.value for cell in next(load_workbook(flow_output).active.iter_rows(max_row=1))]
        self.assertNotIn("瞬转细胞系", flow_headers)
        self.assertEqual(flow_headers[flow_headers.index("检测备注") + 1], "未出原因")
        self.assertEqual(flow_headers.count("肿瘤细胞系"), 1)

    def test_shipping_priority_stays_within_target_across_pages_and_export(self):
        unshipped = self.plant("A", "2026-05-01")["id"]
        other = self.plant("B", "2026-06-01")["id"]
        shipped = self.plant("A", "2026-01-01")["id"]
        same_day = self.plant("A", "2026-05-01")["id"]
        blank_date = self.plant("A")["id"]
        blank_name = self.plant("C", "2026-07-01")["id"]
        for rid in (shipped, other):
            self.db.get(DiscoverySynthesisOrder, rid).arrival_date = date(2026, 8, 1)
        self.db.get(DiscoverySynthesisOrder, blank_name).target_name = "   "
        self.db.commit()
        expected = [shipped, same_day, unshipped, blank_date, other, blank_name]
        actual = [rid for page in (1, 2, 3) for rid, _ in self.rows(page=page, limit=2)]
        self.assertEqual(actual, expected)
        output, _ = service.export_list_workbook(self.db, {"page": 2, "limit": 2})
        sheet = load_workbook(output).active
        date_at = [cell.value for cell in sheet[1]].index("合成日期")
        exported = [row[date_at] for row in sheet.iter_rows(min_row=2, values_only=True)]
        self.assertEqual(exported, ["2026-01-01", "2026-05-01", "2026-05-01", None, "2026-06-01", "2026-07-01"])

    def test_mysql_order_prioritizes_name_then_shipping_flag_then_date(self):
        from sqlalchemy.dialects import mysql

        sql = str(
            select(DiscoverySynthesisOrder.id)
            .order_by(*service._list_order({}))
            .compile(dialect=mysql.dialect(), compile_kwargs={"literal_binds": True})
        )
        self.assertIn("synthetic_date IS NOT NULL", sql)
        self.assertIn("synthetic_date DESC", sql)
        self.assertIn("id DESC", sql)
        self.assertLess(sql.index("target_name"), sql.index("arrival_date IS NOT NULL"))
        self.assertLess(sql.index("arrival_date IS NOT NULL"), sql.index("synthetic_date DESC"))
        self.assertNotIn("CAST", sql)
        self.assertNotIn("!= ''", sql)
        self.assertNotIn("affinity_date", sql)
        self.assertNotIn(AFFINITY_RESULT_ALL_NEG, sql)

        flow_sql = str(
            select(DiscoverySynthesisOrder.id)
            .order_by(*service._list_order({"flow_pending": True}))
            .compile(dialect=mysql.dialect(), compile_kwargs={"literal_binds": True})
        )
        self.assertNotIn("affinity_date !=", flow_sql)
        self.assertNotIn("1000-01-01", flow_sql)
        self.assertNotIn("CAST", flow_sql)
        self.assertNotIn("!= ''", flow_sql)
        self.assertIn("arrival_date IS NOT NULL", flow_sql)
        self.assertNotIn("synthetic_date", flow_sql)
        self.assertNotIn(AFFINITY_RESULT_ALL_NEG, flow_sql)


class CellLineFieldTests(DbTestCase):
    """瞬转、肿瘤细胞系：全部编辑、归属本人的 PM、改造类工单上的改造实验员，以及 cell_line 能改。flow 不能。空存 NULL。"""

    tables = TABLES

    def test_blank_is_null_and_same_editors_as_remark(self):
        old = service.save(self.db, {"target_name": "旧"})
        saved = service.save(
            self.db,
            {"target_name": "新", "transient_cell_line": "  CHO ", "tumor_cell_line": " "},
        )
        self.assertEqual(saved["transient_cell_line"], "CHO")
        self.assertIsNone(saved["tumor_cell_line"])
        self.assertIsNone(old["transient_cell_line"])
        self.assertIsNone(self.db.get(DiscoverySynthesisOrder, old["id"]).tumor_cell_line)
        cleared = service.save(self.db, {"id": saved["id"], "transient_cell_line": ""})
        self.assertIsNone(cleared["transient_cell_line"])
        with self.assertRaises(ValueError):
            service.save(self.db, {"id": saved["id"], "tumor_cell_line": "x" * 201})
        self.assertIsNone(self.db.get(DiscoverySynthesisOrder, saved["id"]).tumor_cell_line)
        later = service.save(self.db, {"target_name": "再"})
        self.assertIsNone(later["transient_cell_line"])
        self.assertIsNone(later["tumor_cell_line"])

        pm = frozenset({"pm"})
        owned = service.save(self.db, {"target_name": "CD9", "pm": "张赞"})
        edited = service.save(
            self.db,
            {"id": owned["id"], "transient_cell_line": "293", "tumor_cell_line": "Raji"},
            created_by="张赞",
            scopes=pm,
        )
        self.assertEqual(edited["transient_cell_line"], "293")
        self.assertEqual(edited["tumor_cell_line"], "Raji")
        with self.assertRaises(ForbiddenError):
            service.save(self.db, {"id": owned["id"], "transient_cell_line": "x"}, scopes=frozenset({"affinity"}))
        with self.assertRaises(ForbiddenError):
            service.save(self.db, {"id": owned["id"], "tumor_cell_line": "x"}, scopes=frozenset({"flow"}))

    def test_cell_line_scope_writes_any_row_and_keeps_flow_out(self):
        mine = service.save(self.db, {"target_name": "CD19", "owner": "别人", "pm": "别人"})
        same = service.save(self.db, {"target_name": "CD19", "owner": "张赞"})
        scope = frozenset({"cell_line"})
        with self.assertRaises(ForbiddenError):
            service.save(self.db, {"target_name": "新", "transient_cell_line": "CHO"}, scopes=scope)
        edited = service.save(
            self.db,
            {"id": mine["id"], "transient_cell_line": "  CHO ", "tumor_cell_line": "Raji"},
            created_by="齐明珠",
            scopes=scope,
        )
        self.assertEqual(edited["transient_cell_line"], "CHO")
        self.assertEqual(edited["tumor_cell_line"], "Raji")
        copied = self.db.get(DiscoverySynthesisOrder, same["id"])
        self.assertEqual(copied.transient_cell_line, "CHO")
        self.assertEqual(copied.tumor_cell_line, "Raji")
        cleared = service.save(self.db, {"id": mine["id"], "transient_cell_line": ""}, scopes=scope)
        self.assertIsNone(cleared["transient_cell_line"])
        self.assertEqual(cleared["tumor_cell_line"], "Raji")
        self.assertIsNone(self.db.get(DiscoverySynthesisOrder, same["id"]).transient_cell_line)
        with self.assertRaises(ValueError):
            service.save(self.db, {"id": mine["id"], "tumor_cell_line": "x" * 201}, scopes=scope)
        self.assertEqual(self.db.get(DiscoverySynthesisOrder, mine["id"]).tumor_cell_line, "Raji")
        self.assertEqual(self.db.get(DiscoverySynthesisOrder, same["id"]).tumor_cell_line, "Raji")
        with self.assertRaises(ForbiddenError):
            service.save(self.db, {"id": mine["id"], "remark": "不许"}, scopes=scope)
        with self.assertRaises(ForbiddenError):
            service.save(self.db, {"id": mine["id"], "tumor_cell_line": "K562"}, scopes=frozenset({"flow"}))

    def test_multiline_copies_the_same_target_cell_and_keeps_flow_filters(self):
        mine = service.save(self.db, {"target_name": "CD19", "owner": "张赞", "pm": "张赞"})
        other = service.save(self.db, {"target_name": "CD19", "owner": "别人", "pm": "别人"})
        different = service.save(self.db, {"target_name": "CD20"})
        mine_row = self.db.get(DiscoverySynthesisOrder, mine["id"])
        other_row = self.db.get(DiscoverySynthesisOrder, other["id"])
        different_row = self.db.get(DiscoverySynthesisOrder, different["id"])
        mine_row.tumor_cell_line = "Raji"
        other_row.tumor_cell_line = "K562"
        other_row.transient_cell_line = "OLD"
        different_row.transient_cell_line = "KEEP"
        different_row.tumor_cell_line = "TUM"
        self.db.commit()
        saved = service.save(
            self.db,
            {"id": mine["id"], "transient_cell_line": " CHO \n\n 293 "},
            created_by="张赞",
            scopes=frozenset({"pm"}),
        )
        self.assertEqual(saved["transient_cell_line"], "CHO\n293")
        self.assertEqual(saved["tumor_cell_line"], "Raji")
        skipped = self.db.get(DiscoverySynthesisOrder, other["id"])
        self.assertEqual(skipped.transient_cell_line, "OLD")
        self.assertEqual(skipped.tumor_cell_line, "K562")

        service.save(self.db, {"id": mine["id"], "transient_cell_line": "CHO\n293"})
        copied = self.db.get(DiscoverySynthesisOrder, other["id"])
        self.assertEqual(copied.transient_cell_line, "CHO\n293")
        self.assertEqual(copied.tumor_cell_line, "K562")
        untouched = self.db.get(DiscoverySynthesisOrder, different["id"])
        self.assertEqual(untouched.transient_cell_line, "KEEP")
        self.assertEqual(untouched.tumor_cell_line, "TUM")

        service.save(self.db, {"id": mine["id"], "tumor_cell_line": "MCF7"})
        copied = self.db.get(DiscoverySynthesisOrder, other["id"])
        self.assertEqual(copied.tumor_cell_line, "MCF7")
        self.assertEqual(copied.transient_cell_line, "CHO\n293")
        mine_row = self.db.get(DiscoverySynthesisOrder, mine["id"])
        self.assertEqual(mine_row.transient_cell_line, "CHO\n293")

        empty_a = service.save(self.db, {"target_name": "  ", "tumor_cell_line": "A"})
        empty_b = service.save(self.db, {"tumor_cell_line": "B"})
        service.save(self.db, {"id": empty_a["id"], "tumor_cell_line": "ONLY"})
        self.assertEqual(self.db.get(DiscoverySynthesisOrder, empty_a["id"]).tumor_cell_line, "ONLY")
        self.assertEqual(self.db.get(DiscoverySynthesisOrder, empty_b["id"]).tumor_cell_line, "B")

        with self.assertRaises(ValueError):
            service.save(self.db, {"id": mine["id"], "transient_cell_line": "x\n" + ("y" * 200)})
        self.assertEqual(self.db.get(DiscoverySynthesisOrder, mine["id"]).transient_cell_line, "CHO\n293")
        self.assertEqual(self.db.get(DiscoverySynthesisOrder, other["id"]).transient_cell_line, "CHO\n293")

        options = service.get_options(self.db)["flow_statuses"]
        self.assertIn("流式待检测", options)
        self.assertIn("流式不适用", options)
        marked = service.save(self.db, {"target_name": "筛选"})
        row = self.db.get(DiscoverySynthesisOrder, marked["id"])
        row.status = "待检测"
        row.flow_status = "流式不适用"
        self.db.commit()
        found = service.get_list(self.db, {"status": "流式不适用", "limit": 50})
        self.assertIn(marked["id"], [item["id"] for item in found["items"]])
        row.flow_status = "流式待检测"
        self.db.commit()
        found = service.get_list(self.db, {"status": "流式待检测", "limit": 50})
        self.assertIn(marked["id"], [item["id"] for item in found["items"]])

    def test_trimmed_target_copies_finished_rows_and_skips_other_targets(self):
        mine = service.save(self.db, {"target_name": "CD19"})
        done = service.save(self.db, {"target_name": "CD19"})
        cancelled = service.save(self.db, {"target_name": "CD19"})
        other = service.save(self.db, {"target_name": "CD20"})
        done_row = self.db.get(DiscoverySynthesisOrder, done["id"])
        done_row.target_name = "CD19 "
        done_row.status = "已完成"
        done_row.transient_cell_line = "KEEP"
        cancelled_row = self.db.get(DiscoverySynthesisOrder, cancelled["id"])
        cancelled_row.target_name = " CD19"
        cancelled_row.status = "已取消"
        self.db.commit()
        service.save(self.db, {"id": mine["id"], "tumor_cell_line": "Raji"})
        done_row = self.db.get(DiscoverySynthesisOrder, done["id"])
        cancelled_row = self.db.get(DiscoverySynthesisOrder, cancelled["id"])
        self.assertEqual(done_row.tumor_cell_line, "Raji")
        self.assertEqual(done_row.transient_cell_line, "KEEP")
        self.assertEqual(cancelled_row.tumor_cell_line, "Raji")
        self.assertIsNone(self.db.get(DiscoverySynthesisOrder, other["id"]).tumor_cell_line)

    def test_header_contains_matches_each_stored_cell_line(self):
        service.save(self.db, {
            "target_name": "筛细胞",
            "transient_cell_line": "CHO\n293",
            "tumor_cell_line": "Raji",
        })
        service.save(self.db, {"target_name": "别的", "transient_cell_line": "Expi", "tumor_cell_line": "K562"})
        transient = service.get_list(self.db, {
            "limit": 50,
            "field_filters": [{"field": "transient_cell_line", "condition": {"op": "contains", "value": "293"}}],
        })
        tumor = service.get_list(self.db, {
            "limit": 50,
            "field_filters": [{"field": "tumor_cell_line", "condition": {"op": "contains", "value": "Raji"}}],
        })
        self.assertEqual([item["target_name"] for item in transient["items"]], ["筛细胞"])
        self.assertEqual([item["target_name"] for item in tumor["items"]], ["筛细胞"])


class FlowDateWeatherTests(DbTestCase):
    """手选流式待检测并清掉日期时，按日期的推导不能盖掉这次手选。"""

    tables = TABLES

    def test_explicit_wait_is_not_overwritten_when_the_date_is_cleared(self):
        saved = service.save(self.db, {
            "target_name": "太阳",
            "arrival_date": "2026-05-01",
            "flow_date": "2026-06-01",
        })
        self.assertEqual(saved["flow_status"], "已完成")
        reset = service.save(self.db, {"id": saved["id"], "flow_status": "流式待检测", "flow_date": ""})
        self.assertEqual(reset["flow_status"], "流式待检测")
        self.assertIsNone(reset["flow_date"])

        for status in ("检测中", "待做PPT", "需重检", "已完成", "未检测（重检）"):
            held = service.save(self.db, {"id": saved["id"], "flow_status": status, "flow_date": "2026-07-01"})
            self.assertEqual(held["flow_status"], status, status)
            back = service.save(self.db, {"id": saved["id"], "flow_status": "流式待检测", "flow_date": ""})
            self.assertEqual(back["flow_status"], "流式待检测", status)
            self.assertIsNone(back["flow_date"], status)

    def test_list_does_not_restore_a_cleared_flow_date_when_a_result_file_exists(self):
        saved = service.save(self.db, {"target_name": "太阳文件", "arrival_date": "2026-05-01"})
        row = self.db.get(DiscoverySynthesisOrder, saved["id"])
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch.object(get_settings(), "repository_root", temp_dir):
                affinity_files.add_archive(
                    self.db, row.id, "flow.xlsx", _result_xlsx("人", ["√"]), channel="flow_excel",
                )
                self.db.refresh(row)
                self.assertTrue(row.flow_date)
                cleared = service.save(self.db, {"id": row.id, "flow_status": "流式待检测", "flow_date": ""})
                self.assertIsNone(cleared["flow_date"])
                listed = next(item for item in service.get_list(self.db, {})["items"] if item["id"] == row.id)
                self.assertEqual(listed["flow_status"], "流式待检测")
                self.assertFalse(listed["flow_date"])
                self.db.refresh(row)
                self.assertFalse(row.flow_date)

                for status in ("未检测", "待检测"):
                    row.flow_status = status
                    row.flow_date = None
                    self.db.commit()
                    affinity_files.apply_upload_dates(self.db, [row], refill_cleared_flow=False)
                    self.db.refresh(row)
                    self.assertFalse(row.flow_date, status)
                    self.assertEqual(row.flow_status, status)

                row.flow_status = "检测中"
                row.flow_date = None
                self.db.commit()
                affinity_files.apply_upload_dates(self.db, [row], refill_cleared_flow=False)
                self.db.refresh(row)
                self.assertTrue(row.flow_date)
                self.assertEqual(row.flow_status, "检测中")


class FlowPageRulesTests(DbTestCase):
    """流式页五态、重检勾选、PPT 完成，以及已完成垫底、没完成按靶点归组的默认排序。"""

    tables = TABLES

    def _plant(self, name, flow, arrival=None, note=None, flow_date=None):
        payload = {"target_name": name}
        if arrival:
            payload["arrival_date"] = arrival
        saved = service.save(self.db, payload)
        row = self.db.get(DiscoverySynthesisOrder, saved["id"])
        row.flow_status = flow
        if note is not None:
            row.flow_recheck_note = note
        if flow_date is not None:
            row.flow_date = flow_date
        self.db.commit()
        return saved

    def test_finished_rows_stay_last_and_open_rows_group_by_target(self):
        self._plant("A", "检测中", "2026-01-01")
        self._plant("A", "未检测", "2026-01-15", flow_date="2026-02-01")
        self._plant("B", "未检测", "2026-03-01")
        self._plant("B", "流式待检测", "2026-03-02")
        self._plant("B", "需重检")
        self._plant("Z", "待做PPT")
        self._plant("A", "已完成", "2020-01-01")
        self._plant("M", "流式已完成", "2020-01-02")
        self._plant("X", "流式不适用", "2026-01-01")
        data = service.get_list(self.db, {"limit": 50, "flow_pending": True})
        self.assertEqual(
            [(item["target_name"], item["flow_status"]) for item in data["items"]],
            [
                ("A", "检测中"),
                ("A", "未检测"),
                ("B", "未检测"),
                ("B", "流式待检测"),
                ("B", "需重检"),
                ("Z", "待做PPT"),
                ("A", "已完成"),
                ("M", "流式已完成"),
            ],
        )
        self.assertNotIn("X", {item["target_name"] for item in data["items"]})

    def test_new_rows_copy_latest_flow_texts_without_backfill(self):
        kept = service.save(self.db, {"target_name": "留下"})
        source = service.save(self.db, {"target_name": "来源"})
        service.save(self.db, {"id": source["id"], "flow_detect_item": "结合", "flow_tumor_line": "Raji"})
        self._stamp(source["id"], datetime(2026, 12, 1, 10, 0, 0))
        kept_row = self.db.get(DiscoverySynthesisOrder, kept["id"])
        self.assertIsNone(kept_row.flow_detect_item)
        self.assertIsNone(kept_row.flow_tumor_line)
        copied = service.save(self.db, {"target_name": "别的靶点"})
        self.assertEqual(copied["flow_detect_item"], "结合")
        self.assertEqual(copied["flow_tumor_line"], "Raji")
        self._stamp(copied["id"], datetime(2026, 12, 1, 11, 0, 0))
        service.save(self.db, {"id": source["id"], "flow_detect_item": "新项目"})
        self._stamp(source["id"], datetime(2026, 12, 1, 12, 0, 0))
        later = service.save(self.db, {"target_name": "再来", "flow_detect_item": "手填"})
        self.assertEqual(later["flow_detect_item"], "手填")
        self.assertEqual(later["flow_tumor_line"], "Raji")
        self._stamp(later["id"], datetime(2026, 12, 1, 12, 30, 0))
        service.save(self.db, {"id": source["id"], "flow_tumor_line": ""})
        self._stamp(source["id"], datetime(2026, 12, 1, 14, 0, 0))
        after_clear = service.save(self.db, {"target_name": "清空后"})
        self.assertEqual(after_clear["flow_detect_item"], "新项目")
        self.assertEqual(after_clear["flow_tumor_line"], "Raji")
        self.db.refresh(kept_row)
        self.assertIsNone(kept_row.flow_detect_item)
        self.assertIsNone(kept_row.flow_tumor_line)

    def _stamp(self, row_id, when):
        row = self.db.get(DiscoverySynthesisOrder, row_id)
        row.updated_at = when
        self.db.commit()

    def test_has_cell_and_plan_date_save_and_filter(self):
        saved = self._plant("细胞", "未检测", "2026-06-01")
        saved = service.save(
            self.db,
            {"id": saved["id"], "flow_has_cell": True, "flow_plan_date": "2026-06-15"},
        )
        self.assertTrue(saved["flow_has_cell"])
        self.assertEqual(saved["flow_plan_date"], "2026-06-15")
        self._plant("无细胞", "未检测", "2026-06-02")
        listed = service.get_list(
            self.db,
            {"limit": 50, "flow_pending": True, "field_filters": [{"field": "flow_has_cell", "values": ["有"]}]},
        )
        self.assertEqual([item["target_name"] for item in listed["items"]], ["细胞"])
        empty = service.get_list(
            self.db,
            {"limit": 50, "flow_pending": True, "field_filters": [{"field": "flow_has_cell", "values": ["无"]}]},
        )
        self.assertEqual([item["target_name"] for item in empty["items"]], ["无细胞"])
        output, _filename = service.export_list_workbook(self.db, {"flow_pending": True})
        sheet = load_workbook(output).active
        headers = [cell.value for cell in next(sheet.iter_rows(max_row=1))]
        body = list(sheet.iter_rows(min_row=2, values_only=True))
        name_at = headers.index("靶点名称")
        cell_at = headers.index("是否有细胞")
        plan_at = headers.index("计划检测日期")
        row = next(item for item in body if item[name_at] == "细胞")
        self.assertEqual(row[cell_at], "有")
        self.assertEqual(str(row[plan_at])[:10], "2026-06-15")
        self.assertEqual(saved["flow_status"], "待做PPT")

    def test_plan_date_sets_page_status_without_touching_the_main_status(self):
        saved = self._plant("排期", "未检测", "2026-06-01")
        main = saved["status"]
        filled = service.save(self.db, {"id": saved["id"], "flow_plan_date": "2026-06-20"})
        self.assertEqual(filled["flow_status"], "待做PPT")
        self.assertFalse(filled["flow_recheck"])
        self.assertEqual(filled["status"], main)
        row = self.db.get(DiscoverySynthesisOrder, saved["id"])
        one_sync.sync_derived_statuses(row, changed_fields={"flow_date"})
        self.assertEqual(row.flow_status, "待做PPT")
        cleared = service.save(self.db, {"id": saved["id"], "flow_plan_date": ""})
        self.assertEqual(cleared["flow_status"], "未检测")
        self.assertEqual(cleared["status"], main)
        self.assertFalse(str(cleared["flow_plan_date"] or "").strip())
        held = service.save(self.db, {"id": saved["id"], "flow_status": "检测中"})
        self.assertEqual(held["flow_status"], "检测中")
        self.assertEqual(held["status"], main)
        chosen = service.save(
            self.db,
            {"id": saved["id"], "flow_plan_date": "2026-08-01", "flow_status": "需重检"},
        )
        self.assertEqual(chosen["flow_status"], "需重检")
        self.assertEqual(chosen["flow_plan_date"], "2026-08-01")
        self.assertEqual(chosen["status"], main)

    def test_recheck_preserves_original_plan_date(self):
        saved = self._plant("重检日期", "未检测")
        main = saved["status"]
        service.save(
            self.db,
            {
                "id": saved["id"],
                "flow_detect_item": "结合",
                "flow_tumor_line": "Raji",
                "flow_plan_date": "2026-07-01",
            },
        )
        on = service.save(self.db, {"id": saved["id"], "flow_recheck": True})
        self.assertEqual(on["flow_status"], "未检测（重检）")
        self.assertTrue(on["flow_recheck"])
        self.assertEqual(on["flow_plan_date"], "2026-07-01")
        self.assertEqual(on["flow_detect_item"], "结合")
        row_id = saved["id"]
        first = service.save(self.db, {"id": row_id, "flow_plan_date": "2099-02-01"})
        self.assertEqual(first["flow_plan_date"], "2026-07-01")
        self.assertEqual(first["flow_plan_date_next"], "2099-02-01")
        service.save(self.db, {"id": row_id, "flow_recheck": True, "flow_plan_date": ""})
        service.save(self.db, {"id": row_id, "flow_plan_date_next": "2099-03-01"})
        service.get_list(self.db, {"limit": 50})
        self.db.expire_all()
        current = self.db.get(DiscoverySynthesisOrder, row_id)
        self.assertEqual(current.flow_status, "检测中")
        self.assertEqual(service.flow_plan_dates(current), ["2026-07-01", "2099-02-01", "2099-03-01"])
        self.assertEqual(current.to_dict()["flow_plan_history"], ["2026-07-01", "2099-02-01"])
        self.assertEqual(on["flow_tumor_line"], "Raji")
        self.assertEqual(on["status"], main)

    def test_plan_history_survives_status_change_and_export(self):
        saved = self._plant("导出重检日期", "未检测")
        row_id = saved["id"]
        service.save(self.db, {"id": row_id, "flow_plan_date": "2026-12-18"})
        service.save(self.db, {"id": row_id, "flow_status": "需重检"})
        service.save(self.db, {"id": row_id, "flow_plan_date": "2026-12-30"})
        done = service.save(self.db, {"id": row_id, "flow_date": "2026-12-30"})
        self.assertEqual(done["flow_plan_date"], "2026-12-18")
        self.assertEqual(done["flow_plan_date_next"], "2026-12-30")
        for pending in (False, True):
            output, _ = service.export_list_workbook(self.db, {"flow_pending": pending})
            sheet = load_workbook(output).active
            values = [cell.value for row in sheet for cell in row]
            self.assertIn("2026-12-18 / 2026-12-30", values)

    def test_recheck_turns_red_state_and_keeps_the_note(self):
        saved = self._plant("重检", "未检测", "2026-04-01", note="先记着")
        on = service.save(self.db, {"id": saved["id"], "flow_recheck": True})
        self.assertEqual(on["flow_status"], "未检测（重检）")
        self.assertTrue(on["flow_recheck"])
        self.assertEqual(on["flow_recheck_note"], "先记着")
        off = service.save(self.db, {"id": saved["id"], "flow_recheck": False})
        self.assertEqual(off["flow_status"], "未检测")
        self.assertFalse(off["flow_recheck"])
        self.assertEqual(off["flow_recheck_note"], "先记着")
        moved = service.save(self.db, {"id": saved["id"], "flow_status": "需重检"})
        self.assertEqual(moved["flow_status"], "需重检")
        self.assertFalse(moved["flow_recheck"])
        self.assertEqual(moved["flow_recheck_note"], "先记着")

    def test_running_and_ppt_do_not_follow_the_flow_date(self):
        running = self._plant("进行", "检测中")
        ppt = self._plant("做表", "待做PPT")
        need = self._plant("重做", "需重检")
        running = service.save(self.db, {"id": running["id"], "flow_date": "2026-05-01"})
        ppt = service.save(self.db, {"id": ppt["id"], "flow_date": "2026-05-02"})
        need = service.save(self.db, {"id": need["id"], "flow_date": "2026-05-03"})
        self.assertEqual(running["flow_status"], "已完成")
        self.assertEqual(ppt["flow_status"], "已完成")
        self.assertEqual(need["flow_status"], "已完成")
        self.assertEqual(need["flow_date"], "2026-05-03")
        self.assertNotEqual(need["status"], "已完成")
        row = self.db.get(DiscoverySynthesisOrder, running["id"])
        one_sync.sync_derived_statuses(row, changed_fields={"flow_date"})
        self.assertEqual(row.flow_status, "已完成")
        secreted = self._plant("分泌", "待做PPT")
        secreted_row = self.db.get(DiscoverySynthesisOrder, secreted["id"])
        secreted_row.target_type = "分泌型"
        secreted_row.flow_date = "2026-05-04"
        one_sync.sync_derived_statuses(secreted_row, changed_fields={"flow_date", "target_type"})
        self.assertEqual(secreted_row.flow_status, "待做PPT")

    def test_vhh_can_use_the_new_flow_statuses(self):
        saved = service.save(
            self.db,
            {
                "order_kind": "改造",
                "supply_mode": "内部转染",
                "target_name": "VHH流式",
                "eng_type": "VHH序列改造",
                "eng_method": "AI",
                "eng_parent_seq": "VHH1",
                "eng_requirement": "缩短",
            },
            created_by="测试员",
        )
        main = saved["status"]
        saved = service.save(self.db, {"id": saved["id"], "flow_status": "待检测"})
        self.assertEqual(saved["flow_status"], "待检测")
        self.assertEqual(saved["status"], main)
        saved = service.save(self.db, {"id": saved["id"], "flow_status": "待做PPT"})
        self.assertEqual(saved["flow_status"], "待做PPT")
        self.assertIsNone(saved["affinity_status"])
        with self.assertRaises(ValueError) as blocked:
            service.save(self.db, {"id": saved["id"], "flow_status": "流式已完成"})
        self.assertIn("流式待检测", str(blocked.exception))
        with self.assertRaises(ValueError) as affinity:
            service.save(self.db, {"id": saved["id"], "affinity_status": "亲和力已完成"})
        self.assertIn("亲和力不适用", str(affinity.exception))

    def test_ppt_upload_completes_and_excel_does_not(self):
        waiting = self._plant("PPT", "检测中", note="留下")
        excel = self._plant("表格", "待做PPT")
        queued = self.db.get(DiscoverySynthesisOrder, waiting["id"])
        queued.sort_order = 4
        queued.affinity_status = "亲和力已完成"
        self.db.commit()
        self.assertNotEqual(waiting["status"], "已完成")
        locks = []

        def record_lock(state):
            stmt = state.statement
            if state.is_select and getattr(stmt, "_for_update_arg", None) is not None:
                locks.append("queue" if stmt.whereclause is None else "row")

        event.listen(self.db, "do_orm_execute", record_lock)
        self.addCleanup(event.remove, self.db, "do_orm_execute", record_lock)
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch.object(get_settings(), "repository_root", temp_dir), patch(
                "modules.discovery.synthesis_progress.affinity_files.decrypt_upload_file_if_available",
                return_value=False,
            ), patch(
                "modules.discovery.synthesis_progress.affinity_files.office_still_encrypted",
                return_value=False,
            ):
                affinity_files.add_archive(
                    self.db,
                    excel["id"],
                    "judge.xlsx",
                    _result_xlsx("人结合", ["√"]),
                    channel="flow_excel",
                )
                self.assertEqual(locks, ["row"])
                locks.clear()
                kept = affinity_files.add_archive(self.db, waiting["id"], "deck.pptx", b"PPT", channel="flow_ppt")
                self.assertEqual(locks, ["queue", "row"])
        self.assertEqual([item["file_kind"] for item in kept], ["flow_ppt"])
        ppt = self.db.get(DiscoverySynthesisOrder, waiting["id"])
        self.assertEqual(ppt.flow_status, "已完成")
        self.assertEqual(ppt.status, "已完成")
        self.assertIsNone(ppt.sort_order)
        self.assertFalse(ppt.flow_recheck)
        self.assertEqual(ppt.flow_recheck_note, "留下")
        one_sync.sync_derived_statuses(ppt, changed_fields={"flow_date"})
        self.assertEqual(ppt.flow_status, "已完成")
        book = self.db.get(DiscoverySynthesisOrder, excel["id"])
        self.assertEqual(book.flow_status, "待做PPT")
        self.assertNotEqual(book.status, "已完成")
        open_affinity = self._plant("亲和力未完", "需重检")
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch.object(get_settings(), "repository_root", temp_dir), patch(
                "modules.discovery.synthesis_progress.affinity_files.decrypt_upload_file_if_available",
                return_value=False,
            ), patch(
                "modules.discovery.synthesis_progress.affinity_files.office_still_encrypted",
                return_value=False,
            ):
                affinity_files.add_archive(
                    self.db, open_affinity["id"], "again.pptx", b"PPT", channel="flow_ppt",
                )
        opened = self.db.get(DiscoverySynthesisOrder, open_affinity["id"])
        self.assertEqual(opened.flow_status, "已完成")
        self.assertNotEqual(opened.status, "已完成")
        self.assertTrue(opened.flow_date)
        legacy = self._plant("旧单", "流式待检测")
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch.object(get_settings(), "repository_root", temp_dir), patch(
                "modules.discovery.synthesis_progress.affinity_files.decrypt_upload_file_if_available",
                return_value=False,
            ), patch(
                "modules.discovery.synthesis_progress.affinity_files.office_still_encrypted",
                return_value=False,
            ):
                affinity_files.add_archive(
                    self.db,
                    legacy["id"],
                    "judge.xlsx",
                    _result_xlsx("人结合", ["√"]),
                    channel="flow_excel",
                )
        legacy_row = self.db.get(DiscoverySynthesisOrder, legacy["id"])
        self.assertEqual(legacy_row.flow_status, "流式待检测")
        service.get_list(self.db, {"flow_pending": True})
        self.db.refresh(legacy_row)
        self.assertEqual(legacy_row.flow_status, "流式待检测")

    def test_cancelled_order_cannot_recheck_or_finish_by_ppt(self):
        saved = self._plant("取消", "未检测", note="留下")
        row = self.db.get(DiscoverySynthesisOrder, saved["id"])
        row.status = "已取消"
        self.db.commit()
        with self.assertRaises(ValueError) as blocked:
            service.save(self.db, {"id": saved["id"], "flow_recheck": True})
        self.assertIn("已取消", str(blocked.exception))
        kept = self.db.get(DiscoverySynthesisOrder, saved["id"])
        self.assertEqual(kept.flow_status, "未检测")
        self.assertEqual(kept.flow_recheck_note, "留下")
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch.object(get_settings(), "repository_root", temp_dir), patch(
                "modules.discovery.synthesis_progress.affinity_files.decrypt_upload_file_if_available",
                return_value=False,
            ), patch(
                "modules.discovery.synthesis_progress.affinity_files.office_still_encrypted",
                return_value=False,
            ):
                with self.assertRaises(ValueError) as uploaded:
                    affinity_files.add_archive(self.db, saved["id"], "deck.pptx", b"PPT", channel="flow_ppt")
        self.assertIn("已取消", str(uploaded.exception))
        self.db.refresh(kept)
        self.assertEqual(kept.flow_status, "未检测")

    def test_main_list_keeps_affinity_progress(self):
        saved = self._plant("主表", "未检测", "2026-06-01")
        row = self.db.get(DiscoverySynthesisOrder, saved["id"])
        row.status = "待检测"
        row.affinity_status = "亲和力已完成"
        self.db.commit()
        main = next(item for item in service.get_list(self.db, {})["items"] if item["id"] == saved["id"])
        self.assertEqual(main["affinity_status"], "亲和力已完成")
        flow = next(
            item for item in service.get_list(self.db, {"flow_pending": True})["items"] if item["id"] == saved["id"]
        )
        self.assertEqual(flow["affinity_status"], "亲和力已完成")
        _output, filename = service.export_list_workbook(self.db, {"flow_pending": True})
        self.assertIn("流式待检测", filename)


class SynthesisFlowSunPlanTests(DbTestCase):
    """点太阳写成流式待检测并留下原计划日。新日期单独记，空着不按旧计划日改状态。写入非空流式日期仍离开成已完成。"""

    tables = TABLES

    def _sun(self, row_id, **extra):
        payload = {
            "id": row_id,
            "flow_status": "流式待检测",
            "flow_date": "",
            "flow_redetect": True,
        }
        payload.update(extra)
        return service.save(self.db, payload)

    def test_sun_keeps_plan_date_until_a_new_date(self):
        saved = service.save(self.db, {
            "target_name": "乌云",
            "arrival_date": "2026-05-01",
            "flow_date": "2026-06-01",
            "flow_plan_date": "2026-06-02",
        })
        marked = self._sun(saved["id"], flow_plan_date="")
        self.assertEqual(marked["flow_status"], "流式待检测")
        self.assertIsNone(marked["flow_date"])
        self.assertEqual(marked["flow_plan_date"], "2026-06-02")
        self.assertFalse(str(marked["flow_plan_date_next"] or "").strip())
        self.assertTrue(marked["flow_redetect"])
        self.assertNotEqual(marked["status"], "已完成")
        service.get_list(self.db, {"limit": 50})
        held = self.db.get(DiscoverySynthesisOrder, saved["id"])
        self.assertEqual(held.flow_status, "流式待检测")
        self.assertEqual(held.flow_plan_date, "2026-06-02")

        planned = service.save(self.db, {"id": saved["id"], "flow_plan_date_next": "2099-06-20"})
        self.assertEqual(planned["flow_status"], "检测中")
        self.assertEqual(planned["flow_plan_date"], "2026-06-02")
        self.assertEqual(planned["flow_plan_date_next"], "2099-06-20")
        self.assertNotEqual(planned["status"], "已完成")
        late = service.save(self.db, {"id": saved["id"], "flow_plan_date_next": "2020-01-02"})
        self.assertEqual(late["flow_status"], "待做PPT")
        self.assertEqual(late["flow_plan_date"], "2026-06-02")
        self.assertEqual(late["flow_plan_date_next"], "2020-01-02")
        today = service.save(self.db, {"id": saved["id"], "flow_plan_date_next": date.today().isoformat()})
        self.assertEqual(today["flow_status"], "检测中")
        self.assertEqual(today["flow_plan_date"], "2026-06-02")
        cleared = service.save(self.db, {"id": saved["id"], "flow_plan_date_next": ""})
        self.assertEqual(cleared["flow_status"], "流式待检测")
        self.assertEqual(cleared["flow_plan_date"], "2026-06-02")
        self.assertFalse(str(cleared["flow_plan_date_next"] or "").strip())

        typed = service.save(self.db, {"id": saved["id"], "flow_plan_date": "2099-08-01"})
        self.assertEqual(typed["flow_plan_date"], "2026-06-02")
        self.assertEqual(typed["flow_plan_date_next"], "2099-08-01")
        self.assertEqual(typed["flow_status"], "检测中")

        again = service.save(self.db, {"id": saved["id"], "flow_date": "2026-08-01"})
        self.assertEqual(again["flow_status"], "已完成")
        self.assertEqual(again["flow_date"], "2026-08-01")
        self.assertEqual(again["flow_plan_date"], "2026-06-02")
        self.assertIsNone(again["flow_redetect"])
        self.assertNotEqual(again["status"], "已完成")
        with self.assertRaises(ValueError) as blocked:
            service.save(self.db, {"id": saved["id"], "flow_plan_date": "2099-07-01"})
        self.assertIn("计划检测日期不能修改", str(blocked.exception))
        left = service.save(self.db, {"id": saved["id"], "flow_status": "检测中"})
        self.assertEqual(left["flow_status"], "检测中")

    def test_clearing_flow_date_keeps_need_recheck_without_arrival(self):
        saved = service.save(self.db, {
            "target_name": "空日期仍重检",
            "supply_mode": "合成到货",
        })
        marked = service.save(self.db, {
            "id": saved["id"],
            "flow_status": "需重检",
            "flow_date": "2026-06-01",
        })
        self.assertEqual(marked["flow_status"], "需重检")
        cleared = service.save(self.db, {"id": saved["id"], "flow_date": ""})
        self.assertEqual(cleared["flow_status"], "需重检")
        self.assertIsNone(cleared["flow_date"])

    def test_completed_order_sun_becomes_assaying(self):
        saved = service.save(self.db, {
            "target_name": "完成重检",
            "arrival_date": "2026-05-01",
            "flow_date": "2026-06-01",
            "flow_plan_date": "2026-06-02",
            "affinity_date": "2026-06-03",
        })
        row = self.db.get(DiscoverySynthesisOrder, saved["id"])
        row.status = "已完成"
        row.affinity_status = "亲和力已完成"
        row.flow_status = "已完成"
        self.db.commit()
        marked = self._sun(saved["id"], flow_plan_date="")
        self.assertEqual(marked["status"], "已完成")
        self.assertEqual(marked["flow_status"], "流式待检测")
        self.assertIsNone(marked["flow_date"])
        self.assertEqual(marked["flow_plan_date"], "2026-06-02")
        self.assertTrue(marked["flow_redetect"])
        self.assertEqual(marked["affinity_status"], "亲和力已完成")
        planned = service.save(self.db, {"id": saved["id"], "flow_plan_date_next": "2099-06-20"})
        self.assertEqual(planned["status"], "已完成")
        self.assertEqual(planned["flow_status"], "检测中")
        self.assertEqual(planned["affinity_status"], "亲和力已完成")
        self.assertEqual(planned["flow_plan_date"], "2026-06-02")
        self.assertEqual(planned["flow_plan_date_next"], "2099-06-20")
        finished = service.save(self.db, {"id": saved["id"], "flow_date": "2026-08-01"})
        self.assertEqual(finished["flow_status"], "已完成")
        self.assertEqual(finished["status"], "已完成")
        self.assertEqual(finished["affinity_status"], "亲和力已完成")
        self.assertEqual(finished["flow_plan_date"], "2026-06-02")
        self.assertIsNone(finished["flow_redetect"])
        with self.assertRaises(ValueError) as blocked:
            service.save(self.db, {"id": saved["id"], "flow_plan_date": "2099-07-01"})
        self.assertIn("计划检测日期不能修改", str(blocked.exception))

    def test_completed_non_secretory_without_flow_date_locks_plan_date(self):
        saved = service.save(self.db, {
            "target_name": "完成无日期",
            "arrival_date": "2026-05-01",
            "target_type": "I型跨膜",
        })
        row = self.db.get(DiscoverySynthesisOrder, saved["id"])
        row.status = "已完成"
        row.target_type = "I型跨膜"
        row.flow_date = None
        row.flow_plan_date = None
        row.flow_status = "未检测"
        self.db.commit()
        with self.assertRaises(ValueError) as blocked:
            service.save(self.db, {"id": saved["id"], "flow_plan_date": "2099-06-20"})
        self.assertIn("计划检测日期不能修改", str(blocked.exception))
        kept = self.db.get(DiscoverySynthesisOrder, saved["id"])
        self.assertEqual(kept.status, "已完成")
        self.assertFalse(str(kept.flow_plan_date or "").strip())

        secreted = service.save(self.db, {
            "target_name": "分泌完成",
            "arrival_date": "2026-05-01",
            "target_type": "分泌型",
        })
        secreted_row = self.db.get(DiscoverySynthesisOrder, secreted["id"])
        secreted_row.status = "已完成"
        secreted_row.target_type = "分泌型"
        secreted_row.flow_date = None
        secreted_row.flow_plan_date = None
        self.db.commit()
        with self.assertRaises(ValueError) as secreted_blocked:
            service.save(self.db, {"id": secreted["id"], "flow_plan_date": "2099-06-21"})
        self.assertIn("计划检测日期不能修改", str(secreted_blocked.exception))
        secreted_kept = self.db.get(DiscoverySynthesisOrder, secreted["id"])
        self.assertEqual(secreted_kept.status, "已完成")
        self.assertFalse(str(secreted_kept.flow_plan_date or "").strip())

        ppt = service.save(self.db, {
            "target_name": "完成仍做表",
            "arrival_date": "2026-05-01",
            "target_type": "I型跨膜",
        })
        ppt_row = self.db.get(DiscoverySynthesisOrder, ppt["id"])
        ppt_row.status = "已完成"
        ppt_row.target_type = "I型跨膜"
        ppt_row.flow_status = "待做PPT"
        ppt_row.flow_date = None
        ppt_row.flow_plan_date = "2020-01-02"
        self.db.commit()
        opened = service.save(self.db, {"id": ppt["id"], "flow_plan_date": "2020-06-01"})
        self.assertEqual(opened["flow_plan_date"], "2020-06-01")
        self.assertEqual(opened["status"], "已完成")
        self.assertEqual(opened["flow_status"], "待做PPT")

        marked = self._sun(saved["id"])
        self.assertEqual(marked["status"], "已完成")
        self.assertEqual(marked["flow_status"], "流式待检测")
        self.assertTrue(marked["flow_redetect"])
        self.assertFalse(str(marked["flow_plan_date"] or "").strip())
        planned = service.save(self.db, {"id": saved["id"], "flow_plan_date_next": "2099-08-01"})
        self.assertFalse(str(planned["flow_plan_date"] or "").strip())
        self.assertEqual(planned["flow_plan_date_next"], "2099-08-01")
        self.assertEqual(planned["flow_status"], "检测中")
        self.assertEqual(planned["status"], "已完成")

    def test_plan_date_page_rule_and_passed_day(self):
        saved = service.save(self.db, {"target_name": "排期", "arrival_date": "2026-05-01"})
        page = service.save(self.db, {"id": saved["id"], "flow_plan_date": "2099-06-20"})
        self.assertEqual(page["flow_status"], "检测中")
        chosen = service.save(self.db, {
            "id": saved["id"],
            "flow_plan_date": "2099-06-21",
            "flow_status": "检测中",
        })
        self.assertEqual(chosen["flow_status"], "检测中")
        self.assertEqual(chosen["flow_plan_date"], "2099-06-21")
        cleared = service.save(self.db, {"id": saved["id"], "flow_plan_date": ""})
        self.assertEqual(cleared["flow_status"], "未检测")

        row = self.db.get(DiscoverySynthesisOrder, saved["id"])
        row.flow_status = "检测中"
        row.flow_plan_date = "2020-01-02"
        row.status = "待检测"
        held = service.save(self.db, {"target_name": "还在测", "arrival_date": "2026-05-01"})
        held_row = self.db.get(DiscoverySynthesisOrder, held["id"])
        held_row.flow_status = "检测中"
        held_row.flow_plan_date = date.today().isoformat()
        held_row.status = "待检测"
        waiting = service.save(self.db, {"target_name": "待测", "arrival_date": "2026-05-01"})
        waiting_row = self.db.get(DiscoverySynthesisOrder, waiting["id"])
        waiting_row.flow_status = "待检测"
        waiting_row.flow_plan_date = "2020-01-03"
        waiting_row.status = "待检测"
        cancelled = service.save(self.db, {"target_name": "取消", "arrival_date": "2026-05-01"})
        cancelled_row = self.db.get(DiscoverySynthesisOrder, cancelled["id"])
        cancelled_row.status = "已取消"
        cancelled_row.flow_status = "检测中"
        cancelled_row.flow_plan_date = "2020-01-04"
        self.db.commit()
        self.db.expire_all()

        listed = {item["id"]: item for item in service.get_list(self.db, {"limit": 50, "status": "已取消"})["items"]}
        self.assertEqual(self.db.get(DiscoverySynthesisOrder, saved["id"]).flow_status, "待做PPT")
        self.assertEqual(self.db.get(DiscoverySynthesisOrder, held["id"]).flow_status, "检测中")
        self.assertEqual(self.db.get(DiscoverySynthesisOrder, waiting["id"]).flow_status, "待检测")
        self.assertEqual(self.db.get(DiscoverySynthesisOrder, cancelled["id"]).flow_status, "检测中")
        self.assertEqual(listed[cancelled["id"]]["flow_status"], "检测中")
        dated = service.save(self.db, {"target_name": "有流式日期", "arrival_date": "2026-05-01"})
        dated_row = self.db.get(DiscoverySynthesisOrder, dated["id"])
        dated_row.flow_status = "检测中"
        dated_row.flow_plan_date = "2020-01-05"
        dated_row.flow_date = "2026-01-01"
        dated_row.status = "待检测"
        self.db.commit()
        service.get_list(self.db, {"limit": 50})
        self.assertEqual(self.db.get(DiscoverySynthesisOrder, dated["id"]).flow_status, "检测中")

        again = self.db.get(DiscoverySynthesisOrder, saved["id"])
        again.flow_status = "检测中"
        again.flow_plan_date = "2020-01-02"
        again.flow_date = None
        self.db.commit()
        service.get_column_values(self.db, {"field": "target_name"})
        self.assertEqual(self.db.get(DiscoverySynthesisOrder, saved["id"]).flow_status, "待做PPT")

        again = self.db.get(DiscoverySynthesisOrder, saved["id"])
        again.flow_status = "检测中"
        again.flow_plan_date = "2020-01-02"
        again.flow_date = None
        self.db.commit()
        service.export_list_workbook(self.db, {})
        self.assertEqual(self.db.get(DiscoverySynthesisOrder, saved["id"]).flow_status, "待做PPT")

        finished = service.save(self.db, {"target_name": "已完成单", "arrival_date": "2026-05-01"})
        finished_row = self.db.get(DiscoverySynthesisOrder, finished["id"])
        finished_row.status = "已完成"
        finished_row.flow_status = "未检测"
        finished_row.target_type = "I型跨膜"
        self.db.commit()
        with self.assertRaises(ValueError) as blocked:
            service.save(self.db, {"id": finished["id"], "flow_plan_date": "2099-01-01"})
        self.assertIn("计划检测日期不能修改", str(blocked.exception))
        kept = self.db.get(DiscoverySynthesisOrder, finished["id"])
        self.assertEqual(kept.status, "已完成")
        self.assertEqual(kept.flow_status, "未检测")
        self.assertFalse(str(kept.flow_plan_date or "").strip())

    def test_open_list_ages_next_date_and_recheck_keeps_it(self):
        saved = service.save(self.db, {
            "target_name": "新日期过期",
            "arrival_date": "2026-05-01",
            "flow_date": "2026-06-01",
            "flow_plan_date": "2020-01-02",
        })
        marked = self._sun(saved["id"])
        self.assertEqual(marked["flow_plan_date"], "2020-01-02")
        self.assertEqual(marked["flow_status"], "流式待检测")
        future = service.save(self.db, {"id": saved["id"], "flow_plan_date_next": "2099-03-01"})
        self.assertEqual(future["flow_status"], "检测中")
        service.get_list(self.db, {"limit": 50})
        stayed = self.db.get(DiscoverySynthesisOrder, saved["id"])
        self.assertEqual(stayed.flow_status, "检测中")
        self.assertEqual(stayed.flow_plan_date, "2020-01-02")

        stayed.flow_plan_date_next = "2020-02-02"
        stayed.flow_status = "检测中"
        self.db.commit()
        service.get_column_values(self.db, {"field": "target_name"})
        aged = self.db.get(DiscoverySynthesisOrder, saved["id"])
        self.assertEqual(aged.flow_status, "待做PPT")
        self.assertEqual(aged.flow_plan_date, "2020-01-02")

        rechecked = service.save(self.db, {"id": saved["id"], "flow_recheck": True})
        self.assertEqual(rechecked["flow_status"], "未检测（重检）")
        self.assertEqual(rechecked["flow_plan_date"], "2020-01-02")
        self.assertIn("2020-02-02", rechecked["flow_plan_history"])

    def test_sun_keeps_main_status_and_does_not_restore_flow_date(self):
        vhh = service.save(self.db, {
            "target_name": "VHH乌云",
            "arrival_date": "2026-05-01",
            "flow_date": "2026-06-01",
            "flow_plan_date": "2026-06-02",
        })
        vhh_row = self.db.get(DiscoverySynthesisOrder, vhh["id"])
        vhh_row.eng_type = "VHH序列改造"
        vhh_row.status = "合成中"
        self.db.commit()
        marked = self._sun(vhh["id"])
        self.assertEqual(marked["status"], "合成中")
        self.assertEqual(marked["flow_status"], "流式待检测")
        self.assertIsNone(marked["flow_date"])
        self.assertEqual(marked["flow_plan_date"], "2026-06-02")

        secreted = service.save(self.db, {
            "target_name": "分泌乌云",
            "arrival_date": "2026-05-01",
            "target_type": "分泌型",
            "flow_plan_date": "2026-06-04",
        })
        secreted_row = self.db.get(DiscoverySynthesisOrder, secreted["id"])
        secreted_row.target_type = "分泌型"
        secreted_row.flow_date = "2026-06-03"
        secreted_row.flow_status = "已完成"
        self.db.commit()
        opened = self._sun(secreted["id"])
        self.assertEqual(opened["flow_status"], "流式待检测")
        self.assertIsNone(opened["flow_date"])
        self.assertEqual(opened["flow_plan_date"], "2026-06-04")
        self.assertEqual(opened["target_type"], "分泌型")

        filed = service.save(self.db, {
            "target_name": "有结果文件",
            "arrival_date": "2026-05-01",
            "flow_date": "2026-06-01",
            "flow_plan_date": "2026-06-02",
        })
        self.db.add(DiscoverySynthesisFile(
            order_id=filed["id"],
            file_kind="flow_excel",
            original_name="flow.xlsx",
            storage_path="repository/uploads/flow.xlsx",
            byte_size=1,
            created_at=datetime(2026, 6, 1, 8, 0, 0),
        ))
        self.db.commit()
        cleared = self._sun(filed["id"])
        self.assertIsNone(cleared["flow_date"])
        planned = service.save(self.db, {"id": filed["id"], "flow_plan_date_next": "2099-04-01"})
        self.assertEqual(planned["flow_status"], "检测中")
        self.assertIsNone(planned["flow_date"])
        service.get_list(self.db, {"limit": 50})
        listed = self.db.get(DiscoverySynthesisOrder, filed["id"])
        self.assertIsNone(listed.flow_date)
        self.assertEqual(listed.flow_status, "检测中")
        self.assertTrue(listed.flow_redetect)
        service.export_list_workbook(self.db, {})
        exported = self.db.get(DiscoverySynthesisOrder, filed["id"])
        self.assertIsNone(exported.flow_date)
        self.assertEqual(exported.flow_plan_date, "2026-06-02")
        rechecked = service.save(self.db, {"id": filed["id"], "flow_recheck": True})
        self.assertEqual(rechecked["flow_status"], "未检测（重检）")
        self.assertIsNone(rechecked["flow_date"])
        self.assertEqual(rechecked["flow_plan_date"], "2026-06-02")
        service.get_list(self.db, {"limit": 50})
        after = self.db.get(DiscoverySynthesisOrder, filed["id"])
        self.assertIsNone(after.flow_date)
        self.assertEqual(after.flow_status, "未检测（重检）")
        self.assertTrue(after.flow_redetect)


class StrategyUrlFieldTests(DbTestCase):
    """改造单策略地址：去空白原文保存，空存 NULL，超长和脚本协议拒绝且不改原值。非改造单不写入。"""

    tables = TABLES

    def test_engineering_order_keeps_text_and_rejects_bad_values(self):
        plain = service.save(self.db, {"target_name": "常规", "order_kind": "常规合成", "strategy_url": "https://skip.example"})
        self.assertIsNone(plain["strategy_url"])

        saved = service.save(self.db, {
            "target_name": "改造",
            "order_kind": "改造",
            "strategy_url": "  pan.example.com/share/abc  ",
        })
        self.assertEqual(saved["strategy_url"], "pan.example.com/share/abc")
        ftp = service.save(self.db, {"id": saved["id"], "strategy_url": "ftp://files/plan"})
        self.assertEqual(ftp["strategy_url"], "ftp://files/plan")
        for blocked in ("javascript:alert(1)", "  data:text/html,hi", "\tvbscript:msg"):
            with self.assertRaises(ValueError):
                service.save(self.db, {"id": saved["id"], "strategy_url": blocked})
            self.assertEqual(self.db.get(DiscoverySynthesisOrder, saved["id"]).strategy_url, "ftp://files/plan")
        with self.assertRaises(ValueError):
            service.save(self.db, {"id": saved["id"], "strategy_url": "a" * 1001})
        self.assertEqual(self.db.get(DiscoverySynthesisOrder, saved["id"]).strategy_url, "ftp://files/plan")
        cleared = service.save(self.db, {"id": saved["id"], "strategy_url": "  "})
        self.assertIsNone(cleared["strategy_url"])
        switched = service.save(self.db, {"id": saved["id"], "order_kind": "常规合成", "strategy_url": "https://hidden.example"})
        self.assertIsNone(switched["strategy_url"])

    def test_pm_can_write_and_affinity_cannot(self):
        owned = service.save(self.db, {"target_name": "CD9", "pm": "张赞", "order_kind": "改造"})
        edited = service.save(
            self.db,
            {"id": owned["id"], "strategy_url": " https://plan.example/a "},
            created_by="张赞",
            scopes=frozenset({"pm"}),
        )
        self.assertEqual(edited["strategy_url"], "https://plan.example/a")
        with self.assertRaises(ForbiddenError):
            service.save(self.db, {"id": owned["id"], "strategy_url": "https://no.example"}, scopes=frozenset({"affinity"}))
        self.assertEqual(self.db.get(DiscoverySynthesisOrder, owned["id"]).strategy_url, "https://plan.example/a")


class EffectCellTbTests(unittest.TestCase):
    def test_listed_phrases_hit_and_plain_cells_do_not(self):
        hits = [
            "T细胞",
            "T cell",
            "T-cell",
            "T-Cell",
            "T淋巴细胞",
            "Treg",
            "treg",
            "B细胞",
            "B cell",
            "B-cell",
            "B淋巴细胞",
            "T细胞，NK细胞",
            "B细胞；",
            " T 细胞 ",
            "t CELL",
            "T细胞，NK细胞，树突细胞，巨噬细胞等免疫细胞；",
        ]
        for text in hits:
            self.assertTrue(service.effect_cell_hits_tb(text), text)
        misses = [
            "",
            "  ",
            None,
            "NK",
            "NK细胞",
            "NK细胞；",
            "肿瘤细胞",
            "肿瘤细胞；",
            "免疫细胞",
            "NA",
            "na",
            "无",
            "淋巴细胞",
            "APC cell",
            "肥大细胞",
        ]
        for text in misses:
            self.assertFalse(service.effect_cell_hits_tb(text), text)


class TargetTbCellMarkTests(DbTestCase):
    tables = TABLES

    def test_list_marks_tb_effect_and_does_not_write_color(self):
        library = [
            (1, "tb1", "CD19", "T细胞"),
            (2, "NK1", "NCR1", "NK"),
            (3, "TU1", "MSLN", "肿瘤细胞"),
            (4, "EM1", "GAPDH", None),
            (5, "NA1", "NAX", "NA"),
            (6, "WU1", "WUNAME", "无"),
            (7, "IM1", "IMMUNE", "免疫细胞"),
            (8, "MX1", "MIXED", "T细胞，NK细胞"),
            (9, "SC1", "SEMI", "B细胞；"),
            (10, "NM1", "Cd22", "B细胞"),
            (11, "NM2", "CD22", "NK"),
            (12, "AB1", "BOTH", "T细胞"),
            (13, "NK2", "NKONLY", "NK细胞"),
            (14, "HR1", "  Her2 ", "B细胞"),
        ]
        for external_id, snum, name, effect_cell in library:
            self.db.add(Target(external_id=external_id, snum=snum, name=name, effect_cell=effect_cell))
        self.db.commit()

        def add(**payload):
            return service.save(self.db, payload, created_by="测试员")

        marked = {
            "code-case": add(target_name="CD19", target_codes=["tb1"]),
            "hand-red": add(target_name="CD19", target_codes=["TB1"], target_color="red"),
            "nk": add(target_name="NCR1", target_codes=["NK1"]),
            "tumor": add(target_name="MSLN", target_codes=["TU1"]),
            "empty": add(target_name="GAPDH", target_codes=["EM1"]),
            "na": add(target_name="NAX", target_codes=["NA1"]),
            "none": add(target_name="WUNAME", target_codes=["WU1"]),
            "immune": add(target_name="IMMUNE", target_codes=["IM1"]),
            "mixed": add(target_name="MIXED", target_codes=["MX1"]),
            "semi": add(target_name="SEMI", target_codes=["SC1"]),
            "name-only": add(target_name="  her2 "),
            "same-name": add(target_name="cd22"),
            "one-of-many": add(target_name="BOTH", target_codes=["NK2", "ab1"]),
            "codes-miss-name-hit": add(target_name="CD19", target_codes=["NO-SUCH"]),
            "unknown-name": add(target_name="没有这个靶点"),
            "blank": add(target_name="  "),
        }
        self.assertTrue(marked["code-case"]["target_tb_cell"])
        self.assertIsNone(marked["code-case"]["target_color"])
        self.assertTrue(marked["hand-red"]["target_tb_cell"])
        self.assertEqual(marked["hand-red"]["target_color"], "red")

        items = service.get_list(self.db, {"limit": 50})["items"]
        by_id = {item["id"]: item for item in items}
        expect_hit = {
            "code-case",
            "hand-red",
            "mixed",
            "semi",
            "name-only",
            "same-name",
            "one-of-many",
        }
        expect_miss = {
            "nk",
            "tumor",
            "empty",
            "na",
            "none",
            "immune",
            "codes-miss-name-hit",
            "unknown-name",
            "blank",
        }
        for key in expect_hit:
            row = by_id[marked[key]["id"]]
            self.assertTrue(row["target_tb_cell"], key)
        for key in expect_miss:
            row = by_id[marked[key]["id"]]
            self.assertFalse(row["target_tb_cell"], key)
        red = self.db.get(DiscoverySynthesisOrder, marked["hand-red"]["id"])
        self.assertEqual(red.target_color, "red")
        plain = self.db.get(DiscoverySynthesisOrder, marked["code-case"]["id"])
        self.assertIsNone(plain.target_color)


class SynthesisRemarkFieldTests(DbTestCase):
    """合成备注：页面码可只写这一格并保留换行；同时改检测备注拒绝；超长拒绝；旧 remark 不变。"""

    tables = (*TABLES, SysFeatureFlag)

    def _make_client(self, permissions: set[str], *, is_superuser: bool = False):
        from fastapi.testclient import TestClient

        def _override_db():
            yield self.db

        def _override_user():
            return SimpleNamespace(id=2, username="tester", display_name="测试员", is_superuser=is_superuser)

        def _override_ctx():
            return UserContext(
                id=2,
                username="tester",
                display_name="测试员",
                roles=[],
                permissions=permissions,
                is_superuser=is_superuser,
            )

        app = create_app()
        app.dependency_overrides[get_db] = _override_db
        app.dependency_overrides[get_current_user] = _override_user
        app.dependency_overrides[get_user_context] = _override_ctx
        return TestClient(app)

    def test_page_scope_saves_only_synthesis_remark_and_keeps_breaks(self):
        row = service.save(self.db, {"target_name": "IL13", "remark": "检测还在", "batch_label": "IL13_RLCW_[6-13]"})
        self.assertIsNone(row["synthesis_remark"])
        saved = service.save(
            self.db,
            {"id": row["id"], "synthesis_remark": "第一行\n第二行"},
            scopes=frozenset(),
        )
        self.assertEqual(saved["synthesis_remark"], "第一行\n第二行")
        self.assertEqual(saved["remark"], "检测还在")
        self.assertEqual(saved["batch_label"], "IL13_RLCW_[6-13]")
        stored = self.db.get(DiscoverySynthesisOrder, row["id"])
        self.assertEqual(stored.synthesis_remark, "第一行\n第二行")
        self.assertEqual(stored.remark, "检测还在")

        with self.assertRaises(ForbiddenError):
            service.save(
                self.db,
                {"id": row["id"], "synthesis_remark": "旁注", "remark": "不许改"},
                scopes=frozenset(),
            )
        kept = self.db.get(DiscoverySynthesisOrder, row["id"])
        self.assertEqual(kept.synthesis_remark, "第一行\n第二行")
        self.assertEqual(kept.remark, "检测还在")

        with self.assertRaises(ValueError):
            service.save(
                self.db,
                {"id": row["id"], "synthesis_remark": "x" * 1001},
                scopes=frozenset(),
            )
        self.assertEqual(self.db.get(DiscoverySynthesisOrder, row["id"]).synthesis_remark, "第一行\n第二行")
        self.assertEqual(self.db.get(DiscoverySynthesisOrder, row["id"]).remark, "检测还在")

        editor = service.save(self.db, {"id": row["id"], "synthesis_remark": "编辑也能改"})
        self.assertEqual(editor["synthesis_remark"], "编辑也能改")
        self.assertEqual(editor["remark"], "检测还在")

        pm = service.save(
            self.db,
            {"id": row["id"], "synthesis_remark": "PM也能改"},
            created_by="别人",
            scopes=frozenset({"pm"}),
        )
        self.assertEqual(pm["synthesis_remark"], "PM也能改")
        with self.assertRaises(ForbiddenError):
            service.save(self.db, {"id": row["id"], "remark": "PM不能借合成备注改检测备注"}, scopes=frozenset({"pm"}))
        self.assertEqual(self.db.get(DiscoverySynthesisOrder, row["id"]).remark, "检测还在")

        viewer = self._make_client({"discovery.page.synthesis_progress"})
        ok = viewer.post(
            "/api/discovery/synthesis-progress/save",
            json={"id": row["id"], "synthesis_remark": "页面保存\n仍换行"},
        )
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(ok.json()["data"]["synthesis_remark"], "页面保存\n仍换行")
        self.assertEqual(ok.json()["data"]["remark"], "检测还在")
        denied = viewer.post(
            "/api/discovery/synthesis-progress/save",
            json={"id": row["id"], "synthesis_remark": "旁注", "remark": "页面不能改检测备注"},
        )
        self.assertEqual(denied.status_code, 403)
        self.assertEqual(self.db.get(DiscoverySynthesisOrder, row["id"]).remark, "检测还在")
        created = service.save(
            self.db,
            {
                "order_kind": "常规合成",
                "supply_mode": "合成到货",
                "mouse_strain": "RN",
                "target_name": "IL13",
                "synthesis_remark": "新建也能写\n第二行",
            },
            created_by="张赞",
            scopes=frozenset({"pm"}),
            require_fields=True,
        )
        self.assertEqual(created["synthesis_remark"], "新建也能写\n第二行")
        self.assertIsNone(created["remark"])
        self.assertNotIn("synthesis_remark", service.HEADER_COLUMNS)
        self.assertNotIn("synthesis_remark", {field for _, field in service.EXPORT_COLUMNS})

