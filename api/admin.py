"""Read-only staff views and native Word export, scoped to the verified academic year."""
import io
import json
import re
from urllib.parse import quote
from fastapi import Depends, HTTPException, Request, Response
from docx import Document
from docx.shared import Inches, Pt, RGBColor
from docx.oxml.ns import qn
from api.sso import platform_request
from api.storage import execute
from api.content import SECTIONS

CODE = 'sdgs-worksheet-20261208'


def require_staff(request: Request):
    header = request.headers.get('authorization', '')
    if not header.startswith('Bearer ') or not header[7:]:
        raise HTTPException(401, '請先登入管理後台')
    user = platform_request('/api/auth/me', header[7:])
    if user.get('account_type') != 'staff' or user.get('role') not in ('admin', 'teacher'):
        raise HTTPException(403, '需要管理員或講師權限')
    return user


def read(sql, params):
    try:
        return execute(sql, params)
    except Exception:
        raise HTTPException(503, '學習單資料暫時無法讀取，請稍後重試')


def format_sections(answers):
    sections = []
    for n, (title, prompt) in enumerate(SECTIONS, 1):
        labels = ['人的痕跡', '森林的回應'] if n != 8 else ['我的答案是什麼？', '今天的六感，最後在您心裡變成了什麼？']
        labels += {3: ['您找到的小樹是？', '它叫什麼？'], 4: ['我處理了幾株？'],
                   6: ['您猜相機拍到誰？'], 7: ['這裡我處理了幾株？']}.get(n, [])
        questions = []
        for j, label in enumerate(labels, 1):
            value = answers.get(f'q{n}_{j}', '')
            text = '、'.join(str(v) for v in value) if isinstance(value, list) else str(value or '')
            questions.append({'label': f'問題 {n}-{j}｜{label}', 'answer': text or '未填寫'})
        sections.append({'title': f'第 {n} 段｜{title}', 'prompt': prompt, 'questions': questions})
    return sections


def detail(student_id, user):
    rows = read('SELECT student_id,name,unit_name,submitted_at,updated_at,answers FROM worksheet_responses WHERE year_id=? AND student_id=?',
                (user['academic_year']['id'], student_id))
    if not rows:
        raise HTTPException(404, '此學年度查無該學員的學習單紀錄')
    row = rows[0]
    return {'student_id': int(row[0]), 'name': row[1], 'unit_name': row[2], 'submitted_at': row[3],
            'updated_at': row[4], 'worksheet_code': CODE, 'sections': format_sections(json.loads(row[5]))}


def word_document(record):
    doc = Document()
    section = doc.sections[0]
    section.page_width, section.page_height = Inches(8.5), Inches(11)
    section.top_margin = section.bottom_margin = section.left_margin = section.right_margin = Inches(1)
    for name, size in [('Normal', 12), ('Title', 18), ('Heading 1', 16), ('Heading 2', 13)]:
        style = doc.styles[name]
        style.font.name, style.font.size = 'Times New Roman', Pt(size)
        style.element.get_or_add_rPr().rFonts.set(qn('w:eastAsia'), 'Microsoft JhengHei')
        style.font.color.rgb = RGBColor(0, 0, 0)
    for border in doc.styles['Title'].element.xpath('./w:pPr/w:pBdr/w:bottom'):
        border.set(qn('w:val'), 'nil')
    def clean(text):
        return re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f]', '', str(text))
    doc.add_heading('第 13 堂學習單', 0)
    doc.add_paragraph('森林復育實地參訪（二）：自然療癒與健康一體驗')
    doc.add_paragraph('日期：2026/12/08　時間：13:30–16:30\n地點：花蓮玉里神社段林')
    for label, key in [('學員姓名', 'name'), ('所屬分會／分團／童軍團', 'unit_name'),
                       ('填寫日期時間', 'updated_at'), ('首次送出時間', 'submitted_at'), ('學習單代碼', 'worksheet_code')]:
        doc.add_paragraph(f'{label}：{clean(record[key])}')
    for group in record['sections']:
        doc.add_heading(group['title'], level=1)
        prompt = doc.add_paragraph(group['prompt'])
        prompt.paragraph_format.keep_with_next = True
        for question in group['questions']:
            p = doc.add_paragraph()
            p.paragraph_format.keep_with_next = True
            p.add_run(question['label']).bold = True
            doc.add_paragraph(clean(question['answer']))
    stream = io.BytesIO()
    doc.save(stream)
    return stream.getvalue()


def install_admin(app):
    @app.get('/api/admin/responses')
    def responses(user=Depends(require_staff)):
        rows = read('SELECT student_id,name,unit_name,updated_at FROM worksheet_responses WHERE year_id=? ORDER BY updated_at DESC,student_id',
                    (user['academic_year']['id'],))
        return [{'student_id': int(r[0]), 'name': r[1], 'unit_name': r[2], 'updated_at': r[3]} for r in rows]

    @app.get('/api/admin/responses/{student_id}')
    def view(student_id: int, user=Depends(require_staff)):
        return detail(student_id, user)

    @app.get('/api/admin/responses/{student_id}/word')
    def export(student_id: int, user=Depends(require_staff)):
        record = detail(student_id, user)
        name = re.sub(r'[\\/:*?"<>|\r\n]', '_', record['name'])
        filename = f'{CODE}_{name}.docx'
        return Response(word_document(record), media_type='application/vnd.openxmlformats-officedocument.wordprocessingml.document',
            headers={'Content-Disposition': f'attachment; filename="worksheet-{student_id}.docx"; filename*=UTF-8\'\'{quote(filename)}', 'Cache-Control': 'no-store'})
