from app.chunking import chunks
from app.context import assemble
from app.ranking import bm25, rrf
from app import retrieval
from app.config import settings
from app.db import SessionLocal
from app.models import Course,Document,User,uid


def test_parent_coordinates_and_cross_page_math_table():
    pages = [{'page':1,'text':'# 章节\n1. 证明\n$$x=\n2. x$$\n|变量|值|\n|x|2|\n![图](a.png)'},
             {'page':2,'text':'解析：等式成立\n2. 下一题\n答案：略'}]
    parts = list(chunks(pages,'structured',14))
    assert any('$$x=\n2. x$$' in p.text for p in parts)
    assert any('|变量|值|\n|x|2|' in p.text for p in parts)
    assert any('![图](a.png)' in p.text for p in parts)
    assert all(p.text==pages[p.page-1]['text'][p.start:p.end] for p in parts)
    assert parts[1].group==next(p.group for p in parts if p.page==2)
    assert parts[-1].group!=parts[1].group


def test_sparse_fusion_and_safe_budget(monkeypatch):
    parts = list(chunks([{'page':1,'text':'1. 文件系统\n2. SPOOLing 中文含义'}],'structured',128))
    assert bm25('spooling',dict(enumerate(parts)),5)[0][0]==1
    assert rrf({'dense':[(1,.9),(2,.2)],'bm25':[(2,90),(3,45)]},60)[0][0]==2
    monkeypatch.setattr(settings,'answer_context_tokens',256)
    item = dict(id='a',text='甲'*1000+'关键证据',page=1,matched={'page':1,'start':1000})
    output = assemble([item,item],'answer')
    assert len(output)==1 and '关键证据' in output[0]['text'] and len(output[0]['text'])<256


def test_incremental_revision_and_live_scope(monkeypatch):
    monkeypatch.setattr(settings,'chunk_strategy','structured')
    calls = []
    def embed(course,texts):
        calls.extend(texts)
        return [[1.]+[0.]*(settings.embedding_dim-1) for _ in texts]
    monkeypatch.setattr(retrieval,'embeddings',embed)
    with SessionLocal() as db:
        user = User(email=uid()+'@example.invalid',password_hash='disabled')
        db.add(user)
        db.flush()
        course = Course(owner_id=user.id,name='测试')
        db.add(course)
        db.flush()
        doc = Document(course_id=course.id,filename='a',sha256='a',kind='paper',storage_key=uid(),
                       confirmed=True,state='ready',pages=[{'page':1,'text':'1. 进程\n答案：调度\n2. 死锁'}])
        db.add(doc)
        db.flush()
        try:
            assert retrieval.index_document(doc,user.id)['embedded']==2
            assert retrieval.index_document(doc,user.id)['embedded']==0
            doc.revision += 1
            doc.pages = [{'page':1,'text':'1. 进程\n答案：调度\n2. 分页'}]
            db.flush()
            assert not retrieval.search(db,course,'死锁',mode='dense')
            stats = retrieval.index_document(doc,user.id)
            assert (stats['embedded'],stats['reused'],stats['expired'])==(1,1,2)
            for mode in ('dense','bm25','hybrid'):
                hits = retrieval.search(db,course,'调度',mode=mode)
                assert any('1. 进程\n答案：调度' in h['text'] and h['revision']==2 for h in hits)
                assert all('死锁' not in h['text'] for h in hits)
            doc.confirmed=False
            db.flush()
            for mode in ('dense','bm25','hybrid','hybrid_rerank'):
                assert not retrieval.search(db,course,'调度',mode=mode)
        finally:
            retrieval.remove_course(course.id)
