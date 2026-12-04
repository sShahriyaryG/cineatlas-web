import test from 'node:test';
import assert from 'node:assert/strict';
import {notificationText,notificationPath,eventLink,unreadLabel} from '../src/activity.ts';
import {parseRoute} from '../src/navigation.ts';
import {isSectionActive,shellNavigation} from '../src/shell.ts';
test('notifications use fixed spoiler-safe messages and stable filtering',()=>{
 assert.equal(notificationText({kind:'review_like',actor:'alice'}),'alice liked your review.');
 assert.equal(notificationPath(2,true),'/me/notifications?page=2&size=12&unread=true');
 assert.equal(unreadLabel(null),'Notifications (count unavailable)');assert.equal(unreadLabel(2),'Notifications (2 unread)');
});
test('activity links are restricted to recognized internal paths',()=>{
 for(const path of ['/movies/1','/collections/2','/community/connections'])assert.equal(eventLink(path),path);
 for(const path of ['https://evil.example','//evil.example','/movies/0','/movies/1?x=y','/admin','/movies/1/../../admin'])assert.equal(eventLink(path),null);
});
test('activity and notifications belong to community navigation',()=>{
 const nav=shellNavigation('member').find(i=>i.kind==='community');
 for(const [path,kind] of [['/community/activity','activity'],['/notifications','notifications']]){assert.deepEqual(parseRoute(path),{kind});assert.equal(isSectionActive(nav,kind),true)}
});
