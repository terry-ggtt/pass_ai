"""Bounded task labels that preserve complete math delimiters."""
import re

MATH=re.compile(r'\$\$[\s\S]*?\$\$|\$(?:\\.|[^$])*\$|\\\([\s\S]*?\\\)|\\\[[\s\S]*?\\\]')


def task_label(stem:str,limit:int=80)->str:
    """Return stem preview up to limit characters, extending through a complete crossing formula up to 2000 characters; oversized formulas are omitted rather than split."""
    end=limit
    for match in MATH.finditer(stem):
        if match.start()>=limit:break
        if match.start()<limit<match.end():
            end=match.end() if match.end()-match.start()<=2000 else match.start()
            break
    return stem[:end]+('…' if end<len(stem) else '')
