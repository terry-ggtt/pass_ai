"""Public bundle cache and version metadata regressions, without model calls or student mutations."""
import re
from fastapi.testclient import TestClient
from app.main import app


def test_frontend_html_is_not_cached_and_hashed_assets_are_immutable():
    """The HTML entry must fetch current asset names while versioned public JavaScript remains safely reusable."""
    client=TestClient(app)
    response=client.get('/')
    assert response.status_code==200
    assert response.headers['cache-control']=='no-store'
    script=re.search(r'src="(/assets/[^"]+\.js)"',response.text)[1]
    assert 'immutable' in client.get(script).headers['cache-control']
    version=client.get('/api/v1/frontend-version')
    assert version.status_code==200 and version.headers['cache-control']=='no-store'
    assert set(version.json())=={'build_id'}
    marker=re.search(r'name="passai-build" content="([^"]+)"',response.text)
    assert marker and version.json()['build_id']==marker[1]
