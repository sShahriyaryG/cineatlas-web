from app.db import SessionLocal
from app.models import ReviewReaction, CommentReaction, ReviewComment, CommentReport, User
from test_api import seed, headers
from test_social import pair, act


def setup(client):
    seed();a,aid,b,bid=pair(client)
    r=client.post('/api/movies/1/reviews',headers=a,json={'title':'Review title','body':'A meaningful review'});assert r.status_code==201,r.text
    return a,aid,b,bid,r.json()['id']


def post_comment(client,h,r,body='A comment',parent=None,spoiler=False):
    response=client.post(f'/api/reviews/{r}/comments',headers=h,json={'body':body,'parent_id':parent,'spoiler':spoiler})
    assert response.status_code==201,response.text
    return response.json()['id']


def admin(client):
    h=headers(client,'interaction_admin','interaction-admin@example.org')
    with SessionLocal() as db:
        db.query(User).filter_by(username='interaction_admin').one().role='admin';db.commit()
    return h


def test_reaction_toggle_and_ownership(client):
    a,_,b,_,r=setup(client);path=f'/api/reviews/{r}/reaction'
    assert client.put(path,json={'value':'like'}).status_code==401
    assert client.put(path,headers=a,json={'value':'like'}).status_code==422
    for value,likes,dislikes in [('like',1,0),('like',1,0),('dislike',0,1),('none',0,0)]:
        x=client.put(path,headers=b,json={'value':value});assert x.status_code==200,x.text
        assert x.json()=={'likes':likes,'dislikes':dislikes,'my_reaction':value}
    assert client.put(path,headers=b,json={'value':'bad'}).status_code==422
    assert client.get('/api/movies/1/reviews').json()[0]['likes']==0


def test_review_edit_and_personal_history(client):
    a,_,b,_,r=setup(client);path=f'/api/reviews/{r}'
    data={'title':'Updated title','body':'New spoiler content','spoiler':True}
    assert client.patch(path,headers=b,json=data).status_code==403
    assert client.patch(path,headers=a,json=data).json()['spoiler'] is True
    own=client.get('/api/me/reviews',headers=a).json();assert own['total']==1 and own['items'][0]['title']=='Updated title'
    assert client.get('/api/me/reviews',headers=b).json()['total']==0
    assert client.delete(path,headers=b).status_code==403
    assert client.delete(path,headers=a).status_code==204
    assert client.get('/api/me/reviews',headers=a).json()['total']==0


def test_comments_replies_edit_delete_and_reactions(client):
    a,_,b,_,r=setup(client);root=post_comment(client,b,r,spoiler=True);reply=post_comment(client,a,r,parent=root)
    assert client.post(f'/api/reviews/{r}/comments',headers=b,json={'body':'nested','parent_id':reply}).status_code==422
    assert client.post(f'/api/reviews/{r}/comments',headers=b,json={'body':'  '}).status_code==422
    path=f'/api/comments/{root}'
    assert client.patch(path,headers=a,json={'body':'No'}).status_code==403
    assert client.patch(path,headers=b,json={'body':'Edited comment','spoiler':True}).json()['edited'] is True
    assert client.put(path+'/reaction',headers=b,json={'value':'like'}).status_code==422
    assert client.put(path+'/reaction',headers=a,json={'value':'like'}).json()['likes']==1
    assert client.put(path+'/reaction',headers=a,json={'value':'dislike'}).json()['dislikes']==1
    assert client.delete(path,headers=b).status_code==204
    tree=client.get(f'/api/reviews/{r}/comments').json()['items'][0]
    assert tree['deleted'] and tree['body']=='' and tree['username'] is None and tree['replies'][0]['id']==reply
    assert client.put(path+'/reaction',headers=a,json={'value':'like'}).status_code==404
    assert client.get('/api/movies/1/reviews').json()[0]['comment_count']==1


def test_blocked_comment_thread_and_review_access(client):
    a,aid,b,bid,r=setup(client)
    from test_profiles import member,settings
    c,cid=member(client,'interaction_third');assert settings(client,c).status_code==200
    root=post_comment(client,b,r);reply=post_comment(client,c,r,parent=root)
    assert act(client,a,bid,'block').status_code==200
    assert client.get(f'/api/reviews/{r}/comments',headers=a).json()['items']==[]
    assert client.put(f'/api/comments/{reply}/reaction',headers=a,json={'value':'like'}).status_code==404
    assert client.get(f'/api/reviews/{r}/comments',headers=b).status_code==404
    assert client.post(f'/api/reviews/{r}/comments',headers=b,json={'body':'Blocked'}).status_code==404
    assert client.post(f'/api/reviews/{r}/reports',headers=b,json={'reason':'A blocked review'}).status_code==404
    assert len(client.get(f'/api/reviews/{r}/comments').json()['items'])==1


def test_comment_reporting_and_moderation(client):
    a,_,b,_,r=setup(client);ad=admin(client);root=post_comment(client,b,r,'Original reported content');post_comment(client,a,r,parent=root)
    p=f'/api/comments/{root}/reports'
    response=client.post(p,headers=a,json={'reason':'Inappropriate content'});assert response.status_code==201,response.text
    rid=response.json()['id'];assert client.post(p,headers=a,json={'reason':'Duplicate report'}).status_code==409
    assert client.patch(f'/api/comments/{root}',headers=b,json={'body':'Changed content'}).status_code==200
    history='/api/admin/comment-report-history';assert client.get(history,headers=b).status_code==403
    assert client.get(history,headers=ad).json()['items'][0]['review_body']=='Original reported content'
    assert client.get('/api/admin/overview',headers=ad).json()['pending_reports']==1
    decision=f'/api/admin/comment-reports/{rid}/hidden'
    assert client.post(decision,headers=b).status_code==403
    assert client.post(decision,headers=ad).json()['status']=='hidden'
    assert client.post(decision,headers=ad).status_code==409
    assert client.get(f'/api/reviews/{r}/comments').json()['items']==[]
    assert client.get('/api/admin/audit',headers=ad,params={'action':'comment_report.hidden'}).json()['total']==1
    assert client.delete(f'/api/reviews/{r}',headers=a).status_code==409
    assert client.delete('/api/admin/catalog/movie/1?confirmation=DELETE',headers=ad).status_code==204
    with SessionLocal() as db:
        assert db.query(CommentReport).count()==0 and db.query(ReviewComment).count()==0


def test_review_moderation_blocks_discussion_and_sorting(client):
    a,_,b,_,r=setup(client);ad=admin(client)
    other=client.post('/api/movies/1/reviews',headers=b,json={'title':'Second','body':'Another review'}).json()['id']
    assert client.put(f'/api/reviews/{r}/reaction',headers=b,json={'value':'like'}).status_code==200
    post_comment(client,b,r)
    for sort in ('liked','discussed','oldest'):
        assert client.get('/api/movies/1/reviews',params={'sort':sort}).json()[0]['id']==r
    assert client.get('/api/movies/1/reviews').json()[0]['id']==other
    report=client.post(f'/api/reviews/{r}/reports',headers=b,json={'reason':'Unmarked spoiler'}).json()['id']
    assert client.patch(f'/api/reviews/{r}',headers=a,json={'title':'Changed','body':'Edited content'}).status_code==409
    assert client.post(f'/api/admin/reports/{report}/hidden',headers=ad).status_code==200
    assert client.get(f'/api/reviews/{r}/comments').status_code==404
    assert client.put(f'/api/reviews/{r}/reaction',headers=b,json={'value':'like'}).status_code==404
    assert client.get('/api/me/reviews',headers=a).json()['items'][0]['hidden'] is True


def test_deletion_cleanup_and_member_removal(client):
    a,_,b,bid,r=setup(client);ad=admin(client);root=post_comment(client,b,r);post_comment(client,a,r,parent=root)
    assert client.put(f'/api/reviews/{r}/reaction',headers=b,json={'value':'like'}).status_code==200
    assert client.put(f'/api/comments/{root}/reaction',headers=a,json={'value':'like'}).status_code==200
    assert client.patch(f'/api/admin/members/{bid}/state',headers=ad,json={'active':False}).status_code==200
    assert client.delete(f'/api/admin/members/{bid}?confirmation=DELETE',headers=ad).status_code==204
    tree=client.get(f'/api/reviews/{r}/comments').json()['items'][0]
    assert tree['deleted'] and len(tree['replies'])==1
    assert client.delete(f'/api/reviews/{r}',headers=a).status_code==204
    with SessionLocal() as db:
        assert db.query(ReviewComment).count()==db.query(ReviewReaction).count()==db.query(CommentReaction).count()==0
