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
