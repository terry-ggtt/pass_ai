"""Validate automatic preparation with real configured AI and synthetic sources only; never modify existing student files."""
import json
from pathlib import Path
import secrets
import time
import httpx
import pymupdf


def pdf_bytes(text):
    """Render self-authored text into one CJK PDF page and return bytes; no external files are read."""
    with pymupdf.open() as pdf:
        page=pdf.new_page()
        page.insert_text((48,60),text,fontname='china-s',fontsize=12)
        return pdf.tobytes()


def main():
    """Upload two synthetic PDFs under explicit text/image consent, verify automatic solutions, retire the course and save a content-free report."""
    report={'scope':'real model, self-authored synthetic paper and separate answers; not an educational quality benchmark'}
    base=None
    with httpx.Client(base_url='http://127.0.0.1:8000',timeout=60) as client:
        credentials={'email':f'auto-live-{secrets.token_hex(8)}@example.com','password':secrets.token_urlsafe(24)}
        client.post('/api/v1/auth/register',json=credentials).raise_for_status()
        login=client.post('/api/v1/auth/login',json=credentials)
        login.raise_for_status()
        client.headers['X-CSRF-Token']=login.json()['csrf']
        try:
            client.put('/api/v1/account/profile',json={'ai_consent':True,'image_ai_consent':True}).raise_for_status()
            course=client.post('/api/v1/courses',json={'name':'自编自动匹配与解答验收'})
            course.raise_for_status()
            base='/api/v1/courses/'+course.json()['id']
            fixtures=[('2026自编自动备考A试卷.pdf','paper',
                '自编自动备考A卷，非学校真实考试，仅用于软件验收。\n考试年份：2026年\n'
                '第一题：选择题（2分）\n1. 已知 f(x)=x^2，则 f\'(x) 等于什么？\nA. x   B. 2x\n'
                '第二题：计算题（本题未标注分值）\n2. 已知 f(x)=x^2，求 f\'(2)，写出计算步骤。'),
                ('2026自编自动备考A答案.pdf','reference_answer',
                '自编自动备考A卷参考答案，仅为自编软件验收资料。\n考试年份：2026年\n'
                '第一题\n1. B\n解：先写已知条件，再列式计算，最后给出结论。\n'
                'f(x)=x^2，故 f\'(x)=2x，选择 B。\n第二题未提供参考答案。')]
            started=time.monotonic()
            for filename,kind,text in fixtures:
                result=client.post(base+'/documents',data={'kind':kind,'year':'2026'},
                    files={'file':(filename,pdf_bytes(text),'application/pdf')})
                result.raise_for_status()
            deadline=time.monotonic()+300
            while time.monotonic()<deadline:
                status=client.get(base+'/preparation')
                status.raise_for_status()
                state=status.json()
                if state['questions']>=2 and state['answered']>=2 and state['matched_answers']>=1 and state['ai_answers']>=1:
                    break
                if not state['pending'] and state['failed_answers']:
                    raise AssertionError('Synthetic automatic answer job failed')
                time.sleep(1)
            else:
                raise TimeoutError('Synthetic automatic preparation did not meet acceptance within 300 seconds')
            questions=client.get(base+'/questions').json()
            docs=client.get(base+'/documents').json()
            assert all(d['extraction'].get('verification',{}).get('human_confirmed') is False for d in docs)
            generated=[q for q in questions if q['content'].get('answer_bundle')]
            assert any(q['content']['score'] is None and not q['content']['answer_bundle']['rubric'] for q in generated)
            assert any('4' in q['content']['answer_bundle']['full'] or '四' in q['content']['answer_bundle']['full'] for q in generated)
            image_pages=sum(bool(p.get('vision')) for d in docs for p in d['pages'])
            assert image_pages>=2
            report.update(passed=True,elapsed_seconds=round(time.monotonic()-started,2),questions=state['questions'],
                answered=state['answered'],matched_answers=state['matched_answers'],ai_answers=state['ai_answers'],
                image_pages=image_pages,human_confirmation_required=False,unknown_score_preserved=True)
        finally:
            client.put('/api/v1/account/profile',json={'ai_consent':False,'image_ai_consent':False}).raise_for_status()
            report['consent_revoked']=True
            if base:
                deleted=client.delete(base)
                deleted.raise_for_status()
                report['synthetic_course_deleted']=client.get(base).status_code==404
            Path('docs/automatic-preparation-live.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(report,ensure_ascii=False))


if __name__=='__main__':
    main()
