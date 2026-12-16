"""Download attributed MIT OCW course PDFs for noncommercial local integration testing."""
from pathlib import Path
import json
import re
import hashlib
from urllib.parse import urljoin
import httpx

COURSES=[('2005','18-01-single-variable-calculus-fall-2005','ocw01f05exam1'),
         ('2006','18-01-single-variable-calculus-fall-2006','exam1'),
         ('2010','18-01sc-single-variable-calculus-fall-2010','exam1')]


def download():
    """Discover official resource links, save PDF bytes and attribution manifest, failing clearly on missing files."""
    out=Path('samples/mit-ocw')
    out.mkdir(parents=True,exist_ok=True)
    manifest=[]
    with httpx.Client(timeout=60,follow_redirects=True) as client:
        for year,slug,hint in COURSES:
            page=f'https://ocw.mit.edu/courses/{slug}/download/'
            response=client.get(page)
            response.raise_for_status()
            links=list(dict.fromkeys(urljoin(page,link) for link in re.findall(r'href="([^"]+\.pdf)"',response.text)))
            candidates=[link for link in links if hint in link.lower() and 'sol' not in link.lower() and 'pr' not in link.rsplit('/',1)[-1].lower()]
            if not candidates:
                raise ValueError(f'No matching exam in {page}')
            url=candidates[0]
            content=client.get(url)
            content.raise_for_status()
            if not content.content.startswith(b'%PDF'):
                raise ValueError('Source did not return PDF')
            filename=f'mit-calculus-{year}-exam.pdf'
            (out/filename).write_bytes(content.content)
            manifest.append({'file':filename,'course_year':year,'source':url,'course_page':page,
                'copyright':'Massachusetts Institute of Technology / named instructors',
                'license':'CC BY-NC-SA 4.0; verify resource-specific credits',
                'sha256':hashlib.sha256(content.content).hexdigest()})
            print(filename, len(content.content))
    (out/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
    (out/'README.md').write_text('# MIT OCW 18.01 真实课程资料\n\n仅用于本地非商业测试。保留 MIT OCW 署名及来源，遵守 [CC BY-NC-SA 4.0](https://ocw.mit.edu/pages/privacy-and-terms-of-use/)。不得将其打包进商业产品公开资料库。课程发布年份可能与 PDF 内试卷年份不同，应以原文为准，不能伪造成不同年份试卷。完整来源见 manifest.json。\n',encoding='utf-8')


if __name__=='__main__':
    download()
