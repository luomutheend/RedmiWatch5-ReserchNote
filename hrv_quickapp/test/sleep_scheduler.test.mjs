import assert from 'node:assert/strict';
import test from 'node:test';
import {
  SCHED_OPTIONS,
  getEffectiveIntervalMin,
  formatSchedButton,
  evaluateSleepState,
} from '../src/common/sleep_scheduler.js';

function localTs(hour, min = 0) {
  const d = new Date(2026, 11, 12, hour, min, 0, 0);
  return d.getTime();
}

test('SCHED_OPTIONS, getEffectiveIntervalMin, and formatSchedButton behave cleanly', () => {
  assert.equal(SCHED_OPTIONS[0], 'smart');
  assert.equal(getEffectiveIntervalMin('smart', false), 15);
  assert.equal(getEffectiveIntervalMin('smart', true), 5);
  assert.equal(getEffectiveIntervalMin(30, true), 30);
  assert.equal(getEffectiveIntervalMin(0, false), 0);

  assert.equal(formatSchedButton('smart', false), '醒15分');
  assert.equal(formatSchedButton('smart', true), '睡5分');
  assert.equal(formatSchedButton(15, true), '15分');
  assert.equal(formatSchedButton(0, false), '关');
});

test('Nighttime quiet & low resting HR transitions 15 -> 5 min (asleep)', () => {
  let st = { isSleeping: false, quietStreak: 0, failStreak: 0 };
  // First quiet window at 22:30 (night, not deep night) with bpm=70 -> stays awake (quietStreak=1)
  st = evaluateSleepState(st, {
    nowMs: localTs(22, 30),
    deltaSteps: 0,
    bpm: 70,
    validBeats: 42,
    wasManual: false,
  });
  assert.equal(st.isSleeping, false);
  assert.equal(st.quietStreak, 1);

  // Second consecutive quiet window at 22:45 -> enters sleep (5 min)
  st = evaluateSleepState(st, {
    nowMs: localTs(22, 45),
    deltaSteps: 1,
    bpm: 66,
    validBeats: 45,
    wasManual: false,
  });
  assert.equal(st.isSleeping, true);
  assert.equal(getEffectiveIntervalMin('smart', st.isSleeping), 5);
});

test('Deep-night (23:00-06:00) low HR locks sleep in 1 cycle', () => {
  const st = evaluateSleepState(
    { isSleeping: false, quietStreak: 0, failStreak: 0 },
    { nowMs: localTs(1, 15), deltaSteps: 0, bpm: 62, validBeats: 45, wasManual: false }
  );
  assert.equal(st.isSleeping, true);
  assert.equal(getEffectiveIntervalMin('smart', st.isSleeping), 5);
});

test('Daytime nap (14:00) with 2 quiet low-HR high-quality windows enters sleep', () => {
  let st = { isSleeping: false, quietStreak: 0, failStreak: 0 };
  st = evaluateSleepState(st, {
    nowMs: localTs(14, 0),
    deltaSteps: 0,
    bpm: 64,
    validBeats: 48,
    wasManual: false,
  });
  assert.equal(st.isSleeping, false);
  st = evaluateSleepState(st, {
    nowMs: localTs(14, 15),
    deltaSteps: 0,
    bpm: 63,
    validBeats: 46,
    wasManual: false,
  });
  assert.equal(st.isSleeping, true);
});

test('Turnover hysteresis keeps sleeping on 1-4 steps, wakes on >=5 steps, >=80 bpm, or manual tap', () => {
  const sleeping = { isSleeping: true, quietStreak: 3, failStreak: 0 };

  // Minor turnover (2 steps, 64 bpm) -> stays asleep
  const turn = evaluateSleepState(sleeping, {
    nowMs: localTs(2, 0),
    deltaSteps: 2,
    bpm: 64,
    validBeats: 40,
    wasManual: false,
  });
  assert.equal(turn.isSleeping, true);

  // Walking (8 steps) -> wakes up (15 min)
  const walk = evaluateSleepState(sleeping, {
    nowMs: localTs(7, 30),
    deltaSteps: 8,
    bpm: 74,
    validBeats: 35,
    wasManual: false,
  });
  assert.equal(walk.isSleeping, false);
  assert.equal(getEffectiveIntervalMin('smart', walk.isSleeping), 15);

  // High resting HR (>= 80 bpm) -> wakes up
  const highHr = evaluateSleepState(sleeping, {
    nowMs: localTs(7, 35),
    deltaSteps: 0,
    bpm: 82,
    validBeats: 40,
    wasManual: false,
  });
  assert.equal(highHr.isSleeping, false);

  // Manual start/finish -> immediately awake
  const manualWake = evaluateSleepState(sleeping, {
    nowMs: localTs(3, 10),
    deltaSteps: 0,
    bpm: 60,
    validBeats: 45,
    wasManual: true,
  });
  assert.equal(manualWake.isSleeping, false);
});
