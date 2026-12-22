from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest
from sqlalchemy import event
from sqlalchemy.orm import Session

from core.errors import ConflictError, ForbiddenError, NotFoundError
from db.session import get_db
from main import create_app
from models.immunology import SerumImmAntigen, SerumImmMouse, SerumImmProject, SerumImmStep
from models.molecular_cell import MolecularLnpOrder, MolecularLnpWeekly, MolecularMrnaStock
from models.system import SysFeatureFlag
from modules.auth.dependencies import get_current_user
from modules.auth.permissions import UserContext, get_user_context
from modules.molecular_cell.lnp import order_routes, order_service
from modules.molecular_cell.lnp.order_routes import SaveRequest
from modules.system.audit_routes import route_audit
from support import DbTestCase


def test_order_conflict_checks_locked_value_before_writing():
    data = SaveRequest(id=8, gap_note="本地修改", _expected={"gap_note": "旧值"})
    db, row = Mock(), Mock()
    row.to_dict.return_value = {"id": 8, "gap_note": "已被修改"}
    with patch.object(order_service, "load_order", return_value=row) as load:
        with pytest.raises(ConflictError):
            order_service.save(db, data.model_dump(exclude_unset=True))
    load.assert_called_once_with(db, 8, lock=True)
    db.commit.assert_not_called()


class LnpOrderBatchSaveTests(DbTestCase):
    tables = (
        SerumImmProject,
        SerumImmMouse,
        SerumImmAntigen,
        SerumImmStep,
        MolecularLnpOrder,
        MolecularLnpWeekly,
        MolecularMrnaStock,
    )

    def test_batch_save_locks_in_id_order_commits_once_and_reuses_write_logic(self):
        peer = order_service.save(self.db, {
            "project_code": "P-PEER",
            "target_name": "CD3",
            "species": "Human",
            "mrna_type": "mRNA",
            "status": "构建完成",
        })
        self.assertEqual(peer["status"], "构建完成")

        first = order_service.save(self.db, {
            "project_code": "P1",
            "target_name": "PD1",
            "species": "Mouse",
            "single_amount": "50",
            "immune_times": 2,
            "lipid": "ALC",
            "remark": "第一行\n第二行",
        })
        second = order_service.save(self.db, {
            "project_code": "P2",
            "target_name": "LAG3",
            "species": "Cyno",
            "gap_note": "原说明",
        })

        lock_sql: list[str] = []

        def _capture_sql(_conn, _cursor, statement, _parameters, _context, _executemany):
            if "molecular_lnp_order" in statement and "ORDER BY" in statement:
                lock_sql.append(statement)

        event.listen(self.engine, "before_cursor_execute", _capture_sql)
        self.addCleanup(event.remove, self.engine, "before_cursor_execute", _capture_sql)

        with (
            patch.object(order_service, "lock_rows_by_id", wraps=order_service.lock_rows_by_id) as lock_spy,
            patch.object(self.db, "commit", wraps=self.db.commit) as commit_spy,
        ):
            saved = order_service.batch_save(self.db, [
                {
                    "id": second["id"],
                    "_expected": {
                        "target_name": "LAG3",
                        "species": "Cyno",
                        "mrna_type": None,
                        "gap_note": "原说明",
                    },
                    "target_name": "CD3",
                    "species": "Human",
                    "mrna_type": "mRNA",
                    "gap_note": "新说明",
                },
                {
                    "id": first["id"],
                    "_expected": {
                        "order_kind": "常规",
                        "project_level": None,
                        "single_amount": "50",
                        "immune_times": 2,
                        "lipid": "ALC",
                        "remark": "第一行\r\n第二行",
                    },
                    "order_kind": "冲击",
                    "project_level": "加急",
                    "single_amount": "100",
                    "immune_times": 3,
                    "lipid": "ALC",
                    "remark": "更新\n备注",
                },
            ])

        lock_spy.assert_called_once()
        self.assertEqual(list(lock_spy.call_args.args[2]), [second["id"], first["id"]])
        self.assertTrue(any("ORDER BY molecular_lnp_order.id ASC" in sql for sql in lock_sql), lock_sql)
        commit_spy.assert_called_once()

        items = saved["items"]
        self.assertEqual([item["id"] for item in items], [second["id"], first["id"]])
        self.assertEqual(items[0]["status"], "有质粒")
        self.assertEqual(items[0]["gap_note"], "新说明")
        self.assertIn("type_mismatch", items[0])
        self.assertIn("lnp_prep_volume", items[0])
        self.assertEqual(items[1]["order_kind"], "冲击")
        self.assertEqual(items[1]["project_level"], "加急")
        self.assertEqual(items[1]["single_amount"], "100")
        self.assertEqual(items[1]["immune_times"], 3)
        # ALC: (100 * 2 + 136) * 3 = 1008
        self.assertEqual(items[1]["mrna_total"], "1008")
        self.assertEqual(items[1]["remark"], "更新\n备注")

        # 保留单行 save 兼容（_expected 可选，忽略只读回显 owner_name / concentration）
        row = self.db.get(MolecularLnpOrder, first["id"])
        row.owner_name = "原负责人"
        row.concentration = "10ug/100ul"
        self.db.commit()
        single = order_service.save(self.db, {
            "id": first["id"],
            "cage_position": "A-01",
            "owner_name": "忽略",
            "concentration": "99",
        })
        self.assertEqual(single["cage_position"], "A-01")
        self.assertEqual(single["owner_name"], "原负责人")
        self.assertEqual(single["concentration"], "10ug/100ul")

    def test_batch_save_groups_once_and_reuses_updated_peer_status_in_request_order(self):
        keys = ["A", "A", "B", None, "A", *[f"other-{i}" for i in range(20)]]
        rows = [
            MolecularLnpOrder(
                lnp_order_id=f"test-{i}", mrna_type="K1", target_name=key, species="K3",
                status=order_service.STATUS_BUILT if i == 4 else order_service.STATUS_NOT_STARTED,
            )
            for i, key in enumerate(keys)
        ]
        self.db.add_all(rows)
        self.db.commit()
        items = [
            {"id": rows[i].id, "gap_note": "updated", "_expected": {"gap_note": None}}
            for i in (1, 2, 0, 3)
        ]
        with (
            patch.object(order_service, "_follow_key", wraps=order_service._follow_key) as key_spy,
            patch.object(order_service, "_apply_follow_status", wraps=order_service._apply_follow_status) as apply,
        ):
            order_service.batch_save(self.db, items)
        self.assertLessEqual(key_spy.call_count, len(rows) + len(items))
        calls = apply.call_args_list
        self.assertEqual([call.args[0].id for call in calls], [rows[i].id for i in (1, 2, 0)])
        self.assertCountEqual(calls[0].args[1], [order_service.STATUS_NOT_STARTED, order_service.STATUS_BUILT])
        self.assertEqual(calls[1].args[1], [])
        self.assertCountEqual(calls[2].args[1], [order_service.STATUS_PLASMID, order_service.STATUS_BUILT])

    def test_batch_save_isolated_transaction_rolls_back_all_rows_on_any_error(self):
        first = order_service.save(self.db, {
            "project_code": "P-KEEP-1",
            "single_amount": "20",
            "remark": "原备注",
        })
        second = order_service.save(self.db, {
            "project_code": "P-KEEP-2",
            "gap_note": "原说明",
        })

        valid_first = {
            "id": first["id"],
            "_expected": {"project_code": "P-KEEP-1"},
            "project_code": "P-DIRTY",
        }

        invalid_cases = [
            # 缺少 _expected 或 _expected 缺少待写字段
            ([valid_first, {"id": second["id"], "gap_note": "缺expected"}], ValueError),
            ([valid_first, {"id": second["id"], "_expected": None, "gap_note": "空expected"}], ValueError),
            ([valid_first, {"id": second["id"], "_expected": ["bad"], "gap_note": "错expected"}], ValueError),
            ([valid_first, {"id": second["id"], "_expected": {}, "gap_note": "漏字段"}], ValueError),
            ([
                valid_first,
                {
                    "id": second["id"],
                    "_expected": {"gap_note": "原说明"},
                    "gap_note": "改说明",
                    "species": "Mouse",
                },
            ], ValueError),
            # 重复工单号、非法/缺失 ID、空批、超过 500 条
            ([valid_first, {"id": first["id"], "_expected": {"project_code": "P-KEEP-1"}, "project_code": "DUP"}], ValueError),
            ([{"_expected": {"project_code": None}, "project_code": "NEW"}], ValueError),
            ([{"id": 0, "_expected": {}}], ValueError),
            ([{"id": "abc", "_expected": {}}], ValueError),
            ([], ValueError),
            ([{"id": idx, "_expected": {}} for idx in range(1, 502)], ValueError),
            # 专有打点动作与系统只读字段拒绝，不得静默忽略
            ([valid_first, {"id": second["id"], "_expected": {}, "action": "build_start"}], ValueError),
            ([valid_first, {"id": second["id"], "_expected": {}, "build_started_on": "2026-12-01"}], ValueError),
            ([valid_first, {"id": second["id"], "_expected": {}, "linear_finished_on": "2026-12-02"}], ValueError),
            ([valid_first, {"id": second["id"], "_expected": {}, "mark_started": False}], ValueError),
            ([valid_first, {"id": second["id"], "_expected": {}, "owner_name": "只读"}], ValueError),
            ([valid_first, {"id": second["id"], "_expected": {}, "concentration": "只读"}], ValueError),
            ([valid_first, {"id": second["id"], "_expected": {}, "lnp_order_id": "LNP-HACK"}], ValueError),
            ([valid_first, {"id": second["id"], "_expected": {}, "mrna_total": "999"}], ValueError),
            ([valid_first, {"id": second["id"], "_expected": {}, "lnp_prep_volume": "10"}], ValueError),
            ([valid_first, {"id": second["id"], "_expected": {}, "unknown_col": "x"}], ValueError),
            # 字段值校验失败
            ([valid_first, {"id": second["id"], "_expected": {"status": "未开始"}, "status": "非法状态"}], ValueError),
            ([valid_first, {"id": second["id"], "_expected": {"order_kind": "常规"}, "order_kind": "非法"}], ValueError),
            ([valid_first, {"id": second["id"], "_expected": {"project_level": None}, "project_level": "特急"}], ValueError),
            ([valid_first, {"id": second["id"], "_expected": {"single_amount": None}, "single_amount": "abc"}], ValueError),
            # 权限不足（普通编辑改备注）
            ([valid_first, {"id": second["id"], "_expected": {"remark": None}, "remark": "越权备注"}], ForbiddenError),
            # 不存在的工单
            ([valid_first, {"id": 999999, "_expected": {"gap_note": None}, "gap_note": "不存在"}], NotFoundError),
        ]

        for batch_items, exc_type in invalid_cases:
            with self.subTest(items=batch_items, exc_type=exc_type):
                with patch.object(self.db, "commit", wraps=self.db.commit) as commit_spy:
                    with self.assertRaises(exc_type):
                        order_service.batch_save(self.db, batch_items, can_manage_remark=False)
                    commit_spy.assert_not_called()
                    self.assertFalse(self.db.dirty)
                self.db.rollback()
                self.assertEqual(self.db.get(MolecularLnpOrder, first["id"]).project_code, "P-KEEP-1")
                self.assertEqual(self.db.get(MolecularLnpOrder, second["id"]).gap_note, "原说明")

        # 独立会话并发抢先修改第二条后，整批冲突拒写，第一条也不得落库
        with Session(bind=self.engine) as other_db:
            other_row = other_db.get(MolecularLnpOrder, second["id"])
            other_row.gap_note = "他人已改"
            other_db.commit()
        self.db.expire_all()

        with patch.object(self.db, "commit", wraps=self.db.commit) as commit_spy:
            with self.assertRaises(ConflictError):
                order_service.batch_save(self.db, [
                    valid_first,
                    {
                        "id": second["id"],
                        "_expected": {"gap_note": "原说明"},
                        "gap_note": "覆盖失败",
                    },
                ])
            commit_spy.assert_not_called()
            self.assertFalse(self.db.dirty)
        self.db.rollback()
        self.assertEqual(self.db.get(MolecularLnpOrder, first["id"]).project_code, "P-KEEP-1")
        self.assertEqual(self.db.get(MolecularLnpOrder, second["id"]).gap_note, "他人已改")


class LnpOrderBatchSaveHttpTests(DbTestCase):
    tables = (
        SerumImmProject,
        SerumImmMouse,
        SerumImmAntigen,
        SerumImmStep,
        MolecularLnpOrder,
        MolecularLnpWeekly,
        MolecularMrnaStock,
        SysFeatureFlag,
    )

    def _make_client(self, permissions: set[str], *, is_superuser: bool = False, job_no: str | None = None):
        from fastapi.testclient import TestClient

        def _override_db():
            yield self.db

        def _override_user():
            return SimpleNamespace(
                id=2,
                username="tester",
                display_name="测试员",
                is_superuser=is_superuser,
                job_no=job_no,
            )

        def _override_ctx():
            return UserContext(**vars(_override_user()), roles=[], permissions=sorted(permissions))

        app = create_app()
        app.dependency_overrides[get_db] = _override_db
        app.dependency_overrides[get_current_user] = _override_user
        app.dependency_overrides[get_user_context] = _override_ctx
        return TestClient(app)

    def test_http_batch_save_permissions_audit_conflict_and_validation(self):
        route = next(r for r in order_routes.router.routes if getattr(r, "path", None) == "/batch_save")
        spec = route_audit(route)
        self.assertIsNotNone(spec)
        self.assertTrue(spec.quiet)
        self.assertEqual(spec.fallback_name, "批量保存抗原LNP下单")
        self.assertEqual(spec.fallback_resource, "lnp_order")

        page = "molecular.page.lnp_order"
        edit = "molecular.lnp_order.edit"
        manage = "molecular.lnp_order.manage"
        url = "/api/molecular-cell/lnp-order/batch_save"

        first = order_service.save(self.db, {"project_code": "P1", "remark": "管理备注"})
        second = order_service.save(self.db, {"project_code": "P2", "gap_note": "说明2"})

        for denied_perms in (
            set(),
            {page},
            {edit},
            {manage},
            {page, "molecular.lnp_weekly.manage"},
        ):
            with self.subTest(denied_perms=denied_perms):
                client = self._make_client(denied_perms)
                res = client.post(url, json={"items": [
                    {"id": first["id"], "_expected": {"project_code": "P1"}, "project_code": "NO"},
                ]})
                self.assertEqual(res.status_code, 403, res.text)
        self.assertEqual(self.db.get(MolecularLnpOrder, first["id"]).project_code, "P1")

        editor = self._make_client({page, edit})
        superuser = self._make_client(set(), is_superuser=True)
        manager = self._make_client({page, manage})
        total_admin = self._make_client({page, "molecular.total_admin"})

        # 编辑与超管：可改普通列并回显未变备注；修改备注整批 403 回滚
        ok_edit = editor.post(url, json={"items": [
            {
                "id": second["id"],
                "_expected": {"gap_note": "说明2"},
                "gap_note": "新说明2",
            },
            {
                "id": first["id"],
                "_expected": {"project_code": "P1", "remark": "管理备注"},
                "project_code": "P1-EDIT",
                "remark": "管理备注",
            },
        ]})
        self.assertEqual(ok_edit.status_code, 200, ok_edit.text)
        self.assertEqual(
            [item["id"] for item in ok_edit.json()["data"]["items"]],
            [second["id"], first["id"]],
        )

        for client in (editor, superuser):
            denied_remark = client.post(url, json={"items": [
                {"id": first["id"], "_expected": {"project_code": "P1-EDIT"}, "project_code": "ROLLBACK"},
                {"id": second["id"], "_expected": {"remark": None}, "remark": "越权改备注"},
            ]})
            self.assertEqual(denied_remark.status_code, 403, denied_remark.text)
            self.db.rollback()
            self.assertEqual(self.db.get(MolecularLnpOrder, first["id"]).project_code, "P1-EDIT")
            self.assertIsNone(self.db.get(MolecularLnpOrder, second["id"]).remark)

        # 模块管理人与总管理（无 edit 码）：可改备注和普通列
        ok_mgr = manager.post(url, json={"items": [
            {"id": second["id"], "_expected": {"remark": None}, "remark": "管理人备注"},
        ]})
        self.assertEqual(ok_mgr.status_code, 200, ok_mgr.text)
        self.assertEqual(ok_mgr.json()["data"]["items"][0]["remark"], "管理人备注")

        ok_admin = total_admin.post(url, json={"items": [
            {
                "id": first["id"],
                "_expected": {"project_code": "P1-EDIT", "remark": "管理备注"},
                "project_code": "P1-ADMIN",
                "remark": "总管理备注",
            },
        ]})
        self.assertEqual(ok_admin.status_code, 200, ok_admin.text)
        self.assertEqual(ok_admin.json()["data"]["items"][0]["remark"], "总管理备注")

        # 冲突 409、不存在 404、非法列/缺_expected/重复号 422 均整批不落库
        for payload, status_code in (
            (
                {"items": [
                    {"id": first["id"], "_expected": {"project_code": "P1-ADMIN"}, "project_code": "NO-SAVE"},
                    {"id": second["id"], "_expected": {"gap_note": "旧值"}, "gap_note": "冲突"},
                ]},
                409,
            ),
            (
                {"items": [
                    {"id": first["id"], "_expected": {"project_code": "P1-ADMIN"}, "project_code": "NO-SAVE"},
                    {"id": 999999, "_expected": {"gap_note": None}, "gap_note": "缺失"},
                ]},
                404,
            ),
            (
                {"items": [
                    {"id": first["id"], "_expected": {"project_code": "P1-ADMIN"}, "project_code": "A"},
                    {"id": first["id"], "_expected": {"project_code": "P1-ADMIN"}, "project_code": "B"},
                ]},
                422,
            ),
            (
                {"items": [
                    {"id": first["id"], "_expected": {}, "project_code": "MISSING-EXP"},
                ]},
                422,
            ),
            (
                {"items": [
                    {"id": first["id"], "_expected": {}, "owner_name": "只读"},
                ]},
                422,
            ),
            (
                {"items": [
                    {"id": first["id"], "_expected": {}, "build_started_on": "2026-12-01"},
                ]},
                422,
            ),
            ({"items": []}, 422),
            ({"items": [{"project_code": "NEW"}]}, 422),
        ):
            with self.subTest(status_code=status_code, payload=payload):
                res = editor.post(url, json=payload)
                self.assertEqual(res.status_code, status_code, res.text)
                self.db.rollback()
                self.assertEqual(self.db.get(MolecularLnpOrder, first["id"]).project_code, "P1-ADMIN")
