import importlib.util
import json
import sqlite3
from pathlib import Path
from threading import Thread
from unittest.mock import MagicMock, Mock
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import pytest


ROOT = Path(__file__).resolve().parents[2]
ERP = ROOT / '赛后训练资料/03 ERP部署'


@pytest.fixture
def reset_service(monkeypatch):
    monkeypatch.chdir(ROOT)
    monkeypatch.setenv('ERP_RESET_KEY', 'test-reset-key')
    monkeypatch.setenv('ERP_DB_PASSWORD', 'test-db-password')
    monkeypatch.setenv('ERP_TRAINING_VERSION', 'v03')
    monkeypatch.setenv('ERP_TRAINING_PERFORMANCE', 'true')
    spec = importlib.util.spec_from_file_location('training_reset', ERP / '构建/reset.py')
    reset = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(reset)
    reset.BASE_SEEDS = (
        ERP / '源码/jshERP-boot/docs/jsh_erp.sql',
        ERP / '数据/20练习业务.sql',
        ERP / '数据/30训练账号与业务.sql',
    )
    base_sql = {path.read_text(encoding='utf-8-sig'): path.name for path in reset.BASE_SEEDS}
    events = []

    with sqlite3.connect(':memory:', check_same_thread=False) as db:
        connection = MagicMock()
        connection.__enter__.return_value = connection
        cursor = connection.cursor.return_value.__enter__.return_value
        cursor.nextset.return_value = None

        def execute(sql, params=()):
            if sql in base_sql:
                events.append(base_sql[sql])
            else:
                if sql.startswith('UPDATE erp_training_state SET'):
                    events.append(sql.strip() if not params else ('startup', *params))
                cursor.fetchone.side_effect = db.execute(
                    sql.replace('INSERT IGNORE', 'INSERT OR IGNORE').replace('%s', '?'), params
                ).fetchone

        def commit():
            events.append('COMMIT')
            db.commit()

        cursor.execute.side_effect = execute
        connection.commit.side_effect = commit
        connection.__exit__.side_effect = lambda *_: db.rollback()
        cache = Mock()
        cache.flushdb.side_effect = lambda: events.append('FLUSHDB')
        monkeypatch.setattr(reset.pymysql, 'connect', Mock(return_value=connection))
        monkeypatch.setattr(reset.redis, 'Redis', Mock(return_value=cache))
        reset.initialize_training_version()

        with reset.ThreadingHTTPServer(('127.0.0.1', 0), reset.ResetPage) as server:
            worker = Thread(target=server.serve_forever)
            worker.start()
            try:
                yield reset, f'http://127.0.0.1:{server.server_port}', events, cache
            finally:
                server.shutdown()
                worker.join()


def request(url, path, fields=None, form=False):
    headers = {}
    body = None
    if fields is not None:
        body = (urlencode(fields) if form else json.dumps(fields)).encode()
        headers['Content-Type'] = 'application/x-www-form-urlencoded' if form else 'application/json'
    try:
        response = urlopen(Request(url + path, data=body, headers=headers), timeout=5)
    except HTTPError as error:
        response = error
    with response:
        content = response.read().decode()
        if response.headers.get_content_type() == 'application/json':
            content = json.loads(content)
        return response.status, content


def test_reset_api_restores_seeds_flushes_sessions_and_preserves_active_version(reset_service, monkeypatch):
    reset, url, events, _ = reset_service
    assert events == [
        'COMMIT', 'jsh_erp.sql', '20练习业务.sql', '30训练账号与业务.sql',
        "UPDATE erp_training_state SET active_version = 'v03' WHERE id = 1;",
        ('startup', 'v03'), 'FLUSHDB', 'COMMIT',
    ]
    status, data = request(url, '/api/status')
    assert status == 200
    assert data['erp_version'] == 'v03' and data['instance_type'] == 'performance'
    assert [entry['version_id'] for entry in data['available_versions']] == [f'v{index:02}' for index in range(1, 11)]
    status, page = request(url, '/')
    assert status == 200 and '当前版本 v03' in page and '<option value="v03" selected>' in page

    events.clear()
    fields = {'key': 'test-reset-key', 'version': 'v05', 'confirm': True}
    status, data = request(url, '/api/reset', fields)
    assert status == 200 and data['ok'] is True and data['erp_version'] == 'v05'
    assert events == [
        'jsh_erp.sql', '20练习业务.sql', '30训练账号与业务.sql',
        "UPDATE erp_training_state SET active_version = 'v05' WHERE id = 1;",
        ('startup', 'v03'), 'FLUSHDB', 'COMMIT',
    ]
    assert request(url, '/api/status')[1]['erp_version'] == 'v05'

    status, page = request(url, '/', {**fields, 'version': 'v08', 'confirm': 'yes'}, form=True)
    assert status == 200 and '<option value="v08" selected>' in page
    status, data = request(url, '/api/reset', {**fields, 'version': 'v06', 'confirm': 'yes'}, form=True)
    assert status == 200 and data['erp_version'] == 'v06'

    events.clear()
    reset.initialize_training_version()
    assert events == ['COMMIT']
    assert request(url, '/api/status')[1]['erp_version'] == 'v06'
    monkeypatch.setattr(reset, 'STARTUP_VERSION', 'v07')
    reset.initialize_training_version()
    assert request(url, '/api/status')[1]['erp_version'] == 'v07'


def test_reset_api_validates_input_and_keeps_active_version_if_redis_fails(reset_service):
    reset, url, events, cache = reset_service
    events.clear()
    fields = {'key': 'test-reset-key', 'version': 'v05', 'confirm': True}
    assert request(url, '/api/reset', {**fields, 'key': 'wrong'})[0] == 403
    assert request(url, '/api/reset', {**fields, 'confirm': 'true'})[0] == 400
    assert request(url, '/api/reset', {**fields, 'version': 'v11'})[0] == 400
    assert events == []

    cache.flushdb.side_effect = reset.redis.RedisError('test connection failure')
    status, data = request(url, '/api/reset', fields)
    assert status == 500 and data['ok'] is False
    assert 'COMMIT' not in events
    assert request(url, '/api/status')[1]['erp_version'] == 'v03'
