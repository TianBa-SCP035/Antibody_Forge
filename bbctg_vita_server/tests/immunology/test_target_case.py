"""免疫实验和工作台靶点名整段存大写，不改类型、大小和编号。"""

from datetime import datetime

from sqlalchemy import func, select

from models.immunology import SerumImmProject, SerumImmStepChoice, SerumImmWorkbench
from models.system import SysOperationLog
from modules.immunology.serum import service as serum
from modules.immunology.serum.service import EXPERIMENT_RELATED_MODELS
from modules.immunology.target_case import apply_serum_target_name_uppercase, uppercase_target_name
from modules.immunology.workbench import service as workbench
from support import DbTestCase


class UppercaseTargetNameTests(DbTestCase):
    def test_uppercase_keeps_other_characters(self):
        self.assertIsNone(uppercase_target_name(None))
        self.assertEqual(uppercase_target_name(""), "")
        self.assertEqual(uppercase_target_name("CD3"), "CD3")
        self.assertEqual(uppercase_target_name("CD79b"), "CD79B")
        self.assertEqual(uppercase_target_name("NKp46"), "NKP46")
        self.assertEqual(uppercase_target_name("dogADGRD1"), "DOGADGRD1")
        self.assertEqual(uppercase_target_name("Nectin-4"), "NECTIN-4")
        self.assertEqual(uppercase_target_name("c-MPL"), "C-MPL")
        self.assertEqual(uppercase_target_name("beta-NGF"), "BETA-NGF")
        self.assertEqual(uppercase_target_name("CD79b&NKp46"), "CD79B&NKP46")


class WorkbenchTargetCaseTests(DbTestCase):
    tables = (
        SerumImmProject,
        SerumImmWorkbench,
        *EXPERIMENT_RELATED_MODELS,
    )

    def test_save_stores_uppercase_and_keeps_type_and_size(self):
        saved = workbench.save(
            self.db,
            {
                "target_name": "NKp46",
                "target_codes": ["ab12"],
                "target_type": "膜蛋白",
                "target_size": "10 kDa",
            },
        )
        row = self.db.get(SerumImmWorkbench, saved["id"])
        self.assertEqual(saved["target_name"], "NKP46")
        self.assertEqual(row.target_name, "NKP46")
        self.assertEqual(row.target_codes, ["ab12"])
        self.assertEqual(row.target_type, "膜蛋白")
        self.assertEqual(row.target_size, "10 kDa")

    def test_start_uppercases_workbench_and_project(self):
        saved = workbench.save(
            self.db,
            {
                "project_code": "P1",
                "owner": "张三",
                "target_name": "dogADGRD1",
                "target_type": "分泌",
                "target_size": "小",
            },
        )
        row = self.db.get(SerumImmWorkbench, saved["id"])
        row.target_name = "dogADGRD1"
        self.db.commit()

        started = workbench.start(self.db, saved["id"])
        project = self.db.scalar(select(SerumImmProject).where(SerumImmProject.experiment_id == started["experiment_id"]))
        self.assertEqual(started["target_name"], "DOGADGRD1")
        self.assertEqual(self.db.get(SerumImmWorkbench, saved["id"]).target_name, "DOGADGRD1")
        self.assertEqual(project.target_name, "DOGADGRD1")
        self.assertEqual(project.target_type, "分泌")
        self.assertEqual(project.target_size, "小")


class SerumTargetCaseTests(DbTestCase):
    tables = (
        SerumImmProject,
        SerumImmWorkbench,
        SerumImmStepChoice,
        *EXPERIMENT_RELATED_MODELS,
    )

    def test_save_stores_uppercase_and_keeps_type_and_size(self):
        project = SerumImmProject(
            project_code="P1",
            experiment_id="P101",
            project_status="待二免",
            target_name="CD3",
            target_type="膜蛋白",
            target_size="10 kDa",
            target_codes=["ab12"],
        )
        self.db.add(project)
        self.db.commit()
        detail = serum.get_detail(self.db, project_id=project.id)
        detail["target_name"] = "CD79b"
        detail["mouse_groups"] = []
        detail["antigens"] = []
        detail["steps"] = []
        detail["titer_targets"] = []
        detail["titer_pcs"] = []
        serum.save_serum(self.db, detail)
        stored = self.db.get(SerumImmProject, project.id)
        self.assertEqual(stored.target_name, "CD79B")
        self.assertEqual(stored.target_type, "膜蛋白")
        self.assertEqual(stored.target_size, "10 kDa")
        self.assertEqual(stored.target_codes, ["ab12"])


class ExistingTargetCaseTests(DbTestCase):
    tables = (SerumImmProject, SerumImmWorkbench, SysOperationLog)

    def test_existing_rows_uppercase_once_and_keep_other_fields(self):
        stamp = datetime(2020, 1, 2, 3, 4, 5)
        self.db.add_all(
            [
                SerumImmProject(
                    experiment_id="E1",
                    project_code="P1",
                    target_name="Nectin-4",
                    target_type="膜蛋白",
                    target_size="大",
                    target_codes=["ab12"],
                ),
                SerumImmProject(
                    experiment_id="E2",
                    project_code="P2",
                    target_name="CD3",
                    target_type="分泌",
                    target_size="小",
                ),
                SerumImmWorkbench(
                    experiment_id="W1",
                    target_name="c-MPL",
                    target_type="膜蛋白",
                    target_size="中",
                    updated_at=stamp,
                ),
            ]
        )
        self.db.commit()

        first = apply_serum_target_name_uppercase(self.db)
        self.db.commit()
        self.assertEqual(first, {"serum_imm_project": 1, "serum_imm_workbench": 1})
        project = self.db.scalar(select(SerumImmProject).where(SerumImmProject.experiment_id == "E1"))
        untouched = self.db.scalar(select(SerumImmProject).where(SerumImmProject.experiment_id == "E2"))
        workbench_row = self.db.scalar(select(SerumImmWorkbench).where(SerumImmWorkbench.experiment_id == "W1"))
        self.assertEqual(project.target_name, "NECTIN-4")
        self.assertEqual(project.target_type, "膜蛋白")
        self.assertEqual(project.target_size, "大")
        self.assertEqual(project.target_codes, ["ab12"])
        self.assertEqual(untouched.target_name, "CD3")
        self.assertEqual(untouched.target_type, "分泌")
        self.assertEqual(workbench_row.target_name, "C-MPL")
        self.assertEqual(workbench_row.target_type, "膜蛋白")
        self.assertEqual(workbench_row.target_size, "中")
        self.assertEqual(workbench_row.updated_at, stamp)
        log = self.db.scalar(select(SysOperationLog))
        self.assertEqual(log.operation_name, "免疫实验靶点名改大写")
        self.assertEqual(log.operator_name, "灞波儿奔（机器人）")
        self.assertEqual(log.affected_count, 2)
        self.assertEqual(log.source, "system")

        second = apply_serum_target_name_uppercase(self.db)
        self.db.commit()
        self.assertEqual(second, {"serum_imm_project": 0, "serum_imm_workbench": 0})
        self.assertEqual(self.db.scalar(select(func.count()).select_from(SysOperationLog)), 1)
