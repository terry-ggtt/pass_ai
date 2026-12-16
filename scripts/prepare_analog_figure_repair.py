"""Build a source-faithful, reviewable repair manifest from the specified local diagnostic PDF; no model calls or database writes."""
import json
import re
from pathlib import Path
from copy import deepcopy
import pymupdf
from app.schemas import ExamQuestion,Extraction,QuestionFigure
from app.workflows import check_extraction
from app.figures import page_regions,source_crop
from app.paper_structure import page_layout
from app.parsing import clean


def prepare(root):
    """Read root/original.pdf and its diagnostic backup; write verified native pages, crop previews and a repair manifest under root. Raise on unexpected structure."""
    diagnostic=json.loads((root/'diagnostic-before.json').read_text(encoding='utf-8'))
    originals={}
    for call in diagnostic['calls']:
        if call['purpose']!='extract-v7':continue
        for choice in call['output'].get('choices',[]):
            try:output=json.loads(choice.get('message',{}).get('content',''))
            except ValueError:continue
            for q in output.get('questions',[]):originals.setdefault(q.get('number'),q)
    labels=['一','二','三','四','五','六','七','八','九','十']
    if set(originals)!=set(labels):raise ValueError('历史候选不完整，不能按此清单修复')
    pages=[]
    with pymupdf.open(root/'original.pdf') as pdf:
        for index,page in enumerate(pdf):
            layout=page_layout(page)
            text=clean(layout['header']+'\n'+'\n'.join(page.get_text(clip=pymupdf.Rect(region),sort=True) for region in layout['regions']))
            pages.append({'page':index+1,'text':text,'layout':layout,'method':'pdf_text','figure_regions':page_regions(page)})
    if [len(p['figure_regions']) for p in pages]!=[4,4,2]:raise ValueError('原图区域数量不符合已核对原件')
    regions={label:(page,index) for label,page,index in [('一.6',1,0),('二',1,1),('三',1,2),('四',1,3),('五',2,0),('六',2,1),('七',2,2),('八',2,3),('九',3,0),('十',3,1)]}
    def figure(label):
        """Return a real source figure for printed label; save a local crop for visual review, with no inferred circuit semantics."""
        number,index=regions[label];bbox=pages[number-1]['figure_regions'][index]
        (root/f'crop-{labels.index(label)+1 if label in labels else "choice6"}.jpg').write_bytes(source_crop(root/'original.pdf',number,bbox))
        return QuestionFigure(page=number,bbox=bbox,caption=f'原卷第{label}题配图').model_dump()
    questions=[]
    for label in labels:
        number=1 if label in labels[:4] else 2 if label in labels[4:8] else 3
        text=pages[number-1]['text'];start=re.search(re.escape(label)+r'、',text).start()
        next_heading=re.search(r'[一二三四五六七八九十]+、',text[start+len(label)+1:])
        end=start+len(label)+1+next_heading.start() if next_heading else len(text)
        block=text[start:end].strip();q=deepcopy(originals[label])
        q.update(number=label,paper_label='B卷',source={'page':number,'quote':block[:45]},sources=[],materials=[],figures=[],reference_answer='',answer_source=None,answer_sources=[],rubric=[])
        if label=='一':
            heading=block.splitlines()[0];q['stem']=heading.split('、',1)[1];q['source']['quote']=heading
            printed=list(re.finditer(r'(?m)^\s*(\d{1,2})[.．]',block))
            if len(printed)!=10:raise ValueError('选择题编号不完整')
            children=[]
            for i,match in enumerate(printed):
                fragment=block[match.end():printed[i+1].start() if i+1<len(printed) else len(block)].strip()
                options=list(re.finditer(r'([ABCD])[.．、]',fragment))
                if len(options)!=4:raise ValueError('选择题选项不完整')
                child=deepcopy(q['children'][i]);stem=fragment[:options[0].start()].strip()
                child.update(number=f'一.{i+1}',paper_label='B卷',stem=stem,score=2,
                    options={m[1]:fragment[m.end():options[j+1].start() if j+1<len(options) else len(fragment)].strip() for j,m in enumerate(options)},
                    source={'page':number,'quote':fragment[:min(40,len(stem))]},sources=[],materials=[],figures=[figure('一.6')] if i==5 else [],
                    reference_answer='',answer_source=None,answer_sources=[],rubric=[])
                children.append(child)
            q['children']=children
        else:
            # Printed text, rather than the old visual paraphrase, is the authoritative stem.
            q['stem']=block.split('、',1)[1].strip();q['figures']=[figure(label)]
            if label=='三':q['knowledge']=['同相比例运算电路','电压增益']
            parts=list(re.finditer(r'[（(](\d)[）)]',block))
            if q.get('children'):
                if len(parts)!=len(q['children']):raise ValueError(f'{label}题小问数量与原件不一致')
                for i,child in enumerate(q['children']):
                    fragment=block[parts[i].start():parts[i+1].start() if i+1<len(parts) else len(block)].strip()
                    child.update(number=f'{label}.{i+1}',paper_label='B卷',stem=fragment,score=None,
                        source={'page':number,'quote':fragment[:45]},sources=[],materials=[],figures=[],reference_answer='',answer_source=None,answer_sources=[],rubric=[])
        questions.append(ExamQuestion.model_validate(q).model_dump())
    warnings=[
        '已对照PDF原件恢复10道大题及10张真实电路图；电路连接以原图为准，旧图像描述不再作为条件。',
        '原卷第2道选择题A/B均为“电压控制电流”；第6道选择题A/B/C/D均为“NPN型晶体管”。原件选项确有重复，不能擅改为PNP或认定唯一正确选项。',
        '卷首标准分表为20、27、20、33（合计100）；正文一至十大题分值为20、6、8、10、10、14、10、6、8、18（合计110）。保留正文原分值，卷面总分待核对，不能按100分回测。',
        '原卷未给参考答案，未生成或冒充原答案；计算题小问未单独标分，保持未知。',
        '原卷第十题文字为“桥式整滤波”，实际图中未显示滤波电容；保留原文和原图，未擅补滤波元件。']
    output=Extraction(year=2024,total_score=None,questions=questions,warnings=warnings,extractor_version='source-figure-repair-v1').model_dump()
    check_extraction(Extraction.model_validate(output),pages)
    manifest={'document_id':diagnostic['document']['id'],'expected_revision':diagnostic['document']['revision'],
        'expected_sha256':diagnostic['document']['sha256'],'pages':pages,'extraction':output,'expected_figures':10,'printed_score_sum':110}
    (root/'repair-manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'roots':len(questions),'choice_children':len(questions[0]['children']),'crops':10,'score_sum':sum(q['score'] for q in questions)},ensure_ascii=False))


if __name__=='__main__':prepare(Path('data/analog-figures-repair-20261108'))
