import {test} from 'node:test';
import assert from 'node:assert/strict';
import {profileActions,listActions,socialListPath} from '../src/social.ts';
const base={self:false,following:false,friendship:'none',can_request:true};
test('social actions distinguish followers from request direction and friendship',()=>{
 assert.deepEqual(profileActions(base),['follow','request','block']);
 assert.deepEqual(profileActions({...base,following:true,friendship:'incoming'}),['unfollow','accept','decline','block']);
 assert.deepEqual(profileActions({...base,friendship:'outgoing'}),['follow','cancel','block']);
 assert.deepEqual(profileActions({...base,friendship:'friends'}),['follow','remove','block']);
 assert.deepEqual(profileActions({...base,can_request:false}),['follow','block']);
 assert.deepEqual(profileActions({...base,self:true}),[]);
 assert.deepEqual(profileActions(null),[]);
});
test('connection management retains cleanup actions for unavailable accounts',()=>{
 assert.deepEqual(listActions('incoming',false),['decline','block']);
 assert.deepEqual(listActions('following',false),['unfollow','block']);
 assert.deepEqual(listActions('blocked',true),['unblock']);
 assert.deepEqual(listActions('people',true),[]);
});
test('social list requests distinguish owner and public lists and paginate',()=>{
 assert.equal(socialListPath('incoming',2),'/me/social/lists/incoming?page=2&size=12');
 assert.equal(socialListPath('friends',1,5),'/community/members/5/social/friends?page=1&size=12');
});

import {parseRoute} from '../src/navigation.ts';
import {isSectionActive,shellNavigation} from '../src/shell.ts';
test('dedicated connections route stays inside Community navigation',()=>{
 assert.deepEqual(parseRoute('/community/connections'),{kind:'connections'});
 assert.equal(parseRoute('/community/connections/').kind,'connections');
 const items=shellNavigation('member');
 assert.equal(isSectionActive(items.find(i=>i.kind==='community'),'connections'),true);
 assert.equal(isSectionActive(items.find(i=>i.kind==='watchlist'),'connections'),false);
});
