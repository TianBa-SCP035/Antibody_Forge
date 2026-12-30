from datetime import datetime
from decimal import Decimal

from sqlalchemy import BigInteger, Boolean, DateTime, ForeignKey, Index, Integer, JSON, Numeric, String, Text, UniqueConstraint, event, func, text
from sqlalchemy.dialects import mysql
from sqlalchemy.orm import Mapped, mapped_column

from db.session import Base
from models.types import DateString


class DiscoveryWorkbench(Base):
    __tablename__ = "discovery_workbench"
    __log_label__ = "发现工作台"
    __audit_label__ = ("experiment_id", "project_code", "discovery_id")
    __table_args__ = (
        UniqueConstraint("discovery_id", name="uk_discovery_workbench_discovery_id"),
        {"comment": "抗体发现项目工作台"},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True, comment="主键ID")
    discovery_id: Mapped[str] = mapped_column(String(32), nullable=False, comment="发现安排号")
    project_code: Mapped[str | None] = mapped_column(String(64), comment="项目管理编号")
    experiment_id: Mapped[str | None] = mapped_column(String(64), comment="实验号")
    target_name: Mapped[str | None] = mapped_column(String(128), comment="靶点名称")
    target_codes: Mapped[list[str] | None] = mapped_column(JSON, comment="靶点编号列表")
    study_type: Mapped[str | None] = mapped_column(String(64), comment="课题类型")
    pm: Mapped[str | None] = mapped_column(String(64), comment="PM")
    mouse_strain_category: Mapped[str | None] = mapped_column(String(128), comment="归类鼠型")
    mouse_strain: Mapped[str | None] = mapped_column(String(128), comment="小鼠品系")
    cage_position: Mapped[str | None] = mapped_column(String(64), comment="笼位")
    mouse_count: Mapped[int | None] = mapped_column(Integer, comment="小鼠只数")
    mouse_nos: Mapped[str | None] = mapped_column(String(1000), comment="鼠号")
    serum_titer: Mapped[str | None] = mapped_column(String(1000), comment="血清效价")
    immune_antigen: Mapped[str | None] = mapped_column(String(1000), comment="免疫用抗原")
    screening_methods: Mapped[str | None] = mapped_column(String(64), comment="筛选方式")
    screening_antigen: Mapped[str | None] = mapped_column(String(1000), comment="筛选抗原")
    prior_screening: Mapped[str | None] = mapped_column(String(2000), comment="既往筛选")
    prior_screening_images: Mapped[list | None] = mapped_column(JSON, comment="既往筛选图片")
    target_batch_no: Mapped[str | None] = mapped_column(String(128), comment="靶点批号")
    positive_cell_count: Mapped[str | None] = mapped_column(String(1000), comment="阳性细胞数")
    plate_nos: Mapped[str | None] = mapped_column(String(1000), comment="板号")
    harvest_date: Mapped[str | None] = mapped_column(DateString, comment="剖鼠取细胞日")
    boost_date: Mapped[str | None] = mapped_column(DateString, comment="冲击免日期")
    boost_antigen: Mapped[str | None] = mapped_column(String(1000), comment="冲击免抗原")
    boost_cells: Mapped[str | None] = mapped_column(String(1000), comment="冲击免细胞")
    owner: Mapped[str | None] = mapped_column(String(64), comment="负责人")
    immune_owner: Mapped[str | None] = mapped_column(String(64), comment="免疫负责人")
    cell_collector: Mapped[str | None] = mapped_column(String(64), comment="细胞收集人")
    status: Mapped[str] = mapped_column(String(128), nullable=False, default="规划中", comment="状态")
    priority: Mapped[str] = mapped_column(String(32), nullable=False, default="正常", comment="优先级")
    sort_order: Mapped[int | None] = mapped_column(Integer, comment="排序值")
    remark: Mapped[str | None] = mapped_column(String(1000), comment="备注")
    created_by: Mapped[str | None] = mapped_column(String(64), comment="创建人")
    created_at: Mapped[object | None] = mapped_column(DateTime, server_default=func.current_timestamp(), comment="创建时间")
    updated_at: Mapped[object | None] = mapped_column(
        DateTime,
        server_default=func.current_timestamp(),
        onupdate=func.current_timestamp(),
        comment="更新时间",
    )

    def to_dict(self) -> dict:
        def format_time(dt):
            if dt is None:
                return None
            return dt.strftime("%Y-%m-%d %H:%M:%S")

        codes = self.target_codes if isinstance(self.target_codes, list) else []
        return {
            "id": self.id,
            "discovery_id": self.discovery_id,
            "project_code": self.project_code,
            "experiment_id": self.experiment_id,
            "target_name": self.target_name,
            "target_codes": codes,
            "study_type": self.study_type,
            "pm": self.pm,
            "mouse_strain_category": self.mouse_strain_category,
            "mouse_strain": self.mouse_strain,
            "cage_position": self.cage_position,
            "mouse_count": self.mouse_count,
            "mouse_nos": self.mouse_nos,
            "serum_titer": self.serum_titer,
            "immune_antigen": self.immune_antigen,
            "screening_methods": [part for part in (self.screening_methods or "").split(",") if part],
            "screening_antigen": self.screening_antigen,
            "prior_screening": self.prior_screening,
            "prior_screening_images": self.prior_screening_images or [],
            "target_batch_no": self.target_batch_no,
            "positive_cell_count": self.positive_cell_count,
            "plate_nos": self.plate_nos,
            "harvest_date": self.harvest_date,
            "boost_date": self.boost_date,
            "boost_antigen": self.boost_antigen,
            "boost_cells": self.boost_cells,
            "owner": self.owner,
            "immune_owner": self.immune_owner,
            "cell_collector": self.cell_collector,
            "status": [part for part in (self.status or "").split(",") if part],
            "priority": self.priority,
            "sort_order": self.sort_order,
            "remark": self.remark,
            "created_by": self.created_by,
            "created_at": format_time(self.created_at),
            "updated_at": format_time(self.updated_at),
        }


class DiscoveryPhageSource(Base):
    __tablename__ = "discovery_phage_source"
    __log_label__ = "噬菌体来源"
    __audit_label__ = ("project_code", "target_name")
    __table_args__ = (
        UniqueConstraint("source_library_order_id", name="uk_discovery_phage_source_library_order"),
        Index("idx_discovery_phage_source_target", "target_name"),
        Index("idx_discovery_phage_source_strain", "mouse_strain"),
        {"comment": "抗体发现噬菌体来源"},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True, comment="主键ID")
    source_library_order_id: Mapped[str | None] = mapped_column(String(32), comment="来源文库工单号")
    display_handoff_status: Mapped[str | None] = mapped_column(String(16), comment="展示交接状态")
    project_code: Mapped[str] = mapped_column(String(64), nullable=False, comment="项目编号")
    target_name: Mapped[str | None] = mapped_column(String(255), comment="靶点")
    target_type: Mapped[str | None] = mapped_column(String(128), comment="靶点类型")
    pm: Mapped[str | None] = mapped_column(String(128), comment="PM")
    mouse_strain: Mapped[str | None] = mapped_column(String(255), comment="小鼠品系")
    harvest_date: Mapped[str | None] = mapped_column(DateString, comment="剖鼠日期")
    created_by: Mapped[str | None] = mapped_column(String(64), comment="创建人")
    created_at: Mapped[datetime | None] = mapped_column(DateTime, server_default=func.current_timestamp(), comment="创建时间")
    updated_at: Mapped[datetime | None] = mapped_column(
        DateTime, server_default=func.current_timestamp(), onupdate=func.current_timestamp(), comment="更新时间"
    )


@event.listens_for(DiscoveryPhageSource, "init")
def _default_phage_handoff_status(_target, _args, kwargs) -> None:
    """列上没有库默认值。新建没写状态时仍是待交接；从库里读出的空值保持空。"""
    kwargs.setdefault("display_handoff_status", "pending")


class DiscoveryPhageLibrary(Base):
    __tablename__ = "discovery_phage_library"
    __log_label__ = "噬菌体文库构建数据"
    __audit_label__ = ("source_library_order_id", "library_code")
    __table_args__ = (
        UniqueConstraint("source_library_order_id", name="uk_phage_library_order"),
        UniqueConstraint("source_id", "library_code", name="uk_phage_library_source_code"),
        Index("idx_phage_library_source", "source_id"),
        {"comment": "抗体发现噬菌体文库构建数据"},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True, comment="主键ID")
    source_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("discovery_phage_source.id", name="fk_phage_library_source", ondelete="CASCADE"),
        nullable=False, comment="噬菌体来源ID",
    )
    source_library_order_id: Mapped[str | None] = mapped_column(String(32), comment="来源文库工单号")
    library_code: Mapped[str | None] = mapped_column(String(64), comment="建库编号")
    effective_library_size: Mapped[str | None] = mapped_column(String(64), comment="有效库容")
    library_completed_at: Mapped[datetime | None] = mapped_column(DateTime, comment="建库完成时间")
    handed_by: Mapped[str | None] = mapped_column(String(64), comment="交接人")
    handed_at: Mapped[datetime | None] = mapped_column(DateTime, comment="交接时间")
    created_by: Mapped[str | None] = mapped_column(String(64), comment="创建人")
    created_at: Mapped[datetime | None] = mapped_column(DateTime, server_default=func.current_timestamp(), comment="创建时间")
    updated_at: Mapped[datetime | None] = mapped_column(
        DateTime, server_default=func.current_timestamp(), onupdate=func.current_timestamp(), comment="更新时间"
    )


class DiscoveryPhage(Base):
    __tablename__ = "discovery_phage"
    __log_label__ = "噬菌体产生数据"
    __audit_label__ = ("phage_code",)
    __table_args__ = (
        Index("idx_discovery_phage_source", "source_id"),
        Index("idx_discovery_phage_library", "library_id"),
        Index("idx_discovery_phage_status", "project_status"),
        {"comment": "抗体发现噬菌体产生数据"},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True, comment="主键ID")
    source_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("discovery_phage_source.id", name="fk_discovery_phage_source", ondelete="CASCADE"),
        nullable=False, comment="噬菌体来源ID",
    )
    library_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("discovery_phage_library.id", name="fk_discovery_phage_library", ondelete="SET NULL"),
        comment="噬菌体文库构建数据ID",
    )
    phage_code: Mapped[str | None] = mapped_column(String(128), comment="噬菌体实验号")
    experiment_type: Mapped[str | None] = mapped_column(String(255), comment="实验类型")
    objective: Mapped[str | None] = mapped_column(String(1000), comment="目标")
    project_level: Mapped[str | None] = mapped_column(String(128), comment="项目等级")
    owner: Mapped[str | None] = mapped_column(String(128), comment="负责人")
    panning_time: Mapped[datetime | None] = mapped_column(DateTime, comment="淘洗时间")
    panning_antigen: Mapped[str | None] = mapped_column(String(1000), comment="淘洗抗原")
    panning_io: Mapped[str | None] = mapped_column(String(1000), comment="淘洗投入产出")
    positive_rate: Mapped[str | None] = mapped_column(String(128), comment="检测阳性率")
    detection_qc: Mapped[list[dict] | None] = mapped_column(JSON, comment="检测质控")
    sequencing_qc: Mapped[list[dict] | None] = mapped_column(JSON, comment="质控")
    submit_sample_name: Mapped[str | None] = mapped_column(String(255), comment="送测样品名称")
    submit_date: Mapped[str | None] = mapped_column(DateString, comment="送测日期")
    remark: Mapped[str | None] = mapped_column(String(1000), comment="备注")
    ngs_round: Mapped[str | None] = mapped_column(String(128), comment="NGS送测淘洗轮数")
    ngs_batch: Mapped[str | None] = mapped_column(String(255), comment="NGS样品批次")
    ngs_concentration: Mapped[Decimal | None] = mapped_column(Numeric(16, 4), comment="NGS样品浓度（ng/ul）")
    ngs_date: Mapped[str | None] = mapped_column(DateString, comment="交接日期")
    ngs_qc: Mapped[list[dict] | None] = mapped_column(JSON, comment="NGS质控结论")
    project_status: Mapped[str | None] = mapped_column(String(128), comment="项目运行状态")
    created_by: Mapped[str | None] = mapped_column(String(64), comment="创建人")
    created_at: Mapped[datetime | None] = mapped_column(DateTime, server_default=func.current_timestamp(), comment="创建时间")
    updated_at: Mapped[datetime | None] = mapped_column(
        DateTime, server_default=func.current_timestamp(), onupdate=func.current_timestamp(), comment="更新时间"
    )


class DiscoverySynthesisOrder(Base):
    __tablename__ = "discovery_synthesis_order"
    __log_label__ = "合成与验证"
    __audit_label__ = ("experiment_id", "project_code", "synthesis_order_id")
    __table_args__ = (
        UniqueConstraint("synthesis_order_id", name="uk_discovery_synthesis_order_id"),
        UniqueConstraint("source_one_type", "source_one_id", name="uk_discovery_synthesis_order_source_one"),
        {"comment": "抗体发现合成与验证单"},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True, comment="主键ID")
    synthesis_order_id: Mapped[str] = mapped_column(String(32), nullable=False, comment="系统单号")
    source_one_type: Mapped[str | None] = mapped_column(String(16), comment="外部来源类型")
    source_one_id: Mapped[int | None] = mapped_column(BigInteger, comment="外部来源记录ID")
    source_snapshot: Mapped[dict | None] = mapped_column(JSON, comment="外部来源当前值快照")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="待下单", comment="状态")
    priority: Mapped[str] = mapped_column(String(32), nullable=False, default="正常", comment="优先级")
    sort_order: Mapped[int | None] = mapped_column(Integer, comment="排序值")
    order_kind: Mapped[str] = mapped_column(String(32), nullable=False, default="常规合成", comment="订单性质")
    supply_mode: Mapped[str] = mapped_column(String(32), nullable=False, default="合成到货", comment="供应方式")
    target_name: Mapped[str | None] = mapped_column(String(128), comment="靶点名称")
    target_codes: Mapped[list[str] | None] = mapped_column(JSON, comment="靶点编号列表")
    target_type: Mapped[str | None] = mapped_column(String(64), comment="靶点类型")
    target_color: Mapped[str | None] = mapped_column(String(16), comment="靶点颜色标记")
    mouse_strain: Mapped[str | None] = mapped_column(String(128), comment="小鼠品系")
    selection_method: Mapped[str | None] = mapped_column(String(128), comment="挑选方式")
    is_rechoose: Mapped[str | None] = mapped_column(String(16), comment="是否补挑")
    synthesis_code: Mapped[str | None] = mapped_column(String(64), comment="送测转码")
    order_no: Mapped[str | None] = mapped_column(String(64), comment="合成订单号")
    synthetic_corp: Mapped[str | None] = mapped_column(String(64), comment="合成公司")
    synthetic_count: Mapped[int | None] = mapped_column(Integer, comment="合成个数")
    synthetic_date: Mapped[str | None] = mapped_column(DateString, comment="合成日期")
    order_sender: Mapped[str | None] = mapped_column(String(128), comment="下单人")
    arrival_count: Mapped[int | None] = mapped_column(Integer, comment="发货个数")
    arrival_date: Mapped[str | None] = mapped_column(DateString, comment="发货日期")
    tracking_number: Mapped[str | None] = mapped_column(Text, comment="快递单号")
    shipping_date: Mapped[str | None] = mapped_column(DateString, comment="首次上清实际发货日期")
    shipping_checked_at: Mapped[datetime | None] = mapped_column(DateTime, comment="发货补查时间")
    supernatant_checked_at: Mapped[object | None] = mapped_column(DateTime, comment="上清补查时间")
    affinity_status: Mapped[str | None] = mapped_column(String(32), comment="亲和力检测状态")
    affinity_owner: Mapped[str | None] = mapped_column(String(64), comment="亲和力人员")
    flow_date: Mapped[str | None] = mapped_column(DateString, comment="流式日期")
    flow_status: Mapped[str | None] = mapped_column(String(32), comment="流式检测状态")
    flow_recheck: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("0"), comment="流式重检勾选"
    )
    flow_recheck_note: Mapped[str | None] = mapped_column(String(500), comment="流式重检备注")
    flow_detect_item: Mapped[str | None] = mapped_column(String(200), comment="检测项目")
    flow_tumor_line: Mapped[str | None] = mapped_column(String(200), comment="肿瘤细胞系")
    flow_has_cell: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("0"), comment="是否有细胞"
    )
    flow_plan_date: Mapped[str | None] = mapped_column(DateString, comment="计划检测日期")
    flow_plan_history: Mapped[list[str] | None] = mapped_column(JSON(none_as_null=True), comment="历次重检前的计划日期")
    flow_plan_date_next: Mapped[str | None] = mapped_column(
        DateString, comment="需重检后另记的计划检测日期"
    )
    flow_redetect: Mapped[bool | None] = mapped_column(
        Boolean, nullable=True, comment="点过太阳要求重新检测"
    )
    assay_only: Mapped[str | None] = mapped_column(
        String(16), comment="交接指定只检测流式或只检测亲和力"
    )
    affinity_date: Mapped[str | None] = mapped_column(DateString, comment="亲和力日期")
    affinity_result: Mapped[str | None] = mapped_column(String(32), comment="亲和力结果")
    owner: Mapped[str | None] = mapped_column(String(64), comment="负责人")
    owner_claimed_at: Mapped[object | None] = mapped_column(DateTime, comment="负责人认领时间")
    batch_label: Mapped[str | None] = mapped_column(String(255), comment="工单批次")
    synthesis_remark: Mapped[str | None] = mapped_column(String(1000), comment="合成备注")
    flow_note: Mapped[str | None] = mapped_column(String(500), comment="流式说明")
    report_reason: Mapped[str | None] = mapped_column(String(500), comment="未出原因")
    remark: Mapped[str | None] = mapped_column(String(1000), comment="备注")
    transient_cell_line: Mapped[str | None] = mapped_column(String(200), comment="瞬转细胞系")
    tumor_cell_line: Mapped[str | None] = mapped_column(String(200), comment="肿瘤细胞系")
    eng_type: Mapped[str | None] = mapped_column(String(128), comment="改造类型")
    eng_method: Mapped[str | None] = mapped_column(String(128), comment="改造方式")
    eng_parent_seq: Mapped[str | None] = mapped_column(String(500), comment="改造序列或母本")
    eng_requirement: Mapped[str | None] = mapped_column(String(1000), comment="改造要求")
    eng_result: Mapped[str | None] = mapped_column(String(500), comment="改造结果")
    strategy_url: Mapped[str | None] = mapped_column(String(1000), comment="策略地址")
    project_code: Mapped[str | None] = mapped_column(String(64), comment="项目管理编号")
    experiment_id: Mapped[str | None] = mapped_column(String(64), comment="实验号")
    study_type: Mapped[str | None] = mapped_column(String(64), comment="课题类型")
    pm: Mapped[str | None] = mapped_column(String(64), comment="PM")
    created_by: Mapped[str | None] = mapped_column(String(64), comment="创建人")
    created_at: Mapped[object | None] = mapped_column(DateTime, server_default=func.current_timestamp(), comment="创建时间")
    updated_at: Mapped[object | None] = mapped_column(
        DateTime,
        server_default=func.current_timestamp(),
        onupdate=func.current_timestamp(),
        comment="更新时间",
    )

    def reset_shipping(self) -> None:
        """订单或公司变更时清理原包裹数据，保留独立填入的发货日期。"""
        if self.shipping_date and self.arrival_date == self.shipping_date:
            self.arrival_date = None
        self.shipping_date = self.tracking_number = self.shipping_checked_at = None

    def to_dict(self) -> dict:
        def format_time(dt):
            if dt is None:
                return None
            return dt.strftime("%Y-%m-%d %H:%M:%S")

        codes = self.target_codes if isinstance(self.target_codes, list) else []
        snapshot = self.source_snapshot if isinstance(self.source_snapshot, dict) else {}
        return {
            "id": self.id,
            "synthesis_order_id": self.synthesis_order_id,
            "source_one_type": self.source_one_type,
            "source_one_id": self.source_one_id,
            "source_snapshot": snapshot,
            "status": self.status,
            "priority": self.priority,
            "sort_order": self.sort_order,
            "order_kind": self.order_kind,
            "supply_mode": self.supply_mode,
            "target_name": self.target_name,
            "target_codes": codes,
            "target_type": self.target_type,
            "target_color": self.target_color,
            "mouse_strain": self.mouse_strain,
            "selection_method": self.selection_method,
            "is_rechoose": self.is_rechoose,
            "synthesis_code": self.synthesis_code,
            "order_no": self.order_no,
            "synthetic_corp": self.synthetic_corp,
            "synthetic_count": self.synthetic_count,
            "synthetic_date": self.synthetic_date,
            "order_sender": self.order_sender,
            "tracking_number": self.tracking_number,
            "shipping_date": self.shipping_date,
            "arrival_count": self.arrival_count,
            "arrival_date": self.arrival_date,
            "supernatant_checked_at": format_time(self.supernatant_checked_at),
            "affinity_status": self.affinity_status,
            "affinity_owner": self.affinity_owner,
            "flow_date": self.flow_date,
            "flow_status": self.flow_status,
            "flow_recheck": bool(self.flow_recheck),
            "flow_recheck_note": self.flow_recheck_note,
            "flow_detect_item": self.flow_detect_item,
            "flow_tumor_line": self.flow_tumor_line,
            "flow_has_cell": bool(self.flow_has_cell),
            "flow_plan_date": self.flow_plan_date,
            "flow_plan_history": self.flow_plan_history or [],
            "flow_plan_date_next": self.flow_plan_date_next,
            "flow_redetect": True if self.flow_redetect else None,
            "assay_only": self.assay_only,
            "affinity_date": self.affinity_date,
            "affinity_result": self.affinity_result,
            "owner": self.owner,
            "owner_claimed_at": format_time(self.owner_claimed_at),
            "batch_label": self.batch_label,
            "synthesis_remark": self.synthesis_remark,
            "flow_note": self.flow_note,
            "report_reason": self.report_reason,
            "remark": self.remark,
            "transient_cell_line": self.transient_cell_line,
            "tumor_cell_line": self.tumor_cell_line,
            "eng_type": self.eng_type,
            "eng_method": self.eng_method,
            "eng_parent_seq": self.eng_parent_seq,
            "eng_requirement": self.eng_requirement,
            "eng_result": self.eng_result,
            "strategy_url": self.strategy_url,
            "project_code": self.project_code,
            "experiment_id": self.experiment_id,
            "study_type": self.study_type,
            "pm": self.pm,
            "created_by": self.created_by,
            "created_at": format_time(self.created_at),
            "updated_at": format_time(self.updated_at),
        }


class DiscoveryAffinityDetection(Base):
    __tablename__ = "discovery_affinity_detection"
    __log_label__ = "亲和力检测"
    __audit_label__ = ("experiment_project_code", "target_name")
    __table_args__ = {"comment": "亲和力检测订单及排班"}

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True, comment="主键ID")
    target_name: Mapped[str] = mapped_column(String(255), comment="靶点名称")
    project_group_code: Mapped[str | None] = mapped_column(String(128), comment="项目集编号")
    experiment_project_code: Mapped[str | None] = mapped_column(String(128), comment="实验项目编号")
    notebook_no: Mapped[str | None] = mapped_column(String(128), comment="记录本号")
    is_customer_project: Mapped[bool | None] = mapped_column(Boolean, comment="是否客户项目")
    created_by: Mapped[str] = mapped_column(String(128), comment="创建人")
    experiment_type: Mapped[str | None] = mapped_column(String(128), comment="实验类型")
    experiment_category: Mapped[str | None] = mapped_column(String(255), comment="实验详细分类")
    sample_count: Mapped[int | None] = mapped_column(Integer, comment="样本数量")
    analysis_requirements: Mapped[str | None] = mapped_column(Text, comment="分析需求")
    project_status: Mapped[str | None] = mapped_column(String(64), comment="项目状态")
    ordered_at: Mapped[datetime] = mapped_column(DateTime, comment="下单时间")
    instrument: Mapped[str | None] = mapped_column(String(128), comment="使用机器")
    project_level: Mapped[str | None] = mapped_column(String(64), comment="项目级别")
    pm: Mapped[str | None] = mapped_column(String(128), comment="PM")
    group_task_code: Mapped[str | None] = mapped_column(String(128), comment="集任务编号")
    group_task_name: Mapped[str | None] = mapped_column(String(255), comment="集任务名称")
    sd: Mapped[str | None] = mapped_column(String(128), comment="SD")
    experiment_description: Mapped[str | None] = mapped_column(Text, comment="实验描述")
    started_at: Mapped[datetime | None] = mapped_column(DateTime, comment="开始时间")
    ended_at: Mapped[datetime | None] = mapped_column(DateTime, comment="结束时间")
    experiment_owner: Mapped[str | None] = mapped_column(String(64), comment="实验负责人")
    experimenter: Mapped[str | None] = mapped_column(String(255), comment="实验员")
    experiment_project_category: Mapped[str | None] = mapped_column(String(64), comment="实验项目分类")
    is_repeat: Mapped[bool] = mapped_column(Boolean, server_default=text("0"), comment="是否重复")
    remark: Mapped[str | None] = mapped_column(Text, comment="备注")
    version: Mapped[int] = mapped_column(Integer, server_default=text("1"), comment="记录版本")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.current_timestamp(), comment="创建时间")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.current_timestamp(), onupdate=func.current_timestamp(), comment="更新时间"
    )


class DiscoveryAffinityFile(Base):
    __tablename__ = "discovery_affinity_file"
    __log_label__ = "亲和力检测附件"
    __audit_label__ = ("original_name",)
    __table_args__ = (
        Index("idx_affinity_file_detection", "detection_id", "kind", "removed_at"),
        {"comment": "亲和力检测附件"},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True, comment="主键ID")
    detection_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("discovery_affinity_detection.id", name="fk_affinity_file_detection"), comment="亲和力检测ID"
    )
    kind: Mapped[str] = mapped_column(String(16), comment="订单附件order或实验结果result")
    original_name: Mapped[str] = mapped_column(String(255), comment="原文件名")
    storage_path: Mapped[str] = mapped_column(String(2048), comment="本地相对路径或 OSS 路径")
    byte_size: Mapped[int] = mapped_column(BigInteger, comment="文件大小")
    uploaded_by: Mapped[str] = mapped_column(String(128), comment="上传人")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.current_timestamp(), comment="上传时间")
    removed_at: Mapped[datetime | None] = mapped_column(DateTime, comment="移除时间")


class DiscoverySynthesisFile(Base):
    __tablename__ = "discovery_synthesis_file"
    __log_label__ = "合成验证文件"
    __audit_label__ = ("original_name",)
    __table_args__ = (
        Index("idx_discovery_synthesis_file_order_id", "order_id"),
        {"comment": "合成与验证附件"},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True, comment="主键ID")
    order_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("discovery_synthesis_order.id", name="fk_discovery_synthesis_file_order"),
        nullable=False,
        comment="合成工单ID",
    )
    file_kind: Mapped[str] = mapped_column(String(16), nullable=False, comment="文件类型")
    original_name: Mapped[str] = mapped_column(String(255), nullable=False, comment="原文件名")
    storage_path: Mapped[str] = mapped_column(String(1024), nullable=False, comment="存储路径")
    mime_type: Mapped[str | None] = mapped_column(String(128), comment="文件MIME")
    byte_size: Mapped[int] = mapped_column(BigInteger, nullable=False, comment="文件大小")
    uploaded_by: Mapped[str | None] = mapped_column(String(64), comment="上传人")
    created_at: Mapped[datetime | None] = mapped_column(
        DateTime, server_default=func.current_timestamp(), comment="上传时间"
    )

    def to_dict(self) -> dict:
        created = self.created_at.strftime("%Y-%m-%d %H:%M:%S") if self.created_at else None
        return {
            "id": self.id,
            "order_id": self.order_id,
            "file_kind": self.file_kind,
            "original_name": self.original_name,
            "storage_path": self.storage_path,
            "mime_type": self.mime_type,
            "byte_size": self.byte_size,
            "uploaded_by": self.uploaded_by,
            "created_at": created,
        }


class DiscoveryCellBank(Base):
    __tablename__ = "discovery_cell_bank"
    __log_label__ = "发现留存细胞"
    __audit_label__ = ("cell_kind",)
    __table_args__ = (
        Index("idx_discovery_cell_bank_workbench_id", "workbench_id"),
        {"comment": "抗体发现留存细胞冻存"},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True, comment="主键ID")
    workbench_id: Mapped[int] = mapped_column(BigInteger, nullable=False, comment="发现安排ID")
    discovery_id: Mapped[str | None] = mapped_column(String(32), comment="发现安排号")
    cell_kind: Mapped[str] = mapped_column(String(32), nullable=False, comment="细胞类型")
    mouse_nos: Mapped[str | None] = mapped_column(String(1000), comment="鼠号")
    tube_count: Mapped[int | None] = mapped_column(Integer, comment="管数")
    cell_count: Mapped[str | None] = mapped_column(String(64), comment="细胞量")
    volume: Mapped[str | None] = mapped_column(String(64), comment="体积")
    box_location: Mapped[str | None] = mapped_column(String(128), comment="冻存位置")
    frozen_on: Mapped[str | None] = mapped_column(DateString, comment="冻存日期")
    operator: Mapped[str | None] = mapped_column(String(64), comment="操作人")
    checked_out_on: Mapped[str | None] = mapped_column(DateString, comment="出库日期")
    checked_out_by: Mapped[str | None] = mapped_column(String(64), comment="出库人")
    remark: Mapped[str | None] = mapped_column(String(500), comment="备注")
    created_by: Mapped[str | None] = mapped_column(String(64), comment="创建人")
    created_at: Mapped[object | None] = mapped_column(DateTime, server_default=func.current_timestamp(), comment="创建时间")

    def to_dict(self) -> dict:
        created = self.created_at.strftime("%Y-%m-%d %H:%M:%S") if self.created_at else None
        return {
            "id": self.id,
            "workbench_id": self.workbench_id,
            "discovery_id": self.discovery_id,
            "cell_kind": self.cell_kind,
            "mouse_nos": self.mouse_nos,
            "tube_count": self.tube_count,
            "cell_count": self.cell_count,
            "volume": self.volume,
            "box_location": self.box_location,
            "frozen_on": self.frozen_on,
            "operator": self.operator,
            "checked_out_on": self.checked_out_on,
            "checked_out_by": self.checked_out_by,
            "remark": self.remark,
            "created_by": self.created_by,
            "created_at": created,
        }


class DiscoveryNgsRun(Base):
    __tablename__ = "discovery_ngs_run"
    __log_label__ = "NGS测序"
    __audit_label__ = ("ngs_run_id", "library_code")
    __table_args__ = (
        UniqueConstraint("ngs_run_id", name="uk_discovery_ngs_run_id"),
        UniqueConstraint("synthesis_order_id", name="uk_discovery_ngs_run_synthesis_order"),
        Index("idx_discovery_ngs_run_library_order", "source_library_order_id"),
        Index("idx_discovery_ngs_run_library_code", "library_code"),
        Index("idx_discovery_ngs_run_status", "status"),
        Index("idx_discovery_ngs_run_sequencing_date", "sequencing_date"),
        {"comment": "NGS测序"},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True, comment="主键ID")
    ngs_run_id: Mapped[str] = mapped_column(String(32), nullable=False, comment="测序单号")
    sample_library: Mapped[str] = mapped_column(String(16), nullable=False, comment="样品库")
    status: Mapped[str] = mapped_column(String(16), nullable=False, comment="状态")
    source_library_order_id: Mapped[str | None] = mapped_column(String(32), comment="来源文库工单号")
    library_code: Mapped[str | None] = mapped_column(String(64), comment="建库编号")
    screening_library_code: Mapped[str | None] = mapped_column(String(64), comment="筛选库建库编号")
    target_name: Mapped[str | None] = mapped_column(String(128), comment="靶点名称")
    target_codes: Mapped[list[str] | None] = mapped_column(JSON, comment="靶点编号列表")
    project_code: Mapped[str | None] = mapped_column(String(64), comment="项目编号")
    project_level: Mapped[str | None] = mapped_column(String(64), comment="项目级别")
    study_type: Mapped[str | None] = mapped_column(String(64), comment="课题类型")
    pm: Mapped[str | None] = mapped_column(String(64), comment="PM")
    mouse_strain: Mapped[str | None] = mapped_column(String(128), comment="小鼠品系")
    antigen_tag: Mapped[str | None] = mapped_column(String(64), comment="标签形式")
    immunogen: Mapped[str | None] = mapped_column(String(1000), comment="具体免疫原")
    cell_count: Mapped[str | None] = mapped_column(String(1000), comment="细胞数量")
    library_checked: Mapped[str | None] = mapped_column(String(128), comment="建库测序核对")
    sequencing_library_checked: Mapped[str | None] = mapped_column(String(128), comment="测序库核对")
    load_note: Mapped[str | None] = mapped_column(String(255), comment="上库备注")
    library_instrument_on: Mapped[str | None] = mapped_column(DateString, comment="建库上机日期")
    sequencing_date: Mapped[str | None] = mapped_column(DateString, comment="测序上机日期")
    instrument_no: Mapped[str | None] = mapped_column(String(64), comment="仪器号")
    dissociation_buffer: Mapped[str | None] = mapped_column(String(255), comment="解离液")
    screening_antigen: Mapped[str | None] = mapped_column(String(1000), comment="筛选抗原")
    batch_name: Mapped[str | None] = mapped_column(String(128), comment="批次号")
    synthesis_code: Mapped[str | None] = mapped_column(String(64), comment="送合成转码")
    synthesis_order_id: Mapped[str | None] = mapped_column(String(32), comment="合成与验证单号")
    rna_location: Mapped[str | None] = mapped_column(String(255), comment="RNA冻存位置")
    cdna_location: Mapped[str | None] = mapped_column(String(255), comment="cDNA冻存位置")
    library_location: Mapped[str | None] = mapped_column(String(255), comment="库冻存位置")
    sample_source: Mapped[str | None] = mapped_column(String(32), comment="样品来源")
    screening_goal: Mapped[str | None] = mapped_column(String(1000), comment="筛选目标")
    fragment_size: Mapped[str | None] = mapped_column(String(32), comment="片段大小")
    barcode: Mapped[str | None] = mapped_column(String(64), comment="barcode")
    i7_name: Mapped[str | None] = mapped_column(String(128), comment="i7名称")
    i7_sequence: Mapped[str | None] = mapped_column(String(64), comment="i7序列")
    i5_name: Mapped[str | None] = mapped_column(String(128), comment="i5名称")
    i5_sequence: Mapped[str | None] = mapped_column(String(64), comment="i5序列")
    sequenced: Mapped[str | None] = mapped_column(String(16), comment="是否已测序")
    owner: Mapped[str | None] = mapped_column(String(64), comment="负责人")
    group_name: Mapped[str | None] = mapped_column(String(1000), comment="分组名")
    remark: Mapped[str | None] = mapped_column(String(1000), comment="备注")
    created_by: Mapped[str | None] = mapped_column(String(64), comment="创建人")
    created_at: Mapped[object | None] = mapped_column(DateTime, server_default=func.current_timestamp(), comment="创建时间")
    updated_at: Mapped[object | None] = mapped_column(
        DateTime,
        server_default=func.current_timestamp(),
        onupdate=func.current_timestamp(),
        comment="更新时间",
    )

    def to_dict(self) -> dict:
        def format_time(dt):
            if dt is None:
                return None
            return dt.strftime("%Y-%m-%d %H:%M:%S")

        codes = self.target_codes if isinstance(self.target_codes, list) else []
        return {
            "id": self.id,
            "ngs_run_id": self.ngs_run_id,
            "sample_library": self.sample_library,
            "status": self.status,
            "source_library_order_id": self.source_library_order_id,
            "library_code": self.library_code,
            "screening_library_code": self.screening_library_code,
            "target_name": self.target_name,
            "target_codes": codes,
            "project_code": self.project_code,
            "project_level": self.project_level,
            "study_type": self.study_type,
            "pm": self.pm,
            "mouse_strain": self.mouse_strain,
            "antigen_tag": self.antigen_tag,
            "immunogen": self.immunogen,
            "cell_count": self.cell_count,
            "library_checked": self.library_checked,
            "sequencing_library_checked": self.sequencing_library_checked,
            "load_note": self.load_note,
            "library_instrument_on": self.library_instrument_on,
            "sequencing_date": self.sequencing_date,
            "instrument_no": self.instrument_no,
            "dissociation_buffer": self.dissociation_buffer,
            "screening_antigen": self.screening_antigen,
            "batch_name": self.batch_name,
            "synthesis_code": self.synthesis_code,
            "synthesis_order_id": self.synthesis_order_id,
            "rna_location": self.rna_location,
            "cdna_location": self.cdna_location,
            "library_location": self.library_location,
            "sample_source": self.sample_source,
            "screening_goal": self.screening_goal,
            "fragment_size": self.fragment_size,
            "barcode": self.barcode,
            "i7_name": self.i7_name,
            "i7_sequence": self.i7_sequence,
            "i5_name": self.i5_name,
            "i5_sequence": self.i5_sequence,
            "sequenced": self.sequenced,
            "owner": self.owner,
            "group_name": self.group_name,
            "remark": self.remark,
            "created_by": self.created_by,
            "created_at": format_time(self.created_at),
            "updated_at": format_time(self.updated_at),
        }


class DiscoveryLegacyWorkbench(Base):
    __tablename__ = "discovery_legacy_workbench"
    __log_label__ = "发现旧工作台"
    __audit_label__ = ("target_name", "run_on", "source_row_no")
    __table_args__ = (
        UniqueConstraint("source_row_no", name="uk_discovery_legacy_workbench_source_row"),
        Index("idx_discovery_legacy_workbench_target", "target_name"),
        Index("idx_discovery_legacy_workbench_run_on", "run_on"),
        Index("idx_discovery_legacy_workbench_mouse_type", "mouse_type"),
        Index("idx_discovery_legacy_workbench_pm", "pm"),
        {"comment": "千鼠万抗 Beacon 上机旧表"},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True, comment="主键ID")
    source_row_no: Mapped[int] = mapped_column(Integer, nullable=False, comment="源表行号")
    project_level: Mapped[str | None] = mapped_column(String(64), comment="项目等级")
    project_code: Mapped[str | None] = mapped_column(String(64), comment="项目编号")
    target_name: Mapped[str | None] = mapped_column(String(128), comment="靶点")
    grade: Mapped[str | None] = mapped_column(String(32), comment="级别")
    run_on: Mapped[str | None] = mapped_column(String(32), comment="上机日期")
    mouse_type: Mapped[str | None] = mapped_column(String(128), comment="鼠型")
    screening_method: Mapped[str | None] = mapped_column(String(64), comment="筛选方式")
    pm: Mapped[str | None] = mapped_column(String(64), comment="PM")
    mouse_count: Mapped[str | None] = mapped_column(String(32), comment="只数")
    immune_antigen: Mapped[str | None] = mapped_column(String(1000), comment="免疫用抗原")
    mouse_id: Mapped[str | None] = mapped_column(String(1000), comment="小鼠ID")
    serum_titer: Mapped[str | None] = mapped_column(String(500), comment="血清效价")
    boost_time: Mapped[str | None] = mapped_column(String(64), comment="冲击免疫时间")
    titer_cell_provider: Mapped[str | None] = mapped_column(String(64), comment="效价冲击细胞提供人")
    boost_method: Mapped[str | None] = mapped_column(String(500), comment="冲击免方式")
    spleen_method: Mapped[str | None] = mapped_column(String(255), comment="脾脏处理方式")
    run_cell_provider: Mapped[str | None] = mapped_column(String(500), comment="上机细胞/提供人")
    screening_antigen: Mapped[str | None] = mapped_column(String(1000), comment="筛选抗原")
    positive_cell_count: Mapped[str | None] = mapped_column(String(1000), comment="阳性细胞数")
    plate_no: Mapped[str | None] = mapped_column(String(500), comment="板号")
    corrected_plate_no: Mapped[str | None] = mapped_column(String(500), comment="校正板号")
    rna: Mapped[str | None] = mapped_column(String(255), comment="RNA")
    cdna_stored: Mapped[str | None] = mapped_column(String(64), comment="cDNA板是否已入库")
    pcr_stored: Mapped[str | None] = mapped_column(String(32), comment="PCR板是否已入库")
    single_cell_owner: Mapped[str | None] = mapped_column(String(64), comment="单细胞负责人")
    remark: Mapped[str | None] = mapped_column(Text, comment="备注")
    sequencing_uploaded: Mapped[str | None] = mapped_column(String(32), comment="测序结果是否上传")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "source_row_no": self.source_row_no,
            "project_level": self.project_level,
            "project_code": self.project_code,
            "target_name": self.target_name,
            "grade": self.grade,
            "run_on": self.run_on,
            "mouse_type": self.mouse_type,
            "screening_method": self.screening_method,
            "pm": self.pm,
            "mouse_count": self.mouse_count,
            "immune_antigen": self.immune_antigen,
            "mouse_id": self.mouse_id,
            "serum_titer": self.serum_titer,
            "boost_time": self.boost_time,
            "titer_cell_provider": self.titer_cell_provider,
            "boost_method": self.boost_method,
            "spleen_method": self.spleen_method,
            "run_cell_provider": self.run_cell_provider,
            "screening_antigen": self.screening_antigen,
            "positive_cell_count": self.positive_cell_count,
            "plate_no": self.plate_no,
            "corrected_plate_no": self.corrected_plate_no,
            "rna": self.rna,
            "cdna_stored": self.cdna_stored,
            "pcr_stored": self.pcr_stored,
            "single_cell_owner": self.single_cell_owner,
            "remark": self.remark,
            "sequencing_uploaded": self.sequencing_uploaded,
        }


class TargetProjectStatistics(Base):
    __tablename__ = "target_project_statistics"
    __log_label__ = "分包统计"
    __audit_label__ = ("snum", "name", "mouse_type")
    __table_args__ = (
        UniqueConstraint("snum", "mouse_type", name="uk_snum_mouse_type"),
        Index("idx_target", "name"),
        Index("idx_project_status", "project_status"),
        {"comment": "靶点项目数据包统计表"},
    )

    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(mysql.BIGINT(unsigned=True), "mysql"),
        primary_key=True, autoincrement=True, comment="主键",
    )
    snum: Mapped[str] = mapped_column(String(100), nullable=False, comment="靶点编码")
    name: Mapped[str] = mapped_column(String(100), nullable=False, comment="靶点")
    mouse_type: Mapped[str] = mapped_column(String(20), nullable=False, comment="鼠型")
    human_binding_clone_count: Mapped[int] = mapped_column(
        mysql.INTEGER(unsigned=True), nullable=False, server_default=text("0"), comment="结合克隆数量（人）"
    )
    human_monkey_binding_clone_count: Mapped[int] = mapped_column(
        mysql.INTEGER(unsigned=True), nullable=False, server_default=text("0"), comment="结合克隆数量（人、猴）"
    )
    human_expected_package_count: Mapped[int] = mapped_column(
        mysql.INTEGER(unsigned=True), nullable=False, server_default=text("0"), comment="人预期数据包"
    )
    human_existing_package_count: Mapped[int] = mapped_column(
        mysql.INTEGER(unsigned=True), nullable=False, server_default=text("0"), comment="人现有数据包"
    )
    human_package_gap: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"), comment="人数据包缺口")
    human_monkey_expected_package_count: Mapped[int] = mapped_column(
        mysql.INTEGER(unsigned=True), nullable=False, server_default=text("0"), comment="人猴预期数据包"
    )
    human_monkey_existing_package_count: Mapped[int] = mapped_column(
        mysql.INTEGER(unsigned=True), nullable=False, server_default=text("0"), comment="人猴现有数据包"
    )
    human_monkey_package_gap: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0"), comment="人猴数据包缺口"
    )
    project_status: Mapped[str | None] = mapped_column(String(50), comment="课题状态")
    owner: Mapped[str | None] = mapped_column(String(64), comment="负责人")
    reminder: Mapped[str | None] = mapped_column(Text, comment="提示")
    pm_feedback: Mapped[str | None] = mapped_column(Text, comment="PM反馈信息")
    expedite: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("0"), comment="催加急"
    )
    immune_reopen: Mapped[str | None] = mapped_column(Text, comment="没有功能抗体需要开免疫")
    handler: Mapped[str | None] = mapped_column(String(64), comment="处理人")
    statistics_time: Mapped[datetime | None] = mapped_column(
        mysql.DATETIME(fsp=3), comment="最近一次成功统计或确认无记录的时间"
    )
    statistics_status: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default=text("'PENDING'"), comment="最近一次统计状态"
    )
    statistics_error: Mapped[str | None] = mapped_column(String(500), comment="最近一次失败原因")
    statistics_version: Mapped[int] = mapped_column(
        mysql.BIGINT(unsigned=True), nullable=False, server_default=text("0"), comment="领取任务时递增的版本"
    )
    immune_ongoing_count: Mapped[int | None] = mapped_column(mysql.INTEGER(unsigned=True), comment="进行中免疫数量")
    discovery_ongoing_count: Mapped[int | None] = mapped_column(mysql.INTEGER(unsigned=True), comment="在途发现任务数量")
    library_ongoing_count: Mapped[int | None] = mapped_column(mysql.INTEGER(unsigned=True), comment="在途建库工单数量")
    ngs_ongoing_count: Mapped[int | None] = mapped_column(mysql.INTEGER(unsigned=True), comment="未送合成的在途测序数量")
    transfection_ongoing_count: Mapped[int | None] = mapped_column(mysql.INTEGER(unsigned=True), comment="在途转染与表达数量")
    detection_ongoing_count: Mapped[int | None] = mapped_column(mysql.INTEGER(unsigned=True), comment="在途检测与合成数量")
    construction_ongoing_count: Mapped[int | None] = mapped_column(mysql.INTEGER(unsigned=True), comment="在途构建数量")
    synthesis_ongoing_count: Mapped[int | None] = mapped_column(mysql.INTEGER(unsigned=True), comment="待下单及合成中数量")
    affinity_pending_count: Mapped[int | None] = mapped_column(mysql.INTEGER(unsigned=True), comment="亲和力待检测数量")
    affinity_testing_count: Mapped[int | None] = mapped_column(mysql.INTEGER(unsigned=True), comment="亲和力检测中数量")
    one_run_pending_count: Mapped[int | None] = mapped_column(mysql.INTEGER(unsigned=True), comment="ONE 上机任务总数")
    progress_detail: Mapped[dict | None] = mapped_column(JSON, comment="Vita 在途任务状态分布")
    progress_updated_at: Mapped[datetime | None] = mapped_column(mysql.DATETIME(fsp=6), comment="Vita 在途统计最近成功时间")
    one_run_detail: Mapped[dict | None] = mapped_column(JSON, comment="ONE 上机状态分布及最近日期")
    one_run_updated_at: Mapped[datetime | None] = mapped_column(mysql.DATETIME(fsp=6), comment="ONE 上机统计最近成功时间")
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.current_timestamp(), comment="创建时间")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=func.current_timestamp(),
        onupdate=func.current_timestamp(),
        comment="更新时间",
    )

    def to_dict(self) -> dict:
        def format_time(dt):
            if dt is None:
                return None
            return dt.strftime("%Y-%m-%d %H:%M:%S")

        return {
            "id": self.id,
            "snum": self.snum,
            "name": self.name,
            "mouse_type": self.mouse_type,
            "human_binding_clone_count": self.human_binding_clone_count,
            "human_monkey_binding_clone_count": self.human_monkey_binding_clone_count,
            "human_expected_package_count": self.human_expected_package_count,
            "human_existing_package_count": self.human_existing_package_count,
            "human_package_gap": self.human_package_gap,
            "human_monkey_expected_package_count": self.human_monkey_expected_package_count,
            "human_monkey_existing_package_count": self.human_monkey_existing_package_count,
            "human_monkey_package_gap": self.human_monkey_package_gap,
            "project_status": self.project_status,
            "owner": self.owner,
            "reminder": self.reminder,
            "expedite": 1 if self.expedite else 0,
            "immune_reopen": self.immune_reopen,
            "handler": self.handler,
            "statistics_time": format_time(self.statistics_time),
            "statistics_status": self.statistics_status or "PENDING",
            "statistics_error": self.statistics_error,
            "statistics_version": self.statistics_version or 0,
            "immune_ongoing_count": self.immune_ongoing_count,
            "discovery_ongoing_count": self.discovery_ongoing_count,
            "library_ongoing_count": self.library_ongoing_count,
            "ngs_ongoing_count": self.ngs_ongoing_count,
            "transfection_ongoing_count": self.transfection_ongoing_count,
            "detection_ongoing_count": self.detection_ongoing_count,
            "construction_ongoing_count": self.construction_ongoing_count,
            "synthesis_ongoing_count": self.synthesis_ongoing_count,
            "affinity_pending_count": self.affinity_pending_count,
            "affinity_testing_count": self.affinity_testing_count,
            "one_run_pending_count": self.one_run_pending_count,
            "progress_updated_at": format_time(self.progress_updated_at),
            "one_run_updated_at": format_time(self.one_run_updated_at),
            "one_run_info": self.one_run_detail,
            "created_at": format_time(self.created_at),
            "updated_at": format_time(self.updated_at),
        }


class TargetProjectStatisticsFile(Base):
    __tablename__ = "target_project_statistics_file"
    __log_label__ = "分包统计材料信息"
    __audit_label__ = ("original_name",)
    __table_args__ = (
        Index("idx_target_project_statistics_file_stats_id", "stats_id"),
        {"comment": "分包统计材料信息附件"},
    )

    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(mysql.BIGINT(unsigned=True), "mysql"),
        primary_key=True, autoincrement=True, comment="主键",
    )
    stats_id: Mapped[int] = mapped_column(
        BigInteger().with_variant(mysql.BIGINT(unsigned=True), "mysql"),
        ForeignKey("target_project_statistics.id", name="fk_target_project_statistics_file_stats"),
        nullable=False,
        comment="分包统计ID",
    )
    original_name: Mapped[str] = mapped_column(String(255), nullable=False, comment="原文件名")
    storage_path: Mapped[str] = mapped_column(String(1024), nullable=False, comment="存储路径")
    mime_type: Mapped[str | None] = mapped_column(String(128), comment="文件MIME")
    byte_size: Mapped[int] = mapped_column(BigInteger, nullable=False, comment="文件大小")
    uploaded_by: Mapped[str | None] = mapped_column(String(64), comment="上传人")
    created_at: Mapped[datetime | None] = mapped_column(
        DateTime, server_default=func.current_timestamp(), comment="上传时间"
    )

    def to_dict(self) -> dict:
        created = self.created_at.strftime("%Y-%m-%d %H:%M:%S") if self.created_at else None
        return {
            "id": self.id,
            "stats_id": self.stats_id,
            "original_name": self.original_name,
            "mime_type": self.mime_type,
            "byte_size": self.byte_size,
            "uploaded_by": self.uploaded_by,
            "created_at": created,
        }

