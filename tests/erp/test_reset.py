import importlib.util
import json
import sqlite3
from dataclasses import replace
from pathlib import Path
from threading import Thread
from unittest.mock import MagicMock, Mock
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

import pytest

from platform_app.config import Config, ERPInstance
from platform_app.services.runner import LocalRunner, _request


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
    reset.SCHEMA = ERP / '源码/jshERP-boot/docs/jsh_erp.sql'
    reset.TRAINING_SEED = ERP / '数据/30训练账号与业务.sql'
    base_sql = {
        (ROOT / 'erp_versions' / entry['seed']).read_text(): entry['version_id']
        for entry in reset.VERSIONS.values()
    }
    base_sql[reset.TRAINING_SEED.read_text()] = reset.TRAINING_SEED.name
    events = []

    with sqlite3.connect(':memory:', check_same_thread=False) as db:
        connection = MagicMock()
        connection.__enter__.return_value = connection
        cursor = connection.cursor.return_value.__enter__.return_value
        cursor.nextset.return_value = None

        def execute(sql, params=()):
            if sql in base_sql:
                events.append(base_sql[sql])
            elif sql.startswith('DELETE FROM `jsh_account`;'):
                assert 'DELETE FROM `jsh_material`;' in sql
                assert 'DELETE FROM `jsh_depot_head`;' in sql
                assert 'erp_training_state' not in sql
                events.append('CLEAR')
            elif sql.startswith('INSERT INTO `jsh_account`'):
                assert 'INSERT INTO `jsh_material`' not in sql
                assert 'DROP TABLE' not in sql
                events.append('BASE DATA')
            else:
                if sql.startswith('UPDATE erp_training_state SET'):
                    events.append(('state', *params))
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
        'COMMIT', 'CLEAR', 'BASE DATA', '30训练账号与业务.sql', 'v03',
        ('state', 'v03', 'v03'), 'FLUSHDB', 'COMMIT',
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
        'CLEAR', 'BASE DATA', '30训练账号与业务.sql', 'v05',
        ('state', 'v05', 'v03'), 'FLUSHDB', 'COMMIT',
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


@pytest.fixture
def windows_runner(reset_service, monkeypatch):
    _, url, _, _ = reset_service
    instance = ERPInstance('performance', '127.0.0.1', 13000, urlsplit(url).port)
    runner = LocalRunner(Config())
    runner.native = True
    monkeypatch.setattr('platform_app.services.windows_erp.WindowsJob', Mock)
    monkeypatch.setattr('platform_app.services.windows_erp.WindowsERP.start', Mock())
    monkeypatch.setattr('platform_app.services.runner.missing_components', lambda config: [])

    def erp_request(host, port, path, *args, **kwargs):
        if path == '/healthz':
            return b'1'
        return _request(host, port, path, *args, **kwargs)

    monkeypatch.setattr('platform_app.services.runner._request', erp_request)
    runner.ensure_started(instance, 'v03', True, print)
    return runner, instance


def test_windows_erp_reuses_service_and_preserves_round_on_restart(reset_service, windows_runner, monkeypatch):
    reset, _, events, _ = reset_service
    runner, instance = windows_runner
    service = runner.services[instance.target]
    events.clear()
    runner.ensure_started(instance, 'v10', True, print)
    assert runner.services[instance.target] is service
    service.job.close.assert_not_called()
    runner.reset(instance, 'v10')
    assert all(item['ok'] for item in runner.check_erp(instance, 'v10'))
    assert events == [
        'CLEAR', 'BASE DATA', '30训练账号与业务.sql', 'v10',
        ('state', 'v10', 'v10'), 'FLUSHDB', 'COMMIT',
    ]

    events.clear()
    assert reset.STARTUP_VERSION == 'v10'
    reset.initialize_training_version()
    assert events == ['COMMIT']

    runner.reset(instance, 'v05')
    events.clear()
    monkeypatch.setattr(reset, 'STARTUP_VERSION', 'v10')
    reset.initialize_training_version()
    assert events == ['COMMIT']
    assert reset.active_version() == 'v05'


def test_windows_erp_restarts_after_process_exit_or_rebind(windows_runner):
    runner, instance = windows_runner
    original = runner.services[instance.target]
    original.processes[Path('java.log')] = Mock(returncode=1, poll=Mock(return_value=1))
    runner.ensure_started(instance, 'v03', True, print)
    original.job.close.assert_called_once()
    restarted = runner.services[instance.target]
    assert restarted is not original

    rebound = replace(instance, port=13001)
    runner.ensure_started(rebound, 'v03', True, print)
    restarted.job.close.assert_called_once()
    assert runner.services[instance.target].instance == rebound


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
