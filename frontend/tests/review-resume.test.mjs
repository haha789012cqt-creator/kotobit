import assert from 'node:assert/strict';
import { existsSync } from 'node:fs';
import { test } from 'node:test';

async function load() {
  const file = new URL('../src/lib/reviewResume.ts', import.meta.url);
  assert.ok(existsSync(file), 'Review checkpoint is missing');
  return import(file.href);
}

test('only the outstanding cards stay in a checkpoint even when a learner misses repeatedly', async () => {
  const { newRound, finishQuestion } = await load();
  let round = newRound(12, 'type', '', 'en', 10, false, [{id: 5,kind:'type',retry:false}]);
  for (let i = 0; i < 80; i++) round = finishQuestion(round, 1);
  assert.deepEqual(round.remaining, [{id:5,kind:'listen',retry:true}]);
  assert.deepEqual(round.ids, [5]);
  assert.equal(round.firstPassTotal, 1);
  assert.equal(round.retries, 80);
  assert.equal(round.done, 80);
  assert.equal(finishQuestion(round, 3).remaining.length, 0);
});

test('storage rejects stale writers and corrupt or cross-account checkpoints', async () => {
  const { newRound, finishQuestion, readRound, writeRound, roundKey } = await load();
  const entries = new Map();
  globalThis.localStorage = {getItem:key=>entries.get(key) ?? null,setItem:(key,v)=>entries.set(key,v),removeItem:key=>entries.delete(key)};
  const round = newRound(7, 'listen', 'my-deck', 'en', 10, false, [{id:3,kind:'listen',retry:false}]);
  assert.equal(writeRound(7,round,null), 'ok');
  assert.deepEqual(readRound(7),round);
  entries.set(roundKey(8), entries.get(roundKey(7)));
  assert.equal(readRound(8),null);
  const newer = {...round,version: round.version+1, pending:{action:'grade',rating:1}};
  assert.equal(writeRound(7,newer,round), 'ok');
  assert.equal(writeRound(7,finishQuestion(round,3),round), 'changed');
  entries.set(roundKey(7),'{"owner":7,"remaining":[true]}');
  assert.equal(readRound(7),null);
});

test('if a pending write hits the storage limit the old resumable record is withdrawn', async () => {
  const { newRound, readRound, writeRound } = await load();
  let value = null;
  globalThis.localStorage = {getItem:()=>value,setItem:(_,v)=>{value=v},removeItem:()=>{value=null}};
  const round = newRound(1, 'flashcard', '', '', 15, false, [{id:1,kind:'flashcard',retry:false}]);
  assert.equal(writeRound(1,round,null), 'ok');
  globalThis.localStorage.setItem = () => {throw Error('QuotaExceededError')};
  assert.equal(writeRound(1,{...round,version:1,pending:{action:'grade',rating:2}},round), 'unavailable');
  assert.equal(readRound(1),null);
});

test('five-card daily rounds keep their mode and position after a refresh', async () => {
  const { newRound, readRound, writeRound, finishQuestion } = await load();
  let stored = null;
  globalThis.localStorage = {getItem:()=>stored, setItem:(_,v)=>{stored=v}, removeItem:()=>{stored=null}};
  const slots = [3,8,6,4,1].map(id=>({id,kind:'flashcard',retry:false}));
  const next = finishQuestion(newRound(9, 'flashcard', '', '', 5, true, slots), 3);
  assert.equal(writeRound(9, next, null), 'ok');
  assert.deepEqual(readRound(9), JSON.parse(JSON.stringify(next)));
});
