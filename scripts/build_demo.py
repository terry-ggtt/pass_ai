"""Build reproducible self-authored example snapshots from actual project teaching files, without calling any model."""
import json
from pathlib import Path
from app.parsing import parse
from app.schemas import Extraction
from app.workflows import check_extraction


def build():
    """Parse bundled PDFs/PPTX/DOCX, validate curated exact references and write the example manifest; never label these real past examinations."""
    documents=[]
    for year in (2023,2024,2025):
        filename=f'calculus-{year}.pdf'
        pages,_=parse(Path('samples/calculus')/filename)
        questions=[{'year':year,'type':'choice','stem':'函数 f(x)=x^2 的导数是？','score':5,'knowledge':['导数的计算'],
            'source':{'page':1,'quote':'导数'},'options':{'A':'x','B':'2x','C':'x^3','D':'2'},'reference_answer':'B',
            'answer_source':{'page':1,'quote':'参考答案：B'},'difficulty':'easy'},
            {'year':year,'type':'short','stem':'说明导数的定义、几何意义并给出例子。','score':15,'knowledge':['导数的定义与几何意义'],
            'source':{'page':1,'quote':'几何意义'},'reference_answer':'导数是函数增量与自变量增量之比的极限；几何意义是切线斜率。例如 f(x)=x^2 在 x=1 处的导数为 2。',
            'answer_source':{'page':1,'quote':'切线斜率'},'rubric':[{'point':'极限定义','score':5,'evidence':'函数增量与自变量增量之比的极限'},
                {'point':'切线斜率','score':5,'evidence':'切线斜率'},{'point':'具体函数例子','score':5,'evidence':'导数为 2'}]}]
        extraction=Extraction(year=year,total_score=20,questions=questions)
        check_extraction(extraction,pages)
        documents.append({'filename':filename,'kind':'paper','year':year,'total_score':20,'pages':pages,'extraction':extraction.model_dump()})
    for filename,kind in [('derivatives.pptx','slides'),('teacher-focus.docx','teacher_focus')]:
        pages,_=parse(Path('samples/calculus')/filename)
        extraction=Extraction(signals=[{'knowledge':name,'level':'explicit' if kind=='teacher_focus' else 'key',
            'source':{'page':1,'quote':name}} for name in ('导数的定义与几何意义','导数的计算')])
        check_extraction(extraction,pages)
        documents.append({'filename':filename,'kind':kind,'year':None,'total_score':None,'pages':pages,'extraction':extraction.model_dump()})
    result={'notice':'项目自编示例，年份用于演示统计，非真实历年试卷。预置校对不代表独立教师专家认证。','documents':documents}
    Path('backend/app/data/demo-course.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print('Built five actual-file demo snapshots with verified source quotes')


if __name__=='__main__':
    build()
