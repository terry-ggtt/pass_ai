"""Bounded stem-derived mathematics; unsupported syntax is review-required, never an LLM-certified proof."""
import ast
import re
import sympy as s


def expression(text):
    """Parse at most 160 characters of bounded arithmetic/polynomials from text into SymPy without eval; reject calls, attributes, large powers and rational functions."""
    value=text.strip().strip('$').replace('−','-').replace('^','**').replace('×','*').replace('÷','/')
    value=value.replace(r'\(','').replace(r'\)','').replace(r'\,','').replace(r'\!','')
    value=re.sub(r'\*\*\{([+-]?\d{1,2})\}',r'**(\1)',value)
    value=value.replace(r'\cdot','*').replace(r'\times','*').replace(r'\left','').replace(r'\right','')
    value=re.sub(r'\s+','',value)
    value=re.sub(r'\\(?:d?frac)\{(-?\d+)\}\{(-?\d+)\}',r'(\1/\2)',value)
    value=re.sub(r'(?<=\d)(?=[xyz(])|(?<=[xyz)])(?=[xyz(])','*',value)
    if not value or len(value)>160:raise ValueError('表达式超出支持范围')
    tree=ast.parse(value,mode='eval')
    if sum(1 for _ in ast.walk(tree))>65:raise ValueError('表达式过于复杂')
    def bounded(result):
        """Bound intermediate polynomial degree and exact coefficient sizes before further arithmetic; return result or reject excessive work."""
        if any(abs(coef.p)>10**12 or coef.q>10**12 for coef in result.atoms(s.Rational)):raise ValueError('系数超出验算范围')
        if result.free_symbols and s.Poly(result,*sorted(result.free_symbols,key=str)).total_degree()>12:raise ValueError('次数超出验算范围')
        return result
    def visit(node):
        """Convert whitelisted node into exact bounded SymPy primitives; no dynamic evaluation or caller-selected functions."""
        if isinstance(node,ast.Constant) and type(node.value) in (int,float) and abs(node.value)<=10000:return s.Rational(str(node.value))
        if isinstance(node,ast.Name) and node.id in ('x','y','z'):return s.Symbol(node.id,real=True)
        if isinstance(node,ast.UnaryOp) and isinstance(node.op,(ast.UAdd,ast.USub)):
            result=visit(node.operand);return -result if isinstance(node.op,ast.USub) else result
        if isinstance(node,ast.BinOp):
            left,right=visit(node.left),visit(node.right)
            if isinstance(node.op,ast.Add):return bounded(left+right)
            if isinstance(node.op,ast.Sub):return bounded(left-right)
            if isinstance(node.op,ast.Mult):return bounded(left*right)
            if isinstance(node.op,ast.Div) and not right.free_symbols and right!=0:return bounded(left/right)
            if isinstance(node.op,ast.Pow) and right.is_Integer and 0<=right<=8:
                if left.free_symbols and s.Poly(left,*sorted(left.free_symbols,key=str)).total_degree()*right>12:raise ValueError('次数超出验算范围')
                return bounded(left**right)
        raise ValueError('表达式包含不支持的语法或除零')
    result=visit(tree.body)
    if not result.is_polynomial() or sum(s.degree(result,v) for v in result.free_symbols)>12:raise ValueError('仅支持低次多项式或常数')
    return s.expand(result)


def equivalent(left,right):
    """Compare supported left/right expressions exactly; return None when either requires unsupported parsing rather than guessing equivalence."""
    try:return s.expand(expression(left)-expression(right))==0
    except (ValueError,SyntaxError,TypeError,OverflowError):return None


def expected(question):
    """Derive the entire supported question's expected answer from its literal stem; return value/method/steps or None, flag no/multiple real solutions explicitly."""
    stem=question['stem'].strip().rstrip('。.?？').replace('$','').strip()
    stem=re.sub(r'[_＿]+|[（(]\s*[)）]','',stem).rstrip('= ：:')
    match=re.fullmatch(r'(?:请)?(?:计算|求)\s*([\dxyz+\-−*/^(). ×÷\\{}]+?)(?:的值)?',stem)
    if match:
        value=expression(match[1])
        if value.free_symbols:return None
        return value,'exact_expression',[f'从题干读取表达式：{match[1]}',f'精确计算：{value}']
    match=re.fullmatch(r'求(?:矩阵)?\s*(?:A\s*=\s*)?\\begin\{(pmatrix|bmatrix|matrix)\}(.+?)\\end\{\1\}\s*的行列式',stem,re.S)
    if match:
        rows=[[expression(cell) for cell in row.split('&')] for row in match[2].split(r'\\')]
        if not 1<=len(rows)<=4 or any(len(row)!=len(rows) or any(cell.free_symbols for cell in row) for row in rows):return None
        value=s.Matrix(rows).det()
        return value,'exact_matrix_determinant',[f'按行读取常数矩阵：{rows}',f'精确行列式计算：{value}']
    match=re.fullmatch(r'(?:求|计算)?(?:函数)?\s*f\(x\)\s*=\s*(.+?)\s*的(?:一阶)?导数(?:是|为)?',stem)
    if match:
        polynomial=expression(match[1])
        if polynomial.free_symbols-{s.Symbol('x',real=True)}:return None
        value=s.diff(polynomial,s.Symbol('x',real=True))
        return value,'polynomial_derivative',[f'从题干读取 f(x)={polynomial}',f'逐项求导：{value}']
    match=re.fullmatch(r'(?:解方程|求方程)\s*(.+?)\s*=\s*(.+?)(?:的解)?',stem)
    if match:
        polynomial=expression(match[1])-expression(match[2]);x=s.Symbol('x',real=True)
        if polynomial.free_symbols-{x} or s.degree(polynomial,x)>2:return None
        roots=s.solveset(polynomial,x,domain=s.S.Reals)
        if not isinstance(roots,s.FiniteSet) or len(roots)!=1:raise ValueError('方程无唯一实数解，不能发布为单一答案题')
        return next(iter(roots)),'unique_real_root',[f'从题干建立方程：{polynomial}=0',f'实数解集：{roots}']
    return None


def verify(question):
    """Return status/method/evidence for all supported answers and choice uniqueness; unsupported subjects/proofs require review, mathematical contradictions fail without model authority."""
    result={'status':'review_required','method':'unsupported','steps':[],'reason':'此题型或表达式暂无独立自动验算，需核对答案、条件与评分点。'}
    if question.get('children'):
        parts=[verify(child) for child in question['children']]
        failed=any(part['status']=='failed' for part in parts)
        return {**result,'status':'failed' if failed else 'review_required','method':'question_group','parts':parts,
            'reason':'小问存在已知错误' if failed else '小问分别核验；共享条件、材料与题组整体仍需人工核对。'}
    if question.get('materials'):
        return {**result,'reason':'含共享材料：尚不能确定性验证材料与设问的完整关系。'}
    if question['type']=='choice':
        from .choice_answers import normalized
        values=[normalized(text) for text in question.get('options',{}).values()]
        if len(values)!=len(set(values)) or question['reference_answer'] not in question.get('options',{}):
            return {'status':'failed','method':'literal_option_uniqueness','steps':['检查选项标签与规范化内容'],'reason':'选项重复或答案不是已有选项标签'}
    if question['type'] in ('short','essay','proof'):return result
    try:
        if question['type']=='true_false':
            stem=question['stem'].strip().replace('$','').rstrip('。?？')
            match=re.fullmatch(r'(?:判断[：:]?)?\s*(.+?)\s*=\s*(.+)',stem)
            if not match:return result
            left,right=expression(match[1]),expression(match[2])
            if left.free_symbols or right.free_symbols:return result
            answer=str(question['reference_answer']).strip().lower()
            if answer not in ('true','false','正确','错误','对','错'):return result
            actual=answer in ('true','正确','对');valid=actual==bool(left==right)
            return {'status':'verified' if valid else 'failed','method':'exact_numeric_proposition','steps':[f'独立计算等式两边：{left}，{right}'],'reason':'' if valid else '判断答案与精确计算结论不符'}
        derived=expected(question)
        if not derived:return result
        value,method,steps=derived
        if question['type']=='choice':
            options=question.get('options',{})
            matches=[]
            for label,text in options.items():
                parsed=expression(text)
                if s.expand(parsed-value)==0:matches.append(label)
            if len(matches)!=1:return {'status':'failed','method':method,'steps':steps,'reason':'选择题不存在唯一正确选项（无解或多个等价选项）'}
            valid=question['reference_answer']==matches[0]
        else:
            valid=equivalent(question['reference_answer'],str(value))
            if valid is None:return {**result,'steps':steps,'reason':'题干可计算，但答案表达式暂不能独立解析；需核对。'}
        return {'status':'verified' if valid else 'failed','method':method,'steps':steps,'reason':'' if valid else '参考答案与题干独立验算结果不符'}
    except (ValueError,SyntaxError,TypeError,OverflowError) as exc:
        if str(exc).startswith('方程无唯一'):return {'status':'failed','method':'real_solution_set','steps':[str(exc)],'reason':str(exc)}
        return result
