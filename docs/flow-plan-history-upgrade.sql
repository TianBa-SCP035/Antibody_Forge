-- 已有库上线前只执行一次，保留原有两列。旧记录不自动补写。
ALTER TABLE discovery_synthesis_order
  ADD COLUMN flow_plan_history JSON NULL COMMENT '历次重检前的计划日期',
  ALGORITHM=INSTANT;
