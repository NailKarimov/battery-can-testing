/* The twin is only worth having if someone checks it.

   `scripts/build_pages.py` records what the Python decided — for readings taken out of the real runs
   and for a few thousand generated ones, for every message on the bus and for a whole diagnostic
   session — into `vectors.json`. This replays all of it through `site/js/twin.js` and fails if a
   single number differs.

       node --test site/test/

   Run from the repository root. No dependencies: Node's own test runner, nothing else. */

import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';

import Twin from '../js/twin.js';

const vectors = JSON.parse(readFileSync(new URL('./vectors.json', import.meta.url), 'utf8'));
const SPEC = JSON.parse(readFileSync(new URL('../data/spec.js', import.meta.url), 'utf8').replace(/^window\.SPEC_DATA = |;\s*$/g, ''));

const close = (mine, theirs, what) =>
  assert.ok(
    Math.abs(mine - theirs) < 1e-6,
    `${what}: the twin said ${mine}, Python said ${theirs}`
  );

test('the twin decides every recorded reading exactly as Python did', () => {
  let checked = 0;
  for (const batch of vectors.decisions) {
    const bms = new Twin.Bms();
    for (const step of batch.steps) {
      const limits = bms.decide({ ...step.r });
      const where = `${batch.name} at ${step.r.clock} s`;
      close(limits.charge_current_a, step.l.charge_current_a, `${where}: charge limit`);
      close(limits.discharge_current_a, step.l.discharge_current_a, `${where}: discharge limit`);
      close(limits.charge_voltage_v, step.l.charge_voltage_v, `${where}: charge voltage`);
      assert.equal(limits.flags, step.l.flags, `${where}: flags`);
      assert.equal(limits.why, step.l.why, `${where}: the reason given`);
      assert.equal(bms.contactorClosed ? 1 : 0, step.k, `${where}: the contactor`);
      checked += 1;
    }
  }
  assert.ok(checked > 2000, `only ${checked} decisions were checked`);
});

test('the twin draws current exactly as the Python charger did', () => {
  for (const [index, batch] of vectors.obedience.entries()) {
    const consumer = new Twin.Consumer({}, batch.wants);
    for (const step of batch.steps) {
      if (step.hear) {
        consumer.hear({ charge_current_a: step.hear[0], discharge_current_a: step.hear[1] }, step.t);
        continue;
      }
      const drawn = consumer.step(step.t, 0.05);
      close(drawn, step.a, `charger ${index} at ${step.t} s: current drawn`);
      close(consumer.allowed(step.t), step.allowed, `charger ${index} at ${step.t} s: what it was allowed`);
    }
  }
});

test('the twin lays every signal into the same bytes', () => {
  const byName = Object.fromEntries(SPEC.messages.map((message) => [message.name, message]));
  for (const row of vectors.frames) {
    const message = byName[row.message];
    assert.ok(message, `no message called ${row.message} in the spec`);
    const mine = Twin.encode(message, row.values);
    assert.deepEqual(
      mine,
      row.data,
      `${row.message}: the twin encoded ${mine.map((b) => b.toString(16)).join(' ')}, ` +
        `Python encoded ${row.data.map((b) => b.toString(16)).join(' ')}`
    );
    const back = Twin.decode(message, row.data);
    for (const [name, value] of Object.entries(row.decoded)) {
      close(back[name], value, `${row.message}.${name} decoded`);
    }
  }
});

test('the twin answers a whole diagnostic session exactly as the Python server did', () => {
  const server = new Twin.Server();
  server.observe({ pack_v: 53.1, soc: 0.62, max_cell_mv: 3320, max_temp_c: 24 }, '');
  for (const turn of vectors.diagnostics) {
    const answer = server.request(turn.ask, turn.t);
    assert.deepEqual(
      answer,
      turn.say,
      `at ${turn.t} s, asked ${turn.ask.map((b) => b.toString(16)).join(' ')}: ` +
        `the twin said ${answer.map((b) => b.toString(16)).join(' ')}, Python said ${turn.say
          .map((b) => b.toString(16))
          .join(' ')}`
    );
    assert.equal(server.session.kind, turn.session, `at ${turn.t} s: the session`);
  }
});

test('the twin was built from this release of the project', () => {
  assert.equal(vectors.release, SPEC.release);
});
