from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import event, inspect, text

from app.db import engine, SessionLocal
from app.main import migration_head
from app.models import Movie, Watchlist
from app.release import mount_web, validate_release
from test_api import headers


def test_readiness_distinguishes_stale_schema_from_liveness(client):
    with engine.begin() as conn:
        conn.execute(text('CREATE TABLE alembic_version (version_num VARCHAR(32))'))
    try:
        for rev, expected in [('0016_personalized_discovery', 503), (migration_head(), 200)]:
            with engine.begin() as conn:
                conn.execute(text('DELETE FROM alembic_version'))
                conn.execute(text('INSERT INTO alembic_version VALUES (:rev)'), {'rev': rev})
            response = client.get('/api/ready')
            assert response.status_code == expected
            assert response.headers['cache-control'] == 'no-store'
            assert client.get('/api/health').json() == {'status':'ok'}
    finally:
        with engine.begin() as conn:
            conn.execute(text('DROP TABLE alembic_version'))
    assert client.get('/api/ready').status_code == 503


@pytest.mark.parametrize('origin,cookie,password,proxy', [
    ('http://cinema.example', 'true', 'test-only', '127.0.0.1'),
    ('https://cinema.example/path', 'true', 'test-only', '127.0.0.1'),
    ('https://*.example', 'true', 'test-only', '127.0.0.1'),
    ('https://cinema.example', 'false', 'test-only', '127.0.0.1'),
    ('https://cinema.example', 'true', 'local-dev-only', '127.0.0.1'),
    ('https://cinema.example', 'true', 'test-only', '*'),
])
def test_release_rejects_invalid_settings(origin, cookie, password, proxy):
    with pytest.raises(ValueError):
        validate_release(origin, cookie, password, proxy)
    validate_release('https://cinema.example:8443', 'true', 'test-only', '127.0.0.1')


def test_web_shell_preserves_api_and_asset_errors(tmp_path):
    (tmp_path/'index.html').write_text('index')
    (tmp_path/'assets').mkdir()
    (tmp_path/'assets'/'app-123.js').write_text('export {}')
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    mount_web(app, tmp_path)
    with TestClient(app) as web:
        assert web.get('/movies/1').text == 'index'
        assert web.get('/').headers['cache-control'] == 'no-cache'
        assert web.get('/assets/app-123.js').headers['cache-control'].endswith('immutable')
        for path in ('/api/missing', '/assets/missing.js', '/openapi.json'):
            assert web.get(path).status_code == 404
        assert web.post('/movies/1').status_code == 405


def test_watchlist_and_discovery_batch_movie_ratings(client):
    auth = headers(client)
    uid = client.get('/api/auth/me', headers=auth).json()['id']
    def seed(start, end):
        with SessionLocal.begin() as db:
            for i in range(start, end):
                movie = Movie(title=f'Cinema {i}', year=2020)
                db.add(movie)
                db.flush()
                db.add(Watchlist(user_id=uid, movie_id=movie.id))

    def measure(path):
        statements = []
        def record(conn, cursor, statement, params, context, many):
            if statement.lstrip().upper().startswith('SELECT'):
                statements.append(statement.lower())
        event.listen(engine, 'before_cursor_execute', record)
        try:
            response = client.get('/api/me/' + path, headers=auth)
            assert response.status_code == 200 and response.json()
        finally:
            event.remove(engine, 'before_cursor_execute', record)
        assert sum('avg(ratings.score)' in s for s in statements) == 1
        return len(statements)

    seed(0, 1)
    one = [measure(path) for path in ('watchlist','recommendations')]
    seed(1, 32)
    assert [measure(path) for path in ('watchlist','recommendations')] == one
    assert 'ix_ratings_movie_id' in {i['name'] for i in inspect(engine).get_indexes('ratings')}
