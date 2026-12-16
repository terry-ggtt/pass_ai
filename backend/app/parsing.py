"""Bounded format validation, text parsing and local Chinese/English OCR."""
from io import BytesIO
from pathlib import Path
import re
from zipfile import ZipFile, BadZipFile
import pymupdf as fitz
from PIL import Image
from docx import Document as WordDocument
from pptx import Presentation

MAX_PAGES = 300
_ocr = None


def validate_file(filename: str, data: bytes) -> str:
    """Return allowed extension after signature/container validation; reject malformed or unsafe data."""
    ext = Path(filename).suffix.lower()
    if ext == '.pdf' and data.startswith(b'%PDF-'):
        return ext
    if ext in ('.pptx', '.docx'):
        try:
            with ZipFile(BytesIO(data)) as archive:
                if sum(x.file_size for x in archive.infolist())>100*1024*1024 or len(archive.infolist())>5000:
                    raise ValueError('文档解压后超过限额')
                names = archive.namelist()
                required = 'ppt/presentation.xml' if ext=='.pptx' else 'word/document.xml'
                if required not in names or any('vbaProject' in name or '/embeddings/' in name or '/activeX/' in name for name in names):
                    raise ValueError('不支持含宏或嵌入可执行对象的文档')
            return ext
        except BadZipFile as exc:
            raise ValueError('Office 文件损坏') from exc
    if ext in ('.png', '.jpg', '.jpeg', '.webp'):
        with Image.open(BytesIO(data)) as image:
            expected={'.png':'PNG','.jpg':'JPEG','.jpeg':'JPEG','.webp':'WEBP'}[ext]
            if image.format!=expected:
                raise ValueError('图片格式与扩展名不一致')
            if image.width*image.height>25_000_000:
                raise ValueError('图片像素过大')
            image.verify()
        return ext
    raise ValueError('不支持的文件类型或文件签名不匹配')


def ocr_text(data: bytes) -> str:
    """Recognize image bytes locally with RapidOCR; return text or raise an actionable empty-page error."""
    global _ocr
    if _ocr is None:
        from rapidocr_onnxruntime import RapidOCR
        _ocr = RapidOCR(intra_op_num_threads=2, inter_op_num_threads=2)
    result, _ = _ocr(data)
    text = '\n'.join(row[1] for row in (result or []))
    if not text.strip():
        raise ValueError('OCR 未识别到文字，请提供更清晰扫描件或手动修正文段')
    return text


def clean(text: str) -> str:
    """Normalize whitespace while retaining mathematical punctuation and line boundaries."""
    return '\n'.join(re.sub(r'[ \t]+', ' ', line).strip() for line in text.replace('\x00', '').splitlines()).strip()


def parse(path: Path,progress=None,filename=None) -> tuple[list[dict], list[str]]:
    """Parse private path to pages/warnings with quality features; progress reports completed/total/stage. filename supplies date evidence; local repair/OCR may fail, no external model is called."""
    data = path.read_bytes()
    ext = validate_file(path.name, data)
    pages, warnings = [], []
    if ext == '.pdf':
        with fitz.open(stream=data, filetype='pdf') as pdf:
            if pdf.needs_pass or not 0<len(pdf)<=MAX_PAGES:
                raise ValueError('PDF 已加密、为空或超过 300 页')
            for index, page in enumerate(pdf):
                from .paper_structure import page_layout
                layout=page_layout(page)
                text = page.get_text(sort=True) if layout['columns']==1 else layout['header']+'\n'+'\n'.join(
                    page.get_text(clip=fitz.Rect(region),sort=True) for region in layout['regions'])
                method = 'pdf_text'
                from .page_routing import pdf_features,repair_native
                features=pdf_features(page)
                if settings_routing_active():
                    text,features=repair_native(page,text,features)
                if not features.get('blank') and (len(text.strip())<20 or text.count('\ufffd')>max(2,len(text)*.05)):
                    if page.rect.width*page.rect.height*(150/72)**2>25_000_000:
                        raise ValueError('扫描页尺寸过大，请缩小页面后重试')
                    if progress:
                        progress(index,len(pdf),'ocr')
                    text = ocr_text(page.get_pixmap(dpi=150).tobytes('png'))
                    method = 'ocr'
                from .figures import page_regions
                pages.append({'page': index+1, 'text': clean(text), 'method': method,'layout':layout,'quality_features':features,'figure_regions':page_regions(page)})
                if progress:
                    progress(index+1,len(pdf),'parsing')
    elif ext == '.pptx':
        deck = Presentation(BytesIO(data))
        if len(deck.slides)>MAX_PAGES:
            raise ValueError('超过 300 张幻灯片')
        for index, slide in enumerate(deck.slides):
            fragments=[]
            for shape in slide.shapes:
                if shape.has_text_frame:
                    fragments.append(shape.text)
                elif shape.has_table:
                    fragments.extend(' | '.join(c.text for c in row.cells) for row in shape.table.rows)
                elif shape.shape_type == 13:
                    fragments.append(ocr_text(shape.image.blob))
            pages.append({'page': index+1, 'text': clean('\n'.join(fragments)), 'method': 'pptx'})
            if progress:
                progress(index+1,len(deck.slides),'parsing')
    elif ext == '.docx':
        from .docx_blocks import read
        pages,warnings=read(data,ocr_text)
    else:
        pages=[{'page':1,'text':clean(ocr_text(data)), 'method':'ocr'}]
    if not pages or len(pages)>MAX_PAGES or not any(p['text'] for p in pages):
        raise ValueError('文档为空或超出页数限制')
    if ext=='.pdf':
        from .exam_dates import enrich
        pages=enrich(path,filename or path.name,pages)
    return pages, warnings


def settings_routing_active():
    """Return whether configured routing applies local repairs; shadow preserves legacy text for comparison."""
    from .config import settings
    return settings.page_routing_mode=='active'
