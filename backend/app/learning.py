"""Owner-only learning aggregates and deterministic adaptive selection from authorized question snapshots."""
from collections import defaultdict
from copy import deepcopy
from datetime import date,timedelta
from hashlib import sha256
import json
from sqlalchemy import select
from fastapi import HTTPException
from .models import Document,Exam,Question,KnowledgePoint,WrongQuestion,StudyPlan,Analysis,CourseLink,uid,now
from .content import leaves,remap
from .shared_analysis import question_key,deduplicate,unique_questions,analyze_sources
from .shared_kb import normalized_sources,record_use
from .campus_policy import readable
from .schemas import Weights


def profile(db,course):
    """Aggregate only graded exams belonging to owned course; return Bayesian evidence, type accuracy, speed proxy and plan completion."""
    stats=defaultdict(lambda: {'success':0.,'weight':0.,'attempts':0})
    types=defaultdict(lambda: {'earned':0.,'maximum':0.,'attempts':0})
    history=[]
    seconds,answered=0.,0
    for exam in db.scalars(select(Exam).where(Exam.course_id==course.id,Exam.state=='graded').order_by(Exam.created_at)):
        grades={g['item_id']:g for g in exam.grading.get('items',[])}
        # Older persisted grading shape is kept compatible without interpreting an ungraded response as evidence.
        if not grades:
            grades={g['item_id']:g for g in exam.grading.get('grades',[])}
        for item in exam.items:
            grade=grades.get(item['id'])
            if not grade or grade['max_score']<=0:
                continue
            content=item['content']
            ratio=max(0,min(1,grade['score']/grade['max_score']))
            weight=.5 if grade['kind']=='AI provisional' else 1.
            names=set(content.get('knowledge',[]))
            for name in names:
                stat=stats[name]
                stat['success']+=ratio*weight/max(1,len(names))
                stat['weight']+=weight/max(1,len(names))
                stat['attempts']+=1
            kind=types[content['type']]
            kind['earned']+=grade['score']
            kind['maximum']+=grade['max_score']
            kind['attempts']+=1
        count=sum(bool(str(v).strip()) for v in exam.responses.values())
        if exam.submitted_at and count:
            seconds+=max(0,(min(exam.submitted_at,exam.deadline)-exam.created_at).total_seconds())
            answered+=count
        history.append({'exam_id':exam.id,'date':exam.created_at.isoformat(),'score':exam.grading.get('score'),
            'maximum':exam.grading.get('maximum',exam.grading.get('max_score'))})
    names={p.name for p in db.scalars(select(KnowledgePoint).where(KnowledgePoint.course_id==course.id))}|set(stats)
    wrong=defaultdict(int)
    for row in db.scalars(select(WrongQuestion).where(WrongQuestion.course_id==course.id,WrongQuestion.mastered.is_(False))):
        from .mistake_collection import included
        if not included(row):continue
        question=db.get(Question,row.question_id)
        if question:
            for name in {k for leaf in leaves(question.content) for k in leaf.get('knowledge',[])}:
                wrong[name]+=1
                names.add(name)
    points=[]
    for name in sorted(names):
        stat=stats[name]
        points.append({'name':name,**stat,'mastery':(1+stat['success'])/(2+stat['weight']) if stat['weight'] else None,
            'uncertainty':2/(2+stat['weight']),'limited':stat['weight']<3,'open_wrong':wrong[name]})
    plan=db.scalar(select(StudyPlan).where(StudyPlan.course_id==course.id).order_by(StudyPlan.created_at.desc()))
    return {'knowledge':points,'types':{k:{**v,'accuracy':v['earned']/v['maximum']} for k,v in types.items()},
        'history':history,'seconds_per_answer_proxy':seconds/answered if answered else None,
        'speed_notice':'整场考试用时/已答题数，包含停留时间，不代表逐题实测速度；旧记录无交卷时间时不估计。',
        'plan':{'total':len(plan.items) if plan else 0,'done':sum(i['state']=='done' for i in plan.items) if plan else 0},
        'method':'Beta(1,1) 平滑；多知识点等分证据；AI 辅助评分证据权重 0.5；未练习掌握度为空。'}


def adaptive(db,course,user,shared_ids=(),count=5):
    """Rank confirmed own/authorized shared questions by priorities and private profile; return bank with auditable component scores."""
    personal=profile(db,course)
    stats={p['name']:p for p in personal['knowledge']}
    priorities={}
    analysis=db.scalar(select(Analysis).where(Analysis.course_id==course.id,Analysis.input_version==course.version).order_by(Analysis.created_at.desc()))
    if analysis:
        priorities={r['name']:(r['score'] or 0)/100 for r in analysis.payload['rows'] if not r['excluded']}
    linked=set(db.scalars(select(CourseLink.shared_course_id).where(CourseLink.course_id==course.id)))
    if not set(shared_ids)<=linked:
        raise HTTPException(422,'仅可使用当前私人课程明确关联且已加入的共享课程')
    shared=normalized_sources(db,user,shared_ids) if shared_ids else []
    if shared:
        from .knowledge_api import duplicate_links
        links=duplicate_links(db,shared_ids)
        result=analyze_sources(shared,{'exam_date':course.exam_date,'teacher':course.teacher,'syllabus_version':course.syllabus_version},Weights(),links)
        for row in result['rows']:
            if not row['excluded']:
                priorities[row['name']]=max(priorities.get(row['name'],0),(row['score'] or 0)/100)
        bank=[{'content':q['content'],'question_id':None,'sources':q['sources']} for q in unique_questions(deduplicate(shared,links))
            if q['confirmed'] and q['provenance_kind']!='ai_inference' and not q['mapping_conflict']]
    else:
        bank=[]
    for question in db.scalars(select(Question).where(Question.course_id==course.id,Question.confirmed.is_(True))):
        # An imported shared item is selected through live authorization again, never by its stale saved copy.
        if question.origin=='shared':
            continue
        for leaf in leaves(question.content):
            content=deepcopy(leaf)
            linked=question.content.get('linked_reference')
            if linked and not question.content.get('children'):
                document=db.get(Document,linked['document_id'])
                if not document or document.course_id!=course.id or not document.confirmed or document.state=='deleted' or document.revision!=linked['revision']:
                    continue
                content.update(reference_answer=linked['answer'],rubric=linked['rubric'],linked_reference=linked)
            bundle=question.content.get('answer_bundle')
            if bundle and not content.get('reference_answer'):
                content.update(reference_answer=bundle['full'],rubric=bundle['rubric'])
            bank.append({'content':content,'question_id':question.id,'sources':[]})
    days=(date.fromisoformat(course.exam_date)-now().date()).days if course.exam_date else None
    urgency=1/(1+max(0,days)/14) if days is not None else 0.
    ranked={}
    for item in bank:
        q=item['content']
        if q.get('score') is None or q['score']<=0 or not q.get('reference_answer') or (q['type'] not in ('choice','fill','true_false') and not q.get('rubric')):
            continue
        names=q.get('knowledge',[])
        if not names:
            continue
        mastery=sum((stats.get(n,{}).get('mastery') if stats.get(n,{}).get('mastery') is not None else .5) for n in names)/len(names)
        importance=max(priorities.get(n,.5) for n in names)
        wrong=min(1,sum(stats.get(n,{}).get('open_wrong',0) for n in names)/3)
        uncertainty=sum(stats.get(n,{}).get('uncertainty',1) for n in names)/len(names)
        difficulty={'easy':.25,'medium':.5,'hard':.8}.get(q.get('difficulty','medium'),.5)
        fit=1-abs(difficulty-mastery)
        components={'priority_gap':.4*importance*(1-mastery),'wrong':.2*wrong,'urgency':.15*urgency*importance,
            'difficulty_fit':.15*fit,'uncertainty':.1*uncertainty}
        item.update(id=question_key(q),score=sum(components.values()),components=components,mastery=mastery,importance=importance)
        existing=ranked.get(item['id'])
        if not existing or (item['question_id'] and not existing['question_id']):
            ranked[item['id']]=item
    return {'items':sorted(ranked.values(),key=lambda i:(-i['score'],i['id']))[:count],
        'days_to_exam':days,'formula':'0.40×考点权重×(1−掌握度)+0.20×错题强度+0.15×临考紧迫度×考点权重+0.15×难度匹配+0.10×不确定性',
        'warning':'未分析考点使用 0.5 中性权重；无练习记录使用 0.5 先验，排序不是考试预测。'}


def start_adaptive(db,course,user,command):
    """Freeze selected authorized items into user's private timed exam; credit explicit shared uses and retain versioned attribution."""
    result=adaptive(db,course,user,command.shared_course_ids,command.count)
    items=[]
    for selected in result['items']:
        content=deepcopy(selected['content'])
        question_id=selected['question_id']
        if not question_id:
            refs=[{'grant_id':r['grant_id'],'revision':r['revision']} for r in selected['sources']]
            for ref in refs:
                grant,doc,shared=readable(db,user,ref['grant_id'])
                if doc.revision!=ref['revision']:
                    raise HTTPException(409,'共享资料已更新，请重新选择')
                record_use(db,user,grant)
            content['_shared_grants']=refs
            content['_shared_key']=sha256(json.dumps(content,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
            question=db.scalar(select(Question).where(Question.course_id==course.id,Question.origin=='shared',
                Question.content['_shared_key'].as_string()==content['_shared_key']))
            if not question:
                question=Question(course_id=course.id,ordinal=0,origin='shared',confirmed=True,content=content)
                db.add(question)
                db.flush()
                remap(db,question)
            question_id=question.id
        items.append({'id':uid(),'question_id':question_id,'content':content})
    if not items:
        raise HTTPException(409,'暂无已确认且答案完整的可用题目，请先核对资料')
    exam=Exam(course_id=course.id,title=course.name+' · 自适应练习',mode='adaptive',deadline=now()+timedelta(minutes=command.minutes),items=items,
        selection_meta={k:v for k,v in result.items() if k!='items'}|{'rankings':[{k:v for k,v in i.items() if k!='content'} for i in result['items']]})
    db.add(exam)
    db.flush()
    return exam
