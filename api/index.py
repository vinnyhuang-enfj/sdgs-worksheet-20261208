import json
import os
from datetime import datetime, timezone, timedelta
from pathlib import Path
import jwt
from dotenv import load_dotenv
from fastapi import FastAPI, Request, HTTPException, Depends
from fastapi.responses import RedirectResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, ConfigDict
from api.content import SECTIONS, PLANTS, ANIMALS, COUNTS
from api.sso import install_sso, platform_request
from api.storage import execute
from api.admin import install_admin

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / '.env')
SECRET = os.getenv('SECRET_KEY') or ('' if os.getenv('VERCEL') else 'local-worksheet-development-only')
if not SECRET:
    raise RuntimeError('請設定學習單 SECRET_KEY')
app = FastAPI(title='第 13 堂學習單｜佛光永續學院')
templates = Jinja2Templates(directory=str(ROOT / 'templates'))
app.mount('/static', StaticFiles(directory=str(ROOT / 'static')), name='static')


@app.middleware('http')
async def headers(request, call_next):
    response = await call_next(request)
    response.headers.update({'Cache-Control': 'no-store', 'Referrer-Policy': 'no-referrer',
                             'X-Content-Type-Options': 'nosniff'})
    return response


def current_user(request: Request):
    try:
        session = jwt.decode(request.cookies.get('worksheet_session', ''), SECRET, algorithms=['HS256'])
        token = session['access_token']
    except (jwt.InvalidTokenError, KeyError):
        raise HTTPException(401, '請從課程登錄登入後開啟學習單')
    profile = platform_request('/api/auth/me', token)
    if profile.get('account_type') != 'student':
        raise HTTPException(403, '學習單請使用學員帳號')
    if profile.get('academic_year', {}).get('year') != 2026:
        raise HTTPException(403, '此學習單屬於 2026 學年度')
    return profile


def previous(user):
    rows = execute('SELECT answers,submitted_at,updated_at FROM worksheet_responses WHERE year_id=? AND student_id=?',
                   (user['academic_year']['id'], user['id']))
    return {'answers': json.loads(rows[0][0]), 'submitted_at': rows[0][1], 'updated_at': rows[0][2]} if rows else {'answers': {}}


@app.get('/')
def home(request: Request):
    try:
        user = current_user(request)
    except HTTPException as error:
        if error.status_code == 401:
            return RedirectResponse('/sso/login', status_code=302)
        raise
    try:
        saved = previous(user)
    except Exception:
        raise HTTPException(503, '學習單暫時無法讀取，請稍後重新整理')
    return templates.TemplateResponse(request=request, name='index.html', context={
        'user': user, 'sections': SECTIONS, 'plants': PLANTS, 'animals': ANIMALS, 'counts': COUNTS,
        'saved': saved, 'answers': saved['answers'],
        'attendance_origin': os.getenv('ATTENDANCE_ORIGIN', 'https://sdgs-attendance-record.vercel.app').rstrip('/')})


class Submission(BaseModel):
    model_config = ConfigDict(extra='forbid')
    answers: dict


def validate_answers(answers):
    expected = {f'q{i}_{j}' for i in range(1, 9) for j in (1, 2)} | {'q3_3', 'q3_4', 'q4_3', 'q6_3', 'q7_3'}
    if set(answers) != expected:
        raise HTTPException(422, '請完成各段題目後送出')
    cleaned = {}
    for key in expected - {'q3_4', 'q6_3'}:
        value = answers[key]
        if not isinstance(value, str) or not value.strip() or len(value) > 2000:
            raise HTTPException(422, '請完成各段題目，每題限 2000 字內')
        cleaned[key] = value.strip()
    if cleaned['q3_3'] not in ('人種的', '森林自己來的') or any(cleaned[k] not in COUNTS for k in ('q4_3', 'q7_3')):
        raise HTTPException(422, '請選擇有效的選項')
    for key, options in [('q6_3', ANIMALS), ('q3_4', PLANTS if cleaned['q3_3'] == '人種的' else None)]:
        value = answers[key]
        if options:
            if not isinstance(value, list) or not value or any(not isinstance(v, str) or v not in options for v in value):
                raise HTTPException(422, '請至少勾選一個有效選項')
            cleaned[key] = list(dict.fromkeys(value))
        else:
            if not isinstance(value, str) or not value.strip() or len(value) > 2000:
                raise HTTPException(422, '請輸入植物名稱')
            cleaned[key] = value.strip()
    return cleaned


@app.post('/api/responses')
def submit(request: Request, body: Submission, user=Depends(current_user)):
    origin = request.headers.get('origin')
    if origin and origin != str(request.base_url).rstrip('/'):
        raise HTTPException(403, '請從學習單頁面送出')
    answers = validate_answers(body.answers)
    now = datetime.now(timezone(timedelta(hours=8))).strftime('%Y/%m/%d %H:%M:%S')
    try:
        execute('''INSERT INTO worksheet_responses VALUES (?,?,?,?,?,?,?)
            ON CONFLICT(year_id,student_id) DO UPDATE SET name=excluded.name,unit_name=excluded.unit_name,
            answers=excluded.answers,updated_at=excluded.updated_at''',
            (user['academic_year']['id'], user['id'], user['name'], user.get('unit_name') or '',
             json.dumps(answers, ensure_ascii=False), now, now))
    except Exception:
        raise HTTPException(503, '學習單尚未儲存，請保留畫面並稍後再試')
    return {'success': True, 'updated_at': now}


@app.get('/healthz')
def health():
    try:
        execute('SELECT 1 FROM worksheet_responses LIMIT 1')
        return {'status': 'ok', 'database': 'turso' if os.getenv('TURSO_DATABASE_URL') else 'sqlite'}
    except Exception:
        return JSONResponse(status_code=503, content={'status': 'unavailable'})


install_admin(app)
install_sso(app, SECRET, bool(os.getenv('VERCEL')))
