"""Convert the Ministry of Education's ordinary-university XLS into a read-only course metadata catalogue."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import sys


def build(source,output):
    """Read official XLS source with optional xlrd build tool; write verified unique metadata rows to output, excluding domains/identity claims."""
    import xlrd
    sheet=xlrd.open_workbook(str(source)).sheet_by_index(0)
    rows=[]
    province=''
    for index in range(sheet.nrows):
        cells=sheet.row_values(index)
        header=re.match(r'(.+?)[（(]\d+所',str(cells[0]))
        if header:
            province=header[1]
        if len(cells)<6:
            continue
        code=str(int(cells[2])) if isinstance(cells[2],(float,int)) else str(cells[2]).strip()
        if not re.fullmatch(r'\d{10}',code):
            continue
        rows.append({'code':code,'name':cells[1].strip(),'province':province,'city':str(cells[4]).strip(),'level':str(cells[5]).strip()})
    if len(rows)!=2952 or len({r['code'] for r in rows})!=len(rows) or any(not r['name'] or not r['province'] for r in rows):
        raise ValueError('Official 2026 catalogue row count/identity validation failed; inspect source before replacing catalogue')
    result={'as_of':'2026-06-17','source_url':'https://www.moe.gov.cn/jyb_xxgk/s5743/s5744/202606/t20260618_1441074.html',
        'attachment_url':'https://www.moe.gov.cn/jyb_xxgk/s5743/s5744/202606/W020260618416094865984.xls',
        'source_sha256':sha256(source.read_bytes()).hexdigest(),'scope':'ordinary_universities_mainland','schools':rows}
    output.parent.mkdir(parents=True,exist_ok=True)
    output.write_text(json.dumps(result,ensure_ascii=False,separators=(',',':'))+'\n',encoding='utf-8')
    print(f'Wrote {len(rows)} official school metadata rows to {output}')


def main():
    """Parse local XLS/output/build-reader arguments and build metadata; this tool never edits identity/university business tables."""
    parser=argparse.ArgumentParser()
    parser.add_argument('--source',type=Path,required=True)
    parser.add_argument('--output',type=Path,default=Path('backend/app/data/universities-2026.json'))
    parser.add_argument('--reader-path',help='Optional local build-only xlrd package directory')
    args=parser.parse_args()
    if args.reader_path:
        sys.path.insert(0,args.reader_path)
    build(args.source,args.output)


if __name__=='__main__':
    main()
