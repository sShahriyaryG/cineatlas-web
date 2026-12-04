"""Serve the built web application and validate settings for a public HTTPS origin."""
import re
from ipaddress import ip_address
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import HTTPException
from starlette.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException


def validate_release(origin, secure_cookie, password, forwarded_ips):
    site = urlsplit(origin)
    host = site.hostname or ''
    try:
        address = ip_address(host)
        authority = f'[{host}]' if address.version == 6 else host
    except ValueError:
        if not host or any(not re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?', label)
                           for label in host.split('.')):
            raise ValueError('Specify a valid HTTPS hostname')
        authority = host
    if site.port is not None:
        authority += f':{site.port}'
    if origin != f'https://{authority}' or site.port in (0, 443):
        raise ValueError('Use one canonical HTTPS origin without a path, credentials or default port')
    if secure_cookie.lower() != 'true':
        raise ValueError('Production sessions require secure cookies')
    if not password or password == 'local-dev-only':
        raise ValueError('Set a production database password')
    if '*' in forwarded_ips:
        raise ValueError('Specify trusted proxy addresses explicitly')


class WebAssets(StaticFiles):
    async def get_response(self, path, scope):
        # Keep API errors JSON and prevent the SPA fallback from masking missing assets.
        first = path.split('/', 1)[0]
        if first in {'api', 'docs', 'redoc', 'openapi.json'}:
            raise HTTPException(404)
        try:
            response = await super().get_response(path, scope)
        except StarletteHTTPException as exc:
            if exc.status_code != 404 or first == 'assets' or Path(path).suffix:
                raise
            response = await super().get_response('index.html', scope)
        response.headers['Cache-Control'] = (
            'public, max-age=31536000, immutable' if first == 'assets' else 'no-cache'
        )
        return response


def mount_web(app, directory):
    if not (Path(directory) / 'index.html').is_file():
        raise RuntimeError('Build the frontend before starting the release application')
    app.mount('/', WebAssets(directory=directory), name='web')

    @app.middleware('http')
    async def web_headers(request, call_next):
        response = await call_next(request)
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['Referrer-Policy'] = 'strict-origin-when-cross-origin'
        response.headers['X-Frame-Options'] = 'DENY'
        response.headers['Content-Security-Policy'] = (
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' https: data:; connect-src 'self'; object-src 'none'; "
            "base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
        )
        return response
