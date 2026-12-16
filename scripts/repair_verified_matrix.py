"""Apply one explicitly PDF-verified matrix correction from a private manifest, with revision/audit fencing and no model calls."""
import argparse
import json
from copy import deepcopy
from hashlib import sha256
from sqlalchemy import select,func
from app.db import SessionLocal
from app.models import Course,Document,Question,Revision,Job,ModelCall
from app.assets import file_path
from app.content import snapshot
from app.schemas import Extraction,AnswerBundle
from app.workflows import check_extraction


def retire_previous_jobs(db,question,cutoff,revision):
    """Mark terminal generation jobs for question older than cutoff obsolete at revision; retain error/results, return count, leave commit to caller and never touch active/new jobs."""
    rows=list(db.scalars(select(Job).where(Job.course_id==question.course_id,Job.resource_id==question.id,
        Job.kind=='generate',Job.state.in_(['failed','succeeded','retried']),Job.created_at<cutoff)))
    for job in rows:
        job.result={**job.result,'source_correction':{'prior_state':job.state,'revision':revision}}
        job.state='cancelled';job.stage='source_corrected'
    return len(rows)


def retire_only(db,manifest,apply=False):
    """Use manifest hash and immutable correction snapshot to retire only pre-correction terminal jobs; apply controls commit, returns counts, refuses mismatched revisions or source identity."""
    course=db.scalar(select(Course).where(Course.id==manifest['course_id'],Course.deleted.is_(False)).with_for_update())
    q=db.get(Question,manifest['question_id'])
    if not course or not q or q.course_id!=course.id:raise ValueError('目标课程或题目不存在')
    doc=db.get(Document,q.document_id)
    note=q.content.get('source_correction',{})
    revision=manifest['expected_revision']+1
    snap=db.scalar(select(Revision).where(Revision.document_id==doc.id,Revision.number==revision))
    if doc.revision!=revision or note.get('source_sha256')!=manifest['source_sha256'] or not snap:raise ValueError('修订或修正凭据不匹配')
    if sha256(file_path(db,doc).read_bytes()).hexdigest()!=manifest['source_sha256']:raise ValueError('原件Hash不匹配')
    count=retire_previous_jobs(db,q,snap.created_at,revision)
    if apply:db.commit()
    else:db.rollback()
    return {'applied':apply,'retired_jobs':count,'model_calls_added':0}


def repair(db,manifest,apply=False):
    """Validate db source hash/revision and literal manifest span, then optionally commit one matrix/answer correction; preserve other answers and history, quarantine same-source variants. Return aggregate audit counts."""
    course=db.scalar(select(Course).where(Course.id==manifest['course_id'],Course.deleted.is_(False)).with_for_update())
    q=db.get(Question,manifest['question_id'])
    if not course or not q or q.course_id!=course.id or q.origin!='historical':raise ValueError('目标课程或历史题目不存在')
    doc=db.scalar(select(Document).where(Document.id==q.document_id,Document.state!='deleted').with_for_update())
    if doc.revision!=manifest['expected_revision']:raise ValueError('资料修订已改变，拒绝覆盖')
    if sha256(file_path(db,doc).read_bytes()).hexdigest()!=manifest['source_sha256']:raise ValueError('原件Hash不匹配')
    active=db.scalar(select(Job.id).where(Job.course_id==course.id,Job.state.in_(['running','queued']),Job.resource_id.in_([q.id,doc.id]),Job.kind.in_(['parse','extract','vision','generate'])))
    if active:raise ValueError('目标仍在处理，请任务结束后重试')
    before=db.scalar(select(func.count()).select_from(ModelCall).where(ModelCall.course_id==course.id))
    old,new=manifest['old_matrix'],manifest['new_matrix']
    pages=deepcopy(doc.pages)
    page=next(p for p in pages if p['page']==q.content['source']['page'])
    data=deepcopy(doc.extraction)
    entry=data['questions'][q.ordinal]
    if entry['stem']!=q.content['stem'] or old not in q.content['stem'] or page['text'].count(old)!=1:raise ValueError('题目或原文片段不唯一，拒绝自动覆盖')
    if not db.scalar(select(Revision.id).where(Revision.document_id==doc.id,Revision.number==doc.revision)):snapshot(db,doc)
    page['text']=page['text'].replace(old,new,1)
    corrected=deepcopy(q.content)
    for target in (entry,corrected):
        target['stem']=target['stem'].replace(old,new)
        target['source']['quote']=target['source']['quote'].replace(old,new)
        target.update(reference_answer='',answer_source=None,answer_sources=[],rubric=[])
        for key in ('answer_matches','linked_reference','answer_bundle','answer_provenance','auto_solution','reference_answer_issue'):target.pop(key,None)
    doc.revision+=1
    note={'kind':'pdf_visual_matrix','page':page['page'],'source_sha256':manifest['source_sha256'],
        'revision':doc.revision,'notice':'此题矩阵已对照原始PDF修正；旧矩阵派生的变式已暂停使用。'}
    data['source_corrections']=[*data.get('source_corrections',[]),note]
    if data.get('verification'):data['verification']={**data['verification'],'revision':doc.revision}
    check_extraction(Extraction.model_validate(data),pages)
    doc.pages=pages;doc.extraction=data
    for sibling in db.scalars(select(Question).where(Question.document_id==doc.id)):
        if sibling.id!=q.id and sibling.content.get('_verification'):
            sibling.content={**sibling.content,'_verification':{**sibling.content['_verification'],'revision':doc.revision}}
    corrected['source_correction']=note
    corrected['_verification']={**corrected.get('_verification',{}),'revision':doc.revision}
    corrected['_source_stale']=False
    if manifest.get('answer_bundle'):
        corrected['answer_bundle']=AnswerBundle.model_validate(manifest['answer_bundle']).model_dump()
        corrected['answer_provenance']={'origin':'pdf_verified_local_calculation','source_revision':doc.revision,'source_sha256':manifest['source_sha256']}
        corrected['auto_solution']={'state':'succeeded','origin':'pdf_verified_local_calculation'}
    q.content=corrected
    from datetime import datetime,timezone
    retired=retire_previous_jobs(db,q,datetime.now(timezone.utc),doc.revision)
    quarantined=0
    for prior in db.scalars(select(Question).where(Question.course_id==course.id,Question.origin=='generated')):
        if prior.content.get('provenance',{}).get('original_question_id')==q.id:
            prior.content={**prior.content,'_source_stale':True,'source_correction':note};prior.confirmed=False;quarantined+=1
    from app.sharing_api import invalidate_revision
    invalidate_revision(db,doc.id,doc.revision)
    course.version+=1
    if apply:
        from app.jobs import enqueue
        enqueue(db,course.id,'index',doc.id,{'revision':doc.revision})
        snapshot(db,doc)
        db.commit()
    else:db.rollback()
    after=db.scalar(select(func.count()).select_from(ModelCall).where(ModelCall.course_id==manifest['course_id']))
    return {'applied':apply,'corrected_questions':1,'quarantined_variants':quarantined,'retired_jobs':retired,'model_calls_added':after-before}


def main():
    """Read private JSON manifest path and optional apply flag; default previews/rolls back, outputs counts without source text or credentials."""
    parser=argparse.ArgumentParser();parser.add_argument('--manifest',required=True);parser.add_argument('--apply',action='store_true');parser.add_argument('--retire-only',action='store_true')
    args=parser.parse_args()
    from pathlib import Path
    manifest=json.loads(Path(args.manifest).read_text(encoding='utf-8'))
    with SessionLocal() as db:print(json.dumps((retire_only if args.retire_only else repair)(db,manifest,args.apply)))


if __name__=='__main__':main()
