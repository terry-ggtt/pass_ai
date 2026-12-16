"""Local operator-only role bootstrap and privacy maintenance; never exposes a self-promotion API."""
import argparse
from sqlalchemy import select
from app.db import SessionLocal
from app.models import User
from app.identity_service import audit,expire_reviews
from app.assets import collect_unused


def main():
    """Parse explicit operator CLI action, grant/revoke a registered account role or run idempotent privacy cleanup."""
    parser=argparse.ArgumentParser()
    parser.add_argument('action',choices=['grant','revoke','maintain'])
    parser.add_argument('--email')
    args=parser.parse_args()
    with SessionLocal() as db:
        if args.action=='maintain':
            expire_reviews(db)
            collect_unused(db)
            db.commit()
            print('Expired credentials and unused originals processed')
            return
        if not args.email:
            parser.error('--email is required')
        user=db.scalar(select(User).where(User.email==args.email.lower()).with_for_update())
        if not user:
            parser.error('Register the intended account first; no account is created automatically')
        user.is_admin=args.action=='grant'
        audit(db,user.id,'operator_role_change',user.id,{'enabled':user.is_admin,'origin':'local_operator_cli'})
        db.commit()
        print('Role updated for account ID',user.id,'enabled',user.is_admin)


if __name__=='__main__':
    main()
