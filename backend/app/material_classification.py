"""Local, explainable material triage; categories never establish source authenticity."""
import re
from pathlib import Path


def classify_material(filename, pages):
    """Classify filename and parsed pages locally; return kind and reviewable reasons, with other for uncertain content."""
    name=Path(filename).stem
    text='\n'.join(p.get('text','') for p in pages)[:24000]
    question=bool(re.search(r'选择题|填空题|简答题|满分|考试时间|试卷|试题',text))
    if re.search(r'试[卷题](?:解答|答案|解析)',name) and not re.search(r'(?:和|及|与|附|含)(?:解答|答案|解析)',name):
        return {'kind':'reference_answer','reason':'文件名标注试卷答案/解答，先归为答案资料；是否含完整题干可在预览中修正。'}
    if re.search(r'试卷|试题|真题|试卷?[AABＢＣC卷]|exam|paper',name,re.I):
        return {'kind':'paper','reason':'文件名或正文含试题、题型或考试标记；含答案的试卷仍归为试卷。'}
    if re.search(r'参考答案|标准答案|答案解析|答案|评分标准',name):
        return {'kind':'reference_answer','reason':'文件名包含答案或评分标准标记。'}
    if re.search(r'重点|考纲|考试范围|复习提纲',name):
        return {'kind':'teacher_focus','reason':'文件名包含重点或考试范围；分类不代表已核实教师来源。'}
    if Path(filename).suffix.lower()=='.pptx' or re.search(r'课件|讲义|教学PPT',name,re.I):
        return {'kind':'slides','reason':'演示文稿格式或课件文件名。'}
    if re.search(r'教材|教科书|textbook',name,re.I):
        return {'kind':'textbook','reason':'文件名包含教材标记。'}
    if question:
        return {'kind':'paper','reason':'正文包含题型或考试标记，请核对是否为完整历史试卷。'}
    if re.search(r'参考答案|评分标准',text):
        return {'kind':'reference_answer','reason':'正文包含参考答案或评分标准。'}
    if re.search(r'考试范围|考试重点|重点掌握',text):
        return {'kind':'teacher_focus','reason':'正文包含考试范围或重点标记；请核对来源。'}
    return {'kind':'other','reason':'分类依据不足，暂归其他，请在预览 / 修正中确认类型。'}
