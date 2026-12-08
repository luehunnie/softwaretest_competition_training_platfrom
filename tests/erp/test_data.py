import json
import re
import sqlite3
from decimal import Decimal
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[2]
ERP = ROOT / '赛后训练资料/03 ERP部署'
WEB = ERP / '源码/jshERP-web/src'
BOOT = ERP / '源码/jshERP-boot/src/main'
VERSIONS = ROOT / 'erp_versions'
BILL_MENUS = {
    'PurchaseIn': ('入库', '采购'), 'PurchaseBack': ('出库', '采购退货'),
    'SaleOut': ('出库', '销售'), 'SaleBack': ('入库', '销售退货'),
    'SaleOrder': ('其它', '销售订单'), 'OtherIn': ('入库', '其它'),
    'OtherOut': ('出库', '其它'), 'AllocationOut': ('出库', '调拨'),
}


@pytest.mark.parametrize('version_id', [f'v{i:02}' for i in range(1, 11)])
def test_seed_balances_and_subtypes(version_id):
    version = VERSIONS / version_id
    manifest = json.loads((version / 'manifest.json').read_text())
    spec = json.loads((version / 'rubric.json').read_text())['artifact_specs']
    seed = (version / 'seed.sql').read_text()
    schema = (ERP / '源码/jshERP-boot/docs/jsh_erp.sql').read_text(encoding='utf-8-sig')
    with sqlite3.connect(':memory:') as db:
        for table, body in re.findall(r'CREATE TABLE `(\w+)`\s+\((.*?)\n\) ENGINE', schema, re.S):
            columns = re.findall(r'^  `(\w+)` (\w+)', body, re.M)
            db.execute(f"CREATE TABLE {table} ({', '.join(f'{name} {kind}' for name, kind in columns)})")
        db.executescript(seed)
        assert db.execute('SELECT DISTINCT type, sub_type FROM jsh_depot_head').fetchall()
        assert {tuple(row) for row in db.execute('SELECT type, sub_type FROM jsh_depot_head')} == set(BILL_MENUS.values())
        assert db.execute("SELECT count(*) FROM jsh_depot_head WHERE purchase_status = '0'").fetchone() == (11,)
        assert set(db.execute('SELECT substr(oper_time, 1, 10) FROM jsh_depot_head')) == {(manifest['business_date'],)}
        expenses = db.execute("SELECT change_amount FROM jsh_account_head WHERE type = '支出'").fetchall()
        assert len(expenses) == 2 and {bool(Decimal(str(value)) % 1) for value, in expenses} == {True, False}
        assert not db.execute('''SELECT h.bill_no FROM jsh_account_head h JOIN jsh_account_item i ON h.id = i.header_id
                              WHERE h.change_amount != i.each_amount OR h.account_id != i.account_id''').fetchall()

        balances = {(mid, depot): count for mid, depot, count in db.execute(
            'SELECT material_id, depot_id, number FROM jsh_material_initial_stock')}
        for mid, depot, dest, qty, kind in db.execute('''
            SELECT i.material_id, i.depot_id, i.another_depot_id, i.basic_number, h.type
            FROM jsh_depot_item i JOIN jsh_depot_head h ON i.header_id = h.id
            WHERE h.status = '1' AND h.type IN ('入库', '出库')
        '''):
            balances[(mid, depot)] = balances.get((mid, depot), 0) + (qty if kind == '入库' else -qty)
            if dest:
                balances[(mid, dest)] = balances.get((mid, dest), 0) + qty
        assert balances == {(mid, depot): count for mid, depot, count in db.execute(
            'SELECT material_id, depot_id, current_number FROM jsh_material_current_stock')}
        for sample in spec['A7']['tasks'][2]['samples'] + [spec['A9']['slow_sample']]:
            assert db.execute('''SELECT s.current_number, initial.low_safe_stock, initial.high_safe_stock
                FROM jsh_material_extend m JOIN jsh_material_current_stock s ON m.material_id = s.material_id
                JOIN jsh_material_initial_stock initial USING (material_id, depot_id)
                WHERE m.bar_code = ? AND s.depot_id = 14''', (sample['sample_code'],)).fetchone() == (
                sample['current_number'], sample['low_safe_stock'], sample['high_safe_stock'])
        for task in spec['A7']['tasks'][:2]:
            total, fee = db.execute('SELECT discount_last_money, other_money FROM jsh_depot_head WHERE number = ?',
                                    (task['sample_code'],)).fetchone()
            assert Decimal(str(total)) + Decimal(str(fee)) == Decimal(task['expected']['need_back_money'])
        valuation = spec['A7']['tasks'][3]
        count, price = db.execute('''SELECT s.current_number, e.purchase_decimal FROM jsh_material_extend e
            JOIN jsh_material_current_stock s USING (material_id) WHERE e.bar_code = ? AND s.depot_id = 14''',
                                  (valuation['sample_code'],)).fetchone()
        assert count == valuation['expected']['total_stock']
        assert Decimal(str(price)) * count == Decimal(valuation['expected']['total_count'])


def test_menu_filters_and_role_permissions():
    for menu, (kind, sub_type) in BILL_MENUS.items():
        vue = (WEB / 'views/bill' / f'{menu}List.vue').read_text()
        assert f'type: "{kind}"' in vue and f'subType: "{sub_type}"' in vue
    head_mapper = (BOOT / 'resources/mapper_xml/DepotHeadMapperEx.xml').read_text()
    assert re.search(r'dh\.sub_type\s*=\s*#\{subType\}', head_mapper)
    common_sql = (ERP / '数据/30训练账号与业务.sql').read_text()
    assert "force_approval_flag = '1', minus_stock_flag = '0'" in common_sql
    assert not any(table in common_sql for table in ('jsh_depot_head', 'jsh_material', 'jsh_account_head'))
    assert {name for name in re.findall(r"'([^']+)', MD5\(", common_sql)} == {
        'purchaselead', 'purchase01', 'purchase02', 'saleslead', 'sales01', 'sales02',
        'stocklead', 'stock01', 'finlead', 'fin01',
    }
    assert "login_name = 'trainingadmin'" in common_sql
    menus = {
        1: {32, 33, 199, 198, 237, 59, 246, 24, 25, 26},
        2: {38, 41, 200, 242, 198, 235, 59, 226, 246, 24, 217},
        3: {239, 40, 201, 202, 198, 59, 226, 227, 244, 246, 248, 24, 26},
        4: {44, 197, 203, 198, 207, 235, 237, 24, 194, 195},
    }
    for role, menu_ids, buttons in re.findall(r"\('RoleFunctions', '80([12][1-4])', '([^']+)', '([^']+)'", common_sql):
        assert menus[int(role[-1])] <= {int(x) for x in re.findall(r'\[(\d+)\]', menu_ids)}
        if role == '13':
            assert all({'2', '7'} <= set(button['btnStr'].split(',')) for button in json.loads(buttons))
    dump = (ERP / '源码/jshERP-boot/docs/jsh_erp.sql').read_text(encoding='utf-8-sig')
    admin = re.search(r"'RoleFunctions', '10', '([^']+)'", dump)[1]
    assert set().union(*menus.values(), {21, 23, 234}) <= {int(x) for x in re.findall(r'\[(\d+)\]', admin)}


def test_warning_and_display_flags_use_manifest_targets():
    java = BOOT / 'java/com/jsh/erp'
    controller = (java / 'controller/DepotItemController.java').read_text().split('public BaseResponseInfo findStockWarningCount(', 1)[1].split('\n    /**', 1)[0]
    assert 'mpList.split' not in controller
    assert '"FX-WARN-' not in controller
    for key in ('warningMode', 'warningLowCode', 'warningEqCode', 'warningHighCode', 'slowSampleCode', 'slowSampleDelayMs'):
        assert f'("{key}")' in controller
    assert 'trainingPerformance ? null' in controller
    sql = (BOOT / 'resources/mapper_xml/DepotItemMapperEx.xml').read_text()
    assert "'FX-WARN-" not in sql and '#{warningEqCode}' in sql and '#{warningHighCode}' in sql
    assert sql.count('<include refid="stockWarningCondition"/>') == 2
    for file, key in {
        'views/financial/ItemInList.vue': 'incomeBillNo', 'views/financial/ItemOutList.vue': 'expenseBillNo',
        'views/bill/PurchaseBackList.vue': 'purchaseReturnFeeBillNo', 'views/bill/SaleOrderList.vue': 'salesOrderStatus',
        'views/report/InOutStockReport.vue': 'stockTotalCode', 'components/tools/UserMenu.vue': 'welcomeName',
    }.items():
        source = (WEB / file).read_text()
        assert 'trainingFlags' in source and key in source and 'TR-FIN-' not in source
