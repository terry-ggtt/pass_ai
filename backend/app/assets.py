"""Content-addressed originals, independent upload records and conservative garbage collection."""
from hashlib import sha256
import time
from sqlalchemy import select, text
from .models import FileBlob, Document, Course, uid
from .config import settings


def store_blob(db, data: bytes, extension: str) -> FileBlob:
    """Return/create a SHA-deduplicated byte entity for data; caller commits an independent upload in the same transaction."""
    digest=sha256(data).hexdigest()
    if db.bind.dialect.name=='postgresql':
        number=int.from_bytes(bytes.fromhex(digest[:16]),'big',signed=True)
        db.execute(text('SELECT pg_advisory_xact_lock(:key)'),{'key':number})
    blob=db.scalar(select(FileBlob).where(FileBlob.sha256==digest).with_for_update())
    if not blob:
        blob=FileBlob(sha256=digest,storage_key=uid()+extension,byte_size=len(data))
        db.add(blob)
        db.flush()
    path=settings.storage/blob.storage_key
    if blob.purged or not path.exists():
        settings.storage.mkdir(parents=True,exist_ok=True)
        path.write_bytes(data)
        blob.purged=False
    return blob


def file_path(db, document: Document):
    """Return original-byte path for an authorized upload; permission checking is the caller's responsibility."""
    blob=db.get(FileBlob,document.file_blob_id) if document.file_blob_id else None
    return settings.storage/(blob.storage_key if blob else document.storage_key)


def collect_unused(db):
    """Purge canonical bytes only when no active independent upload uses them; keep referenced blob tombstones."""
    for blob in db.scalars(select(FileBlob).where(FileBlob.purged.is_(False)).with_for_update(skip_locked=True)):
        used=db.scalar(select(Document.id).join(Course,Course.id==Document.course_id).where(
            Document.file_blob_id==blob.id,Document.state!='deleted',Course.deleted.is_(False)).limit(1))
        if not used:
            (settings.storage/blob.storage_key).unlink(missing_ok=True)
            blob.purged=True
    protected=set(db.scalars(select(FileBlob.storage_key))) | set(db.scalars(select(Document.storage_key)))
    root=settings.storage.resolve()
    if root.exists():
        for path in root.iterdir():
            if path.is_file() and not path.is_symlink() and path.resolve().is_relative_to(root) and path.name not in protected and time.time()-path.stat().st_mtime>86400:
                path.unlink()
