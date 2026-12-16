"""Task labels preserve mathematical source spans without unlimited expansion."""
import pytest
from app.text_preview import task_label


@pytest.mark.parametrize('formula',[r'$A^{-1}=\frac{A-3E}{2}$',r'$$A^2-3A-2E=O$$',r'\(A^{-1}=E\)',r'\[A^2=E\]'])
def test_crossing_formula_is_not_truncated(formula):
    """A formula crossing the normal label boundary is emitted whole, while subsequent text stays abbreviated."""
    assert task_label('题'*75+formula+'后文'*100)=='题'*75+formula+'…'


def test_bounded_and_plain_labels():
    """Plain labels remain bounded and extremely long formulas stop before their opening delimiter."""
    assert task_label('短题干')=='短题干'
    assert task_label('a'*100)=='a'*80+'…'
    assert task_label('题'*75+'$'+'x'*2000+'$')=='题'*75+'…'
