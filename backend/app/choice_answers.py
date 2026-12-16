"""Map explicit choice labels or uniquely matching option values; never guess from a derivation."""
from fractions import Fraction
import re
import unicodedata


def normalized(value):
    """Return value's bounded literal mathematical presentation for option comparison; preserve signs and do not evaluate arbitrary expressions."""
    text=unicodedata.normalize('NFKC',str(value)).replace('−','-').replace('–','-')
    text=re.sub(r'\s+','',text).strip('$')
    for token in (r'\(',r'\)',r'\[',r'\]',r'\left',r'\right'):text=text.replace(token,'')
    text=re.sub(r'\\(?:d?frac)\{([+-]?\d+)\}\{([+-]?\d+)\}',r'\1/\2',text)
    if len(text)<=60 and re.fullmatch(r'[+-]?\d+(?:\.\d+)?(?:/[+-]?\d+)?',text):
        try:return str(Fraction(text))
        except (ValueError,ZeroDivisionError):pass
    return text


def canonical(value,options):
    """Return the unique existing option label for value/options; reject conflicting labelled values, missing matches and ambiguous duplicate option values."""
    raw=unicodedata.normalize('NFKC',str(value or '')).strip()
    raw=re.sub(r'^(?:正确答案|答案|选择|选项|故选|所以选|选)\s*[为是:：]?\s*','',raw)
    if raw in options:return raw
    match=re.fullmatch(r'\$?\(?([A-Za-z])\)?\$?(?:\s*[.、:：]?\s*\(?([^\n]+?)\)?)?',raw)
    if match and match[1].upper() in options:
        label=match[1].upper()
        tail=(match[2] or '').strip()
        if not tail or normalized(tail.strip('()'))==normalized(options[label]):return label
        raise ValueError('选择题答案标签与选项内容矛盾，请重新核验')
    matches=[key for key,text in options.items() if normalized(raw)==normalized(text)]
    if len(matches)==1:return matches[0]
    raise ValueError('选择题答案无法唯一匹配已有选项，请核对选项与解答')
