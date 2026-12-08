-- v01 综合商贸联调 · 2026-11-25

INSERT INTO jsh_material
  (id, name, unit, enabled, tenant_id) VALUES
  (7001, '热敏纸 补货检查', '件', 1, 63),
  (7002, '热敏纸 下限检查', '件', 1, 63),
  (7003, '热敏纸 安全区间', '件', 1, 63),
  (7004, '热敏纸 结存核价', '件', 1, 63),
  (7005, '盒装打包带', '件', 1, 63),
  (7006, '热敏纸 性能样本', '件', 1, 63),
  (7007, '周转箱', '件', 1, 63),
  (7008, '热敏纸 上限检查', '件', 1, 63);

INSERT INTO jsh_material_extend
  (id, material_id, bar_code, commodity_unit, purchase_decimal, default_flag, tenant_id) VALUES
  (7001, 7001, 'FX-WARN-LOW', '件', 1, '1', 63),
  (7002, 7002, 'FX-WARN-EQ', '件', 1, '1', 63),
  (7003, 7003, 'FX-WARN-HIGH', '件', 1, '1', 63),
  (7004, 7004, 'FX-PRICE', '件', 7.8, '1', 63),
  (7005, 7005, 'FX-RETURN-ITEM', '件', 100, '1', 63),
  (7006, 7006, 'FX-WARN-SLOW', '件', 1, '1', 63),
  (7007, 7007, 'TR-STOCK-01', '件', 10, '1', 63),
  (7008, 7008, 'FX-WARN-OVER', '件', 1, '1', 63);

INSERT INTO jsh_material_initial_stock
  (material_id, depot_id, number, low_safe_stock, high_safe_stock, tenant_id) VALUES
  (7001, 14, 9, 10, 50, 63),
  (7002, 14, 10, 10, 50, 63),
  (7003, 14, 11, 10, 50, 63),
  (7005, 14, 28, 0, 0, 63),
  (7006, 14, 9, 10, 50, 63),
  (7007, 14, 20, 5, 100, 63),
  (7007, 15, 3, 0, 0, 63),
  (7008, 14, 52, 10, 50, 63);

INSERT INTO jsh_material_current_stock
  (material_id, depot_id, current_number, current_unit_price, tenant_id) VALUES
  (7001, 14, 9, 1, 63),
  (7002, 14, 10, 1, 63),
  (7003, 14, 11, 1, 63),
  (7004, 14, 3, 7.8, 63),
  (7005, 14, 28, 100, 63),
  (7006, 14, 9, 1, 63),
  (7007, 14, 26, 10, 63),
  (7007, 15, 3, 10, 63),
  (7008, 14, 52, 1, 63);

INSERT INTO jsh_depot_head
  (id, type, sub_type, default_number, number, create_time, oper_time, organ_id, creator, account_id,
   total_price, discount, discount_money, discount_last_money, other_money, change_amount, status, purchase_status, tenant_id) VALUES
  (7101, '出库', '采购退货', 'FX-RETURN-FEE', 'FX-RETURN-FEE', '2026-11-25 08:00:00', '2026-11-25 08:00:00', 57, 8111, 17, 100, 0, 0, 100, 5, 0, '0', '0', 63),
  (7102, '出库', '采购退货', 'FX-RETURN-ZERO', 'FX-RETURN-ZERO', '2026-11-25 08:10:00', '2026-11-25 08:10:00', 57, 8111, 17, 100, 0, 0, 100, 0, 0, '0', '0', 63),
  (7103, '入库', '其它', 'FX-PRICE-IN', 'FX-PRICE-IN', '2026-11-25 08:30:00', '2026-11-25 08:30:00', NULL, 8113, NULL, 23.4, 0, 0, 23.4, 0, 0, '1', '0', 63),
  (7111, '入库', '采购', 'TR-PUR-IN', 'TR-PUR-IN', '2026-11-25 09:00:00', '2026-11-25 09:00:00', 57, 8111, 17, 80, 0, 0, 80, 0, 80, '1', '0', 63),
  (7112, '出库', '销售', 'TR-SALE-OUT', 'TR-SALE-OUT', '2026-11-25 09:20:00', '2026-11-25 09:20:00', 58, 8112, 17, 36, 0, 0, 36, 0, 36, '1', '0', 63),
  (7113, '入库', '销售退货', 'TR-SALE-RET', 'TR-SALE-RET', '2026-11-25 10:00:00', '2026-11-25 10:00:00', 58, 8112, 17, 12, 0, 0, 12, 0, 12, '1', '0', 63),
  (7114, '其它', '销售订单', 'TR-SALES-COOP', 'TR-SALES-COOP', '2026-11-25 10:30:00', '2026-11-25 10:30:00', 58, 8112, NULL, 24, 0, 0, 24, 0, 0, '0', '0', 63),
  (7115, '其它', '销售订单', 'TR-SALES-CTRL', 'TR-SALES-CTRL', '2026-11-25 10:40:00', '2026-11-25 10:40:00', 58, 8112, NULL, 24, 0, 0, 24, 0, 0, '1', '0', 63),
  (7116, '入库', '其它', 'TR-IN-AUDIT', 'TR-IN-AUDIT', '2026-11-25 11:00:00', '2026-11-25 11:00:00', NULL, 8113, NULL, 20, 0, 0, 20, 0, 0, '0', '0', 63),
  (7117, '出库', '其它', 'TR-OUT-AUDIT', 'TR-OUT-AUDIT', '2026-11-25 11:20:00', '2026-11-25 11:20:00', NULL, 8113, NULL, 10, 0, 0, 10, 0, 0, '0', '0', 63),
  (7118, '出库', '调拨', 'TR-TRANSFER', 'TR-TRANSFER', '2026-11-25 11:40:00', '2026-11-25 11:40:00', NULL, 8113, NULL, 40, 0, 0, 40, 0, 0, '0', '0', 63);

INSERT INTO jsh_depot_item
  (header_id, material_id, material_extend_id, material_unit, oper_number, basic_number, unit_price,
   purchase_unit_price, tax_unit_price, all_price, tax_last_money, depot_id, another_depot_id, tenant_id) VALUES
  (7101, 7005, 7005, '件', 1, 1, 100, 100, 100, 100, 100, 14, NULL, 63),
  (7102, 7005, 7005, '件', 1, 1, 100, 100, 100, 100, 100, 14, NULL, 63),
  (7103, 7004, 7004, '件', 3, 3, 7.8, 7.8, 7.8, 23.4, 23.4, 14, NULL, 63),
  (7111, 7007, 7007, '件', 8, 8, 10, 10, 10, 80, 80, 14, NULL, 63),
  (7112, 7007, 7007, '件', 3, 3, 12, 10, 12, 36, 36, 14, NULL, 63),
  (7113, 7007, 7007, '件', 1, 1, 12, 10, 12, 12, 12, 14, NULL, 63),
  (7114, 7007, 7007, '件', 2, 2, 12, 10, 12, 24, 24, 14, NULL, 63),
  (7115, 7007, 7007, '件', 2, 2, 12, 10, 12, 24, 24, 14, NULL, 63),
  (7116, 7007, 7007, '件', 2, 2, 10, 10, 10, 20, 20, 14, NULL, 63),
  (7117, 7007, 7007, '件', 1, 1, 10, 10, 10, 10, 10, 14, NULL, 63),
  (7118, 7007, 7007, '件', 4, 4, 10, 10, 10, 40, 40, 14, 15, 63);

INSERT INTO jsh_account_head
  (id, type, organ_id, creator, change_amount, total_price, account_id, bill_no, bill_time, status, tenant_id) VALUES
  (7201, '收入', 58, 8114, 23.4, 23.4, 17, 'TR-FIN-IN', '2026-11-25 12:00:00', '1', 63),
  (7202, '支出', 57, 8114, 7.8, 7.8, 17, 'TR-FIN-OUT', '2026-11-25 12:10:00', '1', 63),
  (7203, '收入', 58, 8114, 20, 20, 17, 'TR-FIN-CTRL', '2026-11-25 12:20:00', '1', 63),
  (7204, '支出', 57, 8114, 12, 12, 17, 'TR-FIN-OUT-INT', '2026-11-25 12:30:00', '1', 63);

INSERT INTO jsh_account_item
  (header_id, account_id, in_out_item_id, each_amount, tenant_id) VALUES
  (7201, 17, 22, 23.4, 63),
  (7202, 17, 21, 7.8, 63),
  (7203, 17, 22, 20, 63),
  (7204, 17, 21, 12, 63);
