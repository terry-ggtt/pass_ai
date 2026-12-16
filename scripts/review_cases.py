"""Apply a human-authored JSON review sheet to a new immutable dataset version."""
import argparse
import json
from pathlib import Path
from datetime import datetime,timezone
from hashlib import sha256
from app.evaluation import validate_dataset


def apply(dataset, reviews):
    validate_dataset(dataset)
    by_id = {c['id']:c for c in dataset['cases']}
    if not reviews['decisions'] or reviews['version']==dataset['version']:
        raise ValueError('provide decisions and a new dataset version')
    for decision in reviews['decisions']:
        row = by_id[decision['id']]
        if row['status']!='pending' or decision['approved'] is not True:
            raise ValueError('only explicitly approved pending cases can be promoted')
        row.update(status='confirmed',reviewer=decision['reviewer'],rationale=decision['rationale'],
                   reviewed_at=datetime.now(timezone.utc).isoformat(),
                   relevance=decision['relevance'])
    dataset['version'] = reviews['version']
    validate_dataset(dataset)
    return dataset


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    for field in ['dataset','sheet','output']:
        parser.add_argument(field,type=Path)
    args=parser.parse_args()
    raw=args.dataset.read_bytes()
    sheet=json.loads(args.sheet.read_bytes())
    if sheet['dataset_sha256']!=sha256(raw).hexdigest():
        parser.error('wrong dataset revision')
    result=apply(json.loads(raw),sheet)
    with args.output.open('x',encoding='utf8') as out:
        json.dump(result,out,ensure_ascii=False,indent=2)
