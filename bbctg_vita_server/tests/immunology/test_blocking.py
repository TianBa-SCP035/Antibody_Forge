"""阻断实验：勾选进出列表、结论保留、板位名称。"""

from types import SimpleNamespace

from fastapi.testclient import TestClient
from sqlalchemy import select

from db.session import get_db
from models.immunology import (
    SerumBlockingAntigen,
    SerumBlockingConclusion,
    SerumBlockingPc,
    SerumBlockingSecondary,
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

    def test_plate_names_match_sample_and_control_positions(self):
        plate = blocking.blocking_plate()
        self.assertEqual(len(plate["columns"]), 12)
        self.assertEqual([column["dilution"] for column in plate["columns"][:3]], ["1:10倍", "1:50倍", "1:250倍"])
        self.assertEqual(len(plate["rows"]), 8)
        names = [[well["name"] for well in row["wells"]] for row in plate["rows"]]
        self.assertEqual(names[0][:3], ["样本1", "样本1", "样本1"])
        self.assertEqual(names[0][3:6], ["样本9", "样本9", "样本9"])
        self.assertEqual(names[0][6:9], ["样本17", "样本17", "样本17"])
        self.assertEqual(names[0][9:], ["", "", ""])
        self.assertEqual(names[4][9:], ["", "", ""])
        self.assertEqual(names[5][:3], ["样本6", "样本6", "样本6"])
        self.assertEqual(names[5][9:], ["无关血清", "无关血清", "无关血清"])
        self.assertEqual(names[6][9:], ["PC", "PC", "PC"])
        self.assertEqual(names[7][:3], ["样本8", "样本8", "样本8"])
        self.assertEqual(names[7][3:6], ["样本16", "样本16", "样本16"])
        self.assertEqual(names[7][6:9], ["样本24", "样本24", "样本24"])
        self.assertEqual(names[7][9:], ["NC单加配体", "NC单加二抗", "NC什么都不加"])
        flat = [name for row in names for name in row]
        self.assertNotIn("样本25", flat)
        self.assertEqual(flat.count("样本1"), 3)
        self.assertEqual(flat.count("样本24"), 3)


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
        MegaFlowWorkOrder,
    )

    def _project(self, experiment_id="E1", project_code="P1"):
        self.db.add(
            SerumImmProject(
                project_code=project_code,
                experiment_id=experiment_id,
                project_status="已采血",
                target_name="PD-1",
                owner="测试员",
            )
        )

    def _order(self, code, *, blocking_flag=False, experiment_id="E1"):
        order = SerumTiterOrder(
            experiment_id=experiment_id,
            titer_order_id=code,
            serum_status="已采血",
            blocking=blocking_flag,
            remark="备注甲",
        )
        self.db.add(order)
        self.db.flush()
        return order

    def test_only_checked_orders_enter_the_list_and_uncheck_keeps_conclusions(self):
        self._project()
        kept = self._order("T-off", blocking_flag=False)
        shown = self._order("T-on", blocking_flag=True)
        self.db.add(
            SerumBlockingConclusion(
                titer_order_id=shown.titer_order_id,
                sort_order=0,
                mouse_id="M1",
                concentration="1:10",
                judged=True,
            )
        )
        self.db.commit()

        hidden = blocking.get_blocking_list(self.db, {})
        self.assertEqual([item["titer_order_id"] for item in hidden["items"]], ["T-on"])
        self.assertEqual(hidden["items"][0]["immune_operator_remark"], "")
        self.assertEqual(hidden["items"][0]["project_code"], "P1")
        self.assertEqual(hidden["items"][0]["remark"], "备注甲")

        blocking.set_blocking_flag(self.db, kept, True)
        both = [item["titer_order_id"] for item in blocking.get_blocking_list(self.db, {})["items"]]
        self.assertCountEqual(both, ["T-off", "T-on"])

        blocking.set_blocking_flag(self.db, shown, False)
        left = blocking.get_blocking_list(self.db, {})["items"]
        self.assertEqual([item["titer_order_id"] for item in left], ["T-off"])
        still = self.db.scalar(select(SerumTiterOrder).where(SerumTiterOrder.titer_order_id == "T-on"))
        self.assertIsNotNone(still)
        self.assertFalse(still.blocking)
        kept_rows = self.db.scalars(
            select(SerumBlockingConclusion).where(SerumBlockingConclusion.titer_order_id == "T-on")
        ).all()
        self.assertEqual([(row.mouse_id, row.concentration, row.judged) for row in kept_rows], [("M1", "1:10", True)])

    def test_list_project_id_is_the_project_with_the_same_experiment_id(self):
        self._project(experiment_id="E-other", project_code="26D177507")
        self._project(experiment_id="E-hit", project_code="26D177507")
        self.db.flush()
        matched = self.db.scalar(select(SerumImmProject).where(SerumImmProject.experiment_id == "E-hit"))
        other = self.db.scalar(select(SerumImmProject).where(SerumImmProject.experiment_id == "E-other"))
        self._order("T-hit", blocking_flag=True, experiment_id="E-hit")
        self.db.commit()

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
        order = self._order("T-save", blocking_flag=True)
        self.db.commit()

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
        self.assertEqual(detail["plate"]["rows"][7]["wells"][6]["name"], "样本24")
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
        order = self._order("T-sort", blocking_flag=True)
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

        expected = ["2", "10", "2956-2960", "A2", "A10"]
        self.assertEqual(blocking.project_mouse_ids(self.db, "E1"), expected)
        detail = blocking.get_blocking_detail(self.db, order.id)
        self.assertEqual([row["mouse_id"] for row in detail["conclusions"]], ["2", "A10", ""])
        self.assertEqual(detail["plate"]["rows"][0]["wells"][0]["name"], "样本1")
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
        order = self._order("T-mat", blocking_flag=True)
        self.db.add(SerumTiterTarget(experiment_id="E1", name="不要带出", batch_no="B-old", source="旧厂家"))
        self.db.add(SerumTiterPc(experiment_id="E1", pc_name="旧PC", catalog_batch="旧批次", source="旧来源"))
        self.db.commit()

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
        blocking.set_blocking_flag(self.db, order, False)
        self.assertEqual(
            self.db.scalar(select(SerumBlockingAntigen.material_name).where(SerumBlockingAntigen.titer_order_id == "T-mat")),
            "细胞A",
        )
        blocking.set_blocking_flag(self.db, order, True)
        cleared = blocking.save_blocking_materials(
            self.db,
            order,
            {"antigens": [], "pcs": [], "secondaries": []},
        )
        self.assertEqual(cleared, {"antigens": [], "pcs": [], "secondaries": []})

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
        self.assertEqual(detail.json()["data"]["materials"]["antigens"][0]["material_name"], "细胞A")
        self.assertEqual(detail.json()["data"]["materials"]["pcs"], [])
        cleared = client.post("/api/serum/titer/blocking/flag", json={"id": order.id, "blocking": False})
        self.assertEqual(cleared.status_code, 200)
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
