from app.db import SessionLocal
from app.models import User, CollectionFilm, WatchedFilm, Collection
from test_api import seed, headers
from test_profiles import settings
from sqlalchemy import select


def create(client, h, title='Cinema', public=False):
    r=client.post('/api/me/collections',headers=h,json={'title':title,'description':'Films I love','is_public':public})
    assert r.status_code==201,r.text
    return r.json()['id']


def path(identity): return f'/api/me/collections/{identity}'


def test_rating_marks_watched_without_changing_watchlist(client):
    seed();h=headers(client)
    assert client.get('/api/me/watched').status_code==401
    assert client.put('/api/me/watchlist/1',headers=h).status_code==200
    assert client.put('/api/movies/2/rating',headers=h,json={'score':8}).status_code==200
    assert client.put('/api/movies/2/rating',headers=h,json={'score':9}).status_code==200
    assert client.get('/api/me/watched',headers=h).json()['total']==1
    assert client.delete('/api/me/watched/2',headers=h).json()['watched'] is False
    assert len(client.get('/api/me/ratings',headers=h).json()) == 1
    for _ in range(2): assert client.put('/api/me/watched/1',headers=h).json()['watched'] is True
    assert client.get('/api/me/watched',headers=h).json()['total']==1
    assert client.get('/api/me/watchlist',headers=h).json()[0]['id']==1
    assert client.delete('/api/me/watched/1',headers=h).json()['watched'] is False
    assert client.get('/api/me/watched',headers=h).json()['total']==0
    assert len(client.get('/api/me/watchlist',headers=h).json())==1
    assert client.put('/api/me/watched/999',headers=h).status_code==404


def test_collection_crud_memberships_and_delete(client):
    seed();h=headers(client);a=create(client,h);b=create(client,h,'Other')
    for i in [a,a,b]: assert client.put(path(i)+'/films/1',headers=h).status_code==200
    m=client.get('/api/me/library/films/1',headers=h).json()
    assert m['watched'] is False and all(c['saved'] for c in m['collections'])
    assert client.get(path(a),headers=h).json()['count']==1
    assert client.patch(path(a),headers=h,json={'title':'New name','description':'Edited','is_public':False}).json()['title']=='New name'
    assert client.delete(path(a)+'?confirmation=delete',headers=h).status_code==422
    assert client.delete(path(a)+'?confirmation=DELETE',headers=h).status_code==204
    assert client.get(path(a),headers=h).status_code==404
    assert client.get(path(b),headers=h).json()['count']==1
    assert client.get('/api/movies/1').status_code==200
    assert client.delete(path(b)+'/films/1',headers=h).json()['saved'] is False
    assert client.get(path(b),headers=h).json()['count']==0


def test_owner_only_even_for_public_collection(client):
    seed();a=headers(client,'alice','alice@example.org');b=headers(client,'bob','bob@example.org');i=create(client,a,public=True);p=path(i)
    settings(client,a)
    for method,suffix,kwargs in [('GET','',{}),('GET','/films',{}),('PATCH','',{'json':{'title':'Stolen'}}),('PUT','/films/1',{}),('DELETE','/films/1',{}),('PATCH','/films/1/position',{'json':{'direction':'up'}}),('DELETE','?confirmation=DELETE',{})]:
        assert client.request(method,p+suffix,headers=b,**kwargs).status_code==404
    assert client.get('/api/me/collections',headers=b).json()==[]
    assert client.get(f'/api/community/collections/{i}').status_code==200
    assert client.get('/api/me/library/films/1',headers=b).json()=={'watched':False,'collections':[]}


def test_public_visibility_combinations_and_suspension(client):
    seed();h=headers(client);uid=client.get('/api/auth/me',headers=h).json()['id'];a=create(client,h,public=True);b=create(client,h,'Private')
    public=f'/api/community/collections/{a}';listpath=f'/api/community/members/{uid}/collections'
    assert client.put(path(a)+'/films/1',headers=h).status_code==200
    for p in (public,public+'/films',listpath):assert client.get(p).status_code==404
    settings(client,h)
    assert [r['id'] for r in client.get(listpath).json()]==[a]
    assert client.get(f'/api/community/collections/{b}').status_code==404
    movie=client.get(public+'/films').json()['items'][0];assert 'my_score' not in movie and 'watched' not in movie
    assert client.get(public).headers['cache-control']=='no-store'
    settings(client,h,False)
    for p in (public,public+'/films',listpath):assert client.get(p).status_code==404
    settings(client,h)
    client.patch(path(a),headers=h,json={'title':'Cinema','is_public':False})
    assert client.get(public).status_code==404
    client.patch(path(a),headers=h,json={'title':'Cinema','is_public':True})
    with SessionLocal() as db: db.get(User,uid).is_active=False;db.commit()
    for p in (public,public+'/films',listpath):assert client.get(p).status_code==404
    assert client.get(path(a),headers=h).status_code==401


def test_sort_search_filter_pagination_and_order(client):
    seed();h=headers(client);p=path(create(client,h));
    for mid in (1,2): assert client.put(p+f'/films/{mid}',headers=h).status_code==200
    def ids(**params): return [r['id'] for r in client.get(p+'/films',headers=h,params=params).json()['items']]
    assert ids()==[1,2]
    assert client.patch(p+'/films/2/position',headers=h,json={'direction':'up'}).status_code==200
    assert ids()==[2,1] and ids(sort='title')==[1,2] and ids(sort='year')==[2,1]
    assert ids(q='orbit')==[1] and ids(year=2021)==[2] and ids(q='%')==[]
    assert ids(page=2,size=1)==[1]
    assert client.put('/api/movies/1/rating',headers=h,json={'score':9}).status_code==200
    assert ids(sort='rating')==[1,2]
    assert client.patch(p+'/films/999/position',headers=h,json={'direction':'up'}).status_code==404
    assert client.delete(p+'/films/2',headers=h).status_code==200
    assert client.put(p+'/films/2',headers=h).status_code==200
    assert ids()==[1,2]


def test_validation_and_covers(client):
    seed();h=headers(client)
    for data in ({'title':'  '},{'title':'x'*101},{'title':'Valid','description':'x'*1001},{'title':'Valid','user_id':123}):
        assert client.post('/api/me/collections',headers=h,json=data).status_code==422
    p=path(create(client,h,'   My Films  '))
    assert client.get(p,headers=h).json()['title']=='My Films'
    assert client.put(p+'/films/999',headers=h).status_code==404
    assert client.get(p+'/films',headers=h,params={'sort':'bogus'}).status_code==422
    with SessionLocal() as db:
        from app.models import Movie
        db.get(Movie,1).poster_url='https://example.org/poster.jpg';db.commit()
    client.put(p+'/films/1',headers=h)
    assert client.get(p,headers=h).json()['covers']==['https://example.org/poster.jpg']


def test_admin_cleanup_does_not_leave_collection_orphans(client):
    seed();h=headers(client);i=create(client,h);uid=client.get('/api/auth/me',headers=h).json()['id'];
    admin=headers(client,'adminuser','admin@example.org');aid=client.get('/api/auth/me',headers=admin).json()['id']
    with SessionLocal() as db: db.get(User,aid).role='admin';db.commit()
    for mid in (1,2):
        client.put(path(i)+f'/films/{mid}',headers=h);client.put(f'/api/me/watched/{mid}',headers=h)
    assert client.delete('/api/movies/1',headers=admin).status_code==204
    assert client.get(path(i),headers=h).json()['count']==1
    with SessionLocal() as db:
        assert db.get(CollectionFilm,(i,1)) is None and db.get(WatchedFilm,(uid,1)) is None
        db.get(User,uid).is_active=False;db.commit()
    assert client.delete(f'/api/admin/members/{uid}?confirmation=DELETE',headers=admin).status_code==204
    with SessionLocal() as db:
        assert db.get(Collection,i) is None and db.get(CollectionFilm,(i,2)) is None and db.get(WatchedFilm,(uid,2)) is None


def test_rating_preserves_original_watched_date_and_order(client):
    seed()
    owner = headers(client)
    for film in (1, 2):
        assert client.put(f'/api/me/watched/{film}', headers=owner).status_code == 200

    def watched_dates():
        with SessionLocal() as db:
            return dict(db.execute(select(WatchedFilm.movie_id, WatchedFilm.added_at)).all())

    before = watched_dates()
    for score in (7, 9):
        assert client.put('/api/movies/1/rating', headers=owner, json={'score': score}).status_code == 200
    assert watched_dates() == before
    watched = client.get('/api/me/watched', headers=owner)
    assert watched.status_code == 200
    assert [film['id'] for film in watched.json()['items']] == [2, 1]
