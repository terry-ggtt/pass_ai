"""Evidence-based dating for chronological replay; academic periods use their end year conservatively."""
from copy import deepcopy
from .exam_dates import assess
from .sprint import compatible


def prepare(documents,target):
    """Return dated source copies and per-file eligibility from documents/target; never infer an exam year from enrolment filenames or mutate originals."""
    dated=[]
    audit=[]
    for source in documents:
        doc=deepcopy(source)
        report=assess(doc.get('filename',''),doc.get('pages',[]),doc.get('year'),
            explicit=doc.get('year') is not None and doc.get('extraction',{}).get('date_override')==doc.get('year'))
        doc['year']=report['year']
        basis=report['basis']
        stamp=doc.get('extraction',{}).get('verification',{})
        verified=bool(doc.get('confirmed') or stamp.get('mode')=='automatic' and stamp.get('revision')==doc.get('revision'))
        reason=''
        if doc.get('state')=='deleted':reason='已删除'
        elif doc.get('kind')!='paper':reason='非历史试卷'
        elif not compatible(doc,target):reason='教师、版本或考试类型不匹配'
        elif not doc.get('year'):reason=report['message']
        elif not verified:reason='题目尚未通过来源校验'
        elif not doc.get('extraction',{}).get('questions'):reason='尚无可用试题'
        if not reason:
            doc['confirmed']=True
            doc['_allow_observed']=True
            doc['_date_basis']=basis
            dated.append(doc)
        audit.append({'document_id':doc['id'],'filename':doc['filename'],'year':doc.get('year'),'date_basis':basis,'date_evidence':report,
            'eligible':not reason,'reason':reason or ('可回测已识别题目；完整试卷分值统计不可用' if not doc.get('complete') else '可回测'),
            'complete':bool(doc.get('complete'))})
    return dated,audit
