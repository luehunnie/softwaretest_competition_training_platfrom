import json
import sqlite3
from pathlib import Path
from xml.etree import ElementTree

import pytest


ROOT = Path(__file__).resolve().parents[2]
VERSIONS = ROOT / 'erp_versions'
VERSION_IDS = [f'v{index:02}' for index in range(1, 11)]
TIERS = [
    {'max_exclusive': 20, 'label': '刚进考场热身', 'tagline': '离三等奖就差临门一脚'},
    {'min_inclusive': 20, 'max_exclusive': 30, 'label': '三等奖已锁单', 'tagline': '奖状已在路上，再冲二等'},
    {'min_inclusive': 30, 'max_exclusive': 40, 'label': '二等奖稳拿捏', 'tagline': '实力在线，离一等一步之遥'},
    {'min_inclusive': 40, 'max_exclusive': 60, 'label': '一等奖扛把子', 'tagline': '实打实一等奖水平，已经很强'},
    {'min_inclusive': 60, 'max_exclusive': 90, 'label': '考场乱杀选手', 'tagline': '断层领跑，裁判直呼内行'},
    {'min_inclusive': 90, 'max_inclusive': 100, 'label': '测试界扫地僧', 'tagline': '满分边缘游走，妥妥天花板'},
    {'min_exclusive': 100, 'label': '超满分大魔王', 'tagline': '把出题人藏的 Bug 全揪出来了'},
]
SECTIONS = [
    ('A2', '功能测试', 'A2 测试计划', 5, ['*A2*测试计划*', '*测试计划*', '*软件测试方案*']),
    ('A3', '功能测试', 'A3 测试用例', 15, ['*A3*测试用例*', '*测试用例*']),
    ('A4', '功能测试', 'A4 Bug 清单', 20, ['*A4*Bug*', '*A4*bug*', '*Bug清单*', '*缺陷清单*']),
    ('A5', '功能测试', 'A5 测试报告', 5, ['*A5*测试报告*', '*测试报告*', '*软件测试记录*']),
    ('A7', '自动化测试', 'A7 自动化测试报告', 15, ['*A7*自动化*', '*自动化测试报告*']),
    ('A9', '性能测试', 'A9 性能测试报告', 15, ['*A9*性能*', '*性能测试报告*']),
    ('A11', '单元测试', 'A11 单元测试报告', 10, ['*A11*单元*', '*单元测试报告*']),
    ('A13', '接口测试', 'A13 接口测试报告', 10, ['*A13*接口*', '*接口测试报告*']),
    ('PROF', '职业素养', '答卷交付规范', 5, []),
]
TERMS = {
    'A7': ['显式等待', '隐式等待', 'Page Object', '数据驱动测试', '断言'],
    'A9': ['P95', '吞吐量', '事务', '关联', 'Ramp-up'],
    'A13': ['GET', '业务状态码', '环境', 'Cookie', 'Tests'],
}


def load(path):
    return json.loads(path.read_text(encoding='utf-8'))


def assert_concept_groups(groups):
    assert isinstance(groups, list) and groups
    for synonyms in groups:
        assert isinstance(synonyms, list) and synonyms
        assert all(isinstance(term, str) and term.strip() for term in synonyms)


def assert_criterion(criterion, section, defects):
    assert criterion['id'] and criterion['name'] and criterion['max_score'] > 0
    kind = criterion['kind']
    if kind in {'semantic_concepts', 'evidence_artifact'}:
        groups = criterion['concept_groups']
        assert_concept_groups(groups)
        assert 0 < criterion.get('min_groups', len(groups)) <= len(groups)
        if kind == 'evidence_artifact':
            assert criterion['min_evidence_files'] > 0
            assert all(ext.startswith('.') for ext in criterion['file_extensions'])
    elif kind == 'case_coverage':
        assert criterion['min_cases'] > 0
        for case in criterion['key_case_groups']:
            assert case['id'] and case['name']
            assert_concept_groups(case['concept_groups'])
            assert 0 < case['min_groups'] <= len(case['concept_groups'])
    elif kind == 'bug_coverage':
        assert criterion['defect_ids'] == [defect['id'] for defect in defects]
        assert criterion['key_defect_ids'] == [defect['id'] for defect in defects if defect['priority'] == 'key']
        assert set(criterion['required_fields']) == {'steps', 'expected', 'actual', 'module', 'severity'}
    elif kind == 'terminology':
        answers = criterion['terms']
        assert [term['id'] for term in answers] == [f'{section}-{index:02}' for index in range(1, 6)]
        assert [term['accepted'][0] for term in answers] == TERMS[section]
    elif kind == 'script_artifact':
        assert criterion['language'] in {'python_selenium', 'java_junit', 'jmeter', 'loadrunner', 'postman'}
        assert criterion['min_tasks'] > 0
        for check in criterion['required_checks']:
            assert check['id'] and check['name']
            if 'patterns' in check:
                assert check['patterns']
            else:
                assert_concept_groups(check['concept_groups'])
    else:
        assert criterion['max_score'] == {
            'professionalism_naming': 1,
            'professionalism_template': 2,
            'professionalism_references': 2,
        }[kind]


@pytest.mark.parametrize('version_id', VERSION_IDS)
def test_rubric_and_reference_contract(version_id):
    version = VERSIONS / version_id
    manifest = load(version / 'manifest.json')
    rubric = load(version / 'rubric.json')
    reference = version / 'reference_answer'
    index = load(reference / 'index.json')
    reference_cases = load(reference / 'reference_cases.json')
    reference_defects = load(reference / 'reference_defects.json')
    for data in (manifest, rubric, index, reference_cases, reference_defects):
        assert data['schema_version'] == '1.0'
        assert data['version_id'] == version_id
        assert data['version_name'] == manifest['version_name']

    defects = rubric['expected_defects']
    assert defects == reference_defects['defects']
    assert [defect['id'] for defect in defects] == manifest['defect_ids']
    assert {defect['category'] for defect in defects} == {'ui', 'business', 'api', 'performance', 'concurrency'}
    for defect in defects:
        for key in ('id', 'module', 'severity', 'title', 'sample_code', 'summary', 'expected', 'actual'):
            assert isinstance(defect[key], str) and defect[key].strip()
        assert defect['priority'] in {'key', 'normal'}
        assert defect['expected'] != defect['actual']
        assert defect['reproduction_steps'] and all(isinstance(step, str) for step in defect['reproduction_steps'])
        assert defect['evidence_hints'] and all(isinstance(hint, str) for hint in defect['evidence_hints'])
        assert_concept_groups(defect['semantic_concepts'])

    assert rubric['base_max_score'] == sum(section['max_score'] for section in rubric['sections']) == 100
    assert rubric['extra_bug_point'] == 1
    assert rubric['grade_tiers'] == TIERS
    fields = ('code', 'section_group', 'title', 'max_score', 'deliverable_patterns')
    assert [tuple(section[key] for key in fields) for section in rubric['sections']] == SECTIONS
    for section in rubric['sections']:
        assert sum(criterion['max_score'] for criterion in section['criteria']) == section['max_score']
        for criterion in section['criteria']:
            assert_criterion(criterion, section['code'], defects)

    assert {file['path'] for file in index['files']} == {
        'reference_summary.md', 'reference_cases.json', 'reference_defects.json', 'A7_页面查询.py',
        'A9-库存预警.jmx', 'A9-LoadRunner/Action.c', 'SettlementRule.java', 'SettlementRuleTest.java',
        'A13-库存接口.postman_collection.json', 'A13-功能环境.postman_environment.json',
    }
    assert all((reference / file['path']).stat().st_size for file in index['files'])
    assert {defect_id for case in reference_cases['cases'] for defect_id in case['defect_ids']} == set(manifest['defect_ids'])
    assert {f'R{index:02}' for index in range(1, 16)} <= {case['requirement_id'] for case in reference_cases['cases']}
    plan = ElementTree.parse(reference / 'A9-库存预警.jmx')
    arguments = {
        arg.attrib['name']: arg.findtext("stringProp[@name='Argument.value']")
        for arg in plan.findall(".//elementProp[@elementType='Argument']")
    }
    assert (arguments['erp_host'], arguments['erp_port']) == ('127.0.20.1', '13000')
    assert 'default="http://127.0.10.1:13000"' in (reference / 'A7_页面查询.py').read_text(encoding='utf-8')
    summary = (reference / 'reference_summary.md').read_text(encoding='utf-8')
    assert all(value in summary for value in ('127.0.10.1:13000', '127.0.20.1:13000', 'erp_host=127.0.20.1', 'erp_port=13000'))
    collection = load(reference / 'A13-库存接口.postman_collection.json')
    environment = {entry['key']: entry['value'] for entry in load(reference / 'A13-功能环境.postman_environment.json')['values']}
    assert len(collection['item']) == 4
    assert environment['erp_token'] == ''
    assert environment['base_url'] == 'http://127.0.10.1:13000/jshERP-boot'


def test_catalog_seeds_and_distinct_runtime_combinations():
    catalog = load(VERSIONS / 'catalog.json')
    assert catalog['schema_version'] == '1.0'
    assert catalog['default_version'] == 'v01'
    assert [entry['version_id'] for entry in catalog['versions']] == VERSION_IDS
    combinations = set()
    with sqlite3.connect(':memory:') as db:
        db.execute('CREATE TABLE erp_training_state (id TINYINT PRIMARY KEY, active_version CHAR(3), startup_version CHAR(3))')
        db.execute("INSERT INTO erp_training_state VALUES (1, 'v01', 'v01')")
        for entry in catalog['versions']:
            version_id = entry['version_id']
            for key, filename in (('manifest', 'manifest.json'), ('seed', 'seed.sql'),
                                  ('rubric', 'rubric.json'), ('reference_answer', 'reference_answer/index.json')):
                assert entry[key] == f'{version_id}/{filename}'
            db.executescript((VERSIONS / entry['seed']).read_text(encoding='utf-8'))
            assert db.execute('SELECT * FROM erp_training_state').fetchall() == [(1, version_id, 'v01')]

            manifest = load(VERSIONS / entry['manifest'])
            assert entry['version_name'] == manifest['version_name']
            front, back = manifest['frontend_flags'], manifest['backend_flags']
            assert 500 < back['slowSampleDelayMs'] <= 800
            status = front['salesOrderStatus']
            active_defects = {
                'BUG-07',
                {'purchase01': 'BUG-04', 'saleslead': 'BUG-08', 'fin01': 'BUG-09'}[front['welcomeName']['loginName']],
                {('TR-SALES-COOP', '1', '0'): 'BUG-05', ('TR-SALES-COOP', '0', '1'): 'BUG-10',
                 ('TR-SALES-CTRL', '1', '9'): 'BUG-11'}[(status['billNo'], status['from'], status['to'])],
                {'include_equal_low': 'BUG-02', 'extra_low_quantity': 'BUG-14',
                 'warn_within_safe_range': 'BUG-15'}[back['warningMode']],
            }
            for flag, defect_id in (
                (front['purchaseReturnFee'] == 'subtract', 'BUG-01'), (front['stockTotalRound'], 'BUG-03'),
                (front['incomeAmountShift'], 'BUG-06'), (front['expenseAmountRound'], 'BUG-12'),
                (front['purchaseReturnFee'] == 'ignore', 'BUG-13'),
            ):
                if flag:
                    active_defects.add(defect_id)
            assert active_defects == set(manifest['defect_ids'])
            combinations.add(frozenset(active_defects))
    assert len(combinations) == 10
    assert load(VERSIONS / 'v01/manifest.json')['defect_ids'] == [f'BUG-{index:02}' for index in range(1, 8)]
