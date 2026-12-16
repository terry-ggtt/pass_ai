"""One consented, self-authored cross-page repair check; never use or delete actual student materials."""
import json
from pathlib import Path
import secrets
import time
import pymupdf
import httpx


def wait_job(client,base,job_id):
    """Poll client/base's synthetic job_id for at most 150 seconds; return terminal job or raise without exposing source or credentials."""
    deadline=time.monotonic()+150
    while time.monotonic()<deadline:
        job=next(j for j in client.get(base+'/jobs').json() if j['id']==job_id)
        if job['state'] in ('succeeded','failed','cancelled'):
            return job
        time.sleep(.4)
    raise TimeoutError('Synthetic material check timed out')


def main():
    """Run actual HTTP upload/repair/trial/style/skip/delete on a temporary synthetic account; retire consent/course and write a content-free report."""
    report={'scope':'one real source-based repair using self-authored synthetic material; not an educational quality benchmark'}
    base=None
    with httpx.Client(base_url='http://127.0.0.1:8000',timeout=60) as client:
        credentials={'email':f'material-live-{secrets.token_hex(8)}@example.com','password':secrets.token_urlsafe(24)}
        client.post('/api/v1/auth/register',json=credentials).raise_for_status()
        login=client.post('/api/v1/auth/login',json=credentials)
        login.raise_for_status()
        client.headers['X-CSRF-Token']=login.json()['csrf']
        try:
            course=client.post('/api/v1/courses',json={'name':'自编跨页补全验收'}).json()
            base='/api/v1/courses/'+course['id']
            pdf=pymupdf.open()
            for text in ('自编验收资料，不是真实考试。\n第一题（2分）：下列哪种颜色是蓝色？\nA. 红色\n本页用于验证题干与选项跨页。\n题目没有缺失资料，下一页提供后续内容。',
                         '自编跨页验收资料，接续第一题。\nB. 蓝色\n参考答案：B。\n解：先辨认题目条件，再匹配选项，最后列出结论。\n评分点：准确辨认蓝色，得2分。\n这份资料仅用于验证系统，不代表任何学校。'):
                page=pdf.new_page()
                page.insert_text((48,60),text,fontname='china-s',fontsize=12)
            upload=client.post(base+'/documents',files={'file':('self-authored-paper-and-answer.pdf',pdf.tobytes(),'application/pdf')})
            upload.raise_for_status()
            assert wait_job(client,base,upload.json()['job_id'])['state']=='succeeded'
            doc=client.get(base+'/documents').json()[0]
            assert '蓝色' in ''.join(p['text'] for p in doc['pages'])
            candidate={'type':'choice','stem':'下列哪种颜色是蓝色？','score':2,'knowledge':['颜色识别'],
                'source':{'page':1,'quote':'下列哪种颜色是蓝色'},'options':{'A':'红色'}}
            answer='解：先辨认题目条件，再匹配选项，最后列出结论。'
            command={**doc,'expected_revision':doc['revision'],'confirm':False,'extraction':{'questions':[],
                'unresolved':[{'page':1,'stem':candidate['stem'],'reason':'跨页缺少选项 B','candidate':candidate}],
                'answer_fragments':[{'label':'第一题','text':answer,'knowledge':['颜色识别'],'source':{'page':2,'quote':answer}}]}}
            client.put(base+'/documents/'+doc['id'],json=command).raise_for_status()
            style=client.get(base+'/answer-style').json()
            assert style['status']=='available'
            client.put('/api/v1/account/profile',json={'ai_consent':True}).raise_for_status()
            response=client.post(base+'/documents/'+doc['id']+'/repair',json={})
            response.raise_for_status()
            started=time.monotonic()
            job=wait_job(client,base,response.json()['job_id'])
            fixed=client.get(base+'/documents').json()[0]
            report.update(state=job['state'],elapsed_seconds=round(time.monotonic()-started,2),
                adopted_repairs=len(fixed['extraction'].get('repairs',[])),remaining=len(fixed['extraction'].get('unresolved',[])),
                confirmed=fixed['confirmed'],style_sources=style['source_count'])
            assert job['state']=='succeeded' and report['adopted_repairs']==1 and report['remaining']==0
            assert fixed['extraction']['questions'][0]['options']['B']=='蓝色'
            assert fixed['extraction']['repairs'][0]['support_pages']==[1,2]
            assert not fixed['confirmed']
            bulk=client.post(base+'/documents/extract-all',json={}).json()
            assert bulk['skipped_completed']==1 and bulk['queued']==0
            result=client.post(base+'/analysis',json={}).json()['payload']
            assert result['sample_count']==0 and any(r['estimate']['score'] is not None for r in result['rows'])
            report.update(bulk_skipped=True,trial_distinct_from_confirmed=True)
            client.delete(base+'/documents/'+doc['id']).raise_for_status()
            assert client.get(base+'/documents/'+doc['id']+'/download').status_code==404
            assert client.get(base+'/answer-style').json()['status']=='insufficient'
            report.update(delete_revoked_download=True,deleted_style_removed=True)
        finally:
            client.put('/api/v1/account/profile',json={'ai_consent':False})
            if base:
                client.delete(base)
            Path('docs/material-feedback-live.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(report,ensure_ascii=False))


if __name__=='__main__':
    main()
