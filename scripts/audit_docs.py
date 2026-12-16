"""Check local documentation links, required artifacts and adjacent Python function documentation."""
from pathlib import Path
import ast
import re


def check():
    """Validate repository artifacts; print failures and raise if a local link/docstring is missing."""
    failures=[]
    for p in [Path('README.md'),*Path('docs').glob('*.md')]:
        body=p.read_text(encoding='utf-8')
        if body.count('```')%2:
            failures.append(f'{p}: unmatched code fence')
        for match in re.finditer(r'\]\(([^)]+)\)',body):
            target=match[1].split('#')[0]
            if target and '://' not in target and not target.startswith('/') and not (p.parent/target).exists():
                failures.append(f'{p}: broken link {target}')
    for p in [*Path('backend/app').glob('*.py'),*Path('scripts').glob('*.py')]:
        tree=ast.parse(p.read_text(encoding='utf-8-sig'))
        for node in ast.walk(tree):
            if isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef)) and not ast.get_docstring(node):
                failures.append(f'{p}:{node.lineno}: missing docstring')
    if failures:
        raise ValueError('\n'.join(failures))
    print('PASS: local documentation links, code fences and Python function documentation')


if __name__=='__main__':
    check()
