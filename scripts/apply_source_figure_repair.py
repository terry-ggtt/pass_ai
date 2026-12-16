"""Apply one explicitly reviewed, version-fenced source repair manifest; preserve IDs, history and a rollback snapshot."""
import json
import sys
from hashlib import sha256
from pathlib import Path
from sqlalchemy import select
from app.db import SessionLocal
from app.models import Course,Document,Question,Revision,Job,now
from app.assets import file_path
from app.content import snapshot,publish
from app.schemas import Extraction
from app.figures import bind_source_figures,all_figures
from app.workflows import check_extraction
from app.sharing_api import invalidate_revision
from app.jobs import enqueue,wake


def apply(path):
    """Validate manifest at path against current source bytes/revision; atomically publish checked questions, supersede stale derivatives and enqueue only local indexing. Return audit summary."""
    manifest=json.loads(Path(path).read_text(encoding='utf-8'))
    with SessionLocal() as db:
        existing=db.get(Document,manifest['document_id'])
        if not existing:raise ValueError('目标资料不存在')
        course=db.scalar(select(Course).where(Course.id==existing.course_id).with_for_update())
        doc=db.scalar(select(Document).where(Document.id==existing.id).with_for_update().execution_options(populate_existing=True))
        if course.deleted or doc.state=='deleted' or doc.revision!=manifest['expected_revision']:raise ValueError('资料已变更，停止修复')
        if doc.sha256!=manifest['expected_sha256'] or sha256(file_path(db,doc).read_bytes()).hexdigest()!=doc.sha256:raise ValueError('原件摘要与已核对文件不同')
        if db.scalar(select(Job.id).where(Job.course_id==course.id,Job.resource_id==doc.id,Job.state.in_(['running','queued']))):raise ValueError('资料仍有活动任务，请稍后重试')
        old_ids=set(db.scalars(select(Question.id).where(Question.document_id==doc.id)))
        if not db.scalar(select(Revision.id).where(Revision.document_id==doc.id,Revision.number==doc.revision)):snapshot(db,doc)
        doc.revision+=1;invalidate_revision(db,doc.id,doc.revision)
        doc.pages=manifest['pages'];output=manifest['extraction']
        for q in output['questions']:bind_source_figures(q,doc)
        parsed=Extraction.model_validate(output);check_extraction(parsed,doc.pages)
        figures=[f for q in parsed.questions for f in all_figures(q.model_dump())]
        if len(figures)!=manifest['expected_figures']:raise ValueError('配图数量与核对清单不符')
        output=parsed.model_dump();output['verification']={'mode':'automatic','human_confirmed':False,'revision':doc.revision,
            'checked_at':now().isoformat(),'method':'source_visual_repair','checks':['native_column_reading_order','printed_question_identity','exact_source_quotes','original_figure_crops','printed_score_conflict_retained']}
        output['repairs']=[{'kind':'source_figure_repair','original_revision':manifest['expected_revision'],'figures':len(figures),
            'reason':'恢复真实电路图，去除错误的电路文字描述；正文分值与卷首分值冲突保留待核对'}]
        doc.extraction=output;doc.confirmed=True;doc.complete=False;doc.total_score=None;doc.year=parsed.year or doc.year;doc.state='indexing'
        publish(db,doc,output,True)
        for variant in db.scalars(select(Question).where(Question.course_id==course.id,Question.origin=='generated')):
            provenance=variant.content.get('provenance') or {}
            if provenance.get('original_question_id') in old_ids or provenance.get('source_document_id')==doc.id:
                variant.confirmed=False;variant.content={**variant.content,'_source_stale':True}
        snapshot(db,doc);course.version+=1
        repair=enqueue(db,course.id,'extract',doc.id,{'revision':doc.revision,'source_figure_repair':True})
        repair.state='succeeded';repair.stage='source_verified';repair.result={'document_id':doc.id,'questions':len(parsed.questions),'unresolved':0,'figures':len(figures),'source_figure_repair':True}
        index=enqueue(db,course.id,'index',doc.id,{'revision':doc.revision})
        db.commit()
        result={'document_id':doc.id,'revision':doc.revision,'roots':len(parsed.questions),'figures':len(figures),'index_job':index.id,'repair_job':repair.id,'printed_score_sum':manifest['printed_score_sum'],'complete':False}
    wake()
    return result


if __name__=='__main__':print(json.dumps(apply(sys.argv[1]),ensure_ascii=False))
