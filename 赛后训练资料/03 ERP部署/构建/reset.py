import hmac
import logging
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock
from urllib.parse import parse_qs

import pymysql
import redis
from pymysql.constants import CLIENT


RESET_KEY = os.environ['ERP_RESET_KEY']
INSTANCE = '性能测试' if os.environ['ERP_TRAINING_PERFORMANCE'] == 'true' else '功能测试'
SEEDS = sorted(Path('seed').glob('*.sql'))
RESET_LOCK = Lock()


def restore_training_data():
    with pymysql.connect(host='db', user='erp_training', password=os.environ['ERP_DB_PASSWORD'],
                         database='jsh_erp', charset='utf8mb4', autocommit=True,
                         client_flag=CLIENT.MULTI_STATEMENTS) as connection:
        with connection.cursor() as cursor:
            for seed in SEEDS:
                cursor.execute(seed.read_text(encoding='utf-8-sig'))
                while cursor.nextset():
                    pass
    redis.Redis(host='cache', port=6379).flushdb()


class ResetPage(BaseHTTPRequestHandler):
    def page(self, status, message=''):
        body = f'''<!doctype html>
<html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>{INSTANCE}实例重置</title>
<style>body{{max-width:34rem;margin:4rem auto;padding:0 1rem;font:1rem system-ui}}form>*{{display:block;margin:1rem 0}}input,button{{font:inherit}}</style>
<h1>{INSTANCE}实例重置</h1>
<p>暂停本实例的测试后执行。重置会恢复初始账号和业务数据，注销当前会话，并清除本实例中新增的单据。</p>
<p role="status">{message}</p>
<form method="post">
<label>管理员重置密钥 <input type="password" name="key" required></label>
<label><input type="checkbox" name="confirm" value="yes" required> 确认恢复本实例</label>
<button>恢复训练数据</button>
</form></html>'''.encode()
        self.send_response(status)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path != '/':
            self.send_error(404)
            return
        self.page(200)

    def do_POST(self):
        if self.path != '/':
            self.send_error(404)
            return
        length = int(self.headers.get('Content-Length', 0))
        if not 0 < length <= 1024:
            self.send_error(400)
            return
        fields = parse_qs(self.rfile.read(length).decode('utf-8', errors='replace'))
        if not hmac.compare_digest(fields.get('key', [''])[0].encode(), RESET_KEY.encode()):
            self.page(403, '重置密钥不正确。')
            return
        if fields.get('confirm') != ['yes']:
            self.page(400, '请确认恢复本实例。')
            return
        if not RESET_LOCK.acquire(blocking=False):
            self.page(409, '本实例正在恢复，请稍候。')
            return
        try:
            restore_training_data()
        except (pymysql.MySQLError, redis.RedisError):
            logging.exception('恢复训练数据失败')
            self.page(500, '恢复失败。请核对部署日志。')
        else:
            self.page(200, '训练数据已恢复。请重新登录 ERP。')
        finally:
            RESET_LOCK.release()


ThreadingHTTPServer(('0.0.0.0', 8080), ResetPage).serve_forever()
