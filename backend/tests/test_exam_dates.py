"""Independent exam dating protects chronological replay without paid extraction."""
import pymupdf
from app.exam_dates import assess,enrich
from test_api import clients,drain


def test_filename_period_and_cohort_are_distinct():
    """File academic ranges support replay, but enrolment years and mathematical years cannot fabricate exam dates."""
    result=assess('线代2021-2022试卷A.pdf',[])
    assert result['year']==2022 and result['basis']['kind']=='academic_period_end'
    assert result['basis']['source']=='filename'
    assert assess('2019级线代统考试卷.pdf',[],2019)['year'] is None
    assert assess('线代.pdf',[{'page':1,'text':'计算 2019-2020 的值'}])['year'] is None
    assert assess('线代2024试卷.pdf',[])['year']==2024
    assert assess('未命名.pdf',[{'page':1,'text':'考试年份：2024'}])['year']==2024
    assert assess('2019级线代.pdf',[],2020,explicit=True)['year']==2020


def test_full_page_edge_conflict_and_actual_date():
    """Late/edge metadata is scanned and actual dates resolve compatible school years; conflicting evidence never silently selects a cutoff."""
    page={'page':1,'text':'题目'*1000+'2021—2022学年 第二学期期末试卷'}
    assert assess('试卷.pdf',[page])['year']==2022
    edge={'page':1,'text':'试题','layout':{'date_regions':[{'source':'edge_ocr_left','text':'2021-2022学年 2021年12月'}]}}
    result=assess('2021-2022试卷.pdf',[edge])
    assert result['year']==2021 and result['basis']['source']=='edge_ocr_left'
    assert assess('2024试卷.pdf',[page])['status']=='conflict'
    assert assess('试卷.pdf',[page,{'page':2,'text':'2022-2023学年试卷'}])['year'] is None
    manual=assess('2024试卷.pdf',[page],2022,explicit=True)
    assert manual['year']==2022 and manual['basis']['kind']=='manual_year' and len(manual['candidates'])>=2


def test_edge_ocr_is_bounded_cached_and_not_source_text(tmp_path,monkeypatch):
    """Only bounded edge crops are OCRed; metadata caches repeated supplementation and leaves question source text untouched."""
    path=tmp_path/'stored.pdf'
    with pymupdf.open() as pdf:
        pdf.new_page(width=600,height=800)
        pdf.save(path)
    calls=[]
    def recognize(data):
        """Record local crop bytes and return a synthetic printed date without network access."""
        calls.append(data)
        return '2022—2023学年第二学期期末试卷'
    monkeypatch.setattr('app.parsing.ocr_text',recognize)
    original=[{'page':1,'text':'原题','method':'ocr'}]
    pages=enrich(path,'试卷.pdf',original)
    assert len(calls)==4 and pages[0]['text']=='原题' and 'layout' not in original[0]
    assert assess('试卷.pdf',pages)['year']==2023
    assert enrich(path,'试卷.pdf',pages)==pages and len(calls)==4
    assert enrich(path,'2023试卷.pdf',original)[0]['text']=='原题' and len(calls)==4


def test_text_layer_rotated_margin_needs_no_ocr(tmp_path,monkeypatch):
    """A vertical text-layer date outside normal reading order is captured without OCR calls."""
    path=tmp_path/'stored.pdf'
    with pymupdf.open() as pdf:
        page=pdf.new_page(width=600,height=800)
        page.insert_text((12,650),'2021-2022学年',fontname='china-s',rotate=90)
        pdf.save(path)
    def forbidden(data):
        """Fail if this text-layer fixture unnecessarily invokes local OCR."""
        raise AssertionError('unnecessary OCR')
    monkeypatch.setattr('app.parsing.ocr_text',forbidden)
    pages=enrich(path,'试卷.pdf',[{'page':1,'text':'题目'}])
    assert any('2021-2022' in x['text'] for x in pages[0]['layout']['date_regions'])
    assert assess('试卷.pdf',pages)['year']==2022
    assert assess('试卷.pdf',pages)['basis']['source']=='edge_text_left'
    with pymupdf.open() as pdf:
        page=pdf.new_page()
        page.insert_text((60,100),'Digital exam question with no printed date and no embedded images.')
        pdf.save(tmp_path/'undated.pdf')
    pages=enrich(tmp_path/'undated.pdf','试卷.pdf',[{'page':1,'text':'题目'}])
    assert assess('试卷.pdf',pages)['year'] is None


def test_date_metadata_stays_out_of_llm_chunks():
    """Local date evidence must not inflate paid extraction inputs; normal layout identity remains available."""
    from app.extraction_tasks import segments
    pages=[{'page':1,'text':'完整题目','layout':{'variant':'A','date_regions':[{'text':'private date'}],'exam_date':{'year':2024}}}]
    layout=segments(pages)[0]['pages'][0]['layout']
    assert layout['variant']=='A' and 'exam_date' not in layout and 'date_regions' not in layout


def test_upload_dates_use_original_name_and_explicit_year_is_authoritative(clients):
    """Real private upload/parse/replay-options preserves filename dating through UUID storage, human overrides and other-user isolation without models."""
    from sqlalchemy import select,func
    from app.db import SessionLocal
    from app.models import ModelCall
    a,b=clients
    course=a.post('/api/v1/courses',json={'name':'独立年份识别'}).json()
    base='/api/v1/courses/'+course['id']
    with pymupdf.open() as pdf:
        page=pdf.new_page()
        page.insert_text((70,100),'A synthetic question with sufficient text for text-layer parsing.')
        data=pdf.tobytes()
    for filename,fields in [('线代2021-2022试卷A.pdf',{}),('2024试卷.pdf',{'year':'2020'})]:
        response=a.post(base+'/documents',files={'file':(filename,data,'application/pdf')},data={'kind':'paper',**fields})
        assert response.status_code==202,response.text
    drain()
    response=a.get(base+'/sprint/backtest-options')
    assert response.status_code==200,response.text
    sources={s['filename']:s for s in response.json()['sources']}
    assert sources['线代2021-2022试卷A.pdf']['year']==2022
    assert sources['线代2021-2022试卷A.pdf']['date_basis']['source']=='filename'
    assert sources['2024试卷.pdf']['year']==2020
    assert sources['2024试卷.pdf']['date_basis']['kind']=='manual_year'
    assert b.get(base+'/sprint/backtest-options').status_code==404
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(ModelCall).where(ModelCall.course_id==course['id']))==0
