import assert from 'node:assert/strict';
import { existsSync } from 'node:fs';
import test from 'node:test';

test('study links round-trip exact Japanese spelling and reserved characters', async () => {
  const file = new URL('../src/lib/studyLinks.ts', import.meta.url);
  assert.ok(existsSync(file), 'study link parser is missing');
  const { studyHash, parseStudyLink } = await import(file);
  const text = '学生会 + A&B #1 / 入部';
  assert.deepEqual(parseStudyLink(studyHash('anime-test', text)), {deck:'anime-test', word:text});
  assert.deepEqual(parseStudyLink(studyHash('anime-test')), {deck:'anime-test'});
  assert.equal(parseStudyLink('#vocab'), null);
  for (const hash of ['#vocab?word=x', '#vocab?deck=a&deck=b', '#vocab?deck=a&word=', '#vocab?deck=../a', '#vocab?deck=a&word=%00']) {
    assert.deepEqual(parseStudyLink(hash), {invalid:true});
  }
});

test('a daily clip may identify a positive example within the linked public word', async () => {
  const {parseStudyLink,studyHash}=await import('../src/lib/studyLinks.ts');
  assert.deepEqual(parseStudyLink(studyHash('anime-kosys', '申す', 42)), {deck:'anime-kosys', word:'申す', example:42});
  assert.deepEqual(parseStudyLink('#vocab?deck=a&example=42'), {invalid:true});
  assert.deepEqual(parseStudyLink('#vocab?deck=a&word=x&example=-1'), {invalid:true});
});
