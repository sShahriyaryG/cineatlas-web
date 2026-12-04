from app.db import SessionLocal
from app.models import User, Person, UserFollow, Friendship, PersonFollow, UserBlock
from test_profiles import member, settings
from test_api import seed


def pair(client):
    a,aid=member(client,'social_alice'); b,bid=member(client,'social_bob')
    assert settings(client,a).status_code==200
    assert settings(client,b).status_code==200
    return a,aid,b,bid


def act(client,h,uid,action):
    return client.post(f'/api/me/social/members/{uid}',headers=h,json={'action':action})


def listing(client,h,kind):
    return client.get(f'/api/me/social/lists/{kind}',headers=h).json()['items']


def test_follows_independent_and_idempotent(client):
    a,aid,b,bid=pair(client)
    assert act(client,a,aid,'follow').status_code==422
    assert act(client,a,bid,'follow').status_code==200
    assert act(client,a,bid,'follow').status_code==200
    assert len(listing(client,a,'following'))==1
    assert len(listing(client,b,'followers'))==1
    assert listing(client,b,'following')==[]
    assert listing(client,a,'friends')==[]
    assert act(client,a,bid,'unfollow').status_code==200
    assert listing(client,a,'following')==[]


def test_friend_request_lifecycle_and_direction(client):
    a,aid,b,bid=pair(client)
    assert act(client,a,bid,'request').status_code==200
    assert act(client,b,aid,'request').status_code==409
    assert act(client,a,bid,'accept').status_code==409
    assert act(client,b,aid,'cancel').status_code==409
    assert listing(client,b,'incoming')[0]['id']==aid
    assert listing(client,a,'outgoing')[0]['id']==bid
    assert act(client,b,aid,'decline').status_code==200
    assert act(client,a,bid,'request').status_code==200
    assert act(client,a,bid,'cancel').status_code==200
    assert act(client,b,aid,'request').status_code==200
    assert act(client,a,bid,'accept').status_code==200
    assert listing(client,a,'friends')[0]['id']==bid
    assert listing(client,b,'friends')[0]['id']==aid
    assert listing(client,a,'following')==[]
    assert act(client,b,aid,'remove').status_code==200
    assert listing(client,a,'friends')==[]


def test_privacy_preferences_counts_and_visibility(client):
    a,aid,b,bid=pair(client)
    path=f'/api/community/members/{bid}/social'
    assert client.get(path).json()['counts'] is None
    assert client.get(path+'/followers').status_code==404
    pref='/api/me/social/preferences'
    assert client.get(pref,headers=b).json()=={'allow_friend_requests':True,'relationships_public':False}
    assert client.patch(pref,headers=b,json={'allow_friend_requests':False,'relationships_public':True}).status_code==200
    assert act(client,a,bid,'request').status_code==403
    assert act(client,a,bid,'follow').status_code==200
    assert client.get(path).json()['counts']['followers']==0
    assert client.patch(pref,headers=a,json={'allow_friend_requests':True,'relationships_public':True}).status_code==200
    assert client.get(path).json()['counts']['followers']==1
    assert client.get(path+'/followers').json()['items'][0]['id']==aid
    settings(client,a,False)
    assert client.get(path).json()['counts']['followers']==0
    assert listing(client,b,'followers')[0]['display_name']==''
    settings(client,b,False)
    assert client.get(path,headers=a).status_code==404
    assert act(client,a,bid,'follow').status_code==404
    assert act(client,a,bid,'unfollow').status_code==200


def test_block_removes_relationships_and_filters_public_resources(client):
    a,aid,b,bid=pair(client);seed()
    for h,uid in ((a,bid),(b,aid)): assert act(client,h,uid,'follow').status_code==200
    assert act(client,a,bid,'request').status_code==200
    assert act(client,b,aid,'accept').status_code==200
    c=client.post('/api/me/collections',headers=b,json={'title':'Public list','is_public':True}).json()['id']
    assert client.post('/api/movies/1/reviews',headers=b,json={'title':'Review','body':'A meaningful review'}).status_code==201
    assert act(client,a,bid,'block').status_code==200
    assert listing(client,a,'friends')==listing(client,a,'following')==listing(client,b,'followers')==[]
    assert listing(client,a,'blocked')[0]['id']==bid
    for h,uid in ((a,bid),(b,aid)):
        assert client.get(f'/api/community/members/{uid}',headers=h).status_code==404
        assert client.get(f'/api/community/members/{uid}/social',headers=h).status_code==404
        assert act(client,h,uid,'follow').status_code==404
        assert act(client,h,uid,'request').status_code==404
    assert client.get('/api/community/members',headers=a,params={'q':'social_bob'}).json()['total']==0
    for path in (f'/api/community/collections/{c}',f'/api/community/collections/{c}/films',f'/api/community/members/{bid}/collections'):
        assert client.get(path,headers=a).status_code==404
        assert client.get(path).status_code==200
    assert client.get('/api/movies/1/reviews',headers=a).json()==[]
    assert len(client.get('/api/movies/1/reviews').json())==1
    assert act(client,a,bid,'unblock').status_code==200
    assert client.get(f'/api/community/members/{bid}',headers=a).status_code==200
    assert listing(client,a,'friends')==listing(client,a,'following')==[]


def test_block_pending_and_suspension(client):
    a,aid,b,bid=pair(client)
    assert act(client,a,bid,'request').status_code==200
    assert act(client,b,aid,'block').status_code==200
    assert listing(client,a,'outgoing')==[]
    assert act(client,b,aid,'unblock').status_code==200
    assert act(client,a,bid,'follow').status_code==200
    with SessionLocal() as db:
        db.get(User,bid).is_active=False;db.commit()
    assert client.get(f'/api/community/members/{bid}/social',headers=a).status_code==404
    assert act(client,a,bid,'request').status_code==404
    assert listing(client,a,'following')[0]['available'] is False
    assert act(client,a,bid,'unfollow').status_code==200


def test_follow_catalog_people_and_admin_cleanup(client):
    a,aid,b,bid=pair(client)
    with SessionLocal() as db:
        p=Person(name='Social Fixture');db.add(p);db.commit();pid=p.id
    path=f'/api/me/social/people/{pid}'
    assert client.get(path).status_code==401
    assert client.put(path,headers=a).json()['following'] is True
    assert client.put(path,headers=a).json()['following'] is True
    assert len(listing(client,a,'people'))==1
    assert listing(client,b,'people')==[]
    assert client.delete(path,headers=a).json()['following'] is False
    assert client.put(path,headers=a).status_code==200
    admin,adminid=member(client,'social_admin')
    with SessionLocal() as db:
        db.get(User,adminid).role='admin';db.commit()
    assert client.delete(f'/api/admin/catalog/person/{pid}',params={'confirmation':'DELETE'},headers=admin).status_code==204
    assert listing(client,a,'people')==[]
    assert act(client,a,bid,'follow').status_code==200
    assert act(client,a,bid,'request').status_code==200
    assert client.patch(f'/api/admin/members/{bid}/state',headers=admin,json={'active':False}).status_code==200
    assert client.delete(f'/api/admin/members/{bid}',params={'confirmation':'DELETE'},headers=admin).status_code==204
    with SessionLocal() as db:
        assert db.query(UserFollow).count()==db.query(Friendship).count()==db.query(PersonFollow).count()==db.query(UserBlock).count()==0


def test_optional_auth_fails_closed(client):
    a,aid,b,bid=pair(client)
    assert client.get('/api/community/members',params={'q':'social'},headers={'Authorization':'Bearer invalid'}).status_code==401
    assert client.get(f'/api/community/members/{bid}',headers={'X-Session-ID':'invalid'}).status_code==401
    assert client.get('/api/me/social/preferences').status_code==401
    assert client.post(f'/api/me/social/members/{bid}',json={'action':'follow'}).status_code==401


def test_private_id_probe_and_review_author_block(client):
    a,aid,b,bid=pair(client);seed();settings(client,b,False)
    assert act(client,a,bid,'block').status_code==404
    assert act(client,a,999999,'block').status_code==404
    assert act(client,a,bid,'unblock').status_code==act(client,a,999999,'unblock').status_code==200
    assert listing(client,a,'blocked')==[]
    review=client.post('/api/movies/1/reviews',headers=b,json={'title':'Public review','body':'A meaningful review'}).json()['id']
    assert client.post(f'/api/me/social/reviews/{review}/block',headers=b).status_code==422
    assert client.post(f'/api/me/social/reviews/{review}/block',headers=a).status_code==200
    assert listing(client,a,'blocked')[0]['username']=='social_bob'
    assert listing(client,a,'blocked')[0]['display_name']==''
    assert client.get('/api/movies/1/reviews',headers=a).json()==[]
    assert len(client.get('/api/movies/1/reviews').json())==1
    assert act(client,a,bid,'unblock').status_code==200
    assert len(client.get('/api/movies/1/reviews',headers=a).json())==1


def test_public_lists_exclude_blocked_third_party(client):
    a,aid,b,bid=pair(client);c,cid=member(client,'social_carol');settings(client,c)
    assert act(client,b,cid,'follow').status_code==200
    client.patch('/api/me/social/preferences',headers=c,json={'allow_friend_requests':True,'relationships_public':True})
    client.patch('/api/me/social/preferences',headers=b,json={'allow_friend_requests':True,'relationships_public':True})
    path=f'/api/community/members/{bid}/social'
    assert client.get(path,headers=a).json()['counts']['following']==1
    assert act(client,c,aid,'block').status_code==200
    assert client.get(path,headers=a).json()['counts']['following']==0
    assert client.get(path+'/following',headers=a).json()['total']==0
    assert client.get(path+'/following').json()['total']==1
