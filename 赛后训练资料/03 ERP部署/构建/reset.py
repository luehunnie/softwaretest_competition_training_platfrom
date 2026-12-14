import hmac
import json
import logging
import os
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock
from urllib.parse import parse_qs

import pymysql
import redis
from pymysql.constants import CLIENT


RESET_KEY = os.environ['ERP_RESET_KEY']
PERFORMANCE = os.environ['ERP_TRAINING_PERFORMANCE'] == 'true'
INSTANCE_TYPE = 'performance' if PERFORMANCE else 'function'
INSTANCE = '性能测试' if PERFORMANCE else '功能测试'
VERSIONS_DIR = Path(os.environ.get('ERP_VERSIONS_DIR', 'erp_versions'))
CATALOG = json.loads((VERSIONS_DIR / 'catalog.json').read_text(encoding='utf-8'))
VERSIONS = {entry['version_id']: entry for entry in CATALOG['versions']}
STARTUP_VERSION = os.environ.get('ERP_TRAINING_VERSION', CATALOG['default_version'])
SCHEMA = Path(os.environ.get('ERP_SCHEMA', 'seed/10-schema.sql'))
TRAINING_SEED = Path(os.environ.get('ERP_TRAINING_SEED', 'seed/30-training.sql'))
VERSION_TABLES = {
    'jsh_material', 'jsh_material_extend', 'jsh_material_initial_stock', 'jsh_material_current_stock',
    'jsh_depot_head', 'jsh_depot_item', 'jsh_account_head', 'jsh_account_item',
}
RESET_LOCK = Lock()


def connect():
    return pymysql.connect(host=os.environ.get('ERP_DB_HOST', 'db'), port=int(os.environ.get('ERP_DB_PORT', 3306)),
                           user='erp_training', password=os.environ['ERP_DB_PASSWORD'],
                           database='jsh_erp', charset='utf8mb4',
                           client_flag=CLIENT.MULTI_STATEMENTS)


def active_version():
    with connect() as connection, connection.cursor() as cursor:
        cursor.execute('SELECT active_version FROM erp_training_state WHERE id = 1')
        return cursor.fetchone()[0]


def initialize_training_version():
    if STARTUP_VERSION not in VERSIONS:
        raise ValueError(f'未知 ERP 训练版本 {STARTUP_VERSION}')
    with connect() as connection, connection.cursor() as cursor:
        cursor.execute('''CREATE TABLE IF NOT EXISTS erp_training_state (
            id TINYINT PRIMARY KEY,
            active_version CHAR(3),
            startup_version CHAR(3)
        )''')
        cursor.execute('INSERT IGNORE INTO erp_training_state (id) VALUES (1)')
        cursor.execute('SELECT startup_version FROM erp_training_state WHERE id = 1')
        (previous_startup_version,) = cursor.fetchone()
        connection.commit()
    # 普通重启保留手动切换的版本，启动配置改变时恢复指定版本。
    if previous_startup_version != STARTUP_VERSION:
        restore_training_data(STARTUP_VERSION)


def restore_training_data(version, *, set_startup_version=False):
    global STARTUP_VERSION
    startup_version = version if set_startup_version else STARTUP_VERSION
    schema_lines = SCHEMA.read_text(encoding='utf-8-sig').splitlines()
    tables = [line.split('`')[1] for line in schema_lines if line.startswith('CREATE TABLE `')]
    # MySQL DDL 隐式提交，复位时只重放原始数据。
    base_data = '\n'.join(
        line for line in schema_lines
        if line.startswith('INSERT INTO `') and line.split('`')[1] not in VERSION_TABLES
    )
    seed = VERSIONS_DIR / VERSIONS[version]['seed']
    statements = [
        '\n'.join(f'DELETE FROM `{table}`;' for table in tables),
        base_data,
        TRAINING_SEED.read_text(encoding='utf-8-sig'),
        seed.read_text(encoding='utf-8-sig'),
    ]
    with connect() as connection:
        with connection.cursor() as cursor:
            for sql in statements:
                cursor.execute(sql)
                while cursor.nextset():
                    pass
            cursor.execute('UPDATE erp_training_state SET active_version = %s, startup_version = %s WHERE id = 1',
                           (version, startup_version))
        redis.Redis(host=os.environ.get('ERP_REDIS_HOST', 'cache'),
                    port=int(os.environ.get('ERP_REDIS_PORT', 6379))).flushdb()
        connection.commit()
    # 随包服务复用后，后续手动重置也要沿用本轮的启动版本。
    STARTUP_VERSION = startup_version


class ResetPage(BaseHTTPRequestHandler):
    def respond(self, status, content_type, body):
        self.send_response(status)
        self.send_header('Content-Type', f'{content_type}; charset=utf-8')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def json_response(self, status, data):
        self.respond(status, 'application/json', json.dumps(data, ensure_ascii=False).encode())

    def page(self, status, version, message=''):
        options = ''.join(
            f'<option value="{version_id}"{" selected" if version_id == version else ""}>'
            f'{version_id} · {escape(entry["version_name"])}</option>'
            for version_id, entry in VERSIONS.items()
        )
        body = f'''<!doctype html>
<html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>{INSTANCE}实例重置</title>
<style>body{{max-width:34rem;margin:4rem auto;padding:0 1rem;font:1rem system-ui}}form>*{{display:block;margin:1rem 0}}input,select,button{{font:inherit}}</style>
<h1>{INSTANCE}实例重置</h1>
<p>当前版本 {version} · {escape(VERSIONS[version]["version_name"])}</p>
<p>暂停本实例的测试后执行。重置会恢复初始账号和业务数据，注销当前会话，并清除本实例中新增的单据。</p>
<p role="status">{escape(message)}</p>
<form method="post">
<label>恢复版本 <select name="version">{options}</select></label>
<label>管理员重置密钥 <input type="password" name="key" required></label>
<label><input type="checkbox" name="confirm" value="yes" required> 确认恢复本实例</label>
<button>恢复训练数据</button>
</form></html>'''.encode()
        self.respond(status, 'text/html', body)

    def do_GET(self):
        if self.path == '/':
            self.page(200, active_version())
        elif self.path == '/api/status':
            self.json_response(200, {
                'instance_type': INSTANCE_TYPE,
                'erp_version': active_version(),
                'available_versions': [
                    {'version_id': entry['version_id'], 'version_name': entry['version_name']}
                    for entry in VERSIONS.values()
                ],
            })
        else:
            self.send_error(404)

    def reset_response(self, status, message, version=None):
        if self.path == '/api/reset':
            data = {'ok': status == 200, 'instance_type': INSTANCE_TYPE, 'message': message}
            if version is not None:
                data['erp_version'] = version
            self.json_response(status, data)
        else:
            self.page(status, version or active_version(), message)

    def do_POST(self):
        if self.path not in ('/', '/api/reset'):
            self.send_error(404)
            return
        try:
            length = int(self.headers.get('Content-Length', 0))
            if not 0 < length <= 1024:
                raise ValueError
            body = self.rfile.read(length).decode('utf-8')
            if self.headers.get_content_type() == 'application/json':
                fields = json.loads(body)
                if not isinstance(fields, dict):
                    raise ValueError
                confirmed = fields.get('confirm') is True
            else:
                fields = {name: values[0] for name, values in parse_qs(body, keep_blank_values=True).items()}
                confirmed = fields.get('confirm') == 'yes'
        except ValueError:
            self.reset_response(400, '重置请求格式错误。')
            return

        key = fields.get('key')
        if not isinstance(key, str) or not hmac.compare_digest(key.encode('utf-8', errors='replace'), RESET_KEY.encode()):
            self.reset_response(403, '重置密钥不正确。')
            return
        if not confirmed:
            self.reset_response(400, '请确认恢复本实例。')
            return
        version = fields.get('version', STARTUP_VERSION)
        if not isinstance(version, str) or version not in VERSIONS:
            self.reset_response(400, '未知 ERP 训练版本。')
            return
        if not RESET_LOCK.acquire(blocking=False):
            self.reset_response(409, '本实例正在恢复，请稍候。')
            return
        try:
            restore_training_data(version, set_startup_version=fields.get('set_startup_version') is True)
        except (pymysql.MySQLError, redis.RedisError):
            logging.exception('恢复训练数据失败')
            if self.path == '/':
                self.send_error(500, 'Training reset failed')
            else:
                self.reset_response(500, '恢复失败。请核对部署日志。')
        else:
            self.reset_response(200, '训练数据已恢复。请重新登录 ERP。', version)
        finally:
            RESET_LOCK.release()


if __name__ == '__main__':
    initialize_training_version()
    address = (os.environ.get('ERP_RESET_BIND', '0.0.0.0'), int(os.environ.get('ERP_RESET_PORT', 8080)))
    ThreadingHTTPServer(address, ResetPage).serve_forever()
