"""Bounded original-document recovery for incomplete candidates; never synthesize missing historical facts."""
from difflib import SequenceMatcher
from pydantic import BaseModel,Field
from .schemas import CandidateQuestion,ExamQuestion,Extraction
from .workflows import check_extraction
from .providers import structured


class Proposal(BaseModel):
    """Model proposal tied to an explicit local candidate index."""
    candidate_index: int = Field(ge=0,le=2)
    question: CandidateQuestion


class Repairs(BaseModel):
    """At most three proposed source-based repairs, not invented historical questions."""
    repairs: list[Proposal] = Field(default_factory=list,max_length=3)


def context_pages(pages,issues):
    """Select bounded original pages around issues from pages, retaining page numbers and exact text; return at most 6000 characters."""
    wanted={n for issue in issues for n in (issue['page'],issue['page']-1,issue['page']+1)}
    result=[]
    remaining=6000
    for page in sorted(pages,key=lambda p:(not any(i['page']==p['page'] for i in issues),p['page'])):
        if page['page'] not in wanted or remaining<=0:
            continue
        text=page['text']
        quote=next((i['candidate']['source']['quote'] for i in issues if i['page']==page['page']),'')
        position=text.find(quote) if quote else 0
        start=max(0,position-1600)
        fragment=text[start:start+min(4500,remaining)]
        result.append({**{k:v for k,v in page.items() if k not in ('original_text','routing','quality_features','vision')},'text':fragment})
        remaining-=len(fragment)
    return sorted(result,key=lambda p:p['page'])


def repair(course_id,pages,issues):
    """Recover issues using adjacent original pages for course_id; return accepted index/question pairs after strict source/option/score checks."""
    context=context_pages(pages,issues)
    output=structured(course_id,'extract-repair-v1',
        '仅修复 candidates 中指定索引的残缺历史题，pages 是原文及相邻页。找全被切开的题干、小问和选项。'
        '原文缺失时不要猜测、不要创造新题，省略该候选。必须保留已有题干内容、已有选项和明确分值。'
        'source/answer_source 必须引用原文同页连续短句，原文没有答案不能补造参考答案。',
        {'pages':context,'candidates':issues},Repairs)
    accepted=[]
    seen=set()
    text=''.join(''.join(p['text'].split()) for p in context)
    for proposal in output.repairs:
        index=proposal.candidate_index
        if index>=len(issues) or index in seen:
            continue
        seen.add(index)
        old=issues[index]['candidate']
        try:
            question=ExamQuestion.model_validate(proposal.question.model_dump())
            check_extraction(Extraction(questions=[question]),context)
            before=''.join(old['stem'].split())
            after=''.join(question.stem.split())
            if before[:20] not in after and SequenceMatcher(None,before,after).ratio()<.55:
                continue
            if old.get('score') is not None and question.score!=old['score']:
                continue
            if old.get('score') is None:
                question.score=None
            if any(question.options.get(k)!=v for k,v in old.get('options',{}).items()):
                continue
            if any(''.join(value.split()) not in text for value in question.options.values()):
                continue
            if question.year is not None and str(question.year) not in text:
                question.year=old.get('year')
            support={question.source.page}
            for page in context:
                compact=''.join(page['text'].split())
                if any(''.join(value.split()) in compact for value in question.options.values()):
                    support.add(page['page'])
            accepted.append({'candidate_index':index,'question':question.model_dump(),'support_pages':sorted(support)})
        except ValueError:
            continue
    return accepted
