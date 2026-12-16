"""Versioned public frontend delivery; never cache the HTML entry point across deployments."""
from hashlib import sha256
from pathlib import Path
import re
from fastapi.staticfiles import StaticFiles


def frontend_version():
    """Return the public build identifier from the fixed bundled HTML path; no filesystem paths or private configuration are exposed."""
    index=Path('frontend/dist/index.html')
    if not index.exists():
        return {'build_id':None}
    html=index.read_text(encoding='utf-8')
    marker=re.search(r'<meta\s+name="passai-build"\s+content="([a-zA-Z0-9-]+)"',html)
    return {'build_id':marker[1] if marker else sha256(html.encode()).hexdigest()[:20]}


class FrontendFiles(StaticFiles):
    """Serve only the configured public bundle, preventing cached HTML from keeping retired JavaScript active."""
    async def get_response(self,path,scope):
        """Return the static response for path/scope with no-store HTML or immutable hashed assets; preserve existing path safety and 404 behavior."""
        response=await super().get_response(path,scope)
        public_path=path.replace('\\','/')
        if response.headers.get('content-type','').startswith('text/html') or public_path in ('','.', 'index.html'):
            response.headers['Cache-Control']='no-store'
        elif re.search(r'(?:^|/)assets/[^/]+-[\w-]{8,}\.(?:js|css|woff2?|ttf)$',public_path):
            response.headers['Cache-Control']='public, max-age=31536000, immutable'
        return response
