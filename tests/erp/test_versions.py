import json
import re
import shutil
import subprocess
from pathlib import Path
from xml.etree import ElementTree
from zipfile import ZipFile

import pytest

from platform_app.grading.defects import reference_defect
from platform_app.grading.parsers import parse_document


ROOT = Path(__file__).resolve().parents[2]
VERSIONS = ROOT / 'erp_versions'
VERSION_IDS = [f'v{index:02}' for index in range(1, 11)]
MATERIALS = {
    'A1': 'A1-项目需求书.docx', 'A6': 'A6-自动化测试要求.docx', 'A8': 'A8-性能测试要求.docx',
    'A10': 'A10-单元测试要求.docx', 'A12': 'A12-接口测试要求.docx',
}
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
    assert 5 <= len(defects) <= 7
    assert {defect['category'] for defect in defects} == {'ui', 'business', 'api', 'performance', 'concurrency'}
    for defect in defects:
        for key in ('id', 'module', 'severity', 'title', 'sample_code', 'summary', 'expected', 'actual'):
            assert isinstance(defect[key], str) and defect[key].strip()
        assert defect['priority'] in {'key', 'normal'}
        assert defect['expected'] != defect['actual']
        assert defect['reproduction_steps'] and all(isinstance(step, str) for step in defect['reproduction_steps'])
        assert defect['evidence_hints'] and all(isinstance(hint, str) for hint in defect['evidence_hints'])
        assert_concept_groups(defect['semantic_concepts'])
        row = {key: defect[key] for key in ('title', 'module', 'actual', 'expected', 'severity')}
        row['steps'] = ' '.join(defect['reproduction_steps'])
        row['actual'] = re.sub(r'(\d+) ms', r'\1ms', row['actual'])
        assert reference_defect(row, defects) == defect['id']

    assert rubric['base_max_score'] == sum(section['max_score'] for section in rubric['sections']) == 100
    assert rubric['extra_bug_point'] == 1
    assert rubric['grade_tiers'] == TIERS
    fields = ('code', 'section_group', 'title', 'max_score', 'deliverable_patterns')
    assert [tuple(section[key] for key in fields) for section in rubric['sections']] == SECTIONS
    for section in rubric['sections']:
        assert sum(criterion['max_score'] for criterion in section['criteria']) == section['max_score']
        for criterion in section['criteria']:
            assert_criterion(criterion, section['code'], defects)

    spec = rubric['artifact_specs']
    java_class = spec['A11']['class_name']
    assert {file['path'] for file in index['files']} == {
        'reference_summary.md', 'reference_cases.json', 'reference_defects.json', 'A7_页面查询.py',
        'A9-库存预警.jmx', 'A9-LoadRunner/Action.c', f'{java_class}.java', f'{java_class}Test.java',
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
    performance = spec['A9']
    samples = [performance[key]['sample_code'] for key in ('control_sample', 'slow_sample')]
    assert all(code in arguments['erp_material'] for code in samples)
    assert performance['sample_count'] == performance['users'] * performance['iterations']
    assert performance['p95_limit_ms'] < performance['slow_sample_delay_ms'] == manifest['backend_flags']['slowSampleDelayMs']
    loadrunner = (reference / 'A9-LoadRunner/Action.c').read_text()
    assert 'http://127.0.20.1:13000' in loadrunner and all(code in loadrunner for code in samples)
    selenium = (reference / 'A7_页面查询.py').read_text(encoding='utf-8')
    compile(selenium, 'A7_页面查询.py', 'exec')
    assert 'default="http://127.0.10.1:13000"' in selenium
    for task in spec['A7']['tasks']:
        assert all(sample['sample_code'] in selenium for sample in task.get('samples', [task]))
    implementation = (reference / f'{java_class}.java').read_text()
    test_code = (reference / f'{java_class}Test.java').read_text()
    assert f'{spec["A11"]["method_name"]}(' in implementation
    assert all(case['arguments_java'] in test_code for case in spec['A11']['boundary_cases'])
    summary = (reference / 'reference_summary.md').read_text(encoding='utf-8')
    assert all(value in summary for value in ('127.0.10.1:13000', '127.0.20.1:13000', 'erp_host=127.0.20.1', 'erp_port=13000'))
    collection = load(reference / 'A13-库存接口.postman_collection.json')
    environment = {entry['key']: entry['value'] for entry in load(reference / 'A13-功能环境.postman_environment.json')['values']}
    assert len(collection['item']) == 4
    assert environment['erp_token'] == ''
    assert environment['base_url'] == 'http://127.0.10.1:13000/jshERP-boot'

    for item, request in zip(collection['item'], spec['A13']['requests'], strict=True):
        assert item['request']['method'] == request['method'] == 'GET'
        assert item['request']['url']['path'] == request['path'][1:].split('/')
        assert {arg['key']: arg['value'] for arg in item['request']['url']['query']} == {
            key: str(value) for key, value in request['query'].items()
        }
        scripts = '\n'.join(item['event'][0]['script']['exec'])
        assert all(field in scripts for field in request['assertions'] if field != 'http_status')


@pytest.mark.parametrize('version_id', VERSION_IDS)
def test_candidate_papers_follow_exam_specs(version_id):
    folder = VERSIONS / version_id
    manifest = load(folder / 'manifest.json')
    specs = load(folder / 'rubric.json')['artifact_specs']
    assert {file.name for file in (folder / 'materials').iterdir()} == set(MATERIALS.values())
    documents = {}
    for code, name in MATERIALS.items():
        path = folder / 'materials' / name
        with ZipFile(path) as package:
            assert package.testzip() is None
            assert {'[Content_Types].xml', 'word/document.xml'} <= set(package.namelist())
        paper = parse_document(path)
        assert paper.tables and any(block['type'] == 'paragraph' for block in paper.blocks)
        assert specs['business_date'] == manifest['business_date']
        assert specs['business_date'] in paper.text and manifest['version_name'] in paper.text
        documents[code] = paper.text
    a1 = documents['A1']
    assert set(re.findall(r'\bR\d{2}\b', a1)) == {f'R{i:02}' for i in range(1, 16)}
    for token in ('127.0.10.1:13000', '127.0.20.1:13000', 'trainingadmin', 'purchaselead', 'purchase01',
                  'purchase02', 'saleslead', 'sales01', 'sales02', 'stocklead', 'stock01', 'finlead', 'fin01'):
        assert token in a1
    for task in specs['A7']['tasks']:
        assert all(sample['sample_code'] in a1 and sample['sample_code'] in documents['A6']
                   for sample in task.get('samples', [task]))
    p = specs['A9']
    for token in (p['control_sample']['sample_code'], p['slow_sample']['sample_code'],
                  f'{p["users"]} 用户', f'{p["iterations"]} 次', f'{p["p95_limit_ms"]} ms', '127.0.20.1:13000'):
        assert token in documents['A8']
    assert specs['A11']['class_name'] in documents['A10'] and specs['A11']['method_name'] in documents['A10']
    for request in specs['A13']['requests']:
        assert request['path'] in documents['A12'] and request['sample_code'] in documents['A12']


def test_catalog_seeds_and_distinct_runtime_combinations():
    catalog = load(VERSIONS / 'catalog.json')
    assert catalog['schema_version'] == '1.0'
    assert catalog['default_version'] == 'v01'
    assert [entry['version_id'] for entry in catalog['versions']] == VERSION_IDS
    combinations = set()
    barcodes, bill_numbers, java_classes, seeds, dates = set(), set(), set(), set(), set()
    materials = {code: set() for code in MATERIALS}
    for entry in catalog['versions']:
        version_id = entry['version_id']
        for key, filename in (('manifest', 'manifest.json'), ('seed', 'seed.sql'), ('materials', 'materials'),
                              ('rubric', 'rubric.json'), ('reference_answer', 'reference_answer/index.json')):
            assert entry[key] == f'{version_id}/{filename}'
        manifest = load(VERSIONS / entry['manifest'])
        spec = load(VERSIONS / entry['rubric'])['artifact_specs']
        seed = (VERSIONS / entry['seed']).read_text()
        assert entry['version_name'] == manifest['version_name']
        dates.add(manifest['business_date'])
        seeds.add(seed)
        java_classes.add(spec['A11']['class_name'])
        for code, file in MATERIALS.items():
            materials[code].add(parse_document(VERSIONS / entry['materials'] / file).text)
        front, back = manifest['frontend_flags'], manifest['backend_flags']
        samples = {back[k] for k in ('warningLowCode', 'warningEqCode', 'warningHighCode', 'slowSampleCode')}
        assert samples == {request['sample_code'] for request in spec['A13']['requests'][:3]} | {
            spec['A9']['slow_sample']['sample_code']
        }
        assert not barcodes & samples
        barcodes.update(samples)
        status = front['salesOrderStatus']
        orders = {status['billNo']} | {front[k] for k in ('purchaseReturnFeeBillNo', 'incomeBillNo', 'expenseBillNo')}
        assert len(orders) == 4 and not bill_numbers & orders
        assert all(f"'{sample}'" in seed for sample in samples | orders | {front['stockTotalCode']})
        bill_numbers.update(orders)
        active_defects = {
            'BUG-07',
            {'purchase01': 'BUG-04', 'saleslead': 'BUG-08', 'fin01': 'BUG-09'}[front['welcomeName']['loginName']],
            {('1', '0'): 'BUG-05', ('0', '1'): 'BUG-10', ('1', '9'): 'BUG-11'}[(status['from'], status['to'])],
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
    assert len(java_classes) == len(seeds) == len(dates) == 10
    assert all(len(documents) == 10 for documents in materials.values())
    assert load(VERSIONS / 'v01/manifest.json')['defect_ids'] == [f'BUG-{index:02}' for index in range(1, 8)]


def test_fallback_uses_dual_instance_addresses():
    document = parse_document(ROOT / '赛后训练资料/01 选手材料' / MATERIALS['A1'])
    assert '127.0.10.1:13000' in document.text and '127.0.20.1:13000' in document.text
    assert '127.0.0.1:13001' not in document.text


def test_reference_rules_compile_with_javac(tmp_path):
    javac = shutil.which('javac')
    if not javac or subprocess.run([javac, '-version'], capture_output=True).returncode:
        pytest.skip('本机没有可用的 javac')
    rules = [file for file in VERSIONS.glob('v*/reference_answer/*.java') if not file.stem.endswith('Test')]
    assert len(rules) == 10
    subprocess.run([javac, '-encoding', 'UTF-8', '-d', tmp_path, *rules], check=True)
