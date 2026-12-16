"""Small repeatable real-workload measurements, not a claim about internet-scale capacity."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timezone
import json
from pathlib import Path
import statistics
import secrets
import time
import httpx
import pymupdf as fitz
from app.parsing import parse


def summarize(values):
    """Return sample count and millisecond p50/p95/max for measured seconds, without extrapolating throughput."""
    values=sorted(v*1000 for v in values)
    return {'n':len(values),'p50_ms':round(statistics.median(values),2),'p95_ms':round(values[min(len(values)-1,int(len(values)*.95))],2),'max_ms':round(max(values),2)}


def main():
    """Measure actual HTTP uploads/retrieval/concurrency and local PDF/OCR; use only an explicitly synthetic deployment-probe account."""
    parser=argparse.ArgumentParser()
    parser.add_argument('--base-url',required=True)
    parser.add_argument('--state',type=Path,default=Path('data/v1-probe-state.json'))
    parser.add_argument('--output',type=Path,default=Path('docs/v1-performance.json'))
    args=parser.parse_args()
    state=json.loads(args.state.read_text(encoding='utf-8'))
    if not state['email'].startswith('deployment-probe-'):
        raise ValueError('Refusing to benchmark a real student account')
    result={'measured_at':datetime.now(timezone.utc).isoformat(),'scope':'single-machine controlled sample, 8 concurrent clients; not a capacity guarantee'}
    students=[]
    try:
        for index in range(8):
            student=httpx.Client(base_url=args.base_url,timeout=60)
            credentials={'email':f'load-student-{secrets.token_hex(8)}@example.com','password':secrets.token_urlsafe(24)}
            student.post('/api/v1/auth/register',json=credentials).raise_for_status()
            login=student.post('/api/v1/auth/login',json=credentials)
            login.raise_for_status()
            student.headers['X-CSRF-Token']=login.json()['csrf']
            course=student.post('/api/v1/courses',json={'name':'并发学生操作基准'}).json()
            students.append((student,'/api/v1/courses/'+course['id']))
        def mutate(item):
            """Update one student's own metadata, read it back and assert another student's course remains inaccessible."""
            student,base=item
            start=time.perf_counter()
            response=student.put(base,json={'name':'并发更新已完成'})
            response.raise_for_status()
            assert student.get(base).json()['name']=='并发更新已完成'
            other=next(path for client,path in students if client is not student)
            assert student.get(other).status_code==404
            return time.perf_counter()-start
        with ThreadPoolExecutor(max_workers=8) as pool:
            result['eight_distinct_students_update_read_isolation']=summarize(list(pool.map(mutate,students)))
    finally:
        for student,base in students:
            student.delete(base).raise_for_status()
            student.close()
    with httpx.Client(base_url=args.base_url,timeout=90) as client:
        login=client.post('/api/v1/auth/login',json={k:state[k] for k in ('email','password')})
        login.raise_for_status()
        client.headers['X-CSRF-Token']=login.json()['csrf']
        base='/api/v1/courses/'+state['course_id']
        timings=[]
        for _ in range(12):
            start=time.perf_counter()
            response=client.post(base+'/search',json={'query':'导数的定义与几何意义'})
            response.raise_for_status()
            assert response.json()
            timings.append(time.perf_counter()-start)
        result['vector_search_http']=summarize(timings)
        def read(_):
            """Read the same authorized course concurrently; return measured duration with successful status required."""
            start=time.perf_counter()
            client.get(base+'/documents').raise_for_status()
            return time.perf_counter()-start
        with ThreadPoolExecutor(max_workers=8) as pool:
            result['concurrent_course_reads']=summarize(list(pool.map(read,range(24))))
        course=client.post('/api/v1/courses',json={'name':'上传边界基准（自编）'}).json()
        uploadbase='/api/v1/courses/'+course['id']
        try:
            raw=Path('samples/calculus/calculus-2024.pdf').read_bytes()
            cut=raw.rfind(b'startxref')
            size=29*1024*1024
            padded=raw[:cut]+b'%'+b'X'*(size-len(raw)-2)+b'\n'+raw[cut:]
            assert len(padded)==size
            start=time.perf_counter()
            response=client.post(uploadbase+'/documents',files={'file':('boundary-29mb.pdf',padded,'application/pdf')},data={'kind':'other'})
            response.raise_for_status()
            result['upload_29mb']={'elapsed_ms':round((time.perf_counter()-start)*1000,2),'bytes':size,'accepted':True,
                'note':'Valid self-authored PDF with comment padding; measures transfer/admission/storage, not scanned-image complexity.'}
            response=client.post(uploadbase+'/documents',files={'file':('too-large.pdf',padded+b'X'*(2*1024*1024),'application/pdf')},data={'kind':'other'})
            assert response.status_code==413
            result['upload_31mb_rejected']=True
        finally:
            client.delete(uploadbase).raise_for_status()
    document=fitz.open()
    for _ in range(200):
        page=document.new_page()
        page.insert_text((40,60),'University calculus self-authored parser measurement. Derivative and limit question.')
    target=Path('data/v1-parser-200.pdf')
    document.save(target)
    document.close()
    start=time.perf_counter()
    pages,_=parse(target)
    result['pdf_200_pages']={'pages':len(pages),'elapsed_ms':round((time.perf_counter()-start)*1000,2)}
    ocr=[]
    for _ in range(2):
        start=time.perf_counter()
        pages,_=parse(Path('samples/calculus/scanned-notes.pdf'))
        assert '导数' in pages[0]['text']
        ocr.append(round((time.perf_counter()-start)*1000,2))
    result['ocr_one_page']={'cold_ms':ocr[0],'warm_ms':ocr[1],'sample':'self-authored 700x275 scanned PDF'}
    args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(result,ensure_ascii=False,indent=2))


if __name__=='__main__':
    main()
