"""Admin Studio regression tests. All records are disposable SQLite fixtures."""
from app.db import SessionLocal
from app.models import User, Movie, Person, MovieCountry, MovieLanguage, PersonNationality, MovieCertification, Report, Review, AdminAudit
from test_api import seed, headers


def users(client):
    a=headers(client,'siteadmin','adminqa@example.org')
    m=headers(client,'memberqa','memberqa@example.org')
    with SessionLocal() as db:
        db.query(User).filter_by(username='siteadmin').one().role='admin'
        db.commit()
        uid=db.query(User).filter_by(username='memberqa').one().id
    return a,m,uid


def check(r,status=200):
    assert r.status_code==status,r.text
    return r.json() if status!=204 else None


def change(core=None,metadata=None,credits=None,baseline=None):
    c={'core':core or {},'metadata':metadata or {}}
    if credits is not None:c['credits']=credits
    return {'changes':c,'baseline':baseline}


def test_admin_overview_permissions_and_create_person_movie(client):
    seed();a,m,_=users(client)
    assert client.get('/api/admin/overview',headers=m).status_code==403
    assert check(client.get('/api/admin/overview',headers=a))['movies']==2
    p=check(client.post('/api/admin/catalog/person',headers=a,json=change({'name':'Admin QA Person'},{'birthday':'1980-01-01'})),201)
    mid=check(client.post('/api/admin/catalog/movie',headers=a,json=change({'title':'Admin QA Movie','year':2024,'genres':['Drama']},{'production_countries':['Canada']},[{'related_id':p['id'],'role':'actor','character':'Hero'}])),201)['id']
    assert client.get(f'/api/movies/{mid}/credits').json()[0]['person_id']==p['id']
    assert check(client.get('/api/admin/overview',headers=a))['audit_events']==2


def test_admin_direct_update_conflict_validation_and_audit(client):
    seed();a,_,_=users(client)
    before=check(client.get('/api/editor/catalog/movie/1',headers=a))
    check(client.patch('/api/admin/catalog/movie/1',headers=a,json=change({'runtime':100},{'tags':['QA Tag']},baseline=before)))
    assert check(client.get('/api/movies/1'))['runtime']==100
    assert client.patch('/api/admin/catalog/movie/1',headers=a,json=change({'runtime':110},baseline=before)).status_code==409
    new=check(client.get('/api/editor/catalog/movie/1',headers=a))
    invalid=client.patch('/api/admin/catalog/movie/1',headers=a,json=change({'runtime':-3},baseline=new))
    assert invalid.status_code==422 and 'runtime' in invalid.text.lower()
    events=check(client.get('/api/admin/audit',headers=a))
    assert events['total']==1 and events['items'][0]['action']=='catalog.update'


def test_classification_merge_deduplicates_tags_and_preserves_country_relationships(client):
    seed();a,_,_=users(client)
    for name in ('QA Source Tag','QA Target Tag'):
        check(client.post('/api/admin/classifications/tags',headers=a,json={'name':name}),201)
    before=check(client.get('/api/editor/catalog/movie/1',headers=a))
    check(client.patch('/api/admin/catalog/movie/1',headers=a,json=change(metadata={'tags':['QA Source Tag','QA Target Tag']},baseline=before)))
    tags=check(client.get('/api/admin/classifications/tags',headers=a,params={'q':'QA'}))['items']
    source=next(x for x in tags if x['name']=='QA Source Tag')['id']
    target=next(x for x in tags if x['name']=='QA Target Tag')['id']
    assert client.delete(f'/api/admin/classifications/tags/{source}?confirmation=DELETE',headers=a).status_code==409
    check(client.post(f'/api/admin/classifications/tags/{source}/merge',headers=a,json={'target_id':target,'confirmation':'MERGE'}))
    assert check(client.get('/api/movies/1/metadata'))['tags']==['QA Target Tag']
    assert check(client.get('/api/admin/classifications/tags',headers=a,params={'q':'QA'}))['total']==1
    for n in ('QA Country Alpha','QA Country Beta'):
        check(client.post('/api/admin/classifications/countries',headers=a,json={'name':n}),201)
    before=check(client.get('/api/editor/catalog/movie/1',headers=a))
    check(client.patch('/api/admin/catalog/movie/1',headers=a,json=change(metadata={'production_countries':['QA Country Alpha','QA Country Beta'],'certifications':[{'country':'QA Country Alpha','rating':'PG'},{'country':'QA Country Beta','rating':'PG'}]},baseline=before)))
    countries=check(client.get('/api/admin/classifications/countries',headers=a,params={'q':'QA'}))['items']
    src=next(x for x in countries if x['name']=='QA Country Alpha')['id']
    dst=next(x for x in countries if x['name']=='QA Country Beta')['id']
    check(client.post(f'/api/admin/classifications/countries/{src}/merge',headers=a,json={'target_id':dst,'confirmation':'MERGE'}))
    info=check(client.get('/api/movies/1/metadata'))
    assert info['production_countries']==['QA Country Beta'] and info['certifications']==[{'country':'QA Country Beta','rating':'PG'}]


def test_classification_rename_delete_and_conflict(client):
    seed();a,_,_=users(client)
    s=check(client.post('/api/admin/classifications/languages',headers=a,json={'name':'QA Lang Alpha','code':'xa'}),201)
    t=check(client.post('/api/admin/classifications/languages',headers=a,json={'name':'QA Lang Beta','code':'xb'}),201)
    assert client.post(f'/api/admin/classifications/languages/{s["id"]}/merge',headers=a,json={'target_id':t['id'],'confirmation':'MERGE'}).status_code==409
    check(client.patch(f'/api/admin/classifications/languages/{s["id"]}',headers=a,json={'name':'QA Lang Renamed','code':'xa'}))
    check(client.delete(f'/api/admin/classifications/languages/{s["id"]}?confirmation=DELETE',headers=a),204)


def test_member_role_suspend_reactivate_and_delete(client):
    seed();a,m,uid=users(client)
    check(client.patch(f'/api/admin/users/{uid}/role',headers=a,json={'role':'editor'}))
    check(client.patch(f'/api/admin/members/{uid}/state',headers=a,json={'active':False}))
    assert client.get('/api/auth/me',headers=m).status_code==401
    assert client.patch(f'/api/admin/users/{uid}/role',headers=a,json={'role':'member'}).status_code==409
    check(client.patch(f'/api/admin/members/{uid}/state',headers=a,json={'active':True}))
    assert client.get('/api/auth/me',headers=m).status_code==401  # token never reactivated
    # Suspend again, then remove; admin audit actor stays the administrator.
    check(client.patch(f'/api/admin/members/{uid}/state',headers=a,json={'active':False}))
    check(client.delete(f'/api/admin/members/{uid}?confirmation=DELETE',headers=a),204)
    assert check(client.get('/api/admin/members',headers=a,params={'q':'memberqa'}))['total']==0
    assert check(client.get('/api/admin/audit',headers=a))['total']>=5


def test_reports_pagination_and_audit_are_persistent(client):
    seed();a,m,_=users(client)
    with SessionLocal() as db:
        person=db.query(User).filter_by(username='siteadmin').one()
        db.add_all([Review(user_id=person.id,movie_id=1,title='Review one',body='A review'),Review(user_id=person.id,movie_id=2,title='Review two',body='Another review')]);db.flush()
        ids=[x.id for x in db.query(Review).all()]
        db.add_all([Report(user_id=person.id,review_id=i,reason='Needs moderator attention') for i in ids]);db.commit()
    p=check(client.get('/api/admin/report-history',headers=a,params={'size':1}))
    assert p['total']==2 and len(p['items'])==1
    rid=p['items'][0]['id']
    check(client.post(f'/api/admin/reports/{rid}/dismissed',headers=a))
    assert check(client.get('/api/admin/report-history',headers=a,params={'status':'dismissed'}))['total']==1
    audits=check(client.get('/api/admin/audit',headers=a,params={'action':'report.dismissed'}))
    assert audits['total']==1 and audits['items'][0]['action']=='report.dismissed'


def test_catalog_delete_preserves_audit_and_blocks_unconfirmed_action(client):
    seed();a,_,_=users(client)
    assert client.delete('/api/admin/catalog/movie/1?confirmation=WRONG',headers=a).status_code==422
    check(client.delete('/api/admin/catalog/movie/1?confirmation=DELETE',headers=a),204)
    assert client.get('/api/movies/1').status_code==404
    audit=check(client.get('/api/admin/audit',headers=a))['items'][0]
    assert audit['action']=='catalog.delete' and audit['details']['deleted_snapshot']['core']['title']=='Orbit'
