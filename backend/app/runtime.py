"""Bounded request admission, dependency readiness and operator-only queue diagnostics."""
import time
from fastapi import APIRouter,HTTPException
from fastapi.responses import JSONResponse
from redis import Redis
from sqlalchemy import select,func,text
import httpx
from .config import settings
from .sharing_api import DB,USER
from .campus_policy import require_operator
from .models import Job,now

router=APIRouter(prefix='/api/v1',tags=['runtime'])


class RequestLimits:
    """Reject oversized bodies before multipart spooling, including chunked uploads; add safe headers without logging content."""
    def __init__(self,app):
        """Wrap downstream ASGI app; no network or filesystem effects during initialization."""
        self.app=app

    async def __call__(self,scope,receive,send):
        """Admit bounded HTTP scope/receive chunks, send 413 on over-limit streams, and append response security headers."""
        if scope['type']!='http':
            return await self.app(scope,receive,send)
        limit=settings.max_upload_bytes+2*1024*1024 if scope['path'].endswith('/documents') else 10*1024*1024
        headers=dict(scope.get('headers',[]))
        try:
            declared=int(headers.get(b'content-length',b'0'))
        except ValueError:
            declared=0
        if declared>limit:
            return await JSONResponse({'detail':'上传内容超过大小限制，请拆分文件后重试'},status_code=413)(scope,receive,send)
        received=0
        async def bounded_receive():
            """Read one ASGI request chunk; raise 413 before cumulative body exceeds this request's limit."""
            nonlocal received
            message=await receive()
            received+=len(message.get('body',b''))
            if received>limit:
                raise HTTPException(413,'上传内容超过大小限制，请拆分文件后重试')
            return message
        async def secure_send(message):
            """Forward ASGI message with non-content-bearing security headers on response start."""
            if message['type']=='http.response.start':
                message['headers']=list(message.get('headers',[]))+[(b'x-content-type-options',b'nosniff'),(b'referrer-policy',b'strict-origin-when-cross-origin'),
                    (b'content-security-policy',b"default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; font-src 'self' data:; img-src 'self' data: blob:; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'")]
            await send(message)
        await self.app(scope,bounded_receive,secure_send)


@router.get('/ready')
def ready(db:DB):
    """Probe PG/Redis/Qdrant with bounded timeouts; return 503 on dependency failure, never reveal endpoint secrets or raw exceptions."""
    status={}
    try:
        db.execute(text('select 1'))
        status['database']=True
    except Exception:
        status['database']=False
    try:
        status['queue']=bool(Redis.from_url(settings.redis_url,socket_connect_timeout=2,socket_timeout=2).ping())
    except Exception:
        status['queue']=False
    try:
        status['retrieval']=httpx.get(settings.qdrant_url.rstrip('/')+'/readyz',timeout=2).is_success
    except Exception:
        status['retrieval']=False
    healthy=all(status.values())
    return JSONResponse({'status':'ready' if healthy else 'unavailable','checks':status},status_code=200 if healthy else 503)


@router.get('/ops/status')
def status(db:DB,user:USER):
    """Return aggregate queue depth/oldest wait and worker heartbeat to verified operator user, excluding student contents and query text."""
    require_operator(db,user)
    groups=db.execute(select(Job.state,func.count()).group_by(Job.state)).all()
    oldest=db.scalar(select(func.min(Job.created_at)).where(Job.state=='queued'))
    try:
        heartbeat=Redis.from_url(settings.redis_url,socket_connect_timeout=2,socket_timeout=2).get('passai:worker:heartbeat')
    except Exception:
        heartbeat=None
    return {'queue':dict(groups),'oldest_wait_seconds':max(0,(now()-oldest).total_seconds()) if oldest else 0,
        'worker_recent':bool(heartbeat),'checked_at':now().isoformat()}
