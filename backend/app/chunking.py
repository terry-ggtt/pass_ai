"""Exact page coordinates are canonical. Never reserialize a table/formula as citation text."""
from dataclasses import dataclass
import re

BOUNDARY = re.compile(
    r'(?m)^[ \t]*(?:#{1,6}\s+|第[零一二三四五六七八九十百\d]+(?:章|节|部分|题)|'
    r'[一二三四五六七八九十]+[、.．]|(?:知识点|考点|例题|习题|问题|题目|定义|定理|案例)\s*[\d:：一二三四五六七八九十]|'
    r'(?:【(?:知识点|例题|考点|第?\d+题)[^】]*】)|\d{1,3}[、.．](?!\d))')
PROTECTED = re.compile(
    r'\$\$.*?\$\$|\\\[.*?\\\]|\\begin\{(\w+\*?)\}.*?\\end\{\1\}|'
    r'\$[^$\n]+\$|\\\(.*?\\\)|!\[[^\]\n]*\]\([^\n)]*\)|'
    r'(?:^[^\n]*\|[^\n]*(?:\n|$)(?:[ \t]*\n)?)+', re.M | re.S)
BREAK = re.compile(r'\n+|[。！？；]|(?<=\.)\s+')
ANSWER = re.compile(r'^\s*(?:【?(?:参考)?答(?:案)?|解析|解答|解|证明)[】:\s：]')


@dataclass(frozen=True, slots=True)
class Chunk:
    page: int
    start: int
    end: int
    parent_start: int
    parent_end: int
    text: str
    group: str

    @property
    def key(self):
        return self.page, self.start, self.end


def children(text, start, end, size, protected):
    """Prefer sentences. Oversize indivisible objects remain whole, including in the parent."""
    while start < end:
        stop = min(start + size, end)
        if stop < end:
            breaks = [b.end() for b in BREAK.finditer(text,start,stop) if b.end()-start >= size//3]
            if breaks:
                stop = breaks[-1]
            for a,b in protected:
                if a < stop < b:
                    stop = a if a > start else b
                    break
        if text[start:stop].strip():
            yield start,stop
        start = stop


def chunks(pages, strategy, size, extraction=None):
    """Yield stable children and page-local parent spans. Group links cross-page continuations."""
    anchors = {}
    for q in (extraction or {}).get('questions',[]):
        src = q.get('source') or {}
        if src.get('quote'):
            anchors.setdefault(src['page'],[]).append(src['quote'])
    previous = None
    for page in pages:
        n,text = page['page'],page['text']
        if strategy=='fixed':
            for a in range(0,len(text),size-size//8):
                b = min(len(text),a+size)
                if text[a:b].strip():
                    yield Chunk(n,a,b,a,b,text[a:b],f'{n}:{a}')
            continue
        protected = [m.span() for m in PROTECTED.finditer(text)]
        starts = {m.start() for m in BOUNDARY.finditer(text)}
        for quote in anchors.get(n,[]):
            i = text.find(quote)
            if i >= 0:
                starts.add(text.rfind('\n',0,i)+1)
        cuts = sorted({0,len(text)} | {i for i in starts if not any(a<i<b for a,b in protected)})
        for left,right in zip(cuts,cuts[1:]):
            if not text[left:right].strip():
                continue
            group = f'{n}:{left}'
            if not left and previous and (ANSWER.match(text) or (0 not in starts and previous[1])):
                group = previous[0]
            # Limit automatic cross-page joins to a direct continuation of a numbered item.
            previous = (group, bool(re.match(r'^(?:\d{1,3}[.、．]|第.{1,5}题|例题)',text[left:right].lstrip())))
            for a,b in children(text,left,right,size,protected):
                yield Chunk(n,a,b,left,right,text[a:b],group)


def locations(page, start, end):
    """Keep source locations without embedding image bytes or page text in telemetry."""
    cursor = 0
    result = []
    for block in page.get('layout',{}).get('blocks',[]):
        value = block.get('text','')
        a = page['text'].find(value,cursor)
        if a < 0:
            continue
        cursor = a+len(value)
        if a<end and cursor>start:
            result.append({k:block[k] for k in ('id','kind','location','images') if k in block})
    return {'blocks':result,'figure_regions':page.get('figure_regions',[])}
