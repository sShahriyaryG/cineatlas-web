import {test} from 'node:test';
import assert from 'node:assert/strict';
import {parseRoute,historyTarget,historyState,newHistoryEntry} from '../src/navigation.ts';
import {shellNavigation,isSectionActive} from '../src/shell.ts';
import {collectionApi,collectionPath,filmQuery,yearValid,canMove} from '../src/collections.ts';
test('collection routes separate public from authenticated owner views',()=>{
 assert.deepEqual(parseRoute(collectionPath(3)),{kind:'collection',id:3});assert.deepEqual(parseRoute(collectionPath(3,true)),{kind:'public-collection',id:3});
 assert.equal(collectionApi(3),'/me/collections/3');assert.equal(collectionApi(3,true),'/community/collections/3');
 for(const path of ['/collections/0','/library/collections/-2','/collections/99999999999','/collections/2/films'])assert.equal(parseRoute(path).kind,'not-found');
});
test('library and community routes highlight correct destinations and respect session history',()=>{
 for(const [path,href] of [['/library/watched','/library'],['/library/collections','/library'],['/library/collections/7','/library'],['/collections/7','/community']])assert.deepEqual(shellNavigation('member').filter(x=>isSectionActive(x,parseRoute(path).kind)).map(x=>x.href),[href]);
 const entry=newHistoryEntry('test');assert.equal(historyTarget('other',historyState(entry),'/library/collections/7').path,'/');
});
test('film filters encode literal queries and optional year; ordering only when unfiltered',()=>{
 const p=new URLSearchParams(filmQuery(' A & B ','2021','title',2));assert.equal(p.get('q'),'A & B');assert.equal(p.get('page'),'2');assert.equal(p.get('year'),'2021');assert.equal(p.get('sort'),'title');
 assert.equal(new URLSearchParams(filmQuery('','','position',1)).has('year'),false);
 assert.equal(yearValid('1888'),true);assert.equal(yearValid('2201'),false);assert.equal(yearValid('20'),false);
 assert.equal(canMove('position','',''),true);assert.equal(canMove('title','',''),false);assert.equal(canMove('position','A',''),false);assert.equal(canMove('position','','2020'),false);
});
