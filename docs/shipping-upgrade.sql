-- 仅已有库上线前执行一次。新库直接使用 vita-database.sql。
CREATE TABLE IF NOT EXISTS synthesis_shipping_record (
  id BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY,
  corp_name VARCHAR(64) NOT NULL,
  order_no VARCHAR(64) NOT NULL,
  tracking_number VARCHAR(128) NOT NULL,
  goods VARCHAR(32) NOT NULL,
  send_out_date DATE NOT NULL,
  source VARCHAR(8) NOT NULL,
  received_at DATETIME NOT NULL,
  updated_at DATETIME NOT NULL,
  UNIQUE KEY uk_shipping_package (corp_name, order_no, tracking_number)
) COMMENT='合成发货记录';

ALTER TABLE discovery_synthesis_order
  ADD COLUMN tracking_number TEXT NULL COMMENT '快递单号',
  ADD COLUMN shipping_date DATE NULL COMMENT '首次上清实际发货日期',
  ADD COLUMN shipping_checked_at DATETIME NULL COMMENT '发货补查时间';
