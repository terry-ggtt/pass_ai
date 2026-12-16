"""Container health probe for the durable task loop, never requiring access to student contents."""
from redis import Redis
from app.config import settings


def main():
    """Exit successfully only when the worker renewed its Redis heartbeat within its TTL."""
    if not Redis.from_url(settings.redis_url,socket_connect_timeout=2,socket_timeout=2).exists('passai:worker:heartbeat'):
        raise SystemExit(1)


if __name__=='__main__':
    main()
