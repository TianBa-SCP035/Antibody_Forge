from datetime import datetime

from sqlalchemy import BigInteger, DateTime, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from db.session import Base
from models.types import DateString


class ShippingRecord(Base):
    __tablename__ = "synthesis_shipping_record"
    __log_label__ = "合成发货记录"
    __audit_label__ = ("order_no", "tracking_number")
    __table_args__ = (
        UniqueConstraint("corp_name", "order_no", "tracking_number", name="uk_shipping_package"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    corp_name: Mapped[str] = mapped_column(String(64))
    order_no: Mapped[str] = mapped_column(String(64))
    tracking_number: Mapped[str] = mapped_column(String(128))
    goods: Mapped[str] = mapped_column(String(32))
    send_out_date: Mapped[str] = mapped_column(DateString)
    source: Mapped[str] = mapped_column(String(8))
    received_at: Mapped[datetime] = mapped_column(DateTime)
    updated_at: Mapped[datetime] = mapped_column(DateTime)
