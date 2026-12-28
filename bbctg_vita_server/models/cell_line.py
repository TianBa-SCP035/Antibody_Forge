from datetime import datetime

from sqlalchemy import BigInteger, DateTime, Index, String, func
from sqlalchemy.orm import Mapped, mapped_column

from db.session import Base
from models.types import DateString


class CellLineOrder(Base):
    __tablename__ = "cell_line_order"
    __log_label__ = "细胞下单"
    __audit_label__ = ("project_no",)
    __table_args__ = (
        Index("idx_cell_line_order_registration_date", "registration_date"),
        Index("idx_cell_line_order_project_no", "project_no"),
        Index("idx_cell_line_order_ordered_by", "ordered_by"),
        {"comment": "细胞下单记录"},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True, comment="主键ID")
    target: Mapped[str | None] = mapped_column(String(255), comment="靶点")
    registration_date: Mapped[str] = mapped_column(DateString, comment="登记日期")
    project_no: Mapped[str | None] = mapped_column(String(128), comment="项目编号")
    ordered_by: Mapped[str] = mapped_column(String(128), comment="下单人")
    category: Mapped[str | None] = mapped_column(String(128), comment="类别")
    required_date: Mapped[str | None] = mapped_column(DateString, comment="需求日期")
    cell_name: Mapped[str | None] = mapped_column(String(255), comment="细胞名称")
    quantity: Mapped[str | None] = mapped_column(String(128), comment="需求量")
    plasmid_name: Mapped[str | None] = mapped_column(String(255), comment="质粒名称")
    test_requirements: Mapped[str | None] = mapped_column(String(2000), comment="检测需求")
    plasmid_status: Mapped[str | None] = mapped_column(String(128), comment="质粒状态")
    system_1: Mapped[str | None] = mapped_column(String(255), comment="转感染系统1")
    system_2: Mapped[str | None] = mapped_column(String(255), comment="转感染系统2")
    system_3: Mapped[str | None] = mapped_column(String(255), comment="转感染系统3")
    infection_date: Mapped[str | None] = mapped_column(DateString, comment="感染日期")
    basal_cell: Mapped[str | None] = mapped_column(String(255), comment="基底细胞")
    experiment_status: Mapped[str | None] = mapped_column(String(128), comment="实验状态")
    remarks: Mapped[str | None] = mapped_column(String(2000), comment="备注")
    created_by: Mapped[int] = mapped_column(BigInteger, comment="创建人ID")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.current_timestamp(), comment="创建时间")
