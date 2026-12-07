-- 在从 jsh_erp.sql 全新导入的练习库 jsh_erp 中执行一次。
-- 使用种子租户 63、仓库 1（14）、供应商 1（57）和账户 1（17）。
SET NAMES utf8mb4;
START TRANSACTION;

INSERT INTO jsh_material (id, name, unit, enabled, tenant_id) VALUES
  (7001, '练习商品 下限以下', '件', 1, 63),
  (7002, '练习商品 恰好下限', '件', 1, 63),
  (7003, '练习商品 下限以上', '件', 1, 63),
  (7004, '练习商品 结存金额', '件', 1, 63),
  (7005, '练习商品 采购退货', '件', 1, 63);

INSERT INTO jsh_material_extend
  (id, material_id, bar_code, commodity_unit, purchase_decimal, default_flag, tenant_id) VALUES
  (7001, 7001, 'FX-WARN-LOW', '件', 1, '1', 63),
  (7002, 7002, 'FX-WARN-EQ', '件', 1, '1', 63),
  (7003, 7003, 'FX-WARN-HIGH', '件', 1, '1', 63),
  (7004, 7004, 'FX-PRICE', '件', 7.80, '1', 63),
  (7005, 7005, 'FX-RETURN-ITEM', '件', 100.00, '1', 63);

INSERT INTO jsh_material_initial_stock
  (material_id, depot_id, number, low_safe_stock, high_safe_stock, tenant_id) VALUES
  (7001, 14, 9, 10, 50, 63),
  (7002, 14, 10, 10, 50, 63),
  (7003, 14, 11, 10, 50, 63),
  (7005, 14, 20, 0, 0, 63);

INSERT INTO jsh_material_current_stock
  (material_id, depot_id, current_number, current_unit_price, tenant_id) VALUES
  (7001, 14, 9, 1, 63), (7002, 14, 10, 1, 63), (7003, 14, 11, 1, 63),
  (7004, 14, 3, 7.80, 63), (7005, 14, 20, 100, 63);

INSERT INTO jsh_depot_head
  (id, type, sub_type, default_number, number, create_time, oper_time, organ_id,
   creator, account_id, total_price, discount, discount_money, discount_last_money,
   other_money, change_amount, status, tenant_id) VALUES
  (7101, '出库', '采购退货', 'FX-RETURN-FEE', 'FX-RETURN-FEE',
   '2026-11-25 08:00:00', '2026-11-25 08:00:00', 57, 63, 17, 100, 0, 0, 100, 5, 0, '0', 63),
  (7102, '出库', '采购退货', 'FX-RETURN-ZERO', 'FX-RETURN-ZERO',
   '2026-11-25 08:00:00', '2026-11-25 08:00:00', 57, 63, 17, 100, 0, 0, 100, 0, 0, '0', 63),
  (7103, '入库', '其它入库', 'FX-PRICE-IN', 'FX-PRICE-IN',
   '2026-11-25 08:00:00', '2026-11-25 08:00:00', NULL, 63, NULL, 23.40, 0, 0, 23.40, 0, 0, '1', 63);

INSERT INTO jsh_depot_item
  (header_id, material_id, material_extend_id, material_unit, oper_number, basic_number,
   unit_price, purchase_unit_price, tax_unit_price, all_price, tax_last_money, depot_id, tenant_id) VALUES
  (7101, 7005, 7005, '件', 1, 1, 100, 100, 100, 100, 100, 14, 63),
  (7102, 7005, 7005, '件', 1, 1, 100, 100, 100, 100, 100, 14, 63),
  (7103, 7004, 7004, '件', 3, 3, 7.80, 7.80, 7.80, 23.40, 23.40, 14, 63);

COMMIT;
