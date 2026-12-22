from datetime import date, datetime

from sqlalchemy import BigInteger, Boolean, CHAR, Date, DateTime, ForeignKey, Index, Integer, JSON, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from db.session import Base

LIBRARY_PRIMER_REFERENCE_FIELDS = (
    ("h_forward_primer_id", "h_forward_primer_name", None),
    ("h_reverse_primer_id", "h_reverse_primer_name", None),
    ("k_forward_primer_id", "k_forward_primer_name", None),
    ("k_reverse_primer_id", "k_reverse_primer_name", None),
    ("l_forward_primer_id", "l_forward_primer_name", None),
    ("l_reverse_primer_id", "l_reverse_primer_name", None),
    ("i7_catalog_id", "i7_name", "i7_sequence"),
    ("i5_catalog_id", "i5_name", "i5_sequence"),
)
LIBRARY_PRIMER_ID_FIELDS = tuple(
    id_field for id_field, _, _ in LIBRARY_PRIMER_REFERENCE_FIELDS
)


def _format_value(value):
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(value, date):
        return value.isoformat()
    return value


class MolecularLibraryOrder(Base):
    __tablename__ = "molecular_library_order"
    __log_label__ = "文库工单"
    __audit_label__ = ("library_order_id",)
    __table_args__ = (
        UniqueConstraint("library_order_id", name="uk_molecular_library_order_id"),
        UniqueConstraint("library_code", name="uk_molecular_library_order_library_code"),
        Index("idx_molecular_library_order_source_discovery_id", "source_discovery_id"),
        {"comment": "文库构建工单"},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True, comment="主键ID")
    library_order_id: Mapped[str] = mapped_column(String(32), nullable=False, comment="系统工单号")
    library_code: Mapped[str | None] = mapped_column(String(64), comment="建库编号")
    source_discovery_id: Mapped[str | None] = mapped_column(String(32), comment="来源发现ID")
    source_project_code: Mapped[str | None] = mapped_column(String(64), comment="来源项目编号")
    study_type: Mapped[str | None] = mapped_column(String(64), comment="课题类型")
    source_experiment_type: Mapped[str | None] = mapped_column(String(64), comment="噬菌体实验类型")
    project_goal: Mapped[str | None] = mapped_column(String(1000), comment="噬菌体实验目标")
    target_name: Mapped[str | None] = mapped_column(String(128), comment="靶点名称")
    target_codes: Mapped[list[str] | None] = mapped_column(JSON, comment="靶点编号列表")
    pm: Mapped[str | None] = mapped_column(String(64), comment="PM")
    mouse_strain: Mapped[str | None] = mapped_column(String(128), comment="小鼠品系")
    sample_type: Mapped[str | None] = mapped_column(String(32), comment="样品类型")

    build_type: Mapped[str] = mapped_column(String(32), nullable=False, comment="建库类型")
    sample_source: Mapped[str | None] = mapped_column(String(32), comment="样品来源")
    received_on: Mapped[date | None] = mapped_column(Date, comment="样品交接日期")
    instrument_on: Mapped[date | None] = mapped_column(Date, comment="上机日期")
    blood_collected_on: Mapped[date | None] = mapped_column(Date, comment="采血日期")
    positive_cell_count: Mapped[str | None] = mapped_column(String(1000), comment="阳性细胞数")
    plate_nos: Mapped[list[str] | None] = mapped_column(JSON, comment="孔板编号列表")
    cell_type: Mapped[str | None] = mapped_column(String(64), comment="细胞类型")
    target_forms: Mapped[str | None] = mapped_column(String(16), comment="靶点形式")
    notebook_no: Mapped[str | None] = mapped_column(String(64), comment="实验记录本号")
    immunization_stage: Mapped[str | None] = mapped_column(String(64), comment="免疫阶段")
    library_batch_no: Mapped[str | None] = mapped_column(String(64), comment="建库批号")
    sample_batch: Mapped[str | None] = mapped_column(String(128), comment="样品批次")
    sample_concentration: Mapped[str | None] = mapped_column(String(64), comment="样品浓度")
    positive_rate: Mapped[str | None] = mapped_column(String(1000), comment="阳性率")
    sample_qc: Mapped[str | None] = mapped_column(String(1000), comment="样品质控")

    status: Mapped[str] = mapped_column(String(24), nullable=False, default="待处理", comment="状态")
    priority: Mapped[str] = mapped_column(String(24), nullable=False, default="正常", comment="优先级")
    owner: Mapped[str | None] = mapped_column(String(64), comment="负责人")
    plasmid_handoff_person: Mapped[str | None] = mapped_column(String(64), comment="质粒交接人")
    started_at: Mapped[date | None] = mapped_column(Date, comment="工单开始日期")
    finished_at: Mapped[date | None] = mapped_column(Date, comment="工单完成日期")

    rna_location: Mapped[str | None] = mapped_column(String(255), comment="RNA存放位置")
    cdna_location: Mapped[str | None] = mapped_column(String(255), comment="cDNA存放位置")
    library_location: Mapped[str | None] = mapped_column(String(255), comment="文库产物位置")
    fridge_location: Mapped[str | None] = mapped_column(String(64), comment="库位置（冰箱孔位）")
    cdna_concentration: Mapped[str | None] = mapped_column(String(64), comment="cDNA浓度")
    library_concentration: Mapped[str | None] = mapped_column(String(64), comment="文库浓度")
    initial_library_size: Mapped[str | None] = mapped_column(String(64), comment="初始库容")
    effective_library_size: Mapped[str | None] = mapped_column(String(64), comment="有效库容")
    fragment_size_bp: Mapped[str | None] = mapped_column(String(64), comment="片段大小")

    h_forward_primer_id: Mapped[int | None] = mapped_column(BigInteger, comment="H正向引物字典ID")
    h_forward_primer_name: Mapped[str | None] = mapped_column(String(128), comment="H正向引物名称快照")
    h_reverse_primer_id: Mapped[int | None] = mapped_column(BigInteger, comment="H反向引物字典ID")
    h_reverse_primer_name: Mapped[str | None] = mapped_column(String(128), comment="H反向引物名称快照")
    h_primer_concentration: Mapped[str | None] = mapped_column(String(64), comment="H引物浓度")
    k_forward_primer_id: Mapped[int | None] = mapped_column(BigInteger, comment="K正向引物字典ID")
    k_forward_primer_name: Mapped[str | None] = mapped_column(String(128), comment="K正向引物名称快照")
    k_reverse_primer_id: Mapped[int | None] = mapped_column(BigInteger, comment="K反向引物字典ID")
    k_reverse_primer_name: Mapped[str | None] = mapped_column(String(128), comment="K反向引物名称快照")
    k_primer_concentration: Mapped[str | None] = mapped_column(String(64), comment="K引物浓度")
    l_forward_primer_id: Mapped[int | None] = mapped_column(BigInteger, comment="L正向引物字典ID")
    l_forward_primer_name: Mapped[str | None] = mapped_column(String(128), comment="L正向引物名称快照")
    l_reverse_primer_id: Mapped[int | None] = mapped_column(BigInteger, comment="L反向引物字典ID")
    l_reverse_primer_name: Mapped[str | None] = mapped_column(String(128), comment="L反向引物名称快照")
    l_primer_concentration: Mapped[str | None] = mapped_column(String(64), comment="L引物浓度")
    index_mode: Mapped[str | None] = mapped_column(String(16), comment="Barcode方式")
    i7_catalog_id: Mapped[int | None] = mapped_column(BigInteger, comment="i7字典ID")
    i7_name: Mapped[str | None] = mapped_column(String(128), comment="i7名称快照")
    i7_sequence: Mapped[str | None] = mapped_column(String(64), comment="i7序列快照")
    i5_catalog_id: Mapped[int | None] = mapped_column(BigInteger, comment="i5字典ID")
    i5_name: Mapped[str | None] = mapped_column(String(128), comment="i5名称快照")
    i5_sequence: Mapped[str | None] = mapped_column(String(64), comment="i5序列快照")

    qc_result: Mapped[str | None] = mapped_column(String(16), comment="质检结论")
    qc_owner: Mapped[str | None] = mapped_column(String(64), comment="质检人")
    qc_on: Mapped[date | None] = mapped_column(Date, comment="质检日期")
    qc_note: Mapped[str | None] = mapped_column(String(1000), comment="质检说明")

    group_name: Mapped[str | None] = mapped_column(String(1000), comment="分组名")
    mouse_nos: Mapped[str | None] = mapped_column(String(1000), comment="鼠号")
    remark: Mapped[str | None] = mapped_column(String(1000), comment="备注")
    build_remark: Mapped[str | None] = mapped_column(String(1000), comment="建库备注")
    created_by: Mapped[str | None] = mapped_column(String(64), comment="创建人")
    created_at: Mapped[datetime | None] = mapped_column(
        DateTime, server_default=func.current_timestamp(), comment="创建时间"
    )
    updated_at: Mapped[datetime | None] = mapped_column(
        DateTime,
        server_default=func.current_timestamp(),
        onupdate=func.current_timestamp(),
        comment="更新时间",
    )

    def to_dict(self) -> dict:
        data = {
            column.name: getattr(self, column.name)
            for column in self.__table__.columns
        }
        data["target_codes"] = self.target_codes if isinstance(self.target_codes, list) else []
        data["plate_nos"] = self.plate_nos if isinstance(self.plate_nos, list) else []
        return {key: _format_value(value) for key, value in data.items()}


class MolecularPrimerIndexCatalog(Base):
    __tablename__ = "molecular_primer_index_catalog"
    __log_label__ = "引物库"
    __table_args__ = (
        UniqueConstraint("name", name="uk_molecular_primer_index_name"),
        {"comment": "引物与Barcode字典"},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True, comment="主键ID")
    name: Mapped[str] = mapped_column(String(128), nullable=False, comment="名称")
    family: Mapped[str] = mapped_column(String(32), nullable=False, comment="系列")
    direction: Mapped[str | None] = mapped_column(String(8), comment="引物方向")
    version: Mapped[str | None] = mapped_column(String(16), comment="版本")
    short_sequence: Mapped[str] = mapped_column(String(64), nullable=False, comment="显示序列")
    homology_arm_1: Mapped[str | None] = mapped_column(String(128), comment="同源臂1")
    homology_arm_2: Mapped[str | None] = mapped_column(String(128), comment="同源臂2")
    source_file: Mapped[str | None] = mapped_column(String(255), comment="来源文件")
    source_row: Mapped[int | None] = mapped_column(Integer, comment="来源行号")
    active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default="1",
        comment="是否启用",
    )
    note: Mapped[str | None] = mapped_column(String(500), comment="备注")
    created_at: Mapped[datetime | None] = mapped_column(
        DateTime, server_default=func.current_timestamp(), comment="创建时间"
    )
    updated_at: Mapped[datetime | None] = mapped_column(
        DateTime,
        server_default=func.current_timestamp(),
        onupdate=func.current_timestamp(),
        comment="更新时间",
    )

    def to_dict(self) -> dict:
        return {
            column.name: _format_value(getattr(self, column.name))
            for column in self.__table__.columns
        }


class MolecularPrimerPlate(Base):
    __tablename__ = "molecular_primer_plate"
    __log_label__ = "引物板"
    __table_args__ = (
        UniqueConstraint("name", name="uk_molecular_primer_plate_name"),
        {"comment": "引物板"},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True, comment="主键ID")
    name: Mapped[str] = mapped_column(String(64), nullable=False, comment="板名")
    created_at: Mapped[datetime | None] = mapped_column(
        DateTime, server_default=func.current_timestamp(), comment="创建时间"
    )
    updated_at: Mapped[datetime | None] = mapped_column(
        DateTime,
        server_default=func.current_timestamp(),
        onupdate=func.current_timestamp(),
        comment="更新时间",
    )


class MolecularPrimerPlateWell(Base):
    __tablename__ = "molecular_primer_plate_well"
    __log_label__ = "引物板孔位"
    __table_args__ = (
        UniqueConstraint("plate_id", "row_label", "col_no", name="uk_molecular_primer_plate_well_pos"),
        Index("idx_molecular_primer_plate_well_primer", "primer_id"),
        {"comment": "引物板孔位"},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True, comment="主键ID")
    plate_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("molecular_primer_plate.id", name="fk_molecular_primer_plate_well_plate"),
        nullable=False,
        comment="引物板ID",
    )
    row_label: Mapped[str] = mapped_column(String(1), nullable=False, comment="行A-H")
    col_no: Mapped[int] = mapped_column(Integer, nullable=False, comment="列1-12")
    primer_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("molecular_primer_index_catalog.id", name="fk_molecular_primer_plate_well_primer"),
        nullable=False,
        comment="引物字典ID",
    )
    created_at: Mapped[datetime | None] = mapped_column(
        DateTime, server_default=func.current_timestamp(), comment="创建时间"
    )
    updated_at: Mapped[datetime | None] = mapped_column(
        DateTime,
        server_default=func.current_timestamp(),
        onupdate=func.current_timestamp(),
        comment="更新时间",
    )


class MolecularLibraryResultPackage(Base):
    __tablename__ = "molecular_library_result_package"
    __log_label__ = "测序包"
    __table_args__ = (
        UniqueConstraint("signature", name="uk_molecular_library_result_package_signature"),
        Index("idx_molecular_library_result_package_owner_order_id", "owner_order_id"),
        {"comment": "文库测序结果包"},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True, comment="主键ID")
    original_name: Mapped[str] = mapped_column(String(255), nullable=False, comment="原文件夹名")
    signature: Mapped[str] = mapped_column(CHAR(64), nullable=False, comment="包内容指纹")
    storage_prefix: Mapped[str] = mapped_column(String(1024), nullable=False, comment="包存储目录")
    owner_order_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("molecular_library_order.id", name="fk_molecular_library_result_package_owner_order"),
        comment="质检页上传所属工单",
    )
    uploaded_by: Mapped[str | None] = mapped_column(String(64), comment="上传人")
    created_at: Mapped[datetime | None] = mapped_column(
        DateTime, server_default=func.current_timestamp(), comment="上传时间"
    )

    def to_dict(self) -> dict:
        return {
            column.name: _format_value(getattr(self, column.name))
            for column in self.__table__.columns
        }


class MolecularLibraryResultFile(Base):
    __tablename__ = "molecular_library_result_file"
    __log_label__ = "构建文件"
    __table_args__ = (
        Index("idx_molecular_library_result_sha256", "sha256"),
        Index("idx_molecular_library_result_file_package_id", "package_id"),
        UniqueConstraint("dedupe_key", name="uk_molecular_library_result_dedupe_key"),
        {"comment": "文库结果文件"},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True, comment="主键ID")
    package_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("molecular_library_result_package.id", name="fk_molecular_library_result_file_package"),
        comment="所属测序包",
    )
    relative_path: Mapped[str | None] = mapped_column(
        String(1024),
        comment="包内相对路径",
    )
    storage_path: Mapped[str] = mapped_column(String(1024), nullable=False, comment="存储路径")
    mime_type: Mapped[str | None] = mapped_column(String(128), comment="文件MIME")
    byte_size: Mapped[int] = mapped_column(BigInteger, nullable=False, comment="文件大小")
    sha256: Mapped[str] = mapped_column(CHAR(64), nullable=False, comment="文件哈希")
    dedupe_key: Mapped[str | None] = mapped_column(
        String(80),
        comment="可复用物理文件去重键",
    )
    created_at: Mapped[datetime | None] = mapped_column(
        DateTime, server_default=func.current_timestamp(), comment="首次保存时间"
    )

    def to_dict(self) -> dict:
        return {
            column.name: _format_value(getattr(self, column.name))
            for column in self.__table__.columns
        }


class MolecularLibraryResultLink(Base):
    __tablename__ = "molecular_library_result_link"
    __log_label__ = "构建文件"
    __table_args__ = (
        UniqueConstraint("file_id", "order_id", name="uk_molecular_library_result_link"),
        Index("idx_molecular_library_result_link_order_id", "order_id"),
        {"comment": "文库结果关联"},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True, comment="主键ID")
    file_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("molecular_library_result_file.id", name="fk_molecular_library_result_link_file"),
        nullable=False,
        comment="物理文件ID",
    )
    order_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("molecular_library_order.id", name="fk_molecular_library_result_link_order"),
        nullable=False,
        comment="文库工单ID",
    )
    original_name: Mapped[str] = mapped_column(String(255), nullable=False, comment="显示文件名")
    is_final_qc: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default="0",
        comment="是否最终质检文件",
    )
    qc_regions: Mapped[list | None] = mapped_column(
        JSON(none_as_null=True),
        comment="质检选区列表",
    )
    uploaded_by: Mapped[str | None] = mapped_column(String(64), comment="上传人")
    sequence_status: Mapped[str | None] = mapped_column(String(32), comment="序列核对状态")
    sequence_target: Mapped[str | None] = mapped_column(String(8), comment="序列核对目标")
    created_at: Mapped[datetime | None] = mapped_column(
        DateTime, server_default=func.current_timestamp(), comment="上传时间"
    )

    def to_dict(self) -> dict:
        return {
            column.name: _format_value(getattr(self, column.name))
            for column in self.__table__.columns
        }


class MolecularTransfectionOrder(Base):
    __tablename__ = "molecular_transfection_order"
    __log_label__ = "转染工单"
    __audit_label__ = ("transfection_order_id",)
    __table_args__ = (
        UniqueConstraint("transfection_order_id", name="uk_molecular_transfection_order_id"),
        UniqueConstraint("source_library_order_id", name="uk_molecular_transfection_order_source_library"),
        {"comment": "转染与表达工单"},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True, comment="主键ID")
    transfection_order_id: Mapped[str] = mapped_column(String(32), nullable=False, comment="系统工单号")
    transfection_type: Mapped[str] = mapped_column(String(16), nullable=False, comment="转染类型")
    source_library_order_id: Mapped[str | None] = mapped_column(String(32), comment="来源文库工单号")
    source_discovery_id: Mapped[str | None] = mapped_column(String(32), comment="来源发现ID")
    project_code: Mapped[str | None] = mapped_column(String(64), comment="项目编号")
    study_type: Mapped[str | None] = mapped_column(String(64), comment="课题类型")
    target_name: Mapped[str | None] = mapped_column(String(128), comment="靶点名称")
    target_codes: Mapped[list[str] | None] = mapped_column(JSON, comment="靶点编号列表")
    target_type: Mapped[str | None] = mapped_column(String(64), comment="靶点类型")
    pm: Mapped[str | None] = mapped_column(String(64), comment="PM")
    mouse_strain: Mapped[str | None] = mapped_column(String(128), comment="小鼠品系")
    synthesis_code: Mapped[str | None] = mapped_column(String(64), comment="送测转码")
    batch_label: Mapped[str | None] = mapped_column(String(255), comment="工单批次")
    order_sender: Mapped[str | None] = mapped_column(String(128), comment="下单人")
    source_order_no: Mapped[str | None] = mapped_column(String(64), comment="原订单编号")
    synthetic_count: Mapped[int | None] = mapped_column(Integer, comment="合成个数")
    synthetic_date: Mapped[date | None] = mapped_column(Date, comment="合成日期")
    arrival_date: Mapped[date | None] = mapped_column(Date, comment="发货日期")
    supply_mode: Mapped[str] = mapped_column(String(32), nullable=False, default="内部转染", comment="供应方式")
    plate_nos: Mapped[list[str] | None] = mapped_column(JSON, comment="孔板编号列表")
    pcr_rows: Mapped[list[dict] | None] = mapped_column(JSON, comment="PCR转染板号与重轻链")
    manual_plate_layout: Mapped[list | None] = mapped_column(JSON, comment="手搓版布局")
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="待转染", comment="状态")
    priority: Mapped[str] = mapped_column(String(24), nullable=False, default="正常", comment="优先级")
    owner: Mapped[str | None] = mapped_column(String(64), comment="负责人")
    instrument_on: Mapped[date | None] = mapped_column(Date, comment="上机日期")
    transfected_on: Mapped[date | None] = mapped_column(Date, comment="转染日期")
    finished_on: Mapped[date | None] = mapped_column(Date, comment="完成日期")
    remark: Mapped[str | None] = mapped_column(String(1000), comment="备注")
    detection_remark: Mapped[str | None] = mapped_column(String(1000), comment="检测备注")
    created_by: Mapped[str | None] = mapped_column(String(64), comment="创建人")
    created_at: Mapped[datetime | None] = mapped_column(
        DateTime, server_default=func.current_timestamp(), comment="创建时间"
    )
    updated_at: Mapped[datetime | None] = mapped_column(
        DateTime,
        server_default=func.current_timestamp(),
        onupdate=func.current_timestamp(),
        comment="更新时间",
    )

    def to_dict(self) -> dict:
        data = {
            column.name: getattr(self, column.name)
            for column in self.__table__.columns
        }
        data["target_codes"] = self.target_codes if isinstance(self.target_codes, list) else []
        data["plate_nos"] = self.plate_nos if isinstance(self.plate_nos, list) else []
        data["pcr_rows"] = self.pcr_rows if isinstance(self.pcr_rows, list) else []
        return {key: _format_value(value) for key, value in data.items()}


class MolecularTransfectionProtein(Base):
    __tablename__ = "molecular_transfection_protein"
    __log_label__ = "转染表"
    __audit_label__ = ("protein_name",)
    __table_args__ = (
        UniqueConstraint("protein_name", name="uk_molecular_transfection_protein_name"),
        Index("idx_molecular_transfection_protein_source_order_id", "source_order_id"),
        {"comment": "转染表：蛋白与重轻链质粒对应"},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True, comment="主键ID")
    protein_name: Mapped[str] = mapped_column(String(128), nullable=False, comment="蛋白名称")
    heavy_chain: Mapped[str] = mapped_column(String(128), nullable=False, comment="重链")
    light_chain: Mapped[str | None] = mapped_column(String(128), comment="轻链")
    target_name: Mapped[str | None] = mapped_column(String(128), comment="靶点名称")
    target_codes: Mapped[list[str] | None] = mapped_column(JSON, comment="靶点编号列表")
    mouse_strain: Mapped[str | None] = mapped_column(String(128), comment="小鼠品系")
    source_order_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("molecular_transfection_order.id", name="fk_molecular_transfection_protein_source_order"),
        comment="登记工单ID",
    )
    created_by: Mapped[str | None] = mapped_column(String(64), comment="创建人")
    created_at: Mapped[datetime | None] = mapped_column(
        DateTime, server_default=func.current_timestamp(), comment="创建时间"
    )
    updated_at: Mapped[datetime | None] = mapped_column(
        DateTime,
        server_default=func.current_timestamp(),
        onupdate=func.current_timestamp(),
        comment="更新时间",
    )

    def to_dict(self) -> dict:
        data = {
            column.name: getattr(self, column.name)
            for column in self.__table__.columns
        }
        data["target_codes"] = self.target_codes if isinstance(self.target_codes, list) else []
        return {key: _format_value(value) for key, value in data.items()}


class MolecularTransfectionItem(Base):
    __tablename__ = "molecular_transfection_item"
    __log_label__ = "转染蛋白"
    __table_args__ = (
        UniqueConstraint("order_id", "protein_id", name="uk_molecular_transfection_item"),
        Index("idx_molecular_transfection_item_protein_id", "protein_id"),
        {"comment": "转染工单蛋白"},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True, comment="主键ID")
    order_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("molecular_transfection_order.id", name="fk_molecular_transfection_item_order"),
        nullable=False,
        comment="转染工单ID",
    )
    protein_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("molecular_transfection_protein.id", name="fk_molecular_transfection_item_protein"),
        nullable=False,
        comment="蛋白ID",
    )


class MolecularTransfectionFile(Base):
    __tablename__ = "molecular_transfection_file"
    __log_label__ = "转染工单交接Excel"
    __audit_label__ = ("original_name",)
    __table_args__ = (
        UniqueConstraint("order_id", name="uk_molecular_transfection_file_order"),
        {"comment": "转染工单交接Excel"},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True, comment="主键ID")
    order_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("molecular_transfection_order.id", name="fk_molecular_transfection_file_order"),
        nullable=False,
        comment="转染工单ID",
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
        return {column.name: _format_value(getattr(self, column.name)) for column in self.__table__.columns}


class MolecularCellCheckoutRequest(Base):
    __tablename__ = "molecular_cell_checkout_request"
    __log_label__ = "冻存细胞出库申请"
    __audit_label__ = ("request_no",)
    __table_args__ = (
        UniqueConstraint("request_no", name="uk_molecular_cell_checkout_request_no"),
        Index("idx_molecular_cell_checkout_request_status", "status"),
        {"comment": "冻存细胞出库申请"},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True, comment="主键ID")
    request_no: Mapped[str] = mapped_column(String(32), nullable=False, comment="申请单号")
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="待审核", comment="审核状态")
    applicant: Mapped[str | None] = mapped_column(String(64), comment="出库申请人")
    applied_on: Mapped[date | None] = mapped_column(Date, comment="申请日期")
    item_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, comment="冻存记录数量")
    reviewer: Mapped[str | None] = mapped_column(String(64), comment="审核人")
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime, comment="审核时间")
    review_note: Mapped[str | None] = mapped_column(String(500), comment="审核意见")
    qc_images: Mapped[list[dict] | None] = mapped_column(JSON, comment="整批质控图 [{file,name}]")
    created_at: Mapped[datetime | None] = mapped_column(
        DateTime, server_default=func.current_timestamp(), comment="创建时间"
    )

    def to_dict(self) -> dict:
        data = {
            column.name: getattr(self, column.name)
            for column in self.__table__.columns
        }
        data["qc_images"] = self.qc_images if isinstance(self.qc_images, list) else []
        return {key: _format_value(value) for key, value in data.items()}


class MolecularCellCheckoutItem(Base):
    __tablename__ = "molecular_cell_checkout_item"
    __log_label__ = "冻存细胞出库明细"
    __table_args__ = (
        Index("idx_molecular_cell_checkout_item_request_id", "request_id"),
        Index("idx_molecular_cell_checkout_item_cell_bank_id", "cell_bank_id"),
        {"comment": "冻存细胞出库申请明细"},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True, comment="主键ID")
    request_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("molecular_cell_checkout_request.id", name="fk_molecular_cell_checkout_item_request"),
        nullable=False,
        comment="申请单ID",
    )
    cell_bank_id: Mapped[int] = mapped_column(BigInteger, nullable=False, comment="发现留存细胞ID")
    library_order_id: Mapped[int | None] = mapped_column(BigInteger, comment="文库工单ID")
    library_code: Mapped[str | None] = mapped_column(String(64), comment="建库编号")
    discovery_id: Mapped[str | None] = mapped_column(String(32), comment="发现安排号")
    target_name: Mapped[str | None] = mapped_column(String(128), comment="靶点名称")
    instrument_on: Mapped[date | None] = mapped_column(Date, comment="上机日期")
    mouse_strain: Mapped[str | None] = mapped_column(String(128), comment="小鼠品系")
    sample_source: Mapped[str | None] = mapped_column(String(32), comment="样品来源")
    cell_kind: Mapped[str | None] = mapped_column(String(32), comment="细胞类型")
    cell_count: Mapped[str | None] = mapped_column(String(64), comment="细胞量")
    tube_count: Mapped[int | None] = mapped_column(Integer, comment="管数")
    box_location: Mapped[str | None] = mapped_column(String(128), comment="冻存位置")
    remark: Mapped[str | None] = mapped_column(String(500), comment="冻存备注")
    qc_result: Mapped[str | None] = mapped_column(String(16), comment="库管质控结论：合格/不合格")
    qc_note: Mapped[str | None] = mapped_column(String(500), comment="库管质控说明")
    qc_images: Mapped[list[dict] | None] = mapped_column(JSON, comment="库管质控图片列表 [{file,name}]")

    def to_dict(self) -> dict:
        data = {
            column.name: getattr(self, column.name)
            for column in self.__table__.columns
        }
        data["qc_images"] = self.qc_images if isinstance(self.qc_images, list) else []
        return {key: _format_value(value) for key, value in data.items()}


class MolecularDetectionOrder(Base):
    __tablename__ = "molecular_detection_order"
    __log_label__ = "检测与合成"
    __audit_label__ = ("detection_order_id",)
    __table_args__ = (
        UniqueConstraint("detection_order_id", name="uk_molecular_detection_order_id"),
        UniqueConstraint("source_transfection_id", name="uk_molecular_detection_order_source"),
        UniqueConstraint("source_phage_id", name="uk_molecular_detection_order_phage"),
        {"comment": "检测与合成单"},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True, comment="主键ID")
    detection_order_id: Mapped[str] = mapped_column(String(32), nullable=False, comment="系统单号")
    source_transfection_id: Mapped[int | None] = mapped_column(BigInteger, comment="来源PCR转染工单ID")
    source_transfection_order_id: Mapped[str | None] = mapped_column(String(32), comment="来源PCR转染工单号")
    source_phage_id: Mapped[int | None] = mapped_column(BigInteger, comment="来源噬菌体记录ID")
    project_code: Mapped[str | None] = mapped_column(String(64), comment="项目编号")
    target_name: Mapped[str | None] = mapped_column(String(128), comment="靶点名称")
    target_codes: Mapped[list[str] | None] = mapped_column(JSON, comment="靶点编号列表")
    transfection_type: Mapped[str] = mapped_column(
        String(16), nullable=False, default="PCR转染", server_default="PCR转染", comment="转染类型"
    )
    instrument_on: Mapped[date | None] = mapped_column(Date, comment="上机日期")
    source_status: Mapped[str | None] = mapped_column(String(24), comment="来源状态")
    pm: Mapped[str | None] = mapped_column(String(64), comment="PM")
    mouse_strain: Mapped[str | None] = mapped_column(String(128), comment="鼠型")
    plate_nos: Mapped[list[str] | None] = mapped_column(JSON, comment="板号")
    source_discovery_id: Mapped[str | None] = mapped_column(String(32), comment="来源发现ID")
    species: Mapped[str | None] = mapped_column(String(64), comment="种属")
    synthesis_subtype: Mapped[str | None] = mapped_column(String(64), comment="合成亚型")
    project_abbr: Mapped[str | None] = mapped_column(String(64), comment="项目缩写")
    test_sent_on: Mapped[date | None] = mapped_column(Date, comment="送测日期")
    synthesis_on: Mapped[date | None] = mapped_column(Date, comment="合成日期")
    remark: Mapped[str | None] = mapped_column(String(1000), comment="备注")
    sequence_analyst: Mapped[str | None] = mapped_column(String(64), comment="序列分析人")
    facs_positive_overrides: Mapped[dict | None] = mapped_column(JSON, comment="没有FACS文件时的手改阳性孔")
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="进行中", server_default="进行中", comment="结题状态")
    conclusion: Mapped[str | None] = mapped_column(String(16), comment="结题方式")
    synthesis_order_id: Mapped[str | None] = mapped_column(String(32), comment="交接到的合成与验证单号")
    created_by: Mapped[str | None] = mapped_column(String(64), comment="创建人")
    created_at: Mapped[datetime | None] = mapped_column(
        DateTime, server_default=func.current_timestamp(), comment="创建时间"
    )
    updated_at: Mapped[datetime | None] = mapped_column(
        DateTime,
        server_default=func.current_timestamp(),
        onupdate=func.current_timestamp(),
        comment="更新时间",
    )

    def to_dict(self) -> dict:
        data = {column.name: getattr(self, column.name) for column in self.__table__.columns}
        data["target_codes"] = self.target_codes if isinstance(self.target_codes, list) else []
        data["plate_nos"] = self.plate_nos if isinstance(self.plate_nos, list) else []
        return {key: _format_value(value) for key, value in data.items()}


class MolecularDetectionFile(Base):
    __tablename__ = "molecular_detection_file"
    __log_label__ = "检测测序文件"
    __audit_label__ = ("original_name",)
    __table_args__ = (
        Index("idx_molecular_detection_file_order_id", "order_id"),
        {"comment": "检测与合成测序文件"},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True, comment="主键ID")
    order_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("molecular_detection_order.id", name="fk_molecular_detection_file_order"),
        nullable=False,
        comment="检测单ID",
    )
    file_kind: Mapped[str] = mapped_column(String(16), nullable=False, comment="文件类型")
    original_name: Mapped[str] = mapped_column(String(255), nullable=False, comment="原文件名")
    storage_path: Mapped[str] = mapped_column(String(1024), nullable=False, comment="存储路径")
    mime_type: Mapped[str | None] = mapped_column(String(128), comment="文件MIME")
    byte_size: Mapped[int] = mapped_column(BigInteger, nullable=False, comment="文件大小")
    positive_overrides: Mapped[dict | None] = mapped_column(JSON, comment="手改过的阳性孔")
    well_total: Mapped[int | None] = mapped_column(Integer, comment="检测板总孔数，空按96")
    detect_target: Mapped[str | None] = mapped_column(String(500), comment="检测靶标手填")
    uploaded_by: Mapped[str | None] = mapped_column(String(64), comment="上传人")
    created_at: Mapped[datetime | None] = mapped_column(
        DateTime, server_default=func.current_timestamp(), comment="上传时间"
    )

    def to_dict(self) -> dict:
        return {column.name: _format_value(getattr(self, column.name)) for column in self.__table__.columns}


class MolecularGroupAOrder(Base):
    __tablename__ = "molecular_group_a_order"
    __log_label__ = "A组抗体改造"
    __audit_label__ = ("group_a_order_id",)
    __table_args__ = (
        UniqueConstraint("group_a_order_id", name="uk_molecular_group_a_order_id"),
        UniqueConstraint("source_synthesis_order_id", name="uk_molecular_group_a_order_source"),
        UniqueConstraint("transfection_order_id", name="uk_molecular_group_a_order_transfection"),
        Index("idx_molecular_group_a_order_status", "status"),
        {"comment": "A组构建工单"},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True, comment="主键ID")
    group_a_order_id: Mapped[str] = mapped_column(String(32), nullable=False, comment="内部工单号")
    system_order_no: Mapped[str | None] = mapped_column(String(64), comment="系统订单号")
    source_order_no: Mapped[str | None] = mapped_column(String(64), comment="原订单号")
    synthesis_code: Mapped[str | None] = mapped_column(String(64), comment="送测转码")
    batch_label: Mapped[str | None] = mapped_column(String(255), comment="工单批次")
    detection_remark: Mapped[str | None] = mapped_column(String(1000), comment="检测备注")
    source_synthesis_order_id: Mapped[int | None] = mapped_column(BigInteger, comment="来源改造单ID")
    project_code: Mapped[str | None] = mapped_column(String(64), comment="项目编号")
    mouse_strain: Mapped[str | None] = mapped_column(String(128), comment="小鼠品系")
    pm: Mapped[str | None] = mapped_column(String(64), comment="PM")
    target_name: Mapped[str | None] = mapped_column(String(128), comment="靶点名称")
    target_codes: Mapped[list[str] | None] = mapped_column(JSON, comment="靶点编号列表")
    eng_type: Mapped[str | None] = mapped_column(String(128), comment="改造类型")
    eng_method: Mapped[str | None] = mapped_column(String(128), comment="改造方式")
    eng_requirement: Mapped[str | None] = mapped_column(String(1000), comment="改造要求")
    eng_parent_seq: Mapped[str | None] = mapped_column(String(500), comment="母本序列")
    strategy_url: Mapped[str | None] = mapped_column(String(1000), comment="项目策略地址")
    start_date: Mapped[date | None] = mapped_column(Date, comment="开始日期")
    conclude_date: Mapped[date | None] = mapped_column(Date, comment="结题日期")
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="待构建", server_default="待构建", comment="状态")
    transfection_order_id: Mapped[str | None] = mapped_column(String(32), comment="交出去的转染单号")
    created_by: Mapped[str | None] = mapped_column(String(64), comment="创建人")
    created_at: Mapped[datetime | None] = mapped_column(
        DateTime, server_default=func.current_timestamp(), comment="创建时间"
    )
    updated_at: Mapped[datetime | None] = mapped_column(
        DateTime,
        server_default=func.current_timestamp(),
        onupdate=func.current_timestamp(),
        comment="更新时间",
    )

    def to_dict(self) -> dict:
        data = {column.name: getattr(self, column.name) for column in self.__table__.columns}
        data["target_codes"] = self.target_codes if isinstance(self.target_codes, list) else []
        return {key: _format_value(value) for key, value in data.items()}


class MolecularLnpOrder(Base):
    __tablename__ = "molecular_lnp_order"
    __log_label__ = "抗原LNP下单"
    __audit_label__ = ("lnp_order_id",)
    __table_args__ = (
        UniqueConstraint("lnp_order_id", name="uk_molecular_lnp_order_id"),
        UniqueConstraint("source_key", name="uk_molecular_lnp_order_source_key"),
        Index("idx_molecular_lnp_order_status", "status"),
        {"comment": "抗原LNP-mRNA下单"},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True, comment="主键ID")
    lnp_order_id: Mapped[str] = mapped_column(String(32), nullable=False, comment="下单号")
    source_key: Mapped[str | None] = mapped_column(String(80), comment="来源键，手建为空")
    order_kind: Mapped[str] = mapped_column(String(16), nullable=False, default="常规", server_default="常规", comment="常规或冲击")
    project_code: Mapped[str | None] = mapped_column(String(64), comment="项目编号")
    experiment_id: Mapped[str | None] = mapped_column(String(64), comment="实验号")
    target_name: Mapped[str | None] = mapped_column(String(128), comment="靶点")
    species: Mapped[str | None] = mapped_column(String(64), comment="种属")
    project_level: Mapped[str | None] = mapped_column(String(16), comment="项目等级")
    mrna_type: Mapped[str | None] = mapped_column(String(32), comment="mRNA类型")
    single_amount: Mapped[str | None] = mapped_column(String(64), comment="单次LNP需求量")
    immune_times: Mapped[int | None] = mapped_column(Integer, comment="免疫次数")
    mrna_total: Mapped[str | None] = mapped_column(String(64), comment="mRNA需求总量")
    cage_position: Mapped[str | None] = mapped_column(String(255), comment="笼位")
    lipid: Mapped[str | None] = mapped_column(String(64), comment="脂质体")
    other_component: Mapped[str | None] = mapped_column(String(64), comment="其它添加组分")
    owner_name: Mapped[str | None] = mapped_column(String(64), comment="项目负责人，第一版不自动填")
    concentration: Mapped[str | None] = mapped_column(String(64), comment="浓度，第一版不计算")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="未开始", server_default="未开始", comment="制备状态")
    build_started_on: Mapped[date | None] = mapped_column(Date, comment="构建开始")
    build_finished_on: Mapped[date | None] = mapped_column(Date, comment="构建结束")
    linear_started_on: Mapped[date | None] = mapped_column(Date, comment="线性开始")
    linear_finished_on: Mapped[date | None] = mapped_column(Date, comment="线性结束")
    source_discovery_id: Mapped[str | None] = mapped_column(String(32), comment="冲击来源发现安排号")
    antigen_name: Mapped[str | None] = mapped_column(String(255), comment="来源抗原名称")
    gap_note: Mapped[str | None] = mapped_column(String(255), comment="对不上字段时的说明")
    remark: Mapped[str | None] = mapped_column(String(1000), comment="备注")
    created_by: Mapped[str | None] = mapped_column(String(64), comment="创建人")
    created_at: Mapped[datetime | None] = mapped_column(
        DateTime, server_default=func.current_timestamp(), comment="创建时间"
    )
    updated_at: Mapped[datetime | None] = mapped_column(
        DateTime,
        server_default=func.current_timestamp(),
        onupdate=func.current_timestamp(),
        comment="更新时间",
    )
    library_no: Mapped[str | None] = mapped_column(String(64), comment="库编号")

    def to_dict(self) -> dict:
        return {column.name: _format_value(getattr(self, column.name)) for column in self.__table__.columns}


class MolecularMrnaStock(Base):
    __tablename__ = "molecular_mrna_stock"
    __log_label__ = "mRNA库"
    __audit_label__ = ("target_name", "batch_no")
    __table_args__ = (
        Index("idx_molecular_mrna_stock_library_no", "library_no"),
        Index("idx_molecular_mrna_stock_target", "target_name"),
        {"comment": "mRNA库库存"},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True, comment="主键ID")
    mrna_category: Mapped[str | None] = mapped_column(String(32), comment="mRNA分类")
    project_code: Mapped[str | None] = mapped_column(String(64), comment="项目编号")
    library_no: Mapped[str | None] = mapped_column(String(64), comment="库编号")
    target_name: Mapped[str | None] = mapped_column(String(128), comment="靶点名称")
    species: Mapped[str | None] = mapped_column(String(64), comment="种属")
    segment: Mapped[str | None] = mapped_column(String(64), comment="区段")
    batch_no: Mapped[str | None] = mapped_column(String(64), comment="批号")
    locations: Mapped[list | None] = mapped_column(JSON, comment="库存位置")
    order_qty: Mapped[str | None] = mapped_column(String(64), comment="下单量")
    conc: Mapped[str | None] = mapped_column(String(64), comment="入库浓度，手填")
    tube_volume: Mapped[str | None] = mapped_column(String(64), comment="单管体积")
    tube_mass: Mapped[str | None] = mapped_column(String(64), comment="单管质量 ug")
    tube_count: Mapped[str | None] = mapped_column(String(64), comment="管数")
    total_volume: Mapped[str | None] = mapped_column(String(64), comment="总体积 ul，手填")
    inbound_total: Mapped[str | None] = mapped_column(String(64), comment="入库总量")
    outbound_total: Mapped[str | None] = mapped_column(String(64), comment="出库总量")
    created_by: Mapped[str | None] = mapped_column(String(64), comment="创建人")
    created_at: Mapped[datetime | None] = mapped_column(
        DateTime, server_default=func.current_timestamp(), comment="创建时间"
    )
    updated_at: Mapped[datetime | None] = mapped_column(
        DateTime,
        server_default=func.current_timestamp(),
        onupdate=func.current_timestamp(),
        comment="更新时间",
    )
    remark: Mapped[str | None] = mapped_column(String(1000), comment="备注")

    def to_dict(self) -> dict:
        data = {column.name: _format_value(getattr(self, column.name)) for column in self.__table__.columns}
        data["locations"] = list(self.locations or [])
        return data


class MolecularMrnaCheckout(Base):
    __tablename__ = "molecular_mrna_checkout"
    __log_label__ = "mRNA出库"
    __audit_label__ = ("request_no",)
    __table_args__ = (
        UniqueConstraint("request_no", name="uk_molecular_mrna_checkout_no"),
        Index("idx_molecular_mrna_checkout_stock", "stock_id"),
        Index("idx_molecular_mrna_checkout_status", "status"),
        {"comment": "mRNA库出库申请"},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True, comment="主键ID")
    request_no: Mapped[str] = mapped_column(String(32), nullable=False, comment="出库单号")
    stock_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("molecular_mrna_stock.id", name="fk_molecular_mrna_checkout_stock"), nullable=False, comment="库存ID"
    )
    quantity: Mapped[str] = mapped_column(String(64), nullable=False, comment="出库量")
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="待审核", server_default="待审核", comment="审核状态")
    applicant: Mapped[str | None] = mapped_column(String(64), comment="申请人")
    reviewer: Mapped[str | None] = mapped_column(String(64), comment="审核人")
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime, comment="审核时间")
    review_note: Mapped[str | None] = mapped_column(String(255), comment="审核意见")
    created_at: Mapped[datetime | None] = mapped_column(
        DateTime, server_default=func.current_timestamp(), comment="申请时间"
    )

    def to_dict(self) -> dict:
        return {column.name: _format_value(getattr(self, column.name)) for column in self.__table__.columns}


class MolecularMrnaQcImage(Base):
    __tablename__ = "molecular_mrna_qc_image"
    __log_label__ = "mRNA流式图"
    __audit_label__ = ("original_name",)
    __table_args__ = (
        Index("idx_molecular_mrna_qc_image_stock", "stock_id"),
        {"comment": "mRNA库流式图"},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True, comment="主键ID")
    stock_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("molecular_mrna_stock.id", name="fk_molecular_mrna_qc_image_stock"), comment="匹配到的库存ID"
    )
    original_name: Mapped[str] = mapped_column(String(255), nullable=False, comment="原文件名")
    image_kind: Mapped[str | None] = mapped_column(String(32), comment="质检图类型")
    storage_path: Mapped[str] = mapped_column(String(1024), nullable=False, comment="存储路径")
    mime_type: Mapped[str | None] = mapped_column(String(128), comment="文件MIME")
    byte_size: Mapped[int] = mapped_column(BigInteger, nullable=False, comment="文件大小")
    row_text: Mapped[str | None] = mapped_column(String(1000), comment="图右侧文字")
    parsed_target: Mapped[str | None] = mapped_column(String(128), comment="拆出的靶点名称")
    parsed_batch: Mapped[str | None] = mapped_column(String(64), comment="拆出的批号")
    match_status: Mapped[str] = mapped_column(String(16), nullable=False, default="待选择", server_default="待选择", comment="已匹配或待选择")
    uploaded_by: Mapped[str | None] = mapped_column(String(64), comment="上传人")
    created_at: Mapped[datetime | None] = mapped_column(
        DateTime, server_default=func.current_timestamp(), comment="上传时间"
    )

    def to_dict(self) -> dict:
        return {column.name: _format_value(getattr(self, column.name)) for column in self.__table__.columns}


class MolecularLnpWeekly(Base):
    __tablename__ = "molecular_lnp_weekly"
    __log_label__ = "每周LNP需求"
    __audit_label__ = ("project_code", "dose_date")
    __table_args__ = (
        UniqueConstraint("source_key", name="uk_molecular_lnp_weekly_source_key"),
        Index("idx_molecular_lnp_weekly_week", "week_start"),
        Index("idx_molecular_lnp_weekly_status", "status"),
        {"comment": "每周LNP需求"},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True, comment="主键ID")
    source_key: Mapped[str] = mapped_column(String(512), nullable=False, comment="当周来源键")
    week_start: Mapped[date] = mapped_column(Date, nullable=False, comment="当周周一")
    project_code: Mapped[str | None] = mapped_column(String(64), comment="项目编号")
    dose_date: Mapped[date | None] = mapped_column(Date, comment="当周要打的日期")
    target_name: Mapped[str | None] = mapped_column(String(128), comment="靶点")
    species: Mapped[str | None] = mapped_column(String(64), comment="种属")
    single_amount: Mapped[str | None] = mapped_column(String(64), comment="单次免疫量")
    immune_times: Mapped[int | None] = mapped_column(Integer, comment="免疫次数")
    lipid: Mapped[str | None] = mapped_column(String(128), comment="脂质")
    cage_position: Mapped[str | None] = mapped_column(String(255), comment="笼位")
    adjuvant_name: Mapped[str | None] = mapped_column(String(64), comment="佐剂")
    lnp_prep_volume: Mapped[str | None] = mapped_column(String(64), comment="LNP定容体积")
    mouse_count: Mapped[str | None] = mapped_column(String(64), comment="免疫只数")
    other_component: Mapped[str | None] = mapped_column(String(64), comment="其它添加组分")
    rna_kind: Mapped[str | None] = mapped_column(String(64), comment="RNA种类")
    segment_choice: Mapped[str | None] = mapped_column(String(64), comment="区段选择")
    stock_location: Mapped[str | None] = mapped_column(String(2000), comment="mRNA库库存位置")
    owner_name: Mapped[str | None] = mapped_column(String(64), comment="项目负责人，第一版不填")
    concentration: Mapped[str | None] = mapped_column(String(64), comment="浓度，第一版不填")
    mrna_amount: Mapped[str | None] = mapped_column(String(64), comment="反推的mRNA量")
    mrna_conc: Mapped[str | None] = mapped_column(String(64), comment="对上库存的入库浓度")
    mrna_volume: Mapped[str | None] = mapped_column(String(255), comment="mRNA体积，按批出库量除以浓度")
    checkout_request_nos: Mapped[str | None] = mapped_column(String(2000), comment="这次提出库的单号")
    return_amount: Mapped[str | None] = mapped_column(String(64), comment="退回量")
    return_by: Mapped[str | None] = mapped_column(String(64), comment="回库确认人")
    return_at: Mapped[datetime | None] = mapped_column(DateTime, comment="回库确认时间")
    qc_encapsulation: Mapped[str | None] = mapped_column(String(64), comment="包封率，第一版空着")
    qc_concentration: Mapped[str | None] = mapped_column(String(64), comment="质控浓度，第一版空着")
    qc_particle_size: Mapped[str | None] = mapped_column(String(64), comment="粒径，第一版空着")
    antigen_name: Mapped[str | None] = mapped_column(String(255), comment="抗原名称")
    gap_note: Mapped[str | None] = mapped_column(String(255), comment="单次量对不上时的说明")
    remark: Mapped[str | None] = mapped_column(String(1000), comment="备注")
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="待确认", server_default="待确认", comment="确认状态")
    confirmed_by: Mapped[str | None] = mapped_column(String(64), comment="确认人")
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime, comment="确认时间")
    exported_on: Mapped[date | None] = mapped_column(Date, comment="交接单导出日期")
    created_at: Mapped[datetime | None] = mapped_column(
        DateTime, server_default=func.current_timestamp(), comment="创建时间"
    )
    updated_at: Mapped[datetime | None] = mapped_column(
        DateTime,
        server_default=func.current_timestamp(),
        onupdate=func.current_timestamp(),
        comment="更新时间",
    )

    def to_dict(self) -> dict:
        return {column.name: _format_value(getattr(self, column.name)) for column in self.__table__.columns}


class MolecularLnpYieldFormula(Base):
    __tablename__ = "molecular_lnp_yield_formula"
    __log_label__ = "mRNA得率公式"
    __audit_label__ = ("lipid",)
    __table_args__ = (
        UniqueConstraint("lipid", name="uk_molecular_lnp_yield_formula_lipid"),
        {"comment": "mRNA得率公式"},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True, comment="主键ID")
    lipid: Mapped[str] = mapped_column(String(128), nullable=False, comment="脂质")
    formula: Mapped[str] = mapped_column(String(255), nullable=False, comment="由mRNA量算出LNP量的正向公式")
    updated_at: Mapped[datetime | None] = mapped_column(
        DateTime,
        server_default=func.current_timestamp(),
        onupdate=func.current_timestamp(),
        comment="更新时间",
    )

    def to_dict(self) -> dict:
        return {column.name: _format_value(getattr(self, column.name)) for column in self.__table__.columns}


class MolecularGroupBOrder(Base):
    __tablename__ = "molecular_group_b_order"
    __log_label__ = "B组抗原细胞系质粒构建"
    __audit_label__ = ("group_b_order_id",)
    __table_args__ = (
        UniqueConstraint("group_b_order_id", name="uk_molecular_group_b_order_id"),
        Index("idx_molecular_group_b_order_status", "status"),
        {"comment": "B组抗原细胞系质粒构建"},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True, comment="主键ID")
    group_b_order_id: Mapped[str] = mapped_column(String(32), nullable=False, comment="内部工单号")
    project_code: Mapped[str | None] = mapped_column(String(64), comment="项目号")
    project_level: Mapped[str | None] = mapped_column(String(16), comment="项目等级")
    target_name: Mapped[str | None] = mapped_column(String(128), comment="靶点名称")
    ordered_by: Mapped[str | None] = mapped_column(String(64), comment="下单人")
    order_date: Mapped[date | None] = mapped_column(Date, comment="下单日期")
    eng_type: Mapped[str | None] = mapped_column(String(128), comment="改造类型")
    need_tag: Mapped[str | None] = mapped_column(String(8), comment="是否需要标签")
    eng_requirement: Mapped[str | None] = mapped_column(String(1000), comment="具体改造要求")
    plasmid_destination: Mapped[str | None] = mapped_column(String(255), comment="质粒去向")
    build_need_type: Mapped[str | None] = mapped_column(String(32), comment="质粒构建需求类型")
    inbound_plasmid_name: Mapped[str | None] = mapped_column(String(255), comment="入库质粒名称")
    remark: Mapped[str | None] = mapped_column(String(1000), comment="备注")
    start_date: Mapped[date | None] = mapped_column(Date, comment="开始日期")
    conclude_date: Mapped[date | None] = mapped_column(Date, comment="结题日期")
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="待开展", server_default="待开展", comment="状态"
    )
    created_by: Mapped[str | None] = mapped_column(String(64), comment="创建人")
    created_at: Mapped[datetime | None] = mapped_column(
        DateTime, server_default=func.current_timestamp(), comment="创建时间"
    )
    updated_at: Mapped[datetime | None] = mapped_column(
        DateTime,
        server_default=func.current_timestamp(),
        onupdate=func.current_timestamp(),
        comment="更新时间",
    )

    def to_dict(self) -> dict:
        return {column.name: _format_value(getattr(self, column.name)) for column in self.__table__.columns}


class MolecularReferenceDrug(Base):
    __tablename__ = "molecular_reference_drug"
    __log_label__ = "对照药合成"
    __audit_label__ = ("ref_no",)
    __table_args__ = (
        UniqueConstraint("ref_no", name="uk_molecular_reference_drug_ref_no"),
        Index("idx_molecular_reference_drug_target", "target_name"),
        Index("idx_molecular_reference_drug_antibody", "antibody_name"),
        {"comment": "对照药合成"},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True, comment="主键ID")
    ref_no: Mapped[str] = mapped_column(String(32), nullable=False, comment="内部编号")
    target_name: Mapped[str | None] = mapped_column(String(128), comment="靶点")
    antibody_name: Mapped[str | None] = mapped_column(String(255), comment="抗体名称")
    heavy_chain_name: Mapped[str | None] = mapped_column(String(255), comment="重链名称")
    heavy_chain_seq: Mapped[str | None] = mapped_column(Text, comment="重链序列")
    light_chain_name: Mapped[str | None] = mapped_column(String(255), comment="轻链名称")
    light_chain_seq: Mapped[str | None] = mapped_column(Text, comment="轻链序列")
    ordered_by: Mapped[str | None] = mapped_column(String(64), comment="下单人")
    ordered_at: Mapped[datetime | None] = mapped_column(DateTime, comment="下单时间")
    synthesis_started_at: Mapped[datetime | None] = mapped_column(DateTime, comment="合成开始时间")
    synthesis_ended_at: Mapped[datetime | None] = mapped_column(DateTime, comment="合成结束时间")
    project_level: Mapped[str | None] = mapped_column(String(64), comment="项目等级")
    remark: Mapped[str | None] = mapped_column(String(1000), comment="备注")
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="等待合成", server_default="等待合成", comment="状态"
    )
    created_by: Mapped[str | None] = mapped_column(String(64), comment="创建人")
    created_at: Mapped[datetime | None] = mapped_column(
        DateTime, server_default=func.current_timestamp(), comment="创建时间"
    )
    updated_at: Mapped[datetime | None] = mapped_column(
        DateTime,
        server_default=func.current_timestamp(),
        onupdate=func.current_timestamp(),
        comment="更新时间",
    )

    def to_dict(self) -> dict:
        return {column.name: _format_value(getattr(self, column.name)) for column in self.__table__.columns}


class MolecularGroupAFile(Base):
    __tablename__ = "molecular_group_a_file"
    __log_label__ = "A组策略表格"
    __audit_label__ = ("original_name",)
    __table_args__ = (
        Index("idx_molecular_group_a_file_order_id", "order_id"),
        {"comment": "A组构建策略表格"},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True, comment="主键ID")
    order_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("molecular_group_a_order.id", name="fk_molecular_group_a_file_order"),
        nullable=False,
        comment="A组工单ID",
    )
    file_kind: Mapped[str | None] = mapped_column(
        String(16), comment="文件种类：入库单、转染单；空表示原来的策略表格"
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
        return {column.name: _format_value(getattr(self, column.name)) for column in self.__table__.columns}


class MolecularDetectionTarget(Base):
    __tablename__ = "molecular_detection_target"
    __log_label__ = "产物检测靶标"
    __audit_label__ = ("name",)
    __table_args__ = (
        Index("idx_molecular_detection_target_order_id", "order_id"),
        {"comment": "检测单产物检测靶标"},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True, comment="主键ID")
    order_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("molecular_detection_order.id", name="fk_molecular_detection_target_order"), nullable=False, comment="检测单ID"
    )
    sort_no: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0", comment="行序")
    name: Mapped[str | None] = mapped_column(String(128), comment="名称")
    target_type: Mapped[str | None] = mapped_column(String(64), comment="类型")
    species: Mapped[str | None] = mapped_column(String(64), comment="种属")
    batch_no: Mapped[str | None] = mapped_column(String(64), comment="批次")
    passage: Mapped[str | None] = mapped_column(String(64), comment="代次")
    cell_amount: Mapped[str | None] = mapped_column(String(64), comment="细胞量")
    catalog_no: Mapped[str | None] = mapped_column(String(64), comment="货号")
    source: Mapped[str | None] = mapped_column(String(128), comment="来源")

    def to_dict(self) -> dict:
        return {column.name: _format_value(getattr(self, column.name)) for column in self.__table__.columns}


class MolecularDetectionControl(Base):
    __tablename__ = "molecular_detection_control"
    __log_label__ = "阳性对照"
    __audit_label__ = ("name",)
    __table_args__ = (
        Index("idx_molecular_detection_control_order_id", "order_id"),
        {"comment": "检测单阳性对照"},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True, comment="主键ID")
    order_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("molecular_detection_order.id", name="fk_molecular_detection_control_order"), nullable=False, comment="检测单ID"
    )
    sort_no: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0", comment="行序")
    name: Mapped[str | None] = mapped_column(String(128), comment="名称")
    catalog_batch: Mapped[str | None] = mapped_column(String(128), comment="货号批次")
    source: Mapped[str | None] = mapped_column(String(128), comment="来源")
    concentration: Mapped[str | None] = mapped_column(String(64), comment="浓度")

    def to_dict(self) -> dict:
        return {column.name: _format_value(getattr(self, column.name)) for column in self.__table__.columns}


class MolecularDetectionElisa(Base):
    __tablename__ = "molecular_detection_elisa"
    __log_label__ = "ELISA结果"
    __audit_label__ = ("qr_code",)
    __table_args__ = (
        Index("idx_molecular_detection_elisa_order_id", "order_id"),
        {"comment": "检测单ELISA结果板"},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True, comment="主键ID")
    order_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("molecular_detection_order.id", name="fk_molecular_detection_elisa_order"), nullable=False, comment="检测单ID"
    )
    sort_no: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0", comment="板序")
    qr_code: Mapped[str | None] = mapped_column(String(128), comment="二维码编号")
    immune_stage: Mapped[str | None] = mapped_column(String(64), comment="免疫阶段")
    dilutions: Mapped[list | None] = mapped_column(JSON, comment="八行稀释度")
    absorbance: Mapped[dict | None] = mapped_column(JSON, comment="吸光度预览")
    original_name: Mapped[str | None] = mapped_column(String(255), comment="Excel原文件名")
    storage_path: Mapped[str | None] = mapped_column(String(1024), comment="Excel存储路径")
    mime_type: Mapped[str | None] = mapped_column(String(128), comment="文件MIME")
    byte_size: Mapped[int | None] = mapped_column(BigInteger, comment="文件大小")
    positive_overrides: Mapped[dict | None] = mapped_column(JSON, comment="手改过的阳性孔")
    well_total: Mapped[int | None] = mapped_column(Integer, comment="检测板总孔数，空按96")
    detect_target: Mapped[str | None] = mapped_column(String(500), comment="检测靶标手填")
    uploaded_by: Mapped[str | None] = mapped_column(String(64), comment="上传人")
    created_at: Mapped[datetime | None] = mapped_column(
        DateTime, server_default=func.current_timestamp(), comment="创建时间"
    )
    updated_at: Mapped[datetime | None] = mapped_column(
        DateTime,
        server_default=func.current_timestamp(),
        onupdate=func.current_timestamp(),
        comment="更新时间",
    )

    def to_dict(self) -> dict:
        data = {column.name: _format_value(getattr(self, column.name)) for column in self.__table__.columns}
        data.pop("storage_path", None)
        return data


class MolecularDetectionFacsFile(Base):
    __tablename__ = "molecular_detection_facs_file"
    __log_label__ = "FACS结果"
    __audit_label__ = ("original_name",)
    __table_args__ = (
        Index("idx_molecular_detection_facs_file_order_id", "order_id"),
        {"comment": "检测单FACS结果文件"},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True, comment="主键ID")
    order_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("molecular_detection_order.id", name="fk_molecular_detection_facs_file_order"), nullable=False, comment="检测单ID"
    )
    original_name: Mapped[str] = mapped_column(String(255), nullable=False, comment="原文件名")
    storage_path: Mapped[str] = mapped_column(String(1024), nullable=False, comment="存储路径")
    mime_type: Mapped[str | None] = mapped_column(String(128), comment="文件MIME")
    byte_size: Mapped[int] = mapped_column(BigInteger, nullable=False, comment="文件大小")
    positive_overrides: Mapped[dict | None] = mapped_column(JSON, comment="手改过的阳性孔")
    uploaded_by: Mapped[str | None] = mapped_column(String(64), comment="上传人")
    created_at: Mapped[datetime | None] = mapped_column(
        DateTime, server_default=func.current_timestamp(), comment="上传时间"
    )

    def to_dict(self) -> dict:
        data = {column.name: _format_value(getattr(self, column.name)) for column in self.__table__.columns}
        data.pop("storage_path", None)
        return data


class MolecularLibraryInbound(Base):
    __tablename__ = "molecular_library_inbound"
    __log_label__ = "NGS入库记录"
    __audit_label__ = ("library_code",)
    __table_args__ = (
        Index("idx_molecular_library_inbound_order", "order_id"),
        Index("idx_molecular_library_inbound_batch", "batch_key"),
        Index("idx_molecular_library_inbound_on", "inbound_on"),
        {"comment": "NGS入库记录"},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True, comment="主键ID")
    order_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("molecular_library_order.id", name="fk_molecular_library_inbound_order"),
        nullable=False,
        comment="文库工单ID",
    )
    library_code: Mapped[str | None] = mapped_column(String(64), comment="建库编号快照")
    fridge_location: Mapped[str | None] = mapped_column(String(64), comment="库位置（冰箱孔位）")
    library_batch_no: Mapped[str | None] = mapped_column(String(64), comment="库批次号")
    inbound_on: Mapped[date | None] = mapped_column(Date, comment="入库日期")
    batch_key: Mapped[str] = mapped_column(String(64), nullable=False, comment="同一次点击的批次")
    created_at: Mapped[datetime | None] = mapped_column(
        DateTime, server_default=func.current_timestamp(), comment="创建时间"
    )

    def to_dict(self) -> dict:
        return {
            column.name: _format_value(getattr(self, column.name))
            for column in self.__table__.columns
        }


class MolecularLibraryInboundImage(Base):
    __tablename__ = "molecular_library_inbound_image"
    __log_label__ = "NGS入库图片"
    __audit_label__ = ("original_name",)
    __table_args__ = (
        Index("idx_molecular_library_inbound_image_batch", "batch_key"),
        {"comment": "NGS入库图片"},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True, comment="主键ID")
    batch_key: Mapped[str] = mapped_column(String(64), nullable=False, comment="同一次入库批次")
    original_name: Mapped[str] = mapped_column(String(255), nullable=False, comment="原文件名")
    storage_path: Mapped[str] = mapped_column(String(1024), nullable=False, comment="存储路径")
    mime_type: Mapped[str | None] = mapped_column(String(128), comment="文件MIME")
    byte_size: Mapped[int] = mapped_column(BigInteger, nullable=False, comment="文件大小")
    sha256: Mapped[str] = mapped_column(CHAR(64), nullable=False, comment="文件哈希")
    uploaded_by: Mapped[str | None] = mapped_column(String(64), comment="上传人")
    created_at: Mapped[datetime | None] = mapped_column(
        DateTime, server_default=func.current_timestamp(), comment="上传时间"
    )

    def to_dict(self) -> dict:
        data = {column.name: _format_value(getattr(self, column.name)) for column in self.__table__.columns}
        data.pop("storage_path", None)
        return data


class MolecularMenuView(Base):
    """早期按用户记录的打开时间。保留历史数据，不再作为菜单状态来源。"""

    __tablename__ = "molecular_menu_view"
    __log_label__ = "菜单已读"
    __audit_label__ = ("module_key",)
    __table_args__ = (
        UniqueConstraint("user_id", "module_key", name="uk_molecular_menu_view_user_module"),
        {"comment": "分子与细胞菜单已读时间", "info": {"retired": True}},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True, comment="主键ID")
    user_id: Mapped[int] = mapped_column(BigInteger, nullable=False, comment="登录用户")
    module_key: Mapped[str] = mapped_column(String(32), nullable=False, comment="分子与细胞菜单")
    viewed_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, comment="上次打开列表的时间")


class MolecularMenuPending(Base):
    __tablename__ = "molecular_menu_pending"
    __log_label__ = "菜单未读"
    __audit_label__ = ("module_key",)
    __table_args__ = (
        UniqueConstraint("module_key", "kind", "entity_id", name="uk_molecular_menu_pending_entity"),
        Index("idx_molecular_menu_pending_open", "module_key", "cleared_at"),
        {"comment": "分子与细胞菜单未读：新工单直到该模块管理人或总管理开始、结束、删除、交接"},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True, comment="主键ID")
    module_key: Mapped[str] = mapped_column(String(32), nullable=False, comment="分子与细胞菜单")
    kind: Mapped[str] = mapped_column(String(16), nullable=False, default="order", server_default="order", comment="同一菜单下的单据种类")
    entity_id: Mapped[int] = mapped_column(BigInteger, nullable=False, comment="工单主键")
    scope_key: Mapped[str | None] = mapped_column(String(64), comment="建库类型，用来按范围计数")
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, comment="记成未读的时间")
    cleared_at: Mapped[datetime | None] = mapped_column(DateTime, comment="管理人处理掉这条未读的时间")
