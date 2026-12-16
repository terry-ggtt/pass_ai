"""Apply migrations and add missing official school directory metadata, without creating administrators or guessing domains."""
from alembic import command
from alembic.config import Config
from sqlalchemy import select
from app.db import SessionLocal
from app.models import University
from app.course_options import catalogue


def import_schools():
    """Add only absent authoritative catalogue codes; preserve every existing operator-maintained institution and all domain/identity records."""
    with SessionLocal() as db:
        existing=set(db.scalars(select(University.code)))
        rows=[University(code=source['code'],name=source['name'],type=source['level'],region=source['province'])
            for source in catalogue()['schools'] if source['code'] not in existing]
        db.add_all(rows)
        db.commit()
    print('Missing official institutions added:',len(rows))


def main():
    """Initialize a configured application database forward-only, then import official metadata idempotently; never create default passwords/roles."""
    command.upgrade(Config('alembic.ini'),'head')
    import_schools()


if __name__=='__main__':
    main()
