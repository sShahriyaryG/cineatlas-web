from app.db import SessionLocal
from app.models import Notification, ActivityEvent, Review
from test_interactions import setup, post_comment, admin
from test_social import pair, act
from test_profiles import member, settings
from test_api import seed

PREF='/api/me/activity/preferences'
NOTIF='/api/me/notifications'
FEED='/api/me/activity'


def items(client,h,path=NOTIF,**params):
    r=client.get(path,headers=h,params=params); assert r.status_code==200,r.text
    return r.json()['items']


def prefs(client,h,**changes):
    original=client.get(PREF,headers=h).json();original.update(changes)
    r=client.patch(PREF,headers=h,json=original);assert r.status_code==200,r.text
    return r.json()


def count(client,h):
    return client.get(NOTIF+'/count',headers=h).json()['unread']


def post_review(client,h):
    r=client.post('/api/movies/1/reviews',headers=h,json={'title':'Secret review title','body':'Secret spoiler body','spoiler':True});assert r.status_code==201,r.text
    return r.json()['id']


def test_notification_ownership_and_read_lifecycle(client):
    a,aid,b,bid=pair(client)
    for path in (PREF,NOTIF,NOTIF+'/count',FEED): assert client.get(path).status_code==401
    assert client.get(PREF,headers=a).json()==dict(social=True,reactions=True,comments=True,share_reviews=False,share_collections=False,include_followers=False)
    assert act(client,a,bid,'follow').status_code==200
    assert act(client,a,bid,'follow').status_code==200
    row=items(client,b)[0];identity=row['id'];assert row['kind']=='follow' and row['actor']=='social_alice'
    assert items(client,a)==[] and count(client,b)==1
    assert client.patch(f'{NOTIF}/{identity}',headers=a,json={'action':'read'}).status_code==404
    assert client.patch(f'{NOTIF}/{identity}',headers=b,json={'action':'read'}).status_code==200
    assert count(client,b)==0 and items(client,b,unread=True)==[]
    assert client.patch(f'{NOTIF}/{identity}',headers=b,json={'action':'unread'}).status_code==200
    assert count(client,b)==1
    assert client.post(NOTIF+'/read-all',headers=b).status_code==200
    assert count(client,b)==0
    assert client.patch(f'{NOTIF}/{identity}',headers=b,json={'action':'dismiss'}).status_code==200
    assert items(client,b)==[]
    assert act(client,a,bid,'unfollow').status_code==200
    assert act(client,a,bid,'follow').status_code==200
    assert items(client,b)==[]


def test_friend_request_lifecycle_and_notification_preferences(client):
    a,aid,b,bid=pair(client)
    prefs(client,b,social=False)
    assert act(client,a,bid,'follow').status_code==200
    assert items(client,b)==[]
    prefs(client,b,social=True)
    assert items(client,b)==[]
    assert act(client,a,bid,'request').status_code==200
    assert [n['kind'] for n in items(client,b)]==['friend_request']
    assert act(client,b,aid,'decline').status_code==200
    assert items(client,b)==[]
    assert act(client,a,bid,'request').status_code==200
    assert count(client,b)==1
    assert act(client,b,aid,'accept').status_code==200
    assert items(client,b)==[]
    assert [n['kind'] for n in items(client,a)]==['friend_accepted']
    prefs(client,a,social=False);assert count(client,a)==0
    prefs(client,a,social=True);assert items(client,a)==[]
    with SessionLocal() as db: assert db.query(Notification).count()==2


def test_reaction_notifications_deduplicated_and_live(client):
    a,aid,b,bid,r=setup(client)
    path=f'/api/reviews/{r}/reaction'
    for reaction in ('dislike','none'):
        assert client.put(path,headers=b,json={'value':reaction}).status_code==200
        assert items(client,a)==[]
    for reaction in ('like','like','none','like'):
        assert client.put(path,headers=b,json={'value':reaction}).status_code==200
    assert len(items(client,a))==1 and count(client,a)==1
    assert client.put(path,headers=b,json={'value':'dislike'}).status_code==200
    assert count(client,a)==0
    assert client.put(path,headers=b,json={'value':'like'}).status_code==200
    assert len(items(client,a))==1
    assert client.delete(f'/api/reviews/{r}',headers=a).status_code==204
    assert items(client,a)==[]
    with SessionLocal() as db: assert db.query(Notification).count()==0


def test_comment_reply_and_like_notifications_no_spoiler_text(client):
    a,aid,b,bid,r=setup(client)
    c=post_comment(client,b,r,body='Spoiler secret phrase',spoiler=True)
    reply=post_comment(client,a,r,body='Another spoiler phrase',parent=c,spoiler=True)
    assert [n['kind'] for n in items(client,a)]==['review_comment']
    assert [n['kind'] for n in items(client,b)]==['comment_reply']
    assert client.put(f'/api/comments/{c}/reaction',headers=a,json={'value':'like'}).status_code==200
    assert {n['kind'] for n in items(client,b)}=={'comment_reply','comment_like'}
    response=client.get(NOTIF,headers=b);assert 'spoiler phrase' not in response.text and 'body' not in response.text
    assert client.delete(f'/api/comments/{reply}',headers=a).status_code==204
    assert [n['kind'] for n in items(client,b)]==['comment_like']
    assert client.delete(f'/api/comments/{c}',headers=b).status_code==204
    assert items(client,b)==[] and items(client,a)==[]


def test_block_and_moderation_filter_third_party_notifications(client):
    a,aid,b,bid,r=setup(client)
    c,cid=member(client,'activity_third');assert settings(client,c).status_code==200
    root=post_comment(client,b,r);post_comment(client,c,r,parent=root)
    assert len(items(client,b))==1 and len(items(client,a))==2
    assert act(client,b,aid,'block').status_code==200
    assert items(client,b)==[]
    assert act(client,b,aid,'unblock').status_code==200
    assert len(items(client,b))==1
    with SessionLocal() as db:
        db.get(Review,r).hidden=True;db.commit()
    assert items(client,a)==[] and items(client,b)==[]


def test_activity_opt_in_and_current_relationship_visibility(client):
    seed();a,aid,b,bid=pair(client);c,cid=member(client,'activity_stranger');assert settings(client,c).status_code==200
    assert act(client,b,aid,'follow').status_code==200
    post_review(client,a);assert items(client,b,FEED)==[]
    prefs(client,a,share_reviews=True,share_collections=True)
    post_review(client,a)
    assert items(client,b,FEED)==[]
    prefs(client,a,include_followers=True)
    legacy_payload = prefs(client,a)
    del legacy_payload['include_followers']
    assert client.patch(PREF,headers=a,json=legacy_payload).json()['include_followers'] is True
    assert len(items(client,b,FEED))==1 and items(client,b,FEED)[0]['spoiler'] is True
    assert items(client,c,FEED)==[] and items(client,a,FEED)==[]
    response=client.get(FEED,headers=b);assert 'Secret review title' not in response.text and 'Secret spoiler body' not in response.text
    assert settings(client,a,False).status_code==200;assert items(client,b,FEED)==[]
    assert settings(client,a,True).status_code==200;assert len(items(client,b,FEED))==1
    prefs(client,a,include_followers=False)
    assert client.get(FEED,headers=b).json()['total']==0
    assert act(client,b,aid,'unfollow').status_code==200;assert items(client,b,FEED)==[]
    assert act(client,a,bid,'request').status_code==200;assert act(client,b,aid,'accept').status_code==200
    assert len(items(client,b,FEED))==1
    prefs(client,a,share_reviews=False);assert items(client,b,FEED)==[]
    prefs(client,a,share_reviews=True);assert items(client,b,FEED)==[]


def test_collection_activity_coalesces_and_respects_privacy(client):
    seed();a,aid,b,bid=pair(client);prefs(client,a,share_collections=True)
    assert act(client,b,aid,'follow').status_code==200
    payload={'title':'Public collection','description':'Private-by-default library','is_public':False}
    result=client.post('/api/me/collections',headers=a,json=payload);assert result.status_code==201,result.text
    cid=result.json()['id'];path=f'/api/me/collections/{cid}'
    assert items(client,b,FEED)==[]
    payload['is_public']=True;assert client.patch(path,headers=a,json=payload).status_code==200
    assert items(client,b,FEED)==[]
    prefs(client,a,include_followers=True)
    assert items(client,b,FEED)[0]['href']==f'/collections/{cid}'
    for i in (1,1,2):assert client.put(f'{path}/films/{i}',headers=a).status_code==200
    assert len(items(client,b,FEED))==1
    payload['is_public']=False;assert client.patch(path,headers=a,json=payload).status_code==200
    assert items(client,b,FEED)==[]
    payload['is_public']=True;assert client.patch(path,headers=a,json=payload).status_code==200
    assert act(client,a,bid,'block').status_code==200;assert items(client,b,FEED)==[]
    assert client.delete(path+'?confirmation=DELETE',headers=a).status_code==204
    with SessionLocal() as db:assert db.query(ActivityEvent).count()==0


def test_suspension_pagination_and_account_cleanup(client):
    a,aid,b,bid,r=setup(client)
    for i in range(3):post_comment(client,b,r,body=f'Comment {i}')
    page=client.get(NOTIF,headers=a,params={'page':2,'size':2}).json()
    assert page['total']==3 and len(page['items'])==1
    ad=admin(client);assert client.patch(f'/api/admin/members/{bid}/state',headers=ad,json={'active':False}).status_code==200
    assert items(client,a)==[] and count(client,a)==0
    assert client.delete(f'/api/admin/members/{bid}?confirmation=DELETE',headers=ad).status_code==204
    with SessionLocal() as db:assert db.query(Notification).filter_by(actor_id=bid).count()==0


def test_notification_categories_and_idempotent_like_when_disabled(client):
    a,aid,b,bid,r=setup(client)
    prefs(client,a,reactions=False,comments=False)
    assert client.put(f'/api/reviews/{r}/reaction',headers=b,json={'value':'like'}).status_code==200
    post_comment(client,b,r)
    assert items(client,a)==[]
    prefs(client,a,reactions=True,comments=True)
    assert client.put(f'/api/reviews/{r}/reaction',headers=b,json={'value':'like'}).status_code==200
    assert items(client,a)==[]
    assert client.put(f'/api/reviews/{r}/reaction',headers=b,json={'value':'none'}).status_code==200
    assert client.put(f'/api/reviews/{r}/reaction',headers=b,json={'value':'like'}).status_code==200
    post_comment(client,b,r)
    assert {x['kind'] for x in items(client,a)}=={'review_like','review_comment'}
    prefs(client,a,comments=False)
    assert [x['kind'] for x in items(client,a)]==['review_like']


def test_hidden_comment_and_direct_block_remove_notifications(client):
    from app.models import ReviewComment
    a,aid,b,bid,r=setup(client)
    c=post_comment(client,b,r)
    assert count(client,a)==1
    with SessionLocal() as db:
        db.get(ReviewComment,c).hidden=True;db.commit()
    assert count(client,a)==0
    post_comment(client,b,r)
    assert count(client,a)==1
    assert act(client,a,bid,'block').status_code==200
    assert count(client,a)==0
    assert act(client,a,bid,'unblock').status_code==200
    assert count(client,a)==0


def test_feed_audience_is_checked_per_author_before_pagination(client):
    seed()
    author, author_id, viewer, viewer_id = pair(client)
    other, other_id = member(client, 'activity_other_author')
    assert settings(client, other).status_code == 200

    for identity in (author_id, other_id):
        assert act(client, viewer, identity, 'follow').status_code == 200
    prefs(client, other, share_reviews=True, include_followers=True)
    prefs(client, author, share_reviews=True)
    post_review(client, other)
    post_review(client, author)
    assert act(client, viewer, author_id, 'request').status_code == 200

    def page(number):
        response = client.get(FEED, headers=viewer, params={'size': 1, 'page': number})
        assert response.status_code == 200
        data = response.json()
        return data['total'], [event['actor_id'] for event in data['items']]

    assert page(1) == (1, [other_id])
    assert page(2) == (1, [])
    assert act(client, author, viewer_id, 'accept').status_code == 200
    assert page(1) == (2, [author_id])
    assert page(2) == (2, [other_id])
    assert act(client, viewer, author_id, 'remove').status_code == 200
    assert page(1) == (1, [other_id])
    assert page(2) == (1, [])
