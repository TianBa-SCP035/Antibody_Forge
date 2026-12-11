-- 回退：把细胞出库审核码插回 molecular_admin。不要执行，除非要撤销 2026-12-11 这次删除。
-- 原行 sys_permission_bundle_item.id = 630
INSERT INTO sys_permission_bundle_item (id, bundle_code, permission_code)
VALUES (630, 'molecular_admin', 'molecular.library.cell_checkout.review');
