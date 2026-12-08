UPDATE jsh_platform_config SET platform_value = '0' WHERE platform_key = 'register_flag';
UPDATE jsh_system_config SET force_approval_flag = '1', minus_stock_flag = '0',
  in_out_manage_flag = '0' WHERE tenant_id = 63;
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
  ('RoleFunctions', '8011', '[32][33][199][241][198][208][237][59][246][244][24][25][26]', '[{"funId":33,"btnStr":"1,2,3,7"},{"funId":199,"btnStr":"1,2,3,7"},{"funId":241,"btnStr":"1,2,3,7"}]', 63),
  ('RoleFunctions', '8021', '[32][33][199][241][198][208][237][59][246][244][24][25][26]', '[{"funId":33,"btnStr":"1"},{"funId":199,"btnStr":"1"},{"funId":241,"btnStr":"1"}]', 63),
  ('RoleFunctions', '8012', '[38][41][200][242][198][209][235][59][226][227][246][24][217][26]', '[{"funId":41,"btnStr":"1,2,3,7"},{"funId":200,"btnStr":"1,2,3,7"},{"funId":242,"btnStr":"1,2,3,7"}]', 63),
  ('RoleFunctions', '8022', '[38][41][200][242][198][209][235][59][226][227][246][24][217][26]', '[{"funId":41,"btnStr":"1"},{"funId":200,"btnStr":"1"},{"funId":242,"btnStr":"1"}]', 63),
  ('RoleFunctions', '8013', '[239][40][201][202][198][59][226][227][244][246][248][24][26][21][23]', '[{"funId":40,"btnStr":"1,2,3,7"},{"funId":201,"btnStr":"1,2,3,7"},{"funId":202,"btnStr":"1,2,3,7"}]', 63),
  ('RoleFunctions', '8023', '[239][40][201][202][198][59][226][227][244][246][248][24][26][21][23]', '[{"funId":40,"btnStr":"1"},{"funId":201,"btnStr":"1"},{"funId":202,"btnStr":"1"}]', 63),
  ('RoleFunctions', '8014', '[44][197][203][204][205][206][198][207][235][237][24][194][195]', '[{"funId":197,"btnStr":"1,2,3,7"},{"funId":203,"btnStr":"1,2,3,7"},{"funId":204,"btnStr":"1,2,3,7"},{"funId":205,"btnStr":"1,2,3,7"}]', 63),
  ('RoleFunctions', '8024', '[44][197][203][204][205][206][198][207][235][237][24][194][195]', '[{"funId":197,"btnStr":"1"},{"funId":203,"btnStr":"1"},{"funId":204,"btnStr":"1"},{"funId":205,"btnStr":"1"}]', 63);
