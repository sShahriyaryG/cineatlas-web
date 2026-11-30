import test from 'node:test';
import assert from 'node:assert/strict';
import {compactPage,validateConfirmation,auditSummary,CATEGORIES} from '../src/admin.ts';

test('admin history and management queries page on the server',()=>{
 assert.equal(compactPage('/admin/report-history',{status:'pending',page:2}),'/admin/report-history?status=pending&page=2&size=5');
 assert.equal(compactPage('/admin/classifications/tags',{q:'A&B',page:1},6),'/admin/classifications/tags?q=A%26B&page=1&size=6');
 assert.equal(compactPage('/admin/audit',{q:'director',action:'',page:1}),'/admin/audit?q=director&page=1&size=5');
});
test('destructive actions require exact typed confirmation and do not cross modes',()=>{
 assert.equal(validateConfirmation('DELETE','DELETE'),true);
 assert.equal(validateConfirmation(' delete ','DELETE'),false);
 assert.equal(validateConfirmation('MERGE','DELETE'),false);
 assert.equal(validateConfirmation('MERGE','MERGE'),true);
});
test('audit display and classification categories are stable',()=>{
 assert.equal(auditSummary('catalog.update','Orbit'),'catalog · update — Orbit');
 assert.deepEqual(CATEGORIES,['genres','countries','languages','tags']);
});
