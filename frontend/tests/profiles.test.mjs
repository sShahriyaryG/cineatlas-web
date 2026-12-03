import {test} from 'node:test';
import assert from 'node:assert/strict';
import {avatarError,avatarSource,memberSearchPath,MAX_AVATAR_BYTES} from '../src/profiles.ts';
import {parseRoute,memberPath} from '../src/navigation.ts';
import {shellNavigation,isSectionActive} from '../src/shell.ts';
test('community member routes are distinct from catalog people and validate IDs',()=>{
 assert.deepEqual(parseRoute('/profile'),{kind:'profile'});assert.deepEqual(parseRoute('/community'),{kind:'community'});assert.deepEqual(parseRoute(memberPath(42)),{kind:'member',id:42});assert.deepEqual(parseRoute('/people/42'),{kind:'person',id:42});
 for(const path of ['/members/0','/members/-1','/members/2147483648','/members/1/extra'])assert.equal(parseRoute(path).kind,'not-found');
 assert.deepEqual(shellNavigation('admin').filter(i=>isSectionActive(i,'member')).map(i=>i.href),['/community']);
});
test('member search requires two characters and encodes the query',()=>{
 assert.equal(memberSearchPath(' a ',1),null);const path=memberSearchPath(' a&b ',2);const q=new URL(path,'https://example.org');assert.equal(q.searchParams.get('q'),'a&b');assert.equal(q.searchParams.get('page'),'2');
});
test('avatar validation rejects external URLs, SVG, empty and oversized files',()=>{
 assert.equal(avatarError({type:'image/png',size:MAX_AVATAR_BYTES}),'');for(const file of [{type:'image/svg+xml',size:1},{type:'image/png',size:0},{type:'image/png',size:MAX_AVATAR_BYTES+1}])assert.ok(avatarError(file));
 assert.equal(avatarSource('data:image/jpeg;base64,YQ=='),'data:image/jpeg;base64,YQ==');for(const value of [null,'https://example.org/a.jpg','data:image/svg+xml;base64,YQ==','javascript:alert(1)'])assert.equal(avatarSource(value),undefined);
});
