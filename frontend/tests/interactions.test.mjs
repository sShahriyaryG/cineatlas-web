import {test} from 'node:test';
import assert from 'node:assert/strict';
import {nextReaction,canReply,reviewSorts} from '../src/interactions.ts';
import {parseRoute} from '../src/navigation.ts';
import {shellNavigation,isSectionActive} from '../src/shell.ts';
test('reactions toggle off and replace the opposite reaction',()=>{
 for(const value of ['like','dislike']){assert.equal(nextReaction('none',value),value);assert.equal(nextReaction(value,value),'none')}
 assert.equal(nextReaction('like','dislike'),'dislike');assert.equal(nextReaction('dislike','like'),'like');
});
test('only non-deleted root comments can receive replies',()=>{
 assert.equal(canReply({parent_id:null,deleted:false}),true);assert.equal(canReply({parent_id:2,deleted:false}),false);assert.equal(canReply({parent_id:null,deleted:true}),false);
 assert.deepEqual(reviewSorts.map(x=>x[0]),['recent','oldest','liked','discussed']);
});
test('personal reviews route highlights Library',()=>{
 assert.deepEqual(parseRoute('/library/reviews/'),{kind:'reviews'});
 const nav=shellNavigation('member');assert.equal(isSectionActive(nav.find(i=>i.kind==='watchlist'),'reviews'),true);assert.equal(isSectionActive(nav.find(i=>i.kind==='community'),'reviews'),false);
});
