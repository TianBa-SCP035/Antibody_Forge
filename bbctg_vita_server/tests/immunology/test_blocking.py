"""阻断实验：方案选是并选鼠确定后进列表，样本位写小鼠ID。"""

import unittest
from types import SimpleNamespace

from fastapi.testclient import TestClient
from sqlalchemy import select

from db.session import get_db
from models.immunology import (
    SerumBlockingAntigen,
    SerumBlockingConclusion,
    SerumBlockingPc,
    SerumBlockingSecondary,
    SerumFile,
    SerumImmMouse,
    SerumImmProject,
    SerumImmStep,
    SerumTiterOrder,
    SerumTiterPc,
    SerumTiterTarget,
)
from models.mega_automation import MegaFlowWorkOrder
from modules.auth.dependencies import get_current_user
from modules.auth.permissions import UserContext, get_user_context
from modules.immunology.titer import blocking
from server import app
from support import DbTestCase


class BlockingPlateTests(DbTestCase):
    tables = (SerumTiterOrder,)

    def test_plate_names_follow_mouse_ids_and_keep_controls(self):
        plate = blocking.blocking_plate(["2", "10"])
        self.assertEqual(len(plate["columns"]), 12)
        self.assertEqual([column["dilution"] for column in plate["columns"][:3]], ["1:10倍", "1:50倍", "1:250倍"])
        self.assertEqual(len(plate["rows"]), 8)
        names = [[well["name"] for well in row["wells"]] for row in plate["rows"]]
        self.assertEqual(names[0][:3], ["2", "2", "2"])
        self.assertEqual(names[1][:3], ["10", "10", "10"])
        self.assertEqual(names[2][:3], ["", "", ""])
        self.assertEqual(names[0][3:6], ["", "", ""])
        self.assertEqual(names[0][9:], ["", "", ""])
        self.assertEqual(names[4][9:], ["", "", ""])
        self.assertEqual(names[5][9:], ["无关血清", "无关血清", "无关血清"])
        self.assertEqual(names[6][9:], ["PC", "PC", "PC"])
        self.assertEqual(names[7][:3], ["", "", ""])
        self.assertEqual(names[7][6:9], ["", "", ""])
        self.assertEqual(names[7][9:], ["NC单加配体", "NC单加二抗", "NC什么都不加"])
        flat = [name for row in names for name in row]
        self.assertNotIn("样本1", flat)
        self.assertNotIn("样品1", flat)
        self.assertNotIn("样本25", flat)
        self.assertEqual(flat.count("2"), 3)
        self.assertEqual(flat.count("10"), 3)


class BlockingListTests(DbTestCase):
    tables = (
        SerumImmProject,
        SerumImmMouse,
        SerumImmStep,
        SerumTiterOrder,
        SerumBlockingAntigen,
        SerumBlockingConclusion,
        SerumBlockingPc,
        SerumBlockingSecondary,
        SerumTiterPc,
        SerumTiterTarget,
        SerumFile,
        MegaFlowWorkOrder,
    )

    def _project(self, experiment_id="E1", project_code="P1", measure_blocking="否"):
        self.db.add(
            SerumImmProject(
                project_code=project_code,
                experiment_id=experiment_id,
                project_status="已采血",
                target_name="PD-1",
                owner="测试员",
                measure_blocking=measure_blocking,
            )
        )

    def _order(self, code, *, blocking_flag=False, experiment_id="E1", serum_status="已采血"):
        order = SerumTiterOrder(
            experiment_id=experiment_id,
            titer_order_id=code,
            serum_status=serum_status,
            blocking=blocking_flag,
            remark="备注甲",
        )
        self.db.add(order)
        self.db.flush()
        return order

    def test_checkbox_does_not_enter_list_until_scheme_yes_and_mice_confirmed(self):
        self._project()
        flagged = self._order("T-flag", blocking_flag=True, serum_status="已检测")
        waiting = self._order("T-wait")
        self.db.add(
            SerumBlockingConclusion(
                titer_order_id=flagged.titer_order_id,
                sort_order=0,
                mouse_id="M1",
                concentration="1:10",
                judged=True,
            )
        )
        self.db.commit()

        self.assertEqual(blocking.get_blocking_list(self.db, {})["items"], [])
        blocking.set_blocking_flag(self.db, waiting, True)
        self.assertEqual(blocking.get_blocking_list(self.db, {})["items"], [])

        project = self.db.scalar(select(SerumImmProject).where(SerumImmProject.experiment_id == "E1"))
        project.measure_blocking = "是"
        self.db.commit()
        self.assertEqual(blocking.get_blocking_list(self.db, {})["items"], [])
        with self.assertRaises(ValueError):
            blocking.assign_blocking_samples(self.db, waiting, ["10", "2"])
        waiting.serum_status = "已检测"
        self.db.commit()

        saved = blocking.assign_blocking_samples(self.db, waiting, ["10", "2", "2956-2960"])
        listed = blocking.get_blocking_list(self.db, {})
        self.assertEqual([item["titer_order_id"] for item in listed["items"]], ["T-wait"])
        self.assertEqual(listed["items"][0]["measure_blocking"], "是")
        self.assertEqual(listed["items"][0]["immune_operator_remark"], "")
        self.assertEqual(listed["items"][0]["project_code"], "P1")
        self.assertEqual(saved["blocking_sample_ids"], ["2", "10", "2956-2960"])
        self.assertEqual(saved["plate"]["rows"][0]["wells"][0]["name"], "2")
        self.assertEqual(saved["plate"]["rows"][1]["wells"][0]["name"], "10")
        self.assertEqual(saved["plate"]["rows"][2]["wells"][0]["name"], "2956-2960")
        self.assertEqual(saved["plate"]["rows"][3]["wells"][0]["name"], "")
        self.assertEqual(saved["plate"]["rows"][5]["wells"][9]["name"], "无关血清")
        self.assertEqual(saved["plate"]["rows"][6]["wells"][9]["name"], "PC")
        self.assertEqual(saved["plate"]["rows"][7]["wells"][9]["name"], "NC单加配体")
        with self.assertRaises(ValueError):
            blocking.assign_blocking_samples(self.db, waiting, [str(index) for index in range(25)])
        self.db.refresh(waiting)
        self.assertEqual(waiting.blocking_sample_ids, ["2", "10", "2956-2960"])

        project.measure_blocking = "否"
        self.db.commit()
        self.assertEqual(blocking.get_blocking_list(self.db, {})["items"], [])
        kept_rows = self.db.scalars(
            select(SerumBlockingConclusion).where(SerumBlockingConclusion.titer_order_id == "T-flag")
        ).all()
        self.assertEqual([(row.mouse_id, row.concentration, row.judged) for row in kept_rows], [("M1", "1:10", True)])
        self.assertTrue(self.db.scalar(select(SerumTiterOrder).where(SerumTiterOrder.titer_order_id == "T-flag")).blocking)

    def test_list_project_id_is_the_project_with_the_same_experiment_id(self):
        self._project(experiment_id="E-other", project_code="26D177507")
        self._project(experiment_id="E-hit", project_code="26D177507", measure_blocking="是")
        self.db.flush()
        matched = self.db.scalar(select(SerumImmProject).where(SerumImmProject.experiment_id == "E-hit"))
        other = self.db.scalar(select(SerumImmProject).where(SerumImmProject.experiment_id == "E-other"))
        hit = self._order("T-hit", experiment_id="E-hit", serum_status="已检测")
        self.db.commit()
        blocking.assign_blocking_samples(self.db, hit, ["A1"])

        items = blocking.get_blocking_list(self.db, {})["items"]
        self.assertEqual([item["titer_order_id"] for item in items], ["T-hit"])
        self.assertEqual(items[0]["project_code"], "26D177507")
        self.assertEqual(items[0]["project_id"], matched.id)
        self.assertNotEqual(items[0]["project_id"], other.id)

    def test_conclusions_save_mouse_concentration_and_manual_judgment(self):
        self._project()
        self.db.add(SerumImmMouse(experiment_id="E1", mouse_no_list="2956-2960"))
        self.db.add(
            SerumImmMouse(
                experiment_id="E1",
                mouse_registry={"mice": [{"no": "A1"}, {"no": "A2"}]},
            )
        )
        order = self._order("T-save", serum_status="已检测")
        self.db.commit()
        project = self.db.scalar(select(SerumImmProject).where(SerumImmProject.experiment_id == "E1"))
        project.measure_blocking = "是"
        self.db.commit()
        blocking.assign_blocking_samples(self.db, order, ["A2", "2956-2960", "A1"])

        self.assertEqual(blocking.project_mouse_ids(self.db, "E1"), ["2956-2960", "A1", "A2"])
        saved = blocking.save_blocking_conclusions(
            self.db,
            order,
            [
                {"mouse_id": "A1", "concentration": "1:50", "judged": True},
                {"mouse_id": "A2", "concentration": "", "judged": False},
            ],
        )
        self.assertEqual(
            [(row["mouse_id"], row["concentration"], row["judged"]) for row in saved],
            [("A1", "1:50", True), ("A2", "", False)],
        )
        detail = blocking.get_blocking_detail(self.db, order.id)
        self.assertEqual(detail["conclusions"], saved)
        self.assertEqual(detail["mouse_ids"], ["2956-2960", "A1", "A2"])
        self.assertEqual(detail["plate"]["rows"][0]["wells"][0]["name"], "2956-2960")
        self.assertEqual(detail["plate"]["rows"][1]["wells"][0]["name"], "A1")
        self.assertEqual(detail["plate"]["rows"][2]["wells"][0]["name"], "A2")
        self.assertEqual(detail["plate"]["rows"][3]["wells"][0]["name"], "")
        self.assertEqual(detail["plate"]["rows"][7]["wells"][9]["name"], "NC单加配体")
        self.assertEqual(detail["materials"], {"antigens": [], "pcs": [], "secondaries": []})

    def test_mouse_ids_sort_smallest_first_and_conclusions_follow(self):
        self._project()
        self.db.add(
            SerumImmMouse(
                experiment_id="E1",
                mouse_registry={"mice": [
                    {"no": "A10"},
                    {"no": "2"},
                    {"no": "A2"},
                    {"no": "10"},
                    {"no": "2956-2960"},
                ]},
            )
        )
        order = self._order("T-sort", serum_status="已检测")
        self.db.add(
            SerumBlockingConclusion(titer_order_id=order.titer_order_id, sort_order=0, mouse_id="A10", concentration="后")
        )
        self.db.add(
            SerumBlockingConclusion(titer_order_id=order.titer_order_id, sort_order=1, mouse_id="", concentration="空")
        )
        self.db.add(
            SerumBlockingConclusion(titer_order_id=order.titer_order_id, sort_order=2, mouse_id="2", concentration="先")
        )
        self.db.commit()
        project = self.db.scalar(select(SerumImmProject).where(SerumImmProject.experiment_id == "E1"))
        project.measure_blocking = "是"
        self.db.commit()
        blocking.assign_blocking_samples(self.db, order, ["A10", "2"])

        expected = ["2", "10", "2956-2960", "A2", "A10"]
        self.assertEqual(blocking.project_mouse_ids(self.db, "E1"), expected)
        detail = blocking.get_blocking_detail(self.db, order.id)
        self.assertEqual(detail["mouse_ids"], ["2", "A10"])
        self.assertNotIn("10", detail["mouse_ids"])
        self.assertEqual([row["mouse_id"] for row in detail["conclusions"]], ["2", "A10", ""])
        self.assertEqual(detail["plate"]["rows"][0]["wells"][0]["name"], "2")
        self.assertEqual(detail["plate"]["rows"][1]["wells"][0]["name"], "A10")
        self.assertEqual(detail["plate"]["rows"][2]["wells"][0]["name"], "")
        saved = blocking.save_blocking_conclusions(
            self.db,
            order,
            [
                {"mouse_id": "A10", "concentration": "1", "judged": False},
                {"mouse_id": "10", "concentration": "2", "judged": True},
                {"mouse_id": "", "concentration": "空", "judged": False},
                {"mouse_id": "2", "concentration": "3", "judged": False},
            ],
        )
        self.assertEqual([row["mouse_id"] for row in saved], ["2", "10", "A10", ""])

    def test_materials_stay_empty_until_saved_and_do_not_copy_titer_rows(self):
        self._project()
        order = self._order("T-mat", serum_status="已检测")
        self.db.add(SerumTiterTarget(experiment_id="E1", name="不要带出", batch_no="B-old", source="旧厂家"))
        self.db.add(SerumTiterPc(experiment_id="E1", pc_name="旧PC", catalog_batch="旧批次", source="旧来源"))
        self.db.commit()
        project = self.db.scalar(select(SerumImmProject).where(SerumImmProject.experiment_id == "E1"))
        project.measure_blocking = "是"
        self.db.commit()
        blocking.assign_blocking_samples(self.db, order, ["M1"])

        detail = blocking.get_blocking_detail(self.db, order.id)
        self.assertEqual(detail["materials"], {"antigens": [], "pcs": [], "secondaries": []})
        saved = blocking.save_blocking_materials(
            self.db,
            order,
            {
                "antigens": [{
                    "material_name": "细胞A",
                    "batch_no": "B1",
                    "passage": "P2",
                    "catalog_no": "C1",
                    "lot_no": "L1",
                    "amount": "10ul",
                    "vendor": "厂家甲",
                }],
                "pcs": [{"pc_info": "PC1", "batch_no": "PB", "source": "来源甲"}],
                "secondaries": [{"antibody_name": "二抗甲", "catalog_no": "H1", "dilution": "1:500"}],
            },
        )
        self.assertEqual(saved["antigens"][0]["vendor"], "厂家甲")
        self.assertEqual(saved["pcs"][0]["pc_info"], "PC1")
        self.assertEqual(saved["secondaries"][0]["dilution"], "1:500")
        self.assertNotIn("不要带出", str(saved))
        project.measure_blocking = "否"
        self.db.commit()
        self.assertEqual(blocking.get_blocking_list(self.db, {})["items"], [])
        self.assertEqual(
            self.db.scalar(select(SerumBlockingAntigen.material_name).where(SerumBlockingAntigen.titer_order_id == "T-mat")),
            "细胞A",
        )
        project.measure_blocking = "是"
        self.db.commit()
        cleared = blocking.save_blocking_materials(
            self.db,
            order,
            {"antigens": [], "pcs": [], "secondaries": []},
        )
        self.assertEqual(cleared, {"antigens": [], "pcs": [], "secondaries": []})

    def test_detail_mouse_ids_and_board_follow_selected_samples_only(self):
        self._project(measure_blocking="是")
        self.db.add(
            SerumImmMouse(
                experiment_id="E1",
                mouse_registry={"mice": [{"no": "A1"}, {"no": "A2"}, {"no": "B9"}]},
            )
        )
        order = self._order("T-board", serum_status="已检测")
        own = SerumFile(experiment_id="E1", file_name="raw.xlsx", file_path="/titer_files/E1/raw.xlsx")
        other = SerumFile(experiment_id="E2", file_name="other.xlsx", file_path="/titer_files/E2/other.xlsx")
        self.db.add(own)
        self.db.add(other)
        self.db.commit()
        blocking.assign_blocking_samples(self.db, order, ["A2"])

        detail = blocking.get_blocking_detail(self.db, order.id)
        self.assertEqual(detail["mouse_ids"], ["A2"])
        self.assertEqual(blocking.project_mouse_ids(self.db, "E1"), ["A1", "A2", "B9"])
        self.assertEqual(detail["board"], {"facs": False, "elisa": False, "facs_plates": [], "elisa_plates": []})
        self.assertEqual([item["file_name"] for item in detail["files"]], ["raw.xlsx"])
        self.assertIsNone(order.blocking_board)

        with self.assertRaises(ValueError):
            blocking.save_blocking_board(
                self.db,
                order,
                {"facs": True, "elisa": False, "facs_plates": [{"file_ids": [other.id]}], "elisa_plates": []},
            )
        self.db.refresh(order)
        self.assertIsNone(order.blocking_board)

        saved = blocking.save_blocking_board(
            self.db,
            order,
            {
                "facs": True,
                "elisa": False,
                "facs_plates": [{"file_ids": [own.id, own.id]}, {"file_ids": []}],
                "elisa_plates": [{"file_ids": []}],
            },
        )
        self.assertEqual(saved["facs"], True)
        self.assertEqual(saved["facs_plates"], [{"file_ids": [own.id]}, {"file_ids": []}])
        self.assertEqual(saved["elisa_plates"], [{"file_ids": []}])
        hidden = blocking.save_blocking_board(
            self.db,
            order,
            {"facs": False, "elisa": True, "facs_plates": saved["facs_plates"], "elisa_plates": []},
        )
        self.assertEqual(hidden["facs"], False)
        self.assertEqual(hidden["elisa"], True)
        self.assertEqual(hidden["facs_plates"], [{"file_ids": [own.id]}, {"file_ids": []}])
        self.assertEqual(hidden["elisa_plates"], [])
        self.db.refresh(order)
        self.assertEqual(order.blocking_board["facs_plates"][0]["file_ids"], [own.id])

    def test_http_list_is_page_permission_and_writes_need_record_edit(self):
        self._project()
        order = self._order("T-HTTP", blocking_flag=False)
        self.db.commit()
        perms = {"codes": frozenset()}

        def _override_db():
            yield self.db

        def _override_user():
            return SimpleNamespace(id=1, username="tester", display_name="测试员")

        def _override_ctx():
            return UserContext(
                id=1,
                username="tester",
                display_name="测试员",
                roles=[],
                permissions=list(perms["codes"]),
                is_superuser=False,
            )

        app.dependency_overrides[get_db] = _override_db
        app.dependency_overrides[get_current_user] = _override_user
        app.dependency_overrides[get_user_context] = _override_ctx
        self.addCleanup(app.dependency_overrides.clear)
        client = TestClient(app)
        self.addCleanup(client.close)

        self.assertEqual(client.post("/api/serum/titer/blocking/list", json={}).status_code, 403)
        perms["codes"] = frozenset({"serum.page.titer_order"})
        listed = client.post("/api/serum/titer/blocking/list", json={})
        self.assertEqual(listed.status_code, 200)
        self.assertEqual(listed.json()["data"]["total"], 0)
        self.assertEqual(
            client.post("/api/serum/titer/blocking/flag", json={"id": order.id, "blocking": True}).status_code,
            403,
        )

        perms["codes"] = frozenset({"serum.titer_order.record.edit"})
        flagged = client.post("/api/serum/titer/blocking/flag", json={"id": order.id, "blocking": True})
        self.assertEqual(flagged.status_code, 200)
        self.assertTrue(flagged.json()["data"]["blocking"])
        perms["codes"] = frozenset({"serum.page.titer_order", "serum.titer_order.record.edit"})
        still_out = client.post("/api/serum/titer/blocking/list", json={})
        self.assertEqual(still_out.json()["data"]["total"], 0)
        refused = client.post(
            "/api/serum/titer/blocking/samples",
            json={"id": order.id, "mouse_ids": ["10", "2"]},
        )
        self.assertEqual(refused.status_code, 422)
        project = self.db.scalar(select(SerumImmProject).where(SerumImmProject.experiment_id == "E1"))
        project.measure_blocking = "是"
        self.db.commit()
        not_done = client.post(
            "/api/serum/titer/blocking/samples",
            json={"id": order.id, "mouse_ids": ["10", "2"]},
        )
        self.assertEqual(not_done.status_code, 422)
        order.serum_status = "已检测"
        self.db.commit()
        perms["codes"] = frozenset({"serum.page.titer_order"})
        self.assertEqual(
            client.post("/api/serum/titer/blocking/samples", json={"id": order.id, "mouse_ids": ["10", "2"]}).status_code,
            403,
        )
        perms["codes"] = frozenset({"serum.titer_order.record.edit"})
        assigned = client.post(
            "/api/serum/titer/blocking/samples",
            json={"id": order.id, "mouse_ids": ["10", "2"]},
        )
        self.assertEqual(assigned.status_code, 200)
        self.assertEqual(assigned.json()["data"]["blocking_sample_ids"], ["2", "10"])
        self.assertEqual(assigned.json()["data"]["plate"]["rows"][0]["wells"][0]["name"], "2")
        self.assertEqual(assigned.json()["data"]["plate"]["rows"][1]["wells"][0]["name"], "10")
        self.assertEqual(assigned.json()["data"]["plate"]["rows"][2]["wells"][0]["name"], "")
        self.assertEqual(assigned.json()["data"]["plate"]["rows"][6]["wells"][9]["name"], "PC")
        saved = client.post(
            "/api/serum/titer/blocking/conclusions",
            json={"id": order.id, "rows": [{"mouse_id": "A1", "concentration": "1:10", "judged": True}]},
        )
        self.assertEqual(saved.status_code, 200)
        self.assertEqual(saved.json()["data"]["items"][0]["mouse_id"], "A1")
        materials = client.post(
            "/api/serum/titer/blocking/materials",
            json={
                "id": order.id,
                "antigens": [{"material_name": "细胞A", "vendor": "厂家甲"}],
                "pcs": [],
                "secondaries": [],
            },
        )
        self.assertEqual(materials.status_code, 200)
        self.assertEqual(materials.json()["data"]["antigens"][0]["material_name"], "细胞A")
        detail = client.get("/api/serum/titer/blocking/detail", params={"id": order.id})
        self.assertEqual(detail.status_code, 403)

        perms["codes"] = frozenset({"serum.page.titer_order", "serum.titer_order.record.edit"})
        detail = client.get("/api/serum/titer/blocking/detail", params={"id": order.id})
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(detail.json()["data"]["conclusions"][0]["judged"], True)
        self.assertEqual(detail.json()["data"]["plate"]["rows"][0]["wells"][0]["name"], "2")
        self.assertEqual(detail.json()["data"]["mouse_ids"], ["2", "10"])
        self.assertEqual(detail.json()["data"]["board"]["facs"], False)
        self.assertEqual(detail.json()["data"]["materials"]["antigens"][0]["material_name"], "细胞A")
        self.assertEqual(
            client.post(
                "/api/serum/titer/blocking/board",
                json={"id": order.id, "facs": True, "elisa": False, "facs_plates": [], "elisa_plates": []},
            ).status_code,
            200,
        )
        perms["codes"] = frozenset({"serum.page.titer_order"})
        self.assertEqual(
            client.post(
                "/api/serum/titer/blocking/board",
                json={"id": order.id, "facs": False, "elisa": False, "facs_plates": [], "elisa_plates": []},
            ).status_code,
            403,
        )
        perms["codes"] = frozenset({"serum.page.titer_order", "serum.titer_order.record.edit"})
        self.assertEqual(detail.json()["data"]["materials"]["pcs"], [])
        project.measure_blocking = "否"
        self.db.commit()
        gone = client.post("/api/serum/titer/blocking/list", json={})
        self.assertEqual(gone.json()["data"]["total"], 0)
        self.assertIsNotNone(self.db.get(SerumTiterOrder, order.id))
        self.assertEqual(
            self.db.scalar(
                select(SerumBlockingConclusion.mouse_id).where(
                    SerumBlockingConclusion.titer_order_id == "T-HTTP"
                )
            ),
            "A1",
        )
        self.assertEqual(
            self.db.scalar(
                select(SerumBlockingAntigen.material_name).where(
                    SerumBlockingAntigen.titer_order_id == "T-HTTP"
                )
            ),
            "细胞A",
        )


class BlockingColumnSqlTests(unittest.TestCase):
    def test_instant_add_does_not_set_lock(self):
        from main import (
            _BLOCKING_BOARD_ADD_INPLACE,
            _BLOCKING_BOARD_ADD_INSTANT,
            _PROJECT_BLOCKING_ADD_INPLACE,
            _PROJECT_BLOCKING_ADD_INSTANT,
            _TITER_BLOCKING_SAMPLES_ADD_INPLACE,
            _TITER_BLOCKING_SAMPLES_ADD_INSTANT,
            _WORKBENCH_BLOCKING_ADD_INPLACE,
            _WORKBENCH_BLOCKING_ADD_INSTANT,
        )

        pairs = (
            (_PROJECT_BLOCKING_ADD_INSTANT, _PROJECT_BLOCKING_ADD_INPLACE),
            (_WORKBENCH_BLOCKING_ADD_INSTANT, _WORKBENCH_BLOCKING_ADD_INPLACE),
            (_TITER_BLOCKING_SAMPLES_ADD_INSTANT, _TITER_BLOCKING_SAMPLES_ADD_INPLACE),
            (_BLOCKING_BOARD_ADD_INSTANT, _BLOCKING_BOARD_ADD_INPLACE),
        )
        for instant, inplace in pairs:
            self.assertIn("ALGORITHM=INSTANT", instant.text)
            self.assertNotIn("LOCK", instant.text)
            self.assertIn("ALGORITHM=INPLACE", inplace.text)
            self.assertIn("LOCK=NONE", inplace.text)
            self.assertNotIn("ALGORITHM=INSTANT", inplace.text)
