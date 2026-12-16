"""Run repeatable parser/rule baseline against separately maintained provisional calculus references."""
import argparse
import json
import re
from pathlib import Path
from hashlib import sha256
from app.parsing import parse
from app.evaluation import metrics,backtest


def predict(paths):
    """Extract numbered fixture questions from actual PDFs in paths without access to gold labels; return predictions/pages/source snapshots."""
    questions,pages,sources=[],{},[]
    for path in paths:
        parsed,warnings=parse(path)
        text='\n'.join(p['text'] for p in parsed)
        year=int(re.search(r'20\d{2}',path.stem)[0])
        doc=path.name
        pages[doc]={p['page']:p['text'] for p in parsed}
        extracted=[]
        # Separate groups keep the rule baseline independent of reference JSON.
        for match in re.finditer(r'(\d+)\.\s*[（(](选择题|简答题)[，,]\s*(\d+)\s*分[）)]([^\n]+)(.*?)(?=\n\d+\.|\Z)',text,re.S):
            number,kind,score,stem,tail=match.groups()
            knowledge=re.search(r'知识点[：:]([^。\n]+)',tail)
            answer=re.search(r'参考答案[：:]([^。\n]+)',tail)
            names=[knowledge[1].strip()] if knowledge else []
            questions.append({'id':f'{year}-{number}','stem':stem.strip(),'knowledge':names,'answer':answer[1].strip() if answer else ''})
            extracted.append({'type':'choice' if kind=='选择题' else 'short','stem':stem.strip(),'score':int(score),'knowledge':names,
                'source':{'page':1,'quote':stem.strip()},'options':{},'children':[]})
        sources.append({'grant_id':doc,'shared_course_id':'calculus-fixture','revision':1,'filename':doc,'sha256':sha256(path.read_bytes()).hexdigest(),
            'kind':'paper','year':year,'teacher':'自编','semester':str(year),'syllabus_version':'v1','trust':1.,'complete':True,'total_score':20,
            'confirmed':True,'provenance_kind':'teacher','pages':parsed,'extraction':{'questions':extracted,'signals':[]}})
    citations=[{'question_id':q['id'],'document_id':f'calculus-{q["id"][:4]}.pdf','page':1,'quote':q['stem']} for q in questions]
    power=3
    variant={'id':'power-cube-choice','stem':f'函数 f(x)=x^{power} 的导数是？','answer':f'{power}x^{power-1}',
        'knowledge':['导数的计算'],'source':'derivatives.pptx','page':1}
    return {'questions':questions,'citations':citations,'variants':[variant]},pages,sources


def main():
    """Read CLI reference/prediction paths, run actual parser baseline or supplied frozen predictions, and write reproducible JSON report."""
    parser=argparse.ArgumentParser()
    parser.add_argument('--reference',default='samples/evaluation/calculus-reference.json')
    parser.add_argument('--predictions',help='Optional actual pipeline output JSON; never synthesized from reference labels')
    parser.add_argument('--output',default='docs/v0.3-evaluation-report.json')
    args=parser.parse_args()
    reference=json.loads(Path(args.reference).read_text(encoding='utf-8'))
    baseline,pages,sources=predict([Path(f'samples/calculus/calculus-{y}.pdf') for y in (2023,2024,2025)])
    predictions=json.loads(Path(args.predictions).read_text(encoding='utf-8')) if args.predictions else baseline
    replay=backtest(sources,2024,2025,reference['relevance'],k=2)
    predictions['ranking']=predictions.get('ranking',replay['ranking'])
    report={'dataset':reference['dataset'],'curation_status':reference['curation_status'],
        'mode':'supplied_predictions' if args.predictions else 'actual_pdf_parser_and_rule_baseline',
        'reference_sha256':sha256(Path(args.reference).read_bytes()).hexdigest(),
        'metrics':metrics(reference,predictions,pages,k=2),'backtest':replay,'unstable':True,
        'limitations':['自编小样本，仅两个训练年份；不能代表真实高校考试质量。','参考标注由项目维护，尚无独立教师人工签署。',
            '默认基线不是 LLM 质量评测；变式题未提供独立标签时有效率为空。']}
    Path(args.output).parent.mkdir(parents=True,exist_ok=True)
    Path(args.output).write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(report,ensure_ascii=False,indent=2))


if __name__=='__main__':
    main()
