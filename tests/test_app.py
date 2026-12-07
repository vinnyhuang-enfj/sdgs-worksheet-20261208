import json
import os
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path
from urllib.parse import urlsplit, parse_qs
import jwt
from fastapi import HTTPException
from fastapi.testclient import TestClient
from api import index
from api.storage import execute, SCHEMA


class WorksheetTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {'PYTHON_DOTENV_DISABLED':'1','TURSO_DATABASE_URL':'','TURSO_AUTH_TOKEN':'',
            'VERCEL':'','DATABASE_PATH':str(Path(self.tmp.name)/'isolated.db')})
        self.env.start()
        execute(SCHEMA)
        self.user = {'id':7,'account_type':'student','name':'測試學員','unit_name':'測試分會','academic_year':{'id':1,'year':2026}}
        self.remote = patch('api.index.platform_request', side_effect=lambda *a: self.user)
        self.remote.start()
        self.client = TestClient(index.app)
        self.client.cookies.set('worksheet_session', jwt.encode({'access_token':'verified','exp':4102444800},index.SECRET,algorithm='HS256'))
        self.answers = {f'q{i}_{j}':'觀察' for i in range(1,9) for j in (1,2)}
        self.answers.update(q3_3='人種的',q3_4=['楓香','肖楠'],q4_3='2',q6_3=['山羌','人'],q7_3='5個以上')

    def tearDown(self):
        self.client.close();self.remote.stop();self.env.stop();self.tmp.cleanup()

    def test_save_reload_upsert_and_identity_is_server_verified(self):
        body={'answers':self.answers}
        response=self.client.post('/api/responses',json=body)
        self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(self.client.post('/api/responses',json=body).status_code,200)
        rows=execute('SELECT student_id,name,unit_name,answers FROM worksheet_responses')
        self.assertEqual(len(rows),1);self.assertEqual(rows[0][:3],(7,'測試學員','測試分會'))
        self.assertEqual(json.loads(rows[0][3]),self.answers)
        page=self.client.get('/')
        self.assertIn('測試學員',page.text);self.assertIn('測試分會',page.text)
        self.assertIn('上次儲存',page.text);self.assertEqual(page.text.count('class="station"'),8)
        self.assertEqual(self.client.post('/api/responses',json={**body,'student_id':99}).status_code,422)
        self.user['id']=8
        self.assertNotIn('上次儲存',self.client.get('/').text)

    def test_auth_year_csrf_and_incomplete_answers_do_not_write(self):
        self.assertEqual(self.client.post('/api/responses',json={'answers':{}}).status_code,422)
        self.assertEqual(self.client.post('/api/responses',json={'answers':self.answers},headers={'Origin':'https://evil.example'}).status_code,403)
        for key,value in [('q3_4',[]),('q6_3',['無效']),('q4_3','100'),('q1_1',' '),('q3_3','無效')]:
            self.assertEqual(self.client.post('/api/responses',json={'answers':{**self.answers,key:value}}).status_code,422)
        self.user['academic_year']['year']=2027
        self.assertEqual(self.client.post('/api/responses',json={'answers':self.answers}).status_code,403)
        self.client.cookies.clear()
        self.assertEqual(self.client.post('/api/responses',json={'answers':self.answers}).status_code,401)
        self.assertEqual(execute('SELECT count(*) FROM worksheet_responses')[0][0],0)

    def test_wild_branch_escapes_content_and_database_failure_keeps_answers_unsaved(self):
        answers={**self.answers,'q3_3':'森林自己來的','q3_4':'<script>alert(1)</script>'}
        self.assertEqual(self.client.post('/api/responses',json={'answers':answers}).status_code,200)
        self.assertIn('&lt;script&gt;',self.client.get('/').text)
        with patch('api.index.execute',side_effect=RuntimeError('offline')):
            result=self.client.post('/api/responses',json={'answers':self.answers})
            self.assertEqual(result.status_code,503)
        self.assertEqual(json.loads(execute('SELECT answers FROM worksheet_responses')[0][0]),answers)

    def test_pkce_state_mismatch_rejected_and_callback_uses_registered_client(self):
        response=self.client.get('/sso/login',follow_redirects=False)
        query=parse_qs(urlsplit(response.headers['location']).query)
        self.assertEqual(query['client_id'],['worksheet-20261208'])
        self.assertEqual(query['redirect_uri'],['https://sdgs-worksheet-20261208.vercel.app/auth/sso/callback'])
        self.assertNotIn('access_token',query)
        self.assertEqual(self.client.get('/auth/sso/callback?state=bad&code=bad').status_code,400)
        with patch('api.sso.platform_request',return_value={'access_token':'verified','user':self.user}):
            response=self.client.get('/auth/sso/callback',params={'state':query['state'][0],'code':'one-time'},follow_redirects=False)
        self.assertEqual(response.status_code,302)
        self.assertIn('HttpOnly',response.headers['set-cookie'])
        self.assertEqual(response.headers['location'],'/')

    def test_same_form_uses_environment_specific_prd_backlink(self):
        with patch.dict(os.environ,{'ATTENDANCE_ORIGIN':'https://sdgs-attendance-record-prd.vercel.app'}):
            page=self.client.get('/')
        self.assertIn('https://sdgs-attendance-record-prd.vercel.app/dashboard',page.text)
        self.assertEqual(page.text.count('class="station"'),8)

    def test_long_saved_answers_keep_multiline_content_in_responsive_fields(self):
        text='森林的觀察與人的痕跡。'*100+'\n第二行觀察'
        answers={**self.answers,'q1_1':text,'q3_3':'森林自己來的','q3_4':'植物辨識觀察。'*100}
        self.assertEqual(self.client.post('/api/responses',json={'answers':answers}).status_code,200)
        page=self.client.get('/')
        self.assertIn('<textarea data-grow id="q1_1"',page.text)
        self.assertIn('<textarea data-grow id="wild-name"',page.text)
        self.assertIn(text,page.text)
        self.assertEqual(json.loads(execute('SELECT answers FROM worksheet_responses')[0][0]),answers)
