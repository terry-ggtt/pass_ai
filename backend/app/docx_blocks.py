"""Read Word content in XML order, preserving cell/image locations and local failures."""
from io import BytesIO
from docx import Document
from docx.oxml.ns import qn


def read(data,ocr):
    """Return pages/warnings from DOCX bytes; ocr receives image bytes, failures remain located placeholders."""
    doc=Document(BytesIO(data));pages=[];blocks=[];warnings=[];cache={};counter=0
    def paragraph(node,location):
        """Read node's text/math/images in order at location; return text and image diagnostics."""
        parts=[];images=[]
        for item in node.iter():
            if item.tag in (qn('w:t'),qn('m:t')):parts.append(item.text or '')
            elif item.tag==qn('w:tab'):parts.append('\t')
            elif item.tag==qn('w:br'):parts.append('\n')
            elif item.tag==qn('a:blip'):
                rid=item.get(qn('r:embed'))
                if not rid:continue
                if rid not in cache:
                    try:
                        relation=doc.part.rels[rid]
                        if relation.is_external:raise ValueError('外部图片未读取')
                        text=ocr(relation.target_part.blob)
                        cache[rid]=(text,'recognized')
                    except Exception:
                        cache[rid]=('[图片待核对：请查看原文位置]','review_required')
                text,status=cache[rid];parts.append('\n'+text+'\n')
                images.append({'relationship_id':rid,'status':status,'location':location})
                if status!='recognized':warnings.append(location+'：图片未能可靠识别，正文已保留')
        return ''.join(parts),images
    def append(text,location,kind,images):
        """Append a located text block to current logical page; inputs are source text and bounded metadata."""
        nonlocal counter
        counter+=1
        if text.strip():blocks.append({'id':f'b{counter}','kind':kind,'location':location,'text':text.strip(),'images':images})
    def flush():
        """Persist current nonempty blocks as one logical page, then clear their accumulator."""
        if blocks:
            pages.append({'page':len(pages)+1,'text':'\n\n'.join(b['text'] for b in blocks),
                'method':'docx_logical_page','layout':{'version':'docx-order-v1','blocks':list(blocks)}})
            blocks.clear()
    def table(node,path):
        """Traverse table node rows/cells at path without expanding merged cells; preserve nested tables."""
        for ri,row in enumerate(node.findall(qn('w:tr')),1):
            cells=[];images=[]
            for ci,cell in enumerate(row.findall(qn('w:tc')),1):
                location=f'{path}/行{ri}/单元格{ci}';pieces=[]
                for child in cell:
                    if child.tag==qn('w:p'):
                        text,found=paragraph(child,location);pieces.append(text);images.extend(found)
                    elif child.tag==qn('w:tbl'):
                        # Keep nested content in this cell instead of moving it to the document tail.
                        for p in child.iter(qn('w:p')):
                            text,found=paragraph(p,location+'/嵌套表');pieces.append(text);images.extend(found)
                cells.append('\n'.join(pieces).strip())
            append(' | '.join(cells),f'{path}/行{ri}','table_row',images)
            if sum(len(b['text']) for b in blocks)>12000:flush()
    for i,node in enumerate(doc.element.body,1):
        if node.tag==qn('w:p'):
            text,images=paragraph(node,f'正文块{i}');append(text,f'正文块{i}','paragraph',images)
            if node.xpath('.//w:br[@w:type="page"]') or node.xpath('.//w:lastRenderedPageBreak'):flush()
        elif node.tag==qn('w:tbl'):table(node,f'表格块{i}')
    flush()
    warnings.append('Word 按正文、表格行和单元格原位解析；页码为逻辑页，非印刷页。图片疑点保留具体位置。')
    return pages,list(dict.fromkeys(warnings))
