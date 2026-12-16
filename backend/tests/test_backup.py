"""Reject corrupted or unsafe backup packages before touching any deployment target."""
import importlib.util
from pathlib import Path
import json
import tarfile
import pytest


@pytest.mark.parametrize('case',['checksum','traversal','symlink'])
def test_backup_package_rejected_before_any_target_operation(tmp_path,monkeypatch,case):
    """Build a local corrupt checksum/path/link case and prove validation fails before any Compose/database operation."""
    source=Path('scripts/stack_backup.py')
    spec=importlib.util.spec_from_file_location('backup_tool',source)
    module=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    def forbidden(*args,**kwargs):
        """Fail if rejected package validation attempts to contact or mutate a target environment."""
        raise AssertionError('Unsafe backup must be rejected before invoking Compose')
    monkeypatch.setattr(module,'execute',forbidden)
    (tmp_path/'database.dump').write_bytes(b'synthetic-dump-not-restored')
    with tarfile.open(tmp_path/'files.tar','w') as archive:
        item=tarfile.TarInfo('files/../../outside' if case=='traversal' else 'files/link' if case=='symlink' else 'files')
        item.type=tarfile.SYMTYPE if case=='symlink' else tarfile.DIRTYPE
        if case=='symlink':
            item.linkname='/etc'
        archive.addfile(item)
    manifest={'format':'passai-backup-v1','files':{name:module.digest(tmp_path/name) for name in ('database.dump','files.tar')}}
    if case=='checksum':
        manifest['files']['database.dump']='invalid'
    (tmp_path/'manifest.json').write_text(json.dumps(manifest),encoding='utf-8')
    with pytest.raises(ValueError,match='validation|Unsafe'):
        module.restore(['must-not-run'],tmp_path)
