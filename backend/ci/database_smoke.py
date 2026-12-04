"""Exercise real Alembic migrations and API against an EMPTY, disposable database.

Run from backend/ as python -m ci.database_smoke --require-postgresql.
Unlike pytest, this script never invokes the SQLite-resetting test fixture.
"""
import argparse
import os

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import inspect, text


def checked_json(response, expected_status=200):
    assert response.status_code == expected_status, response.text
    return response.json()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--require-postgresql', action='store_true')
    args = parser.parse_args()
    if not os.environ.get('DATABASE_URL'):
        raise SystemExit('Set DATABASE_URL explicitly to an empty, disposable CI database.')

    from app.db import Base, SessionLocal, engine
    from app import models
    from app.models import MovieCredit, Person, User, MovieMetadataOverride
    from fastapi.testclient import TestClient

    if args.require_postgresql and engine.dialect.name != 'postgresql':
        raise SystemExit('The PostgreSQL CI check must use a real PostgreSQL database.')
    if inspect(engine).get_table_names():
        raise SystemExit('Refusing to run against a non-empty database. Use a fresh CI database.')

    config = Config('alembic.ini')
    # Stage a pre-normalization record, then verify the real 0003 backfill.
    command.upgrade(config, '0002_movie_sources')
    with engine.begin() as conn:
        movie_id = conn.execute(text('''
            INSERT INTO movies (title, year, genres, synopsis, poster_url, runtime, language, country)
            VALUES (:title, 2020, :genres, :synopsis, '', 100, 'English', 'France') RETURNING id
        '''), {'title': 'CI Legacy Film', 'genres': 'Sci-Fi, Drama, science fiction film',
               'synopsis': 'A twist in the story'}).scalar_one()
    command.upgrade(config, '0009_admin_audit')
    with engine.begin() as conn:
        legacy_user_id = conn.execute(text("INSERT INTO users (username,email,password_hash,role,bio,is_active,created_at) VALUES ('legacy_profile','legacy-profile@example.org','not-a-login-hash','member','Existing private biography',true,CURRENT_TIMESTAMP) RETURNING id")).scalar_one()
    command.upgrade(config, '0010_community_profiles')
    with engine.begin() as conn:
        conn.execute(text('INSERT INTO watchlist (user_id,movie_id) VALUES (:user,:film)'), {'user':legacy_user_id,'film':movie_id})
    command.upgrade(config, '0011_personal_collections')
    with engine.connect() as conn:
        assert conn.execute(text('SELECT COUNT(*) FROM watchlist WHERE user_id=:user AND movie_id=:film'), {'user':legacy_user_id,'film':movie_id}).scalar_one() == 1
        assert conn.execute(text('SELECT COUNT(*) FROM watched_films')).scalar_one() == 0
        assert conn.execute(text('SELECT COUNT(*) FROM collections')).scalar_one() == 0
        old = conn.execute(text('SELECT display_name, profile_public, avatar, bio FROM users WHERE id=:id'), {'id':legacy_user_id}).one()
        assert tuple(old) == ('', False, None, 'Existing private biography')
    # Preserve pre-social library records and profile visibility across 0012.
    with engine.begin() as conn:
        legacy_collection = conn.execute(text("INSERT INTO collections (user_id,title,description,is_public,created_at) VALUES (:user,'Legacy collection','Keep me',false,CURRENT_TIMESTAMP) RETURNING id"), {'user':legacy_user_id}).scalar_one()
        conn.execute(text('INSERT INTO collection_films (collection_id,movie_id,position,added_at) VALUES (:cid,:film,0,CURRENT_TIMESTAMP)'), {'cid':legacy_collection,'film':movie_id})
        conn.execute(text('INSERT INTO watched_films (user_id,movie_id,added_at) VALUES (:user,:film,CURRENT_TIMESTAMP)'), {'user':legacy_user_id,'film':movie_id})
    command.upgrade(config, '0012_social_connections')
    with engine.begin() as conn:
        legacy_review = conn.execute(text("INSERT INTO reviews (user_id,movie_id,title,body,spoiler,hidden,created_at) VALUES (:user,:film,'Legacy review','Preserve existing review',true,false,CURRENT_TIMESTAMP) RETURNING id"), {'user':legacy_user_id,'film':movie_id}).scalar_one()
        legacy_report = conn.execute(text("INSERT INTO reports (user_id,review_id,reason,status) VALUES (:user,:review,'Existing report','dismissed') RETURNING id"), {'user':legacy_user_id,'review':legacy_review}).scalar_one()
    command.upgrade(config, '0013_community_interactions')
    with engine.begin() as conn:
        legacy_comment = conn.execute(text("INSERT INTO review_comments (review_id,user_id,body,spoiler,hidden,deleted,created_at) VALUES (:review,:user,'Existing comment',true,false,false,CURRENT_TIMESTAMP) RETURNING id"), {'review':legacy_review,'user':legacy_user_id}).scalar_one()
    command.upgrade(config, '0014_activity_notifications')
    with engine.begin() as conn:
        conn.execute(text('INSERT INTO activity_preferences (user_id,social,reactions,comments,share_reviews,share_collections) VALUES (:id,true,false,true,true,false)'), {'id': legacy_user_id})
    command.upgrade(config, '0015_activity_audience')
    command.upgrade(config, '0016_personalized_discovery')
    # Recreate the actual 0.8 catalog schema even when 0001 uses current metadata.
    with engine.begin() as conn:
        conn.execute(text('DROP INDEX IF EXISTS ix_ratings_movie_id'))
    command.upgrade(config, 'head')
    with engine.connect() as conn:
        assert conn.execute(text('SELECT body FROM review_comments WHERE id=:id'), {'id':legacy_comment}).scalar_one()=='Existing comment'
        assert tuple(conn.execute(text('SELECT reactions,share_reviews,include_followers FROM activity_preferences WHERE user_id=:id'), {'id':legacy_user_id}).one()) == (False, True, False)
        for table in ('notifications','activity_events'):
            assert conn.execute(text('SELECT COUNT(*) FROM '+table)).scalar_one()==0
        assert tuple(conn.execute(text('SELECT profile_public,allow_friend_requests,relationships_public FROM users WHERE id=:id'), {'id':legacy_user_id}).one()) == (False,True,False)
        assert conn.execute(text('SELECT COUNT(*) FROM collection_films WHERE collection_id=:cid AND movie_id=:film'), {'cid':legacy_collection,'film':movie_id}).scalar_one()==1
        assert conn.execute(text('SELECT COUNT(*) FROM watched_films WHERE user_id=:user AND movie_id=:film'), {'user':legacy_user_id,'film':movie_id}).scalar_one()==1
        assert tuple(conn.execute(text('SELECT title,body,spoiler,hidden FROM reviews WHERE id=:id'),{'id':legacy_review}).one()) == ('Legacy review','Preserve existing review',True,False)
        assert conn.execute(text('SELECT status FROM reports WHERE id=:id'),{'id':legacy_report}).scalar_one()=='dismissed'
        for table in ('user_follows','friendships','person_follows','user_blocks','review_reactions','comment_reactions','comment_reports'):
            assert conn.execute(text('SELECT COUNT(*) FROM '+table)).scalar_one()==0
    command.upgrade(config, 'head')  # A repeated upgrade is a no-op.

    # Inspect before starting FastAPI: its development lifespan calls create_all.
    with engine.connect() as conn:
        expected_head = ScriptDirectory.from_config(config).get_current_head()
        assert MigrationContext.configure(conn).get_current_revision() == expected_head
    schema = inspect(engine)
    for name, table in Base.metadata.tables.items():
        actual = {col['name'] for col in schema.get_columns(name)}
        assert set(table.columns.keys()) == actual, f'Column mismatch: {name}'
    assert 'ix_ratings_movie_id' in {i['name'] for i in schema.get_indexes('ratings')}
    command.check(config)
    print('PASS: migration chain reaches head, repeats safely, and matches model metadata.', flush=True)

    with SessionLocal() as db:
        person = Person(name='CI Example Director', biography='Synthetic test data')
        db.add(person)
        db.flush()
        person_id = person.id
        db.add(MovieCredit(movie_id=movie_id, person_id=person_id, role='director', character=''))
        db.commit()

    from app.main import app
    with TestClient(app) as client:
        assert checked_json(client.get('/api/health')) == {'status': 'ok'}
        movie = checked_json(client.get(f'/api/movies/{movie_id}'))
        assert movie['title'] == 'CI Legacy Film'
        assert movie['synopsis'] == 'A twist in the story'
        assert movie['genres'] == ['Drama', 'Science Fiction']
        assert movie['language'] == 'English' and movie['country'] == 'France'
        assert movie['production_countries'] == ['France']
        assert movie['unspecified_languages'] == ['English'] and movie['original_language'] is None
        assert checked_json(client.get('/api/movies', params={'q': 'twi'}))['total'] == 0
        assert checked_json(client.get('/api/movies', params={'q': 'twi', 'mode': 'synopsis'}))['total'] == 1
        assert checked_json(client.get('/api/movies', params={'q': 'Example Director', 'mode': 'director'}))['total'] == 1
        assert checked_json(client.get('/api/movies', params={'genres': ['Drama', 'Sci-Fi']}))['total'] == 1
        assert checked_json(client.get(f'/api/persons/{person_id}'))['credits'][0]['movie_id'] == movie_id
        result = checked_json(client.post('/api/auth/register', json={
            'username': 'ci_member', 'email': 'ci-member@example.org',
            'password': 'synthetic-test-password-123',
        }), 201)
        headers = {'Authorization': 'Bearer ' + result['token']}
        profile_path = f"/api/community/members/{result['user']['id']}"
        assert client.get(profile_path).status_code == 404
        assert checked_json(client.get('/api/me/profile', headers=headers))['profile_public'] is False
        checked_json(client.patch('/api/me/profile', headers=headers, json={'display_name':'CI Profile','bio':'Community smoke','profile_public':True}))
        assert checked_json(client.get(profile_path))['display_name'] == 'CI Profile'
        assert checked_json(client.get('/api/community/members', params={'q':'CI Profile'}))['total'] == 1
        assert client.get(f'/api/community/members/{legacy_user_id}').status_code == 404
        rated = checked_json(client.put(f'/api/movies/{movie_id}/rating', json={'score': 9}, headers=headers))
        assert rated['average_rating'] == 9 and rated['rating_count'] == 1
        personal = checked_json(client.get('/api/me/ratings', headers=headers))
        assert [(m['id'],m['my_score']) for m in personal] == [(movie_id,9)]
        assert checked_json(client.get('/api/movies', params={'rating_min': 8}))['total'] == 1
        checked_json(client.put(f'/api/me/watchlist/{movie_id}', headers=headers))
        assert len(checked_json(client.get('/api/me/watchlist', headers=headers))) == 1
        collection = checked_json(client.post('/api/me/collections', headers=headers, json={'title':'CI Collection','is_public':True}),201)
        cid = collection['id']; collection_path = f'/api/me/collections/{cid}'
        checked_json(client.put(f'{collection_path}/films/{movie_id}', headers=headers))
        checked_json(client.put(f'{collection_path}/films/{movie_id}', headers=headers))
        checked_json(client.put(f'/api/me/watched/{movie_id}', headers=headers))
        assert checked_json(client.get('/api/me/watched', headers=headers))['total'] == 1
        assert checked_json(client.get('/api/me/watchlist', headers=headers))[0]['id'] == movie_id
        assert checked_json(client.get(f'/api/community/collections/{cid}/films'))['total'] == 1
        assert checked_json(client.get(profile_path+'/collections'))[0]['id'] == cid
        checked_json(client.patch('/api/me/profile', headers=headers, json={'display_name':'CI Profile','bio':'Community smoke','profile_public':False}))
        assert client.get(f'/api/community/collections/{cid}').status_code == 404
        assert client.get(f'/api/community/collections/{cid}/films').status_code == 404
        assert checked_json(client.get(collection_path, headers=headers))['count'] == 1
        assert client.delete(collection_path+'?confirmation=DELETE', headers=headers).status_code == 204
        assert checked_json(client.get('/api/me/watched', headers=headers))['total'] == 1
        assert checked_json(client.get('/api/me/watchlist', headers=headers))[0]['id'] == movie_id
        checked_json(client.patch('/api/me/profile', headers=headers, json={'display_name':'CI Profile','bio':'Community smoke','profile_public':True}))
        print('PASS: watched and collection independence, public privacy, deletion and watchlist preservation.', flush=True)
        peer = checked_json(client.post('/api/auth/register',json={'username':'ci_social_peer','email':'ci-social-peer@example.org','password':'synthetic-social-password-123'}),201)
        peer_headers={'Authorization':'Bearer '+peer['token']}; peer_id=peer['user']['id']; owner_id=result['user']['id']
        checked_json(client.patch('/api/me/profile',headers=peer_headers,json={'display_name':'Social peer','bio':'','profile_public':True}))
        target=f'/api/me/social/members/{peer_id}'; reverse=f'/api/me/social/members/{owner_id}'
        for action in ('follow','follow','request'):
            checked_json(client.post(target,headers=headers,json={'action':action}))
        assert {n['kind'] for n in checked_json(client.get('/api/me/notifications',headers=peer_headers))['items']}=={'follow','friend_request'}
        assert checked_json(client.get('/api/me/notifications/count',headers=peer_headers))['unread']==2
        assert client.post(target,headers=headers,json={'action':'accept'}).status_code==409
        checked_json(client.post(reverse,headers=peer_headers,json={'action':'accept'}))
        assert checked_json(client.get('/api/me/social/lists/friends',headers=headers))['items'][0]['id']==peer_id
        assert checked_json(client.get('/api/me/social/lists/following',headers=headers))['total']==1
        assert checked_json(client.get(f'/api/community/members/{peer_id}/social'))['counts'] is None
        checked_json(client.patch('/api/me/social/preferences',headers=peer_headers,json={'allow_friend_requests':True,'relationships_public':True}))
        assert checked_json(client.get(f'/api/community/members/{peer_id}/social'))['counts']['followers']==0
        checked_json(client.patch('/api/me/social/preferences',headers=headers,json={'allow_friend_requests':True,'relationships_public':True}))
        assert checked_json(client.get(f'/api/community/members/{peer_id}/social'))['counts']['followers']==1
        checked_json(client.put(f'/api/me/social/people/{person_id}',headers=headers))
        assert checked_json(client.get('/api/me/social/lists/people',headers=headers))['items'][0]['id']==person_id
        checked_json(client.post(target,headers=headers,json={'action':'block'}))
        assert client.get(f'/api/community/members/{peer_id}',headers=headers).status_code==404
        assert client.get(f'/api/community/members/{owner_id}',headers=peer_headers).status_code==404
        assert checked_json(client.get('/api/me/social/lists/friends',headers=headers))['total']==0
        assert checked_json(client.get('/api/me/social/lists/following',headers=headers))['total']==0
        assert client.post(reverse,headers=peer_headers,json={'action':'follow'}).status_code==404
        checked_json(client.post(target,headers=headers,json={'action':'unblock'}))
        assert checked_json(client.get('/api/me/social/lists/friends',headers=headers))['total']==0
        print('PASS: social relationship lifecycle, privacy, block cleanup and catalog-person following.',flush=True)
        # Exercise the new interactions using the migrated schema and separate accounts.
        activity_prefs=checked_json(client.get('/api/me/activity/preferences',headers=headers))
        assert activity_prefs==dict(social=True,reactions=True,comments=True,share_reviews=False,share_collections=False,include_followers=False)
        activity_prefs['share_reviews']=True
        checked_json(client.patch('/api/me/activity/preferences',headers=headers,json=activity_prefs))
        checked_json(client.post(reverse,headers=peer_headers,json={'action':'follow'}))
        review=checked_json(client.post(f'/api/movies/{movie_id}/reviews',headers=headers,json={'title':'CI interaction review','body':'A meaningful review'}),201)['id']
        assert checked_json(client.get('/api/me/activity',headers=peer_headers))['total'] == 0
        activity_prefs['include_followers'] = True
        checked_json(client.patch('/api/me/activity/preferences',headers=headers,json=activity_prefs))
        assert checked_json(client.get('/api/me/activity',headers=peer_headers))['items'][0]['href']==f'/movies/{movie_id}'
        assert checked_json(client.put(f'/api/reviews/{review}/reaction',headers=peer_headers,json={'value':'like'}))['likes']==1
        assert 'review_like' in {n['kind'] for n in checked_json(client.get('/api/me/notifications',headers=headers))['items']}
        checked_json(client.post('/api/me/notifications/read-all',headers=headers))
        assert checked_json(client.get('/api/me/notifications/count',headers=headers))['unread']==0
        comment=checked_json(client.post(f'/api/reviews/{review}/comments',headers=peer_headers,json={'body':'A comment','spoiler':True}),201)['id']
        reply=checked_json(client.post(f'/api/reviews/{review}/comments',headers=headers,json={'body':'A reply','parent_id':comment}),201)['id']
        checked_json(client.put(f'/api/comments/{comment}/reaction',headers=headers,json={'value':'dislike'}))
        assert client.delete(f'/api/comments/{comment}',headers=peer_headers).status_code==204
        tree=checked_json(client.get(f'/api/reviews/{review}/comments'))['items'][0]
        assert tree['deleted'] and tree['replies'][0]['id']==reply
        assert checked_json(client.get('/api/me/reviews',headers=headers))['total']==1
        checked_json(client.post(target,headers=headers,json={'action':'block'}))
        assert client.get(f'/api/reviews/{review}/comments',headers=peer_headers).status_code==404
        checked_json(client.post(target,headers=headers,json={'action':'unblock'}))
        assert client.delete(f'/api/reviews/{review}',headers=headers).status_code==204
        assert checked_json(client.get('/api/me/activity',headers=peer_headers))['total']==0
        assert checked_json(client.get('/api/me/notifications',headers=headers))['total']==0
        print('PASS: existing review preservation, reactions, replies, blocking and cleanup.',flush=True)
        sessions = checked_json(client.get('/api/auth/sessions', headers=headers))
        assert len(sessions) == 1 and sessions[0]['current'] is True
        # First verify the normal member cannot directly alter catalog metadata.
        metadata_path = f'/api/movies/{movie_id}/metadata'
        assert client.patch(metadata_path, json={'original_language':'English'}, headers=headers).status_code == 403
        # Promote the disposable account to exercise admin endpoints; role is
        # checked on every request so no new token is required.
        with SessionLocal() as db:
            db.get(User,result['user']['id']).role='admin'; db.commit()
        enriched=checked_json(client.patch(metadata_path,headers=headers,json={
            'original_language':'English','spoken_languages':['English','French'],
            'production_countries':['France','Canada'],'tags':['Fixture'],
            'certifications':[{'country':'Canada','rating':'PG'}],
            'quotes':[{'quote':'Synthetic CI quotation','spoiler':True}]
        }))
        assert enriched['original_language']=='English' and enriched['unspecified_languages']==[]
        assert enriched['production_countries']==['Canada','France'] and enriched['certifications'][0]['rating']=='PG'
        assert enriched['quotes'][0]['spoiler'] is True
        assert checked_json(client.patch(metadata_path,headers=headers,json={'quotes':[]}))['quotes']==[]
        with SessionLocal() as db:
            assert db.get(MovieMetadataOverride,(movie_id,'quotes')) is not None
        person_meta=checked_json(client.patch(f'/api/persons/{person_id}/metadata',headers=headers,json={
            'birthday':'1980-01-01','birthplace':'Synthetic City','nationalities':['Canada']
        }))
        assert person_meta['birthday']=='1980-01-01' and person_meta['nationalities']==['Canada']
        checked_json(client.post(f'/api/movies/{movie_id}/credits',headers=headers,json={'person_id':person_id,'role':'composer'}),201)
        assert {c['role'] for c in checked_json(client.get(f'/api/persons/{person_id}'))['credits']}=={'director','composer'}
        directory = checked_json(client.get('/api/directory/people',params={'role':'composer'}))
        assert directory['items'][0]['id'] == person_id and directory['items'][0]['film_count'] == 1
        assert set(directory['items'][0]['roles']) == {'director','composer'}
        metadata = checked_json(client.get(metadata_path))
        english = next(x for x in metadata['classifications']['languages'] if x['kind']=='original')
        language_page = checked_json(client.get('/api/directory/classifications/languages',params={'q':'English'}))
        assert language_page['items'][0]['film_count'] == 1  # original + spoken is not two films
        film_page = checked_json(client.get(f'/api/directory/classifications/languages/{english["id"]}'))
        options=checked_json(client.get('/api/directory/filter-options'))
        country=next(x['id'] for x in options['countries'] if x['name']=='France')
        tag=next(x['id'] for x in options['tags'] if x['name']=='Fixture')
        params={'q':'Legacy Film','country_ids':[country],'tag_ids':[tag],'language_ids':[english['id']]}
        assert checked_json(client.get('/api/movies',params=params))['total']==1
        scoped=f'/api/directory/classifications/languages/{english["id"]}'
        assert checked_json(client.get(scoped,params=params))['total']==1
        assert checked_json(client.get(scoped,params={'q':'not a matching title'}))['total']==0
        genre_id=metadata['classifications']['genres'][0]['id']
        combined={'genre_ids':[genre_id],'credit':[f'{person_id}:composer'],'runtime_min':1, 'exclude_tag_ids':[tag]}
        assert checked_json(client.get(scoped,params=combined))['total']==0
        # Certification matching must use the same country and rating row.
        certs=checked_json(client.get('/api/directory/certification-options'))
        canada=next(x['country_id'] for x in certs if x['country']=='Canada' and x['rating']=='PG')
        assert checked_json(client.get(scoped,params={'credit':[f'{person_id}:director'],'certification_country':canada,'certification_rating':'PG'}))['total']==1
        assert checked_json(client.get(scoped,params={'exclude_credit':[f'{person_id}:composer']}))['total']==0
        assert checked_json(client.get('/api/directory/people',params={'sort':'count_desc','role':'director'}))['items'][0]['id']==person_id
        assert checked_json(client.get('/api/search',params={'q':'CI Legacy Film'}))['films']['items'][0]['id']==movie_id
        assert checked_json(client.get('/api/search',params={'q':'Example Director'}))['people']['items'][0]['id']==person_id
        assert film_page['total'] == 1 and film_page['items'][0]['id'] == movie_id
        assert film_page['items'][0]['average_rating'] == 9
        # Use a distinct editor identity and the existing administrator for review.
        contributor=checked_json(client.post('/api/auth/register',json={
            'username':'ci_editor','email':'ci-editor@example.org','password':'synthetic-editor-password-123'}),201)
        editor_headers={'Authorization':'Bearer '+contributor['token']}
        with SessionLocal() as db:
            db.get(User,contributor['user']['id']).role='editor';db.commit()
        baseline=checked_json(client.get(f'/api/editor/catalog/movie/{movie_id}',headers=editor_headers))
        draft=checked_json(client.post('/api/me/contributions',headers=editor_headers,json={
            'entity':'movie','target_id':movie_id,'baseline':baseline,'reason':'Synthetic correction',
            'changes':{'core':{'runtime':105},'metadata':{'tags':['Fixture','Editorial']}}}),201)
        identity=draft['id']
        assert checked_json(client.get('/api/admin/contributions',headers=headers))['total']==0
        pending=checked_json(client.post(f'/api/me/contributions/{identity}/submit',headers=editor_headers,json={'version':draft['version']}))
        assert checked_json(client.get(f'/api/movies/{movie_id}'))['runtime']==100
        assert client.post(f'/api/admin/contributions/{identity}/review',headers=editor_headers,json={'version':pending['version'],'decision':'approved'}).status_code==403
        published=checked_json(client.post(f'/api/admin/contributions/{identity}/review',headers=headers,json={'version':pending['version'],'decision':'approved'}))
        assert published['status']=='approved' and published['result_id']==movie_id
        assert checked_json(client.get(f'/api/movies/{movie_id}'))['runtime']==105
        assert checked_json(client.get(metadata_path))['tags']==['Editorial','Fixture']
        print('PASS: private draft, transactional editorial submission, authorization and publication.',flush=True)
        # Admin Studio smoke: persistent audit migration, direct metadata publication,
        # classification reconciliation and role restrictions on the migrated schema.
        assert checked_json(client.get('/api/admin/overview',headers=headers))['movies']>=1
        new_person=checked_json(client.post('/api/admin/catalog/person',headers=headers,json={
            'changes':{'core':{'name':'CI Admin New Person'},'metadata':{'birthday':'1990-01-01'}}}),201)
        assert checked_json(client.get(f'/api/persons/{new_person["id"]}'))['name']=='CI Admin New Person'
        first=checked_json(client.post('/api/admin/classifications/tags',headers=headers,json={'name':'CI Merge Source'}),201)
        target=checked_json(client.post('/api/admin/classifications/tags',headers=headers,json={'name':'CI Merge Destination'}),201)
        checked_json(client.post(f'/api/admin/classifications/tags/{first["id"]}/merge',headers=headers,json={
            'target_id':target['id'],'confirmation':'MERGE'}))
        assert checked_json(client.get('/api/admin/audit',headers=headers))['total']>=4
        assert client.get('/api/admin/audit',headers=editor_headers).status_code==403
        print('PASS: admin catalog publication, classification merge, audit persistence and permissions.',flush=True)
        assert client.post('/api/auth/logout', headers=headers).status_code == 204
        assert client.get('/api/auth/me', headers=headers).status_code == 401
    # Exercise enrichment on the migrated database without HTTP or secrets.
    from app.enrichment_v2 import enrich_linked
    from app.models import Movie, MovieSource, PersonSource, PersonEnrichmentField, MovieEnrichmentField
    from app.metadata import movie_metadata_out, person_metadata_out
    from sqlalchemy import select, func

    class FixtureProvider:
        poster_base='https://image.tmdb.org/t/p/w500'
        profile_base='https://image.tmdb.org/t/p/w185'
        languages={'en':'English'}
        countries={'CA':'Canada'}
        def configuration(self): pass
        def linked_movie(self, external):
            return {'id':int(external),'imdb_id':'tt0000007','release_date':'2020-01-01',
                    'original_language':'en','production_countries':[{'iso_3166_1':'CA'}],
                    'credits':{'cast':[{'id':42,'name':'CI Synthetic Actor','character':'Fixture'}],'crew':[]}}
        def linked_person(self, external):
            return {'id':int(external),'biography':'Fixture biography','profile_path':'/fixture.jpg'}

    with SessionLocal() as db:
        film=Movie(title='Synthetic enrichment film',year=2020)
        db.add(film); db.flush(); fid=film.id
        db.add_all([MovieSource(source='tmdb',external_id='7',movie_id=fid),
                    MovieSource(source='imdb',external_id='tt0000007',movie_id=fid)])
        db.commit()
        r=enrich_linked(db,FixtureProvider())
        assert r.matched==1 and r.person_fields_filled==2
        db.rollback()
        assert db.scalar(select(func.count()).select_from(PersonEnrichmentField))==0
        assert movie_metadata_out(db,db.get(Movie,fid))['original_language'] is None
        enrich_linked(db,FixtureProvider(),dry_run=False); db.commit()
        assert movie_metadata_out(db,db.get(Movie,fid))['production_countries']==['Canada']
        pid=db.get(PersonSource,('tmdb','42')).person_id
        assert person_metadata_out(db,db.get(Person,pid))['profile_url'].endswith('/fixture.jpg')
        assert db.get(PersonEnrichmentField,(pid,'biography','tmdb')) is not None
        assert db.get(MovieEnrichmentField,(fid,'production_countries','tmdb')) is not None
        r=enrich_linked(db,FixtureProvider(),dry_run=False); db.commit()
        assert r.fields_filled==r.person_fields_filled==r.credits_created==0
    print('PASS: extended enrichment preview rollback, import provenance and idempotency.', flush=True)
    print('PASS: legacy language/country backfill, metadata permissions, manual overrides and extended credit roles.', flush=True)
    print('PASS: durable session creation and revocation.', flush=True)
    print('PASS: legacy genre backfill, title/synopsis/director search, filmography, auth, rating and watchlist.', flush=True)
    from io import StringIO
    from app.catalog_sync import sync_snapshot
    source = 'film,title,year,genres,runtime\nQ889977,Sync fixture,2001,Adventure,100\n'
    with SessionLocal.begin() as db:
        assert sync_snapshot(db, StringIO(source), apply=True).inserted == 1
    with SessionLocal.begin() as db:
        assert sync_snapshot(db, StringIO(source.replace(',100', ',101')), apply=True).updated == 1
    with TestClient(app) as client:
        extra = checked_json(client.post('/api/auth/register',json={'username':'discovery_ci','email':'discovery@example.org','password':'discovery-test-passphrase'}),201)
        owner = {'Authorization': 'Bearer ' + extra['token']}
        genres = checked_json(client.get('/api/me/favorite-genres',headers=owner))
        chosen = next(g['id'] for g in genres if g['name']=='Adventure')
        checked_json(client.put('/api/me/favorite-genres',headers=owner,json={'genre_ids':[chosen]}))
        picks = checked_json(client.get('/api/me/recommendations',headers=owner))
        assert any(p['title']=='Sync fixture' and p['runtime']==101 and 'favorite genres' in p['recommendation_reason'] for p in picks)
    print('PASS: snapshot sync, persisted favorites and personalized suggestions on the migrated schema.',flush=True)
    engine.dispose()


if __name__ == '__main__':
    main()
