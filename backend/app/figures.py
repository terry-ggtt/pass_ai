"""Reproducible safe drawings and revision-bound source crops; no generated code execution."""
import base64
from html import escape,unescape
from io import BytesIO
import re
from pathlib import Path
import pymupdf
from PIL import Image
from .schemas import FigureSpec,QuestionFigure

FIGURE_INSTRUCTION=(
    '题图规则：figures保存题干或图片选项，materials[].figures保存共享图，option填写对应选项标签。'
    '原件图必须origin=source，page为真实页码，bbox为未旋转原页归一化坐标[x0,y0,x1,y1]；只能使用输入figure_regions给出的区域，不能猜坐标。'
    '新题必须origin=generated并提供spec，禁止复用原题source配图冒充新图。'
    '支持geometry（points含label/x/y，edges为点下标对）、polynomial（coefficients从常数项到最高次项）、bar（values/labels）。'
    'x_range/y_range必须覆盖所需内容；题干、图、答案共用相同参数，不能只改题干不改图。'
    '精确几何条件以点坐标确定；标签仅用简短名称，条件写题干或caption，不能用标签伪造长度角度。'
    '不支持的必要题图不能省略或用文字假装已配图，必须报告无法完成。'
)


def without_previews(value):
    """Return nested value without derived preview payloads, keeping model inputs and caches compact."""
    if isinstance(value,dict):return {k:without_previews(v) for k,v in value.items() if k!='preview'}
    if isinstance(value,list):return [without_previews(v) for v in value]
    return value


def all_figures(question):
    """Yield all figure dictionaries from question, shared materials and descendants, in display order."""
    yield from question.get('figures',[])
    for material in question.get('materials',[]):yield from material.get('figures',[])
    for child in question.get('children',[]):yield from all_figures(child)


def svg(spec):
    """Render validated spec (dict or FigureSpec) to bounded escaped SVG; return UTF-8 text without external content."""
    s=FigureSpec.model_validate(spec) if isinstance(spec,dict) else spec
    left,right=s.x_range;bottom,top=s.y_range
    def xy(x,y):
        """Map numeric x/y to equal-scale geometry or full plotting viewport; return screen coordinates."""
        sx,sy=480/(right-left),280/(top-bottom)
        if s.kind=='geometry':sx=sy=min(sx,sy)
        return 300+(x-(left+right)/2)*sx,180-(y-(bottom+top)/2)*sy
    def line(a,b,color='#334155'):
        """Return an SVG line between screen points a/b with a fixed safe stroke color."""
        return f'<line x1="{a[0]:.3f}" y1="{a[1]:.3f}" x2="{b[0]:.3f}" y2="{b[1]:.3f}" stroke="{color}" stroke-width="2"/>'
    def label(x,y,value):
        """Return escaped label value at finite screen x/y; no markup from the caller is preserved."""
        return f'<text x="{x:.3f}" y="{y:.3f}" font-family="sans-serif" font-size="14" fill="#172b24">{escape(str(value))}</text>'
    out=['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 600 380" width="600" height="380">',
         '<rect width="600" height="380" fill="white"/>']
    if s.kind=='geometry':
        for a,b in s.edges:out.append(line(xy(s.points[a].x,s.points[a].y),xy(s.points[b].x,s.points[b].y)))
        for p in s.points:
            x,y=xy(p.x,p.y)
            out.extend([f'<circle cx="{x:.3f}" cy="{y:.3f}" r="3" fill="#087f5b"/>',label(x+6,y-8,p.label)])
    else:
        xaxis=max(bottom,min(top,0));yaxis=left if s.kind=='bar' else max(left,min(right,0))
        out.extend([line(xy(left,xaxis),xy(right,xaxis)),line(xy(yaxis,bottom),xy(yaxis,top))])
        for i in range(6):
            x=left+(right-left)*i/5;y=bottom+(top-bottom)*i/5
            px,py=xy(x,xaxis);qx,qy=xy(yaxis,y)
            if s.kind!='bar':out.extend([line((px,py-3),(px,py+3)),label(px-8,py+20,f'{x:.3g}')])
            out.append(label(qx-40,qy+4,f'{y:.3g}'))
        if s.kind=='polynomial':
            path=[];drawing=False
            for i in range(481):
                x=left+(right-left)*i/480
                y=sum(c*x**power for power,c in enumerate(s.coefficients))
                if bottom<=y<=top:
                    px,py=xy(x,y);path.append(f'{"L" if drawing else "M"}{px:.3f},{py:.3f}');drawing=True
                else:drawing=False
            if not path:raise ValueError('函数曲线完全在配图范围外')
            out.append(f'<path d="{" ".join(path)}" fill="none" stroke="#087f5b" stroke-width="2"/>')
        else:
            width=480/len(s.values)
            for i,(value,name) in enumerate(zip(s.values,s.labels)):
                px=60+(i+.2)*width;_,py=xy(left,value);_,zero=xy(left,0)
                out.append(f'<rect x="{px:.3f}" y="{min(py,zero):.3f}" width="{width*.6:.3f}" height="{abs(py-zero):.3f}" fill="#15866a"/>')
                out.extend([label(px,350,name),label(px,min(py,zero)-6,f'{value:g}')])
    return ''.join([*out,'</svg>'])


def preview_uri(figure):
    """Return a derived SVG data URI or authenticated source-crop URL for validated figure; never trust model URLs."""
    f=figure if isinstance(figure,QuestionFigure) else QuestionFigure.model_validate(figure)
    if f.origin=='generated':return 'data:image/svg+xml;base64,'+base64.b64encode(svg(f.spec).encode()).decode()
    if not f.document_id:return ''
    from urllib.parse import quote
    return f'/api/v1/figures/source/{quote(f.document_id,safe="")}/{f.revision}/{f.page}?bbox='+','.join(str(v) for v in f.bbox)+('&grant_id='+quote(f.grant_id,safe='') if f.grant_id else '')


def drawing_jpeg(spec):
    """Rasterize validated spec for model review; overlay escaped labels with bundled CJK fonts, returning JPEG bytes without system font dependencies."""
    markup=svg(spec)
    labels=re.findall(r'<text x="([^"]+)" y="([^"]+)"[^>]*>(.*?)</text>',markup)
    shapes=re.sub(r'<text\b[^>]*>.*?</text>','',markup)
    with pymupdf.open(stream=shapes.encode(),filetype='svg') as drawing:
        pdf_bytes=drawing.convert_to_pdf()
    with pymupdf.open(stream=pdf_bytes,filetype='pdf') as pdf:
        page=pdf[0]
        for x,y,value in labels:
            text=unescape(value)
            page.insert_text((float(x),float(y)),text,fontsize=14,fontname='china-s' if any(ord(c)>127 for c in text) else 'helv',color=(.09,.17,.14))
        return page.get_pixmap(alpha=False).tobytes('jpeg')


def source_crop(path,page,bbox):
    """Render owned path's 1-based page and normalized bbox to JPEG bytes; reject unsupported, missing or oversized input."""
    path=Path(path)
    if not path.is_file():raise ValueError('题图原件不存在')
    x0,y0,x1,y1=QuestionFigure(page=page,bbox=bbox).bbox
    if path.suffix.lower()=='.pdf':
        with pymupdf.open(path) as pdf:
            if page>len(pdf):raise ValueError('题图页码不存在')
            p=pdf[page-1]
            p.set_rotation(0)
            # Coordinates refer to the unrotated page, consistently with PDF text/drawing boxes.
            rect=p.rect*p.derotation_matrix
            clip=pymupdf.Rect(rect.x0+x0*rect.width,rect.y0+y0*rect.height,rect.x0+x1*rect.width,rect.y0+y1*rect.height)
            scale=min(3,1600/max(clip.width,clip.height))
            # get_pixmap clip is in unrotated coordinates; existing page rotation is respected.
            data=p.get_pixmap(matrix=pymupdf.Matrix(scale,scale),clip=clip,alpha=False).tobytes('jpeg',jpg_quality=85)
    elif path.suffix.lower() in ('.png','.jpg','.jpeg','.webp'):
        if page!=1:raise ValueError('题图页码不存在')
        with Image.open(path) as im:
            if im.width*im.height>25_000_000:raise ValueError('题图像素过大')
            crop=im.crop((int(x0*im.width),int(y0*im.height),int(x1*im.width),int(y1*im.height))).convert('RGB')
            crop.thumbnail((1600,1600));output=BytesIO();crop.save(output,format='JPEG',quality=85);data=output.getvalue()
    else:raise ValueError('此格式暂不支持原页题图，请提供 PDF 或图片')
    if len(data)>2*1024*1024:raise ValueError('题图超过处理上限')
    return data


def page_regions(page):
    """Return conservative normalized image/vector clusters for native PDF page; candidates include surrounding labels and require binding review."""
    rect=page.rect*page.derotation_matrix
    boxes=[pymupdf.Rect(b['bbox']) for b in page.get_text('dict')['blocks'] if b.get('type')==1
           and b['bbox'][3]>rect.height*.12]
    # Long rules, enclosing frames and the header must not connect every diagram into a full-page crop.
    boxes += [pymupdf.Rect(d['rect']) for d in page.get_drawings()
              if (d['rect'].width>2 or d['rect'].height>2)
              and not (d['rect'].y0<rect.height*.18 and d['rect'].width>rect.width*.3)
              and d['rect'].width<rect.width*.7 and d['rect'].height<rect.height*.65
              and not (d.get('color') is None and d.get('fill') and min(d['fill'])>.95)
              and d['rect'].width*d['rect'].height<rect.width*rect.height*.35]
    if len(boxes)>300:return []
    groups=[]
    for box in boxes:
        if box.width*box.height>rect.width*rect.height*.85:continue
        near=box+(-12,-12,12,12)
        hits=[g for g in groups if g.intersects(near)]
        for g in hits:box|=g;groups.remove(g)
        groups.append(box)
    output=[]
    for box in groups:
        if box.width<20 or box.height<20:continue
        box=(box+(-15,-18,15,18))&rect
        output.append([round((box.x0-rect.x0)/rect.width,5),round((box.y0-rect.y0)/rect.height,5),round((box.x1-rect.x0)/rect.width,5),round((box.y1-rect.y0)/rect.height,5)])
    return output[:24]


def bind_source_figures(question,document):
    """Bind question's source crops to document ID/revision in place, overriding untrusted IDs; generated figures are forbidden for originals."""
    for figure in all_figures(question):
        if figure['origin']!='source':raise ValueError('原题必须保留真实配图')
        figure['document_id']=document.id;figure['revision']=document.revision
        figure['grant_id']=''
    return question


def validate_figures(question,generated=False,template=None,bound=True):
    """Validate question figures; generated forbids source reuse, template enforces coverage, bound requires resolved source IDs. Raise on missing/invalid images."""
    from .assessment import nodes
    for node in nodes(question):
        figures=list(all_figures({**node,'children':[]}))
        if generated and re.search(r'!\[[^\]]*\]\(',node.get('stem','')):
            raise ValueError('生成题图必须使用绘图规格，不能使用外部图片链接')
        if any(m.get('kind')=='figure' and not m.get('figures') for m in node.get('materials',[])) and not figures:
            raise ValueError('共享材料缺少必要配图，请先补全题图')
        for value in figures:
            f=QuestionFigure.model_validate(value)
            if f.option and f.option not in node.get('options',{}):raise ValueError('题图选项标签不存在')
            if generated and f.origin!='generated':raise ValueError('新题不能复用原题配图，必须重新绘制')
            if f.origin=='generated':svg(f.spec)
            elif bound and not f.document_id:raise ValueError('题图尚未绑定原件')
    def coverage(node,inherited=False,original=None):
        """Check node against its actual inherited figures and optional original subtree; sibling images never supply missing conditions."""
        direct=list(all_figures({**node,'children':[]}))
        if re.search(r'如图|图示|下图|看图|图中|图像所示',node.get('stem','')) and not (direct or inherited):
            raise ValueError('题目缺少必要配图，请先补全题图')
        original_figures=list(all_figures({**original,'children':[]})) if original else []
        if any(f.get('required',True) for f in original_figures) and not direct:
            raise ValueError('生成题目遗漏原题要求的配图')
        if original and original.get('type')==node.get('type'):
            required_options={f.get('option') for f in original_figures if f.get('required',True) and f.get('option')}
            if not required_options.issubset({f.get('option') for f in direct}):raise ValueError('生成题目遗漏必要图片选项')
        shared=inherited or any(not f.get('option') for f in direct)
        for index,child in enumerate(node.get('children',[])):
            originals=original.get('children',[]) if original else []
            coverage(child,shared,originals[index] if index<len(originals) else None)
    coverage(question,original=template)


def model_images(course_id,question):
    """Resolve question figures under current course ownership/reference authorization; return bounded JPEG data URLs for model calls or fail closed."""
    figures=list(all_figures(question))
    if not figures:return []
    if len(figures)>8:raise ValueError('单次最多读取8张题图，请按小问处理')
    from .db import SessionLocal
    from .models import Document,Course,User
    from .auth import course_owned
    from .assets import file_path
    from .vision_recovery import allowed
    images=[]
    with SessionLocal() as db:
        course=db.get(Course,course_id)
        if not course or not allowed(db,course):raise ValueError('带图题需要启用支持图像的模型并授权图像处理')
        course_owned(db,course.id,course.owner_id)
        for value in figures:
            f=QuestionFigure.model_validate(value)
            if f.origin=='source':
                doc=db.get(Document,f.document_id)
                if not doc or doc.state=='deleted' or doc.revision!=f.revision:raise ValueError('题图来源已失效，请重新读取原件')
                if doc.course_id!=course.id:
                    from .campus_policy import readable
                    from fastapi import HTTPException
                    try:grant,shared_doc,_=readable(db,course.owner_id,f.grant_id)
                    except HTTPException as exc:raise ValueError('共享题图权限已失效') from exc
                    author=db.get(User,grant.owner_id)
                    if shared_doc.id!=doc.id or not author or not author.preferences.get('ai_consent') or not author.preferences.get('image_ai_consent'):
                        raise ValueError('共享题图作者尚未授权图像处理')
                data=source_crop(file_path(db,doc),f.page,f.bbox)
            else:
                data=drawing_jpeg(f.spec)
            images.append('data:image/jpeg;base64,'+base64.b64encode(data).decode())
    return images
