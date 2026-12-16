"""Consistent Compose backup and non-destructive fresh-target restoration; no shell interpolation or credential logging."""
import argparse
from datetime import datetime,timezone
from hashlib import sha256
import json
from pathlib import Path
import os
import subprocess
import tarfile


def execute(prefix,args,stdin=None,stdout=None):
    """Run Compose prefix/args without a shell, optionally streaming binary stdin/stdout; hide raw stderr that may include deployment secrets."""
    result=subprocess.run([*prefix,*args],stdin=stdin,stdout=stdout or subprocess.PIPE,stderr=subprocess.PIPE,check=False)
    if result.returncode:
        raise RuntimeError(f'Compose operation failed ({args[0]}, exit {result.returncode}); inspect restricted deployment logs')
    return result.stdout or b''


def digest(path):
    """Return streaming SHA256 of local backup path without loading private original files into a combined memory buffer."""
    checksum=sha256()
    with path.open('rb') as source:
        for block in iter(lambda:source.read(1024*1024),b''):
            checksum.update(block)
    return checksum.hexdigest()


def backup(prefix,directory):
    """Stop only currently running app writers, export PG and originals into new directory, then restore previous app service state even on failure."""
    directory.mkdir(parents=True,exist_ok=False,mode=0o700)
    running=execute(prefix,['ps','--status','running','--services']).decode().splitlines()
    writers=[service for service in ('api','worker','edge') if service in running]
    try:
        if writers:
            execute(prefix,['stop','-t','120',*writers])
        with (directory/'database.dump').open('wb') as output:
            execute(prefix,['exec','-T','postgres','pg_dump','-U','passai','-d','passai','-Fc'],stdout=output)
        code="import sys,tarfile; archive=tarfile.open(fileobj=sys.stdout.buffer,mode='w|'); archive.add('/app/data/files',arcname='files'); archive.close()"
        with (directory/'files.tar').open('wb') as output:
            execute(prefix,['run','--rm','--no-deps','-T','--entrypoint','python','api','-c',code],stdout=output)
        manifest={'format':'passai-backup-v1','created_at':datetime.now(timezone.utc).isoformat(),
            'files':{name:digest(directory/name) for name in ('database.dump','files.tar')},
            'excludes':['identity images','mail tokens','model cache','Redis wakeups','derived Qdrant vectors'],
            'notice':'Contains private student materials; store in restricted encrypted storage. This tool does not encrypt or upload the backup.'}
        (directory/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
        for path in directory.iterdir():
            path.chmod(0o600)
    finally:
        if writers:
            execute(prefix,['up','-d','--no-deps',*writers])
    print('Consistent backup written:',directory)


def restore(prefix,directory):
    """Restore validated backup into an empty PG/files target only; refuse overwrite, migrate and rebuild derived state without starting app writers."""
    manifest=json.loads((directory/'manifest.json').read_text(encoding='utf-8'))
    if manifest.get('format')!='passai-backup-v1' or any(digest(directory/name)!=manifest['files'].get(name) for name in ('database.dump','files.tar')):
        raise ValueError('Backup manifest/checksum validation failed')
    with tarfile.open(directory/'files.tar') as archive:
        for item in archive.getmembers():
            path=Path(item.name)
            if path.is_absolute() or '..' in path.parts or not path.parts or path.parts[0]!='files' or not(item.isfile() or item.isdir()):
                raise ValueError('Unsafe path or link in backup archive')
    running=execute(prefix,['ps','--status','running','--services']).decode().splitlines()
    if any(name in running for name in ('api','worker','edge')):
        raise ValueError('Stop app writers first; restoration only supports an empty new project')
    count=execute(prefix,['exec','-T','postgres','psql','-U','passai','-d','passai','-Atc',"select count(*) from information_schema.tables where table_schema='public'"]).decode().strip()
    if count!='0':
        raise ValueError('Target database is not empty; refusing to overwrite existing data')
    code="from pathlib import Path; raise SystemExit(0 if not any(Path('/app/data/files').iterdir()) else 4)"
    execute(prefix,['run','--rm','--no-deps','-T','--entrypoint','python','api','-c',code])
    with (directory/'database.dump').open('rb') as source:
        execute(prefix,['exec','-T','postgres','pg_restore','-U','passai','-d','passai','--no-owner','--no-acl'],stdin=source)
    code="import sys,tarfile; archive=tarfile.open(fileobj=sys.stdin.buffer,mode='r|'); archive.extractall('/app/data',filter='data'); archive.close()"
    with (directory/'files.tar').open('rb') as source:
        execute(prefix,['run','--rm','--no-deps','-T','--entrypoint','python','api','-c',code],stdin=source)
    execute(prefix,['run','--rm','--no-deps','-T','api','python','-m','alembic','upgrade','head'])
    execute(prefix,['run','--rm','--no-deps','-T','api','python','scripts/restore_state.py'])
    print('Fresh-target restore completed; start API/Worker and wait for real indexing before retrieval')


def main():
    """Read operator-supplied Compose/project/env/backup paths and run backup or empty-target restore without exposing credentials."""
    parser=argparse.ArgumentParser()
    parser.add_argument('--compose',action='append',default=[])
    parser.add_argument('--project',required=True)
    parser.add_argument('--env-file',required=True,type=Path)
    parser.add_argument('action',choices=['backup','restore'])
    parser.add_argument('directory',type=Path)
    args=parser.parse_args()
    if not args.env_file.is_file():
        raise ValueError('Deployment environment file does not exist')
    os.environ['PASSAI_RUNTIME_ENV']=str(args.env_file.resolve())
    prefix=['docker','compose','--env-file',str(args.env_file.resolve()),'-p',args.project]
    for compose in args.compose or ['compose.production.yaml']:
        prefix+=['-f',compose]
    (backup if args.action=='backup' else restore)(prefix,args.directory.resolve())


if __name__=='__main__':
    main()
