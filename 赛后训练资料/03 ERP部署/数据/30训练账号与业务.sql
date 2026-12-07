SET NAMES utf8mb4;
START TRANSACTION;

UPDATE jsh_platform_config SET platform_value = '0' WHERE platform_key = 'register_flag';
UPDATE jsh_tenant SET login_name = 'trainingadmin', user_num_limit = 11 WHERE tenant_id = 63;
DELETE FROM jsh_user WHERE id <> 63;
UPDATE jsh_user SET username = '系统管理员', login_name = 'trainingadmin', password = MD5('Training!2026'),
  position = '系统管理员', department = '训练中心', email = NULL, phonenum = NULL WHERE id = 63;

DELETE FROM jsh_orga_user_rel;
DELETE FROM jsh_organization;
INSERT INTO jsh_organization (id, org_no, org_abr, parent_id, sort, tenant_id) VALUES
  (8000, 'TRAIN', '训练中心', NULL, '0', 63),
  (8001, 'PUR', '采购部', 8000, '1', 63), (8002, 'SAL', '销售部', 8000, '2', 63),
  (8003, 'STK', '仓库部', 8000, '3', 63), (8004, 'FIN', '财务部', 8000, '4', 63);

DELETE FROM jsh_role WHERE id NOT IN (4, 10);
INSERT INTO jsh_role (id, name, type, enabled, tenant_id) VALUES
  (8011, '采购主管', '本部门数据', b'1', 63), (8021, '采购专员', '本部门数据', b'1', 63),
  (8012, '销售主管', '本部门数据', b'1', 63), (8022, '销售专员', '本部门数据', b'1', 63),
  (8013, '仓库主管', '本部门数据', b'1', 63), (8023, '仓库专员', '本部门数据', b'1', 63),
  (8014, '财务主管', '本部门数据', b'1', 63), (8024, '财务专员', '本部门数据', b'1', 63);

INSERT INTO jsh_user (id, username, login_name, password, leader_flag, position, department, tenant_id) VALUES
  (8111, '采购主管', 'purchaselead', MD5('Training!2026'), '1', '主管', '采购部', 63),
  (8112, '销售主管', 'saleslead', MD5('Training!2026'), '1', '主管', '销售部', 63),
  (8113, '仓库主管', 'stocklead', MD5('Training!2026'), '1', '主管', '仓库部', 63),
  (8114, '财务主管', 'finlead', MD5('Training!2026'), '1', '主管', '财务部', 63),
  (8121, '采购专员甲', 'purchase01', MD5('Training!2026'), '0', '专员', '采购部', 63),
  (8122, '采购专员乙', 'purchase02', MD5('Training!2026'), '0', '专员', '采购部', 63),
  (8123, '销售专员甲', 'sales01', MD5('Training!2026'), '0', '专员', '销售部', 63),
  (8124, '销售专员乙', 'sales02', MD5('Training!2026'), '0', '专员', '销售部', 63),
  (8125, '仓库专员', 'stock01', MD5('Training!2026'), '0', '专员', '仓库部', 63),
  (8126, '财务专员', 'fin01', MD5('Training!2026'), '0', '专员', '财务部', 63);

INSERT INTO jsh_orga_user_rel (orga_id, user_id, user_blng_orga_dspl_seq, tenant_id) VALUES
  (8000, 63, '1', 63),
  (8001, 8111, '1', 63), (8001, 8121, '2', 63), (8001, 8122, '3', 63),
  (8002, 8112, '1', 63), (8002, 8123, '2', 63), (8002, 8124, '3', 63),
  (8003, 8113, '1', 63), (8003, 8125, '2', 63), (8004, 8114, '1', 63), (8004, 8126, '2', 63);

DELETE FROM jsh_user_business WHERE NOT (type = 'RoleFunctions' AND key_id IN ('4','10'));
INSERT INTO jsh_user_business (type, key_id, value, tenant_id) VALUES
  ('UserRole', '63', '[10]', 63),
  ('UserRole', '8111', '[8011]', 63), ('UserRole', '8121', '[8021]', 63), ('UserRole', '8122', '[8021]', 63),
  ('UserRole', '8112', '[8012]', 63), ('UserRole', '8123', '[8022]', 63), ('UserRole', '8124', '[8022]', 63),
  ('UserRole', '8113', '[8013]', 63), ('UserRole', '8125', '[8023]', 63),
  ('UserRole', '8114', '[8014]', 63), ('UserRole', '8126', '[8024]', 63);
INSERT INTO jsh_user_business (type, key_id, value, tenant_id)
  SELECT 'UserDepot', id, '[14][15]', 63 FROM jsh_user;
INSERT INTO jsh_user_business (type, key_id, value, tenant_id)
  SELECT 'UserCustomer', id, '[58][59][71]', 63 FROM jsh_user;
INSERT INTO jsh_user_business (type, key_id, value, btn_str, tenant_id) VALUES
  ('RoleFunctions', '8011', '[32][33][199][241][198][208][237][24][25]', '[{"funId":33,"btnStr":"1,2,3,7"},{"funId":199,"btnStr":"1,2,3,7"},{"funId":241,"btnStr":"1,2,3,7"}]', 63),
  ('RoleFunctions', '8021', '[32][33][199][241][198][208][237][24][25]', '[{"funId":33,"btnStr":"1"},{"funId":199,"btnStr":"1"},{"funId":241,"btnStr":"1"}]', 63),
  ('RoleFunctions', '8012', '[38][41][200][242][198][209][235][24][217]', '[{"funId":41,"btnStr":"1,2,3,7"},{"funId":200,"btnStr":"1,2,3,7"},{"funId":242,"btnStr":"1,2,3,7"}]', 63),
  ('RoleFunctions', '8022', '[38][41][200][242][198][209][235][24][217]', '[{"funId":41,"btnStr":"1"},{"funId":200,"btnStr":"1"},{"funId":242,"btnStr":"1"}]', 63),
  ('RoleFunctions', '8013', '[239][40][201][202][198][59][226][227][244][246][248][24][26][21][23]', '[{"funId":40,"btnStr":"1,2,3,7"},{"funId":201,"btnStr":"1,2,3,7"},{"funId":202,"btnStr":"1,2,3,7"}]', 63),
  ('RoleFunctions', '8023', '[239][40][201][202][198][59][226][227][244][246][248][24][26][21][23]', '[{"funId":40,"btnStr":"1"},{"funId":201,"btnStr":"1"},{"funId":202,"btnStr":"1"}]', 63),
  ('RoleFunctions', '8014', '[44][197][203][204][205][206][198][207][24][194][195]', '[{"funId":197,"btnStr":"1,2,3,7"},{"funId":203,"btnStr":"1,2,3,7"},{"funId":204,"btnStr":"1,2,3,7"},{"funId":205,"btnStr":"1,2,3,7"}]', 63),
  ('RoleFunctions', '8024', '[44][197][203][204][205][206][198][207][24][194][195]', '[{"funId":197,"btnStr":"1"},{"funId":203,"btnStr":"1"},{"funId":204,"btnStr":"1"},{"funId":205,"btnStr":"1"}]', 63);

UPDATE jsh_depot_head SET creator = 8111 WHERE id IN (7101, 7102);
UPDATE jsh_depot_head SET creator = 8113 WHERE id = 7103;
INSERT INTO jsh_material (id, name, unit, enabled, tenant_id) VALUES
  (7006, '练习商品 查询样本', '件', 1, 63),
  (7007, '练习商品 联动单据', '件', 1, 63);
INSERT INTO jsh_material_extend
  (id, material_id, bar_code, commodity_unit, purchase_decimal, default_flag, tenant_id) VALUES
  (7006, 7006, 'FX-WARN-SLOW', '件', 1, '1', 63),
  (7007, 7007, 'TR-STOCK-01', '件', 10, '1', 63);
INSERT INTO jsh_material_initial_stock
  (material_id, depot_id, number, low_safe_stock, high_safe_stock, tenant_id) VALUES
  (7006, 14, 9, 10, 50, 63), (7007, 14, 20, 5, 50, 63), (7007, 15, 3, 0, 0, 63);
INSERT INTO jsh_material_current_stock
  (material_id, depot_id, current_number, current_unit_price, tenant_id) VALUES
  (7006, 14, 9, 1, 63), (7007, 14, 26, 10, 63), (7007, 15, 3, 10, 63);

INSERT INTO jsh_depot_head
  (id, type, sub_type, default_number, number, create_time, oper_time, organ_id,
   creator, account_id, total_price, discount, discount_money, discount_last_money,
   other_money, change_amount, status, tenant_id) VALUES
  (7111, '入库', '采购入库', 'TR-PUR-IN', 'TR-PUR-IN', '2026-11-25 09:00:00', '2026-11-25 09:00:00', 57, 8111, 17, 80, 0, 0, 80, 0, 80, '1', 63),
  (7112, '出库', '销售出库', 'TR-SALE-OUT', 'TR-SALE-OUT', '2026-11-25 09:20:00', '2026-11-25 09:20:00', 58, 8112, 17, 36, 0, 0, 36, 0, 36, '1', 63),
  (7113, '入库', '销售退货', 'TR-SALE-RET', 'TR-SALE-RET', '2026-11-25 10:00:00', '2026-11-25 10:00:00', 58, 8112, 17, 12, 0, 0, 12, 0, 12, '1', 63),
  (7114, '其它', '销售订单', 'TR-SALES-COOP', 'TR-SALES-COOP', '2026-11-25 10:30:00', '2026-11-25 10:30:00', 58, 8112, 17, 24, 0, 0, 24, 0, 0, '0', 63),
  (7115, '其它', '销售订单', 'TR-SALES-CTRL', 'TR-SALES-CTRL', '2026-11-25 10:40:00', '2026-11-25 10:40:00', 58, 8112, 17, 24, 0, 0, 24, 0, 0, '1', 63),
  (7116, '入库', '其它入库', 'TR-IN-AUDIT', 'TR-IN-AUDIT', '2026-11-25 11:00:00', '2026-11-25 11:00:00', NULL, 8113, NULL, 20, 0, 0, 20, 0, 0, '0', 63),
  (7117, '出库', '其它出库', 'TR-OUT-AUDIT', 'TR-OUT-AUDIT', '2026-11-25 11:20:00', '2026-11-25 11:20:00', NULL, 8113, NULL, 10, 0, 0, 10, 0, 0, '0', 63),
  (7118, '出库', '调拨出库', 'TR-TRANSFER', 'TR-TRANSFER', '2026-11-25 11:40:00', '2026-11-25 11:40:00', NULL, 8113, NULL, 40, 0, 0, 40, 0, 0, '0', 63);

INSERT INTO jsh_depot_item
  (header_id, material_id, material_extend_id, material_unit, oper_number, basic_number,
   unit_price, purchase_unit_price, tax_unit_price, all_price, tax_last_money, depot_id, another_depot_id, tenant_id) VALUES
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
  (7201, '收入', 58, 8114, 23.40, 23.40, 17, 'TR-FIN-IN', '2026-11-25 12:00:00', '1', 63),
  (7202, '支出', 57, 8114, 7.80, 7.80, 17, 'TR-FIN-OUT', '2026-11-25 12:20:00', '1', 63),
  (7203, '收入', 58, 8114, 20.00, 20.00, 17, 'TR-FIN-CTRL', '2026-11-25 12:40:00', '1', 63);
INSERT INTO jsh_account_item (header_id, account_id, in_out_item_id, each_amount, tenant_id) VALUES
  (7201, 17, 22, 23.40, 63), (7202, 17, 21, 7.80, 63), (7203, 17, 22, 20.00, 63);

COMMIT;
