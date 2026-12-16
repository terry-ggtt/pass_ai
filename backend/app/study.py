"""Exam selection, grading snapshots and daily study plans."""
from datetime import timedelta, date
from fastapi import HTTPException
from sqlalchemy import select
from .models import Question, QuestionKnowledge, KnowledgePoint, Exam, Analysis, WrongQuestion, StudyPlan, Document, uid, now
from .content import leaves


def create_exam(db, course, command):
    """Create and return a timed exam from confirmed scoped questions using command's selection strategy."""
    questions=list(db.scalars(select(Question).where(Question.course_id==course.id,Question.confirmed.is_(True)).order_by(Question.created_at,Question.id)))
    selected_names=set()
    rankings={}
    if command.mode=='historical':
        if not command.document_id:
            raise HTTPException(422,'请选择历史试卷')
        questions=[q for q in questions if q.document_id==command.document_id and q.origin=='historical']
    elif command.mode=='knowledge':
        if not command.knowledge_ids:
            raise HTTPException(422,'请选择知识点')
        selected=list(db.scalars(select(KnowledgePoint).where(KnowledgePoint.course_id==course.id,KnowledgePoint.id.in_(command.knowledge_ids))))
        if len(selected)!=len(set(command.knowledge_ids)):
            raise HTTPException(404,'知识点不存在')
        selected_names={name for point in selected for name in [point.name,*point.aliases]}
        allowed=set(db.scalars(select(QuestionKnowledge.question_id).where(QuestionKnowledge.knowledge_id.in_(command.knowledge_ids))))
        questions=[q for q in questions if q.id in allowed]
    else:
        analysis=db.scalar(select(Analysis).where(Analysis.course_id==course.id).order_by(Analysis.created_at.desc()))
        if not analysis or analysis.input_version!=course.version:
            raise HTTPException(409,'请先生成当前版本的考点分析')
        rankings={r['name']:r['score'] or 0 for r in analysis.payload['rows'] if not r['excluded']}
        questions.sort(key=lambda q:max([rankings.get(k,0) for leaf in leaves(q.content) for k in leaf['knowledge']] or [0]),reverse=True)
    items=[]
    for question in questions:
        if question.origin=='shared':
            from .shared_kb import shared_evidence
            try:
                shared_evidence(db,course.owner_id,question.content.get('_shared_grants',[]))
            except HTTPException:
                continue
        entries=leaves(question.content)
        from .study_automation import linked_for_leaf,leaf_entries,answer_value
        paths={tuple(path):leaf for path,leaf in leaf_entries(question.content)}
        for content in entries:
            if command.mode=='knowledge' and not selected_names.intersection(content['knowledge']):
                continue
            bundle=question.content.get('answer_bundle')
            linked=linked_for_leaf(db,course.id,question.content,content)
            manual=question.content.get('linked_reference')
            if manual and not manual.get('automatic') and not question.content.get('children') and not linked:
                raise HTTPException(409,'关联参考答案已更新，请重新核对绑定')
            if linked:
                source=db.get(Document,linked['document_id'])
                from .study_automation import automatic_source
                if not source or source.course_id!=course.id or not (source.confirmed or automatic_source(source)) or source.revision!=linked['revision']:
                    raise HTTPException(409,'关联参考答案已更新，请重新核对绑定')
                content={**content,'reference_answer':linked['answer'],'rubric':linked['rubric'],'linked_reference':linked}
            if bundle and not content['reference_answer']:
                if question.content.get('children'):
                    part=next((part for part in bundle.get('parts',[]) if tuple(part['path']) in paths and paths[tuple(part['path'])]['stem']==content['stem']),None)
                    if part:
                        content={**content,'reference_answer':part['answer'],'rubric':part['rubric']}
                else:
                    content={**content,'reference_answer':bundle.get('answer') or bundle['full'],'rubric':bundle['rubric']}
            if content['type']=='choice':
                direct=answer_value({'text':content['reference_answer']},content)
                if not direct:
                    continue
                content={**content,'reference_answer':direct}
            if content['score'] is None or not content['reference_answer'] or (content['type'] not in ('choice','fill','true_false') and not content['rubric']):
                continue
            items.append({'id':uid(),'question_id':question.id,'content':content})
    if command.mode=='weighted':
        items.sort(key=lambda item:max([rankings.get(k,0) for k in item['content']['knowledge']] or [0]),reverse=True)
    items=items[:command.count]
    if not items:
        raise HTTPException(409,'暂无已确认、具备分值、答案及评分点的可用题目')
    exam=Exam(course_id=course.id,title=course.name+' · 模拟考试',mode=command.mode,deadline=now()+timedelta(minutes=command.minutes),items=items)
    db.add(exam)
    db.flush()
    return exam


def exam_view(exam: Exam) -> dict:
    """Return exam-safe DTO, excluding answers, rubric and references until the exam is submitted."""
    items=exam.items
    if exam.state in ('in_progress','prepared'):
        items=[{**item,'content':safe_question(item['content'])} for item in items]
    selection_notice=exam.selection_meta.get('notice','') if exam.selection_meta.get('strategy')=='sprint-type-deficit-v1' else ''
    if selection_notice:
        selection_notice+=f' 本场 {len(items)} 道去重题，目标 {exam.selection_meta.get("requested_count",len(items))} 道。'
    return {'id':exam.id,'title':exam.title,'mode':exam.mode,'state':exam.state,'deadline':exam.deadline,'selection_notice':selection_notice,
            'server_time':now(),'items':items,'responses':exam.responses,'save_version':exam.save_version,'grading':exam.grading,
            'template_structure':exam.selection_meta.get('structure'),'validation_notice':exam.selection_meta.get('validation',''),'sprint_report_id':exam.selection_meta.get('sprint_report_id'),'sprint_focus':exam.selection_meta.get('focus')}


def build_plan(db, course, minutes: int) -> StudyPlan:
    """Persist a dated plan from current priorities/wrong questions, preserving completed tasks on rebuild."""
    if not course.exam_date:
        raise HTTPException(409,'请先设置考试日期')
    end=date.fromisoformat(course.exam_date)
    today=now().astimezone(__import__('zoneinfo').ZoneInfo('Asia/Shanghai')).date()
    if end<today:
        raise HTTPException(409,'考试日期已过，请更新课程考试日期')
    days=min((end-today).days+1,60)
    analysis=db.scalar(select(Analysis).where(Analysis.course_id==course.id).order_by(Analysis.created_at.desc()))
    if not analysis or analysis.input_version!=course.version:
        raise HTTPException(409,'请先更新考点分析')
    wrong_ids=set(db.scalars(select(WrongQuestion.question_id).where(WrongQuestion.course_id==course.id,WrongQuestion.mastered.is_(False))))
    weak=set()
    for question in db.scalars(select(Question).where(Question.id.in_(wrong_ids))):
        weak.update(k for leaf in leaves(question.content) for k in leaf['knowledge'])
    rows=[r for r in analysis.payload['rows'] if not r['excluded']]
    rows.sort(key=lambda r:((r['name'] in weak),r['score'] or 0),reverse=True)
    previous=db.scalar(select(StudyPlan).where(StudyPlan.course_id==course.id).order_by(StudyPlan.created_at.desc()))
    completed=[x for x in previous.items if x['state']=='done'] if previous else []
    done_names={x['name'] for x in completed}
    pending=[r for r in rows if r['name'] not in done_names]
    items=completed.copy()
    for index,row in enumerate(pending):
        offset=index//max(1,minutes//25)
        day=today+timedelta(days=offset)
        items.append({'id':uid(),'knowledge_id':row['knowledge_id'],'name':row['name'],'date':day.isoformat() if offset<days else '',
                      'minutes':min(25,minutes),'state':'todo','reason':('错题优先' if row['name'] in weak else '按考点优先级')+('；考试前时间不足，待安排' if offset>=days else ''),
                      'task':'复习资料并完成一题；核对评分点'})
    # If work cannot fit, show overflow explicitly rather than claiming a feasible schedule.
    plan=StudyPlan(course_id=course.id,basis_version=course.version,items=items)
    db.add(plan)
    db.flush()
    return plan


def safe_question(content):
    """Return recursive visible question fields from frozen content, hiding all answers, rubric, provenance and validation internals before submission."""
    return {**{k:content.get(k) for k in ('stem','type','options','score','difficulty','number')},'materials':content.get('materials',[]),'figures':content.get('figures',[]),'children':[safe_question(child) for child in content.get('children',[])]}
