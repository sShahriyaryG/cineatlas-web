from app.catalog import set_movie_genres
from app.db import SessionLocal
from app.models import Movie, MovieCredit, Person, PersonFollow
from test_api import headers

PICKS = '/api/me/recommendations'
FAVORITES = '/api/me/favorite-genres'


def catalog(genres):
    with SessionLocal.begin() as db:
        for i, genre in enumerate(genres):
            movie = Movie(title=f'Film {i+1}', year=2000+i)
            set_movie_genres(db, movie, genre)
            db.add(movie)


def picks(client, h, mix=0):
    response = client.get(PICKS, headers=h, params={'mix':mix})
    assert response.status_code == 200
    return response.json()


def test_favorites_are_private_and_reject_invalid_replacement(client):
    catalog(['Drama','Comedy'])
    a = headers(client)
    b = headers(client,'second','second@example.org')
    assert client.get(FAVORITES).status_code == 401
    assert client.get(PICKS).status_code == 401
    comedy = next(g['id'] for g in client.get(FAVORITES,headers=a).json() if g['name']=='Comedy')
    assert client.put(FAVORITES,headers=a,json={'genre_ids':[comedy]}).status_code == 200
    assert client.put(FAVORITES,headers=a,json={'genre_ids':[99999]}).status_code == 422
    assert picks(client,a)[0]['id'] == 2
    assert 'favorite genres' in picks(client,a)[0]['recommendation_reason']
    assert all(not g['selected'] for g in client.get(FAVORITES,headers=b).json())
    assert client.put(FAVORITES,headers=a,json={'genre_ids':[]}).status_code == 200
    assert all(not g['selected'] for g in client.get(FAVORITES,headers=a).json())


def test_watched_and_ratings_affect_rank_and_exclusions(client):
    catalog(['Drama','Drama','Comedy','Comedy','Western'])
    a = headers(client)
    assert client.put('/api/me/watched/1',headers=a).status_code == 200
    assert client.put('/api/movies/3/rating',headers=a,json={'score':2}).status_code == 200
    rows = picks(client,a)
    assert [r['id'] for r in rows] == [2,5,4]
    assert 'viewing history' in rows[0]['recommendation_reason']
    assert client.delete('/api/me/watched/3',headers=a).status_code == 200
    assert 3 not in [r['id'] for r in picks(client,a)]


def test_followed_person_counts_once_across_roles(client):
    catalog(['Comedy','Drama'])
    a = headers(client)
    uid = client.get('/api/auth/me',headers=a).json()['id']
    with SessionLocal.begin() as db:
        person = Person(name='Alex Example')
        db.add(person)
        db.flush()
        for role in ('director','actor'):
            db.add(MovieCredit(movie_id=2,person_id=person.id,role=role))
        db.add(PersonFollow(user_id=uid,person_id=person.id))
    rows = picks(client,a)
    assert len(rows) == 2 and rows[0]['id']==2
    assert 'Alex Example' in rows[0]['recommendation_reason']

    # Two distinct people can share a name. The first film also has an explicit
    # favorite genre, so counting names or credit rows would reverse the order.
    genre_id = next(g['id'] for g in client.get(FAVORITES, headers=a).json() if g['name'] == 'Comedy')
    assert client.put(FAVORITES, headers=a, json={'genre_ids': [genre_id]}).status_code == 200
    with SessionLocal.begin() as db:
        other_person = Person(name='Alex Example')
        db.add(other_person)
        db.flush()
        db.add(PersonFollow(user_id=uid, person_id=other_person.id))
        db.add(MovieCredit(movie_id=2, person_id=other_person.id, role='actor'))
        for role in ('director', 'actor'):
            db.add(MovieCredit(movie_id=1, person_id=other_person.id, role=role))
    assert [row['id'] for row in picks(client, a)] == [2, 1]


def test_selections_exhaust_unseen_catalog_before_repeating(client):
    catalog(['Drama']*17)
    a = headers(client)
    groups = [[x['id'] for x in picks(client,a,i)] for i in range(3)]
    assert list(map(len,groups)) == [8,8,1]
    assert len(set().union(*groups)) == 17
    assert [x['id'] for x in picks(client,a,3)] == groups[0]
    assert client.get(PICKS,headers=a,params={'mix':-1}).status_code == 422
