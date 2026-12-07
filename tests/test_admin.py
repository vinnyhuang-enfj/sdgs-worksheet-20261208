import io
import json
import unittest
from unittest.mock import patch
from pathlib import Path
from docx import Document
from api.storage import execute
from tests import test_app


class AdminTests(unittest.TestCase):
    setUp = test_app.WorksheetTests.setUp
    tearDown = test_app.WorksheetTests.tearDown

    def staff(self, year=1):
        return patch('api.admin.platform_request', return_value={**self.user, 'account_type':'staff', 'role':'admin', 'academic_year':{'id':year,'year':2026}})

    def seed(self):
        self.client.post('/api/responses', json={'answers': self.answers})
        execute('INSERT INTO worksheet_responses VALUES (?,?,?,?,?,?,?)', (2,7,'其他學年','其他單位',json.dumps(self.answers),'2027/01/01 10:00:00','2027/01/01 10:00:00'))

    def test_anonymous_and_student_cannot_list_view_or_export(self):
        for path in ['/api/admin/responses','/api/admin/responses/7','/api/admin/responses/7/word']:
            self.assertEqual(self.client.get(path).status_code,401)
            with patch('api.admin.platform_request', return_value=self.user):
                self.assertEqual(self.client.get(path,headers={'Authorization':'Bearer student'}).status_code,403)

    def test_staff_list_detail_export_are_scoped_and_read_only(self):
        self.seed();before=execute('SELECT * FROM worksheet_responses ORDER BY year_id')
        with self.staff():
            listing=self.client.get('/api/admin/responses',headers={'Authorization':'Bearer staff'})
            self.assertEqual(listing.status_code,200,listing.text)
            self.assertEqual([r['name'] for r in listing.json()],['測試學員'])
            record=self.client.get('/api/admin/responses/7',headers={'Authorization':'Bearer staff'}).json()
            self.assertEqual(len(record['sections']),8)
            self.assertEqual(sum(len(s['questions']) for s in record['sections']),21)
            self.assertEqual(record['sections'][2]['questions'][3]['answer'],'楓香、肖楠')
            self.assertEqual(self.client.get('/api/admin/responses/99',headers={'Authorization':'Bearer staff'}).status_code,404)
            response=self.client.get('/api/admin/responses/7/word',headers={'Authorization':'Bearer staff'})
            self.assertEqual(response.status_code,200)
            self.assertIn('filename*=UTF-8',response.headers['content-disposition'])
            text='\n'.join(p.text for p in Document(io.BytesIO(response.content)).paragraphs)
            for value in ['測試學員','測試分會','問題 8-2','楓香、肖楠','sdgs-worksheet-20261208']:
                self.assertIn(value,text)
        with self.staff(2):
            self.assertEqual(self.client.get('/api/admin/responses/7',headers={'Authorization':'Bearer staff'}).json()['name'],'其他學年')
        self.assertEqual(execute('SELECT * FROM worksheet_responses ORDER BY year_id'),before)
