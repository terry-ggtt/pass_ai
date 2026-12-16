"""Create reproducible, self-authored university calculus fixtures; never label them real historical exams."""
from pathlib import Path
import json
import pymupdf as fitz
from pptx import Presentation
from docx import Document
from PIL import Image, ImageDraw, ImageFont

OUT=Path('samples/calculus')


def pdf(path: Path, text: str):
    """Write self-authored Chinese text into one PDF page at path with embedded standard CJK font."""
    doc=fitz.open()
    page=doc.new_page()
    page.insert_textbox(fitz.Rect(45,45,550,800),text,fontname='china-s',fontsize=12)
    doc.save(path)


def make():
    """Write three year-tagged fixture PDFs, PPTX, DOCX teacher notes and an OCR image; return nothing."""
    OUT.mkdir(parents=True,exist_ok=True)
    for year in (2023,2024,2025):
        text=f'''高等数学测试样卷（自编，非真实历年试卷）
考试年份：{year}；总分：20 分。
1. （选择题，5 分）函数 f(x)=x^2 的导数是？
A. x  B. 2x  C. x^3  D. 2
知识点：导数的计算。参考答案：B。
2. （简答题，15 分）说明导数的定义、几何意义并给出例子。
知识点：导数的定义与几何意义。
参考答案：导数是函数增量与自变量增量之比的极限。
几何意义是曲线在该点的切线斜率。
例如 f(x)=x^2 在 x=1 处的导数为 2。
评分点：正确给出极限定义 5 分；说明切线斜率 5 分；例子正确 5 分。
'''
        pdf(OUT/f'calculus-{year}.pdf',text)
    deck=Presentation()
    slide=deck.slides.add_slide(deck.slide_layouts[1])
    slide.shapes.title.text='导数：定义、计算与应用'
    slide.placeholders[1].text='重点：导数的定义与几何意义\n导数是增量比的极限，表示切线斜率。\n导数的计算：x^n 的导数是 n*x^(n-1)。\n以 x^2 为例，导数是 2x。'
    deck.save(OUT/'derivatives.pptx')
    word=Document()
    word.add_heading('教师重点（自编测试资料）',0)
    word.add_paragraph('本份资料覆盖本次测试全部重点。')
    word.add_paragraph('导数的定义与几何意义是明确必考内容，必须能说明极限定义和切线斜率，并给出具体函数例子。')
    word.add_paragraph('导数的计算是重点，需熟练掌握幂函数求导。')
    word.save(OUT/'teacher-focus.docx')
    image=Image.new('RGB',(1400,550),'white')
    draw=ImageDraw.Draw(image)
    font=ImageFont.truetype('C:/Windows/Fonts/msyh.ttc',35)
    draw.multiline_text((40,50),'高等数学 OCR 测试资料\n导数的几何意义是曲线在该点的切线斜率。\nf(x)=x^2 的导数为 2x。',font=font,fill='black',spacing=35)
    image.save(OUT/'ocr-notes.png')
    scan=fitz.open()
    scan.new_page(width=700,height=275).insert_image(fitz.Rect(0,0,700,275),filename=str(OUT/'ocr-notes.png'))
    scan.save(OUT/'scanned-notes.pdf')
    (OUT/'README.md').write_text('# 自编高等数学联调资料\n\n三份 PDF 的年份仅用于测试跨年统计，均为项目自编样卷，不能当作真实历史考题。PPTX、DOCX 和图片同为自编。真实公开课程资料另见 samples/mit-ocw。\n',encoding='utf-8')
    print(f'Created fixtures in {OUT}')


if __name__=='__main__':
    make()
