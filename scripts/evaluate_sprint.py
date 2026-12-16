"""Repeatable self-authored chronological sprint smoke evaluation; not an expert or real-exam benchmark."""
from pathlib import Path
import json
from app.sprint import SprintInput,backtest


def main():
    """Load only project demo sources, replay 2023–2024 against 2025, and write a non-private labelled JSON artifact."""
    data=json.loads(Path('backend/app/data/demo-course.json').read_text(encoding='utf-8'))
    docs=[]
    bank=[]
    names=set()
    for i,source in enumerate(data['documents']):
        doc={**source,'id':str(i),'sha256':source['filename'],'confirmed':True,'complete':True,'revision':1,
            'teacher':'示例教师','syllabus_version':'示例版本','trust':1,'state':'ready'}
        docs.append(doc)
        for j,q in enumerate(source['extraction'].get('questions',[])):
            names.update(q['knowledge'])
            bank.append({'id':f'{i}-{j}','document_id':str(i),'origin':'historical','confirmed':True,'content':q})
    result=backtest(docs,[{'id':str(i),'name':n,'aliases':[]} for i,n in enumerate(sorted(names))],bank,
        {'teacher':'示例教师','syllabus_version':'示例版本'},SprintInput(),2024,2025,10)
    result['dataset_notice']=data['notice']+' 仅功能回放，不代表真实命题预测效果。'
    destination=Path('docs/sprint-evaluation-report.json')
    destination.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(f'Self-authored chronological replay written: {destination}; unstable={result["unstable"]}')


if __name__=='__main__':
    main()
