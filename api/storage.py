import json
import os
import sqlite3
import urllib.request
from pathlib import Path
from contextlib import closing

SCHEMA = """CREATE TABLE IF NOT EXISTS worksheet_responses (
    year_id INTEGER NOT NULL, student_id INTEGER NOT NULL,
    name TEXT NOT NULL, unit_name TEXT NOT NULL, answers TEXT NOT NULL,
    submitted_at TEXT NOT NULL, updated_at TEXT NOT NULL,
    PRIMARY KEY (year_id, student_id))"""


def execute(sql, params=()):
    url, token = os.getenv('TURSO_DATABASE_URL', ''), os.getenv('TURSO_AUTH_TOKEN', '')
    if url or token:
        if not url.startswith('libsql://sdgs-worksheet-20261208-') or not token:
            raise RuntimeError('學習單資料庫設定不完整或目標錯誤')
        args = [{'type': 'integer' if isinstance(v, int) else 'text', 'value': str(v)} for v in params]
        request = urllib.request.Request(url.replace('libsql://', 'https://', 1) + '/v2/pipeline',
            data=json.dumps({'requests': [{'type': 'execute', 'stmt': {'sql': sql, 'args': args}}, {'type': 'close'}]}).encode(),
            headers={'Authorization': 'Bearer ' + token, 'Content-Type': 'application/json'})
        with urllib.request.urlopen(request, timeout=20) as response:
            result = json.load(response)['results'][0]
        if result['type'] != 'ok':
            raise RuntimeError('學習單資料庫查詢失敗')
        return [[c.get('value') for c in row] for row in result['response']['result']['rows']]
    if os.getenv('VERCEL'):
        raise RuntimeError('雲端學習單必須設定 Turso')
    path = os.getenv('DATABASE_PATH', str(Path(__file__).resolve().parent.parent / 'worksheet.db'))
    with closing(sqlite3.connect(path)) as conn, conn:
        cursor = conn.execute(sql, params)
        return cursor.fetchall() if cursor.description else []
