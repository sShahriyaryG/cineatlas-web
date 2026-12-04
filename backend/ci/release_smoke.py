"""Read-only checks against a running release image. Usage: python ci/release_smoke.py URL"""
import json
import re
import sys
from urllib.error import HTTPError
from urllib.request import urlopen


def check(origin):
    def get(path):
        with urlopen(origin.rstrip('/') + path, timeout=10) as response:
            return response.headers, response.read()
    for path, state in [('/api/health', 'ok'), ('/api/ready', 'ready')]:
        headers, body = get(path)
        assert json.loads(body)['status'] == state and headers['Cache-Control'] == 'no-store'
    headers, index = get('/recommended')
    assert headers['Cache-Control'] == 'no-cache'
    assert "frame-ancestors 'none'" in headers['Content-Security-Policy']
    asset = re.search(rb'src="(/assets/[^"]+\.js)"', index).group(1).decode()
    headers, code = get(asset)
    assert 'immutable' in headers['Cache-Control'] and code
    for missing in ['/api/unknown-route', '/assets/missing.js', '/openapi.json']:
        try:
            get(missing)
        except HTTPError as exc:
            assert exc.code == 404, (missing, exc.code)
        else:
            raise AssertionError(f'Expected 404 from {missing}')
    print('PASS: release liveness, readiness, SPA navigation, headers, assets and 404s.')


if __name__ == '__main__':
    check(sys.argv[1])
