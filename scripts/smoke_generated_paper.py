"""Explicit opt-in live model smoke using self-authored, nonprivate calculus material; removes its temporary course."""
import argparse
import io
import json
from pathlib import Path
import secrets
import time
import httpx
import pymupdf


def main():
    """Run one two-part root through production API only with --live-model; write a secret-free report and delete only the course this run created."""
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live-model',action='store_true',help='Explicitly allow paid generation/review of one self-authored root')
    parser.add_argument('--url',default='http://127.0.0.1:8000')
    parser.add_argument('--report',default='data/generated-paper-live-smoke.json')
    args=parser.parse_args()
    if not args.live_model:parser.error('requires explicit --live-model; real provider calls may incur charges')
    client=httpx.Client(base_url=args.url,timeout=45)
    credentials={'email':'paper-smoke-'+secrets.token_hex(8)+'@example.com','password':secrets.token_urlsafe(25)}
    report={'material':'self_authored_public_calculus','roots':1,'children':2,'live_model':True};base=None
    try:
        client.post('/api/v1/auth/register',json=credentials).raise_for_status()
        login=client.post('/api/v1/auth/login',json=credentials);login.raise_for_status();client.headers['X-CSRF-Token']=login.json()['csrf']
        created=client.post('/api/v1/courses',json={'name':'自编微分模拟验收（临时）'});created.raise_for_status();base='/api/v1/courses/'+created.json()['id']
        text='自编测试资料，非真实学校试卷。计算依据：对变量求偏导时，其他变量视为常数。x的平方的导数为2x，常数倍保持不变。\n已知f(x1,x2)=x1^2+2*x2^2，求两个一阶偏导数。第一小问5分，第二小问5分，总分10分。'
        pdf=pymupdf.open();page=pdf.new_page();page.insert_textbox((40,40,550,740),text,fontname='china-s',fontsize=12)
        upload=client.post(base+'/documents',files={'file':('self-authored-calculus-2026.pdf',pdf.tobytes(),'application/pdf')},data={'kind':'paper','year':2026});upload.raise_for_status();doc_id=upload.json()['document_id'];pdf.close()
        deadline=time.monotonic()+90;doc=None
        while time.monotonic()<deadline:
            doc=next(d for d in client.get(base+'/documents').json() if d['id']==doc_id)
            if doc['pages']:break
            time.sleep(1)
        if not doc or not doc['pages']:raise ValueError('self-authored upload did not finish parsing')
        source={'page':1,'quote':'计算依据'}
        children=[{'type':'calculation','stem':'求关于x1的一阶偏导数','score':5,'knowledge':['偏导数'],'difficulty':'easy','source':source},
            {'type':'calculation','stem':'求关于x2的一阶偏导数','score':5,'knowledge':['偏导数'],'difficulty':'easy','source':source}]
        question={'type':'calculation','stem':'已知 $f(x1,x2)=x1^2+2x2^2$，分别回答以下小问。','score':10,'difficulty':'easy','knowledge':[], 'source':source,'children':children}
        saved=client.put(base+'/documents/'+doc_id,json={**doc,'pages':[{'page':1,'text':text,'method':'manual'}],
            'extraction':{'questions':[question]},'expected_revision':doc['revision'],'complete':True,'total_score':10,'confirm':True});saved.raise_for_status()
        current=next(d for d in client.get(base+'/documents').json() if d['id']==doc_id)
        client.put('/api/v1/account/profile',json={'ai_consent':True}).raise_for_status()
        queued=client.post(base+'/paper-simulations',json={'document_id':doc_id,'expected_revision':current['revision'],'minutes':15,'acknowledge_extracted_structure':True});queued.raise_for_status();job_id=queued.json()['job_id']
        deadline=time.monotonic()+240;job=None
        while time.monotonic()<deadline:
            job=next(j for j in client.get(base+'/jobs').json() if j['id']==job_id)
            if job['state'] in ('failed','succeeded','cancelled'):break
            time.sleep(2)
        report['state']=job['state'] if job else 'missing'
        if not job or job['state']!='succeeded':
            report['reason']=(job or {}).get('error','generation did not reach a terminal result')[:400]
        else:
            exam_id=job['result']['exam_id'];exam=next(e for e in client.get(base+'/exams').json() if e['id']==exam_id)
            report['structure_match']=exam['state']=='prepared' and len(exam['items'])==1 and len(exam['items'][0]['content']['children'])==2 and [c['score'] for c in exam['items'][0]['content']['children']]==[5,5]
            report['answers_hidden']='reference_answer' not in exam['items'][0]['content'] and all('reference_answer' not in c for c in exam['items'][0]['content']['children'])
            started=client.post(base+'/paper-simulations/'+exam_id+'/start',json={});started.raise_for_status();report['timer_started']=started.json()['state']=='in_progress'
        usage=client.get(base+'/ai-usage').json().get('course',{})
        report['calls']=usage.get('calls');report['tokens']=usage.get('tokens')
    except Exception as exc:
        report['state']='error';report['reason']=str(exc).split('\n')[0][:300]
    finally:
        if base:report['temporary_course_removed']=client.delete(base).status_code==202
        Path(args.report).parent.mkdir(parents=True,exist_ok=True);Path(args.report).write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        print(json.dumps(report,ensure_ascii=False));client.close()


if __name__=='__main__':main()
