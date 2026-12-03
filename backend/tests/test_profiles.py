from base64 import b64decode
from io import BytesIO
from PIL import Image, PngImagePlugin
from app.db import SessionLocal
from app.models import User
from test_api import headers, seed


def member(client, name='profileuser'):
    h = headers(client, name, name+'@example.org')
    return h, client.get('/api/auth/me', headers=h).json()['id']


def settings(client,h,public=True,name='Film Fan',bio='A private biography'):
    return client.patch('/api/me/profile', headers=h,json={'display_name':name,'bio':bio,'profile_public':public})


def image_bytes(fmt='PNG', size=(512,128),metadata=False):
    data=BytesIO();image=Image.new('RGB',size,'blue')
    if metadata:
        info=PngImagePlugin.PngInfo();info.add_text('Private','Do not retain this');image.save(data,format=fmt,pnginfo=info)
    else: image.save(data,format=fmt)
    return data.getvalue()


def test_private_default_and_opt_in(client):
    h,uid=member(client);path=f'/api/community/members/{uid}'
    assert client.get('/api/me/profile').status_code==401
    assert client.get('/api/me/profile',headers=h).json()['profile_public'] is False
    assert client.get(path).status_code==404
    assert settings(client,h,False).status_code==200
    assert client.get('/api/community/members',params={'q':'Film Fan'}).json()['total']==0
    assert settings(client,h).status_code==200
    public=client.get(path).json()
    assert set(public)=={'id','username','display_name','bio','avatar'}
    assert public['bio']=='A private biography'
    assert client.get(path).headers['cache-control']=='no-store'
    assert settings(client,h,False).status_code==200
    assert client.get(path).status_code==404


def test_profile_updates_are_owner_only_and_validated(client):
    h,uid=member(client);other,oid=member(client,'anotheruser')
    assert settings(client,h,name='  Cine fan  ').json()['display_name']=='Cine fan'
    assert client.patch('/api/me/profile',headers=other,json={'display_name':'bad','bio':'','profile_public':True,'id':uid}).status_code==422
    assert settings(client,h,name='x'*81).status_code==422
    assert settings(client,h,bio='x'*1001).status_code==422
    assert client.get('/api/me/profile',headers=other).json()['id']==oid
    assert client.get('/api/me/profile',headers=h).json()['display_name']=='Cine fan'
    assert client.patch('/api/auth/me',headers=h,json={'bio':'legacy update'}).status_code==200
    assert client.get('/api/me/profile',headers=h).json()['bio']=='legacy update'


def test_member_search_is_paginated_literal_and_excludes_private_or_suspended(client):
    a,aid=member(client,'fan_one');b,bid=member(client,'fan_two');c,cid=member(client,'fan_three')
    for h in (a,b,c): assert settings(client,h,name='Cinema Fan').status_code==200
    with SessionLocal() as db:
        db.get(User,cid).is_active=False;db.commit()
    for q in ('','f','%%'):
        assert client.get('/api/community/members',params={'q':q}).json()['total']==0
    one=client.get('/api/community/members',params={'q':'CINEMA','size':1,'page':1}).json()
    two=client.get('/api/community/members',params={'q':'cinema','size':1,'page':2}).json()
    assert one['total']==two['total']==2
    assert {one['items'][0]['id'],two['items'][0]['id']}=={aid,bid}
    assert set(one['items'][0])=={'id','username','display_name'}
    assert client.get(f'/api/community/members/{cid}').status_code==404


def test_avatar_reencoded_and_removed_without_exposing_private_profile(client):
    h,uid=member(client);path=f'/api/community/members/{uid}'
    r=client.put('/api/me/profile/avatar',headers={**h,'Content-Type':'image/png'},content=image_bytes(metadata=True))
    assert r.status_code==200,r.text
    encoded=r.json()['avatar'];assert encoded.startswith('data:image/jpeg;base64,')
    with Image.open(BytesIO(b64decode(encoded.split(',')[1]))) as img:
        assert img.size==(256,256) and img.format=='JPEG' and not img.getexif() and 'Private' not in img.info
    assert client.get(path).status_code==404
    settings(client,h)
    assert client.get(path).json()['avatar']==encoded
    assert client.delete('/api/me/profile/avatar',headers=h).json()['avatar'] is None
    assert client.get(path).json()['avatar'] is None


def test_avatar_rejects_unsupported_malformed_oversized_and_animated(client):
    h,_=member(client);path='/api/me/profile/avatar'
    cases=[('image/svg+xml',b'<svg/>',415),('image/png',b'not an image',422),('image/jpeg',image_bytes(),415),('image/png',b'x'*(2*1024*1024+1),413),('image/png',image_bytes(size=(4097,1)),422)]
    data=BytesIO();im=Image.new('RGB',(16,16),'blue');im.save(data,format='PNG',save_all=True,append_images=[Image.new('RGB',(16,16),'red')],duration=100)
    cases.append(('image/png',data.getvalue(),422))
    for fmt,body,status in cases:
        r=client.put(path,headers={**h,'Content-Type':fmt},content=body);assert r.status_code==status,r.text
    assert client.get('/api/me/profile',headers=h).json()['avatar'] is None
    assert client.put(path,headers={'Content-Type':'image/png'},content=image_bytes()).status_code==401


def test_review_links_follow_profile_visibility_without_hiding_reviews(client):
    seed();h,uid=member(client)
    client.post('/api/movies/1/reviews',headers=h,json={'title':'Film Review','body':'A detailed review'})
    assert client.get('/api/movies/1/reviews').json()[0]['profile_id'] is None
    settings(client,h)
    assert client.get('/api/movies/1/reviews').json()[0]['profile_id']==uid
    settings(client,h,False)
    review=client.get('/api/movies/1/reviews').json()[0]
    assert review['profile_id'] is None and review['username']=='profileuser'


def test_cookie_profile_mutations_require_origin_and_session_marker(client,monkeypatch):
    from app import security
    from app.security import WEB_ORIGINS
    monkeypatch.setattr(security,'COOKIE_SECURE',False)  # local HTTP Compose configuration
    origin='http://localhost:5173'; assert origin in WEB_ORIGINS
    res=client.post('/api/auth/register',headers={'X-Auth-Transport':'cookie','Origin':origin},json={'username':'cookieprofile','email':'cookieprofile@example.org','password':'test-password-123'})
    assert res.status_code==201,res.text
    marker={'X-Session-ID':res.json()['session_id']}
    path='/api/me/profile/avatar';payload=image_bytes()
    assert client.put(path,headers={**marker,'Content-Type':'image/png'},content=payload).status_code==403
    assert client.put(path,headers={**marker,'Origin':origin,'Content-Type':'image/png'},content=payload).status_code==200
    assert client.delete(path,headers={**marker,'Origin':'https://evil.example'}).status_code==403
    assert client.delete(path,headers={**marker,'Origin':origin}).status_code==200
