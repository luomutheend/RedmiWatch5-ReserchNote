import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';
import { createHrvEngine, decodeRawSession } from '../src/common/hrv_dsp.js';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const EXPORTS_DIR = process.env.HRV_EXPORTS_DIR || path.resolve(__dirname, '../../exports');

function resolveExportFile(t, filename) {
  const fullPath = path.join(EXPORTS_DIR, filename);
  if (!fs.existsSync(fullPath)) {
    t.skip(`private export fixture not present: ${filename}`);
    return null;
  }
  return fullPath;
}

function synthesizePpg(rrListMs, sampleRateHz = 50, baseline = 200000, amp = 8000, sign = 1) {
  const dt = 1000 / sampleRateHz;
  const peakTimes = [];
  let t = 500;
  for (const rr of rrListMs) {
    peakTimes.push(t);
    t += rr;
  }
  const endTime = t + 400;
  const samples = [];
  for (let ts = 0; ts <= endTime; ts += dt) {
    let pulse = 0;
    for (const pt of peakTimes) {
      const diff = (ts - pt) / 85;
      if (Math.abs(diff) < 5) {
        pulse += Math.exp(-0.5 * diff * diff);
      }
    }
    const raw = Math.round(baseline + sign * amp * pulse);
    samples.push({ raw, ts });
  }
  return samples;
}

test('Test 1: alternating 980/1020 ms synthetic 50 Hz PPG recovers RMSSD/SDNN/BPM', () => {
  const rrs = [];
  for (let i = 0; i < 30; i++) {
    rrs.push(i % 2 === 0 ? 980 : 1020);
  }
  const samples = synthesizePpg(rrs, 50);
  const eng = createHrvEngine();
  let last = null;
  for (const s of samples) {
    last = eng.pushSample(s.raw, s.ts);
  }
  assert.ok(last, 'metrics returned');
  assert.ok(last.signalOk, 'signalOk should be true');
  assert.ok(last.bpm >= 58 && last.bpm <= 62, `expected bpm in [58,62], got ${last.bpm}`);
  assert.ok(
    last.rmssd !== null && last.rmssd >= 33 && last.rmssd <= 47,
    `expected rmssd in [33,47], got ${last.rmssd}`
  );
  assert.ok(
    last.sdnn !== null && last.sdnn >= 15 && last.sdnn <= 25,
    `expected sdnn in [15,25], got ${last.sdnn}`
  );
});

test('Test 2: unsigned 32-bit negative int32 wraparound handled cleanly', () => {
  const rrs = Array(15).fill(800);
  const samples = synthesizePpg(rrs, 50, 0xfff00000, 12000);
  const eng = createHrvEngine();
  let last = null;
  for (const s of samples) {
    // Pass as signed 32-bit negative integer (JS bitwise >> 0)
    const signed = s.raw | 0;
    assert.ok(signed < 0, 'test input should be negative signed int32');
    last = eng.pushSample(signed, s.ts);
    assert.ok(!Number.isNaN(last.lastRaw));
    assert.ok(last.lastRaw > 0xf0000000);
  }
  assert.ok(last.bpm !== null && last.bpm >= 72 && last.bpm <= 78, `bpm=${last.bpm}`);
  assert.ok(last.rmssd !== null && !Number.isNaN(last.rmssd), `rmssd=${last.rmssd}`);
});

test('Test 3: motion/ectopic spike outlier rejected without exploding RMSSD', () => {
  const rrs = [
    1000, 1000, 1000, 1000, 1000, 1000,
    450, 1550, // single ectopic / false beat pair -> >25% deviation from 1000 ms median
    1000, 1000, 1000, 1000, 1000, 1000,
  ];
  const samples = synthesizePpg(rrs, 50);
  const eng = createHrvEngine();
  let last = null;
  for (const s of samples) {
    last = eng.pushSample(s.raw, s.ts);
  }
  assert.ok(last.rmssd !== null, 'rmssd computed');
  assert.ok(last.rmssd < 25, `outlier should be rejected; expected rmssd < 25, got ${last.rmssd}`);
});

test('Test 4: 25 Hz PPG stream (40 ms period) recovers BPM, RMSSD, and SDNN accurately', () => {
  const rrs = [];
  for (let i = 0; i < 30; i++) {
    rrs.push(i % 2 === 0 ? 980 : 1020);
  }
  const samples = synthesizePpg(rrs, 25);
  const eng = createHrvEngine();
  let last = null;
  for (const s of samples) {
    last = eng.pushSample(s.raw, s.ts);
  }
  assert.ok(last && last.signalOk, '25 Hz signalOk should be true');
  assert.ok(last.hz >= 24 && last.hz <= 26, `expected hz ~25, got ${last.hz}`);
  assert.ok(last.bpm >= 58 && last.bpm <= 62, `expected bpm in [58,62], got ${last.bpm}`);
  assert.ok(
    last.rmssd !== null && last.rmssd >= 32 && last.rmssd <= 48,
    `expected rmssd in [32,48], got ${last.rmssd}`
  );
  assert.ok(
    last.sdnn !== null && last.sdnn >= 14 && last.sdnn <= 26,
    `expected sdnn in [14,26], got ${last.sdnn}`
  );
  assert.ok(last.acAmp > 0, `expected acAmp > 0, got ${last.acAmp}`);
});

test('Test 5: inverted-polarity PPG waveform flips to polarity - and recovers BPM and RMSSD', () => {
  const rrs = [];
  for (let i = 0; i < 30; i++) {
    rrs.push(i % 2 === 0 ? 980 : 1020);
  }
  const samples = synthesizePpg(rrs, 50, 200000, 8000, -1);
  const eng = createHrvEngine();
  let last = null;
  for (const s of samples) {
    last = eng.pushSample(s.raw, s.ts);
  }
  assert.ok(last && last.signalOk, 'inverted PPG signalOk should be true');
  assert.equal(last.polarity, '-', `expected polarity -, got ${last.polarity}`);
  assert.ok(last.bpm >= 58 && last.bpm <= 62, `expected bpm in [58,62], got ${last.bpm}`);
  assert.ok(
    last.rmssd !== null && last.rmssd >= 33 && last.rmssd <= 47,
    `expected rmssd in [33,47], got ${last.rmssd}`
  );
});

test('Test 6: 25 Hz stream delivered in 10-sample 400ms FIFO bursts de-jitters cleanly', () => {
  const rrs = [];
  for (let i = 0; i < 30; i++) {
    rrs.push(i % 2 === 0 ? 980 : 1020);
  }
  const samples = synthesizePpg(rrs, 25);
  const eng = createHrvEngine();
  let last = null;
  let maxBatch = 0;
  for (let i = 0; i < samples.length; i += 10) {
    const chunk = samples.slice(i, i + 10);
    const batchTs = chunk[chunk.length - 1].ts;
    for (const s of chunk) {
      last = eng.pushSample(s.raw, batchTs);
      if (last && last.lastBatchSize > maxBatch) maxBatch = last.lastBatchSize;
    }
  }
  last = eng.flush();
  assert.ok(last && last.signalOk, 'batched 25 Hz signalOk should be true');
  assert.equal(maxBatch, 10, `expected full 10-sample bursts, got maxBatch=${maxBatch}`);
  assert.ok(last.hz >= 24 && last.hz <= 26, `expected de-jittered hz ~25, got ${last.hz}`);
  assert.ok(last.bpm >= 58 && last.bpm <= 62, `expected bpm in [58,62], got ${last.bpm}`);
  assert.ok(
    last.rmssd !== null && last.rmssd >= 32 && last.rmssd <= 48,
    `expected rmssd in [32,48], got ${last.rmssd}`
  );
  assert.ok(
    last.sdnn !== null && last.sdnn >= 14 && last.sdnn <= 26,
    `expected sdnn in [14,26], got ${last.sdnn}`
  );
});

test('Test 7: startup transients within first 3 seconds (warmupMs) are discarded', () => {
  const cleanRrs = Array(20).fill(1000);
  const samples = synthesizePpg(cleanRrs, 25);
  // Inject bogus spikes during first 2.5s (t <= 2500 ms) so peak detector sees false RR beats
  for (let i = 0; i < samples.length; i++) {
    const ts = samples[i].ts;
    if (Math.abs(ts - 900) < 45 || Math.abs(ts - 1800) < 45 || Math.abs(ts - 2450) < 45) {
      samples[i].raw += 14000;
    }
  }
  const eng = createHrvEngine({ warmupMs: 3000 });
  let last = null;
  for (const s of samples) {
    last = eng.pushSample(s.raw, s.ts);
  }
  assert.ok(last && last.rmssd !== null, 'rmssd computed after warm-up');
  assert.ok(last.bpm >= 58 && last.bpm <= 62, `expected bpm ~60, got ${last.bpm}`);
  assert.ok(last.rmssd < 8, `startup transients should be discarded; expected rmssd < 8, got ${last.rmssd}`);
  assert.ok(last.sdnn < 8, `startup transients should be discarded; expected sdnn < 8, got ${last.sdnn}`);
});

test('Test 8: cross-gap beats after missed/rejected pulse do not inflate RMSSD or pNN50', () => {
  // Segment A: 1000 ms (~60 bpm) for ~10s, then a single 1500 ms missed beat, then Segment B shifted to 850 ms ->
  // actually simplest clean non-contiguous pair: Segment A = alternating 980/1020 or steady 1000ms,
  // missed beat 1800ms (>25% outlier rejected), then Segment B = steady 1180ms (>=25% change would shift regime,
  // OR 1000ms -> 2500ms missed beat (>maxRrMs=2000) -> 1200ms within 25% of 1000ms!)
  // Notice: 1000 ms, then a 2500 ms pause (>maxRrMs), then 1180 ms (within 25% of 1000 ms)!
  // Without gap-awareness, |1180 - 1000| = 180 ms diff enters RMSSD & pNN50!
  // With gap-awareness, post-gap 1180 ms has contiguous=false, so pairs stay 0 ms diff.
  const rrs = [
    1000, 1000, 1000, 1000, 1000, 1000, 1000, 1000, 1000,
    2500, // missed beats (> maxRrMs = 2000), breaks continuity
    1180, 1180, 1180, 1180, 1180, 1180, 1180, 1180, 1180,
  ];
  const samples = synthesizePpg(rrs, 25);
  const eng = createHrvEngine({ warmupMs: 3000 });
  let last = null;
  for (const s of samples) {
    last = eng.pushSample(s.raw, s.ts);
  }
  assert.ok(last && last.rmssd !== null, 'rmssd computed');
  assert.ok(last.rmssd < 10, `cross-gap diff must be excluded; expected rmssd < 10, got ${last.rmssd}`);
  assert.equal(last.pnn50, 0, `cross-gap diff must be excluded; expected pnn50 == 0, got ${last.pnn50}`);
});

test('Test 9: 25 Hz 10-sample FIFO bursts with +/-60ms OS scheduling jitter stay phase-locked', () => {
  const rrs = Array(25).fill(1000);
  const samples = synthesizePpg(rrs, 25);
  const eng = createHrvEngine({ warmupMs: 3000 });
  let last = null;
  for (let i = 0, b = 0; i < samples.length; i += 10, b++) {
    const chunk = samples.slice(i, i + 10);
    const jitter = b % 2 === 0 ? 60 : -60;
    const jitteredTs = chunk[chunk.length - 1].ts + jitter;
    for (const s of chunk) {
      last = eng.pushSample(s.raw, jitteredTs);
    }
  }
  last = eng.flush();
  assert.ok(last && last.signalOk, 'PLL jitter test signalOk should be true');
  assert.ok(last.hz >= 24 && last.hz <= 26, `expected hz in [24,26], got ${last.hz}`);
  assert.ok(last.bpm >= 58 && last.bpm <= 62, `expected bpm in [58,62], got ${last.bpm}`);
  assert.ok(last.rmssd !== null && last.rmssd < 10, `expected rmssd < 10 under jitter, got ${last.rmssd}`);
  assert.ok(last.sdnn !== null && last.sdnn < 10, `expected sdnn < 10 under jitter, got ${last.sdnn}`);
});

test('Test 10: getRawSession() + decodeRawSession() roundtrips raw PPG, timestamps, and RR losslessly', () => {
  const rrs = [960, 1040, 950, 1050, 970, 1030, 960, 1040];
  const baseTs = 1765500000000;
  const samples = synthesizePpg(rrs, 25, 0xfff80000, 9000);
  const eng = createHrvEngine({ warmupMs: 2000 });
  for (let i = 0; i < samples.length; i += 5) {
    const chunk = samples.slice(i, i + 5);
    const arrival = baseTs + chunk[chunk.length - 1].ts;
    for (const s of chunk) {
      eng.pushSample(s.raw | 0, arrival);
    }
  }
  const metrics = eng.flush();
  const sess = eng.getRawSession();
  assert.equal(sess.sampleCount, samples.length);
  assert.equal(sess.dppg.length, samples.length - 1);
  assert.equal(sess.dt.length, samples.length - 1);
  assert.equal(sess.rr.length, metrics.validBeats);
  assert.equal(sess.rrContig.length, sess.rr.length);

  const decoded = decodeRawSession(sess);
  assert.equal(decoded.ppg.length, samples.length);
  assert.equal(decoded.ts.length, samples.length);
  for (let i = 0; i < samples.length; i++) {
    assert.equal(decoded.ppg[i], samples[i].raw >>> 0);
    if (i > 0) assert.ok(decoded.ts[i] >= decoded.ts[i - 1]);
  }
});

test('Test 11: maxRawSamples caps stored PPG samples and reset() clears raw buffer', () => {
  const samples = synthesizePpg(Array(15).fill(800), 25);
  const eng = createHrvEngine({ maxRawSamples: 50 });
  for (const s of samples) eng.pushSample(s.raw, s.ts);
  eng.flush();
  const sess1 = eng.getRawSession();
  assert.equal(sess1.sampleCount, 50);
  assert.equal(sess1.dppg.length, 49);

  eng.reset();
  const sess2 = eng.getRawSession();
  assert.equal(sess2.sampleCount, 0);
  assert.equal(sess2.rr.length, 0);
});

test('Test 12: 50 Hz 20-sample FIFO bursts with +/-60ms OS jitter lock to ~50 Hz cleanly', () => {
  const rrs = Array(35).fill(1000);
  const samples = synthesizePpg(rrs, 50);
  const eng = createHrvEngine({ warmupMs: 3000 });
  let last = null;
  for (let i = 0, b = 0; i < samples.length; i += 20, b++) {
    const chunk = samples.slice(i, i + 20);
    const jitter = b % 2 === 0 ? 60 : -60;
    const batchTs = chunk[chunk.length - 1].ts + jitter;
    for (const s of chunk) {
      last = eng.pushSample(s.raw, batchTs);
    }
  }
  last = eng.flush();
  assert.ok(last && last.signalOk, '50 Hz burst signalOk should be true');
  assert.ok(last.hz >= 47 && last.hz <= 53, `expected hz ~50, got ${last.hz}`);
  assert.ok(last.bpm >= 58 && last.bpm <= 62, `expected bpm ~60, got ${last.bpm}`);
  assert.ok(last.rmssd !== null && last.rmssd < 10, `expected rmssd < 10, got ${last.rmssd}`);
  const sess = eng.getRawSession();
  const zeroDts = sess.dt.filter((d) => d === 0).length;
  assert.equal(zeroDts, 0, `expected zero dt=0 backward snapbacks, got ${zeroDts}`);
});

test('Test 13: Real watch 2400-sample PPG replay in 20-sample 400ms bursts eliminates PLL snapback & stabilizes RMSSD', (t) => {
  const rawPath = resolveExportFile(t, 'hrv_raw_20261212_163846.json');
  if (!rawPath) return;
  const payload = JSON.parse(fs.readFileSync(rawPath, 'utf8'));
  const rawSess = payload.sessions.find((s) => s.hasRaw);
  assert.ok(rawSess && rawSess.ppg && rawSess.ppg.length === 2400, 'real 2400-sample session loaded');

  const eng = createHrvEngine({ warmupMs: 3000 });
  const totalSamples = rawSess.ppg.length;
  // Hardware delivered 20-sample bursts every ~400ms (approx 45..50 Hz real period -> ~48s for 2400 samples)
  const batchPeriodMs = 400;
  let last = null;
  for (let i = 0; i < totalSamples; i += 20) {
    const chunk = rawSess.ppg.slice(i, i + 20);
    const batchTs = ((i / 20) + 1) * batchPeriodMs;
    for (const v of chunk) {
      last = eng.pushSample(v, batchTs);
    }
  }
  last = eng.flush();
  const outSess = eng.getRawSession();
  const zeroDts = outSess.dt.filter((d) => d === 0).length;

  assert.ok(last.bpm >= 68 && last.bpm <= 78, `expected true HR in [68,78] bpm, got ${last.bpm}`);
  assert.ok(last.hz >= 45 && last.hz <= 52, `expected real burst rate in [45,52] Hz, got ${last.hz}`);
  assert.ok(last.validBeats >= 35, `expected >= 35 valid beats in 48s slice, got ${last.validBeats}`);
  assert.ok(
    last.rmssd !== null && last.rmssd >= 25 && last.rmssd <= 55,
    `expected clean real RMSSD in [25,55] ms (vs broken 74.1 ms), got ${last.rmssd}`
  );
  assert.equal(zeroDts, 0, `expected 0 dt=0 snapbacks (was 117), got ${zeroDts}`);
});

function replaySessionWithBatchArrival(rawSess) {
  const ppg = rawSess.ppg;
  const ts = rawSess.tsMs;
  const eng = createHrvEngine({ warmupMs: 3000 });
  const dts = [];
  for (let i = 1; i < ts.length; i++) dts.push(ts[i] - ts[i - 1]);
  const hasOldSnapbacks = dts.filter((d) => d === 0).length > 10;

  let last = null;
  if (hasOldSnapbacks) {
    // Reconstruct true ~400ms arrival cadence for pre-v0.6 session (Session 4)
    for (let i = 0; i < ppg.length; i += 20) {
      const chunk = ppg.slice(i, i + 20);
      const batchTs = ((i / 20) + 1) * 400;
      for (const v of chunk) last = eng.pushSample(v, batchTs);
    }
  } else {
    // Group into 20-sample FIFO bursts delivered at batch end timestamps (or exact sample rate batches)
    let batchSize = 20;
    if (ts.length > 100 && ts[50] - ts[0] > 1700) {
      // Session 2 starts at ~25 Hz (40ms) -> 10-sample batches every 400ms
      batchSize = 10;
    }
    let i = 0;
    while (i < ppg.length) {
      const dtNow = i > 0 ? ts[i] - ts[i - 1] : 40;
      const curBatch = dtNow < 30 ? 20 : batchSize;
      const chunkEnd = Math.min(ppg.length, i + curBatch);
      const batchTs = ts[chunkEnd - 1];
      for (let j = i; j < chunkEnd; j++) {
        last = eng.pushSample(ppg[j], batchTs);
      }
      i = chunkEnd;
    }
  }
  last = eng.flush();
  return { last, sess: eng.getRawSession() };
}

test('Test 14: All 4 real sessions from 17:05 export eliminate HR doubling and stabilize HRV', (t) => {
  const rawPath = resolveExportFile(t, 'hrv_raw_20261212_170519.json');
  if (!rawPath) return;
  const payload = JSON.parse(fs.readFileSync(rawPath, 'utf8'));
  const sessions = payload.sessions.filter((s) => s.hasRaw);
  assert.equal(sessions.length, 4, 'expected 4 raw sessions');

  const results = sessions.map((s) => replaySessionWithBatchArrival(s));

  // Session 1 (17:03:59): formerly bpm=146 -> true ~71 bpm
  assert.ok(results[0].last.bpm >= 65 && results[0].last.bpm <= 78, `S1 bpm=${results[0].last.bpm}`);
  assert.ok(results[0].last.rmssd >= 25 && results[0].last.rmssd <= 55, `S1 rmssd=${results[0].last.rmssd}`);
  assert.ok(results[0].last.validBeats >= 45, `S1 beats=${results[0].last.validBeats}`);

  // Session 2 (17:01:15): 25 Hz -> 50 Hz switch, formerly bpm=95 rmssd=91.2
  assert.ok(results[1].last.bpm >= 60 && results[1].last.bpm <= 80, `S2 bpm=${results[1].last.bpm}`);
  assert.ok(results[1].last.rmssd >= 25 && results[1].last.rmssd <= 60, `S2 rmssd=${results[1].last.rmssd}`);
  assert.ok(results[1].last.validBeats >= 45, `S2 beats=${results[1].last.validBeats}`);

  // Session 3 (16:59:55): formerly bpm=168 -> true ~75 bpm
  assert.ok(results[2].last.bpm >= 68 && results[2].last.bpm <= 80, `S3 bpm=${results[2].last.bpm}`);
  assert.ok(results[2].last.rmssd >= 25 && results[2].last.rmssd <= 50, `S3 rmssd=${results[2].last.rmssd}`);
  assert.ok(results[2].last.sdnn >= 35 && results[2].last.sdnn <= 75, `S3 sdnn=${results[2].last.sdnn}`);
  assert.ok(results[2].last.validBeats >= 55, `S3 beats=${results[2].last.validBeats}`);

  // Session 4 (16:50:43): formerly rmssd=101.8 -> clean ~38 ms
  assert.ok(results[3].last.bpm >= 75 && results[3].last.bpm <= 86, `S4 bpm=${results[3].last.bpm}`);
  assert.ok(results[3].last.rmssd >= 25 && results[3].last.rmssd <= 50, `S4 rmssd=${results[3].last.rmssd}`);
});

test('Test 15: Mid-session 25 Hz -> 50 Hz hardware rate switch tracks smoothly via 8-batch sliding PLL', () => {
  const part1Rrs = Array(50).fill(800); // 40s at 75 BPM
  const s1 = synthesizePpg(part1Rrs, 25);
  // Start part 2 cleanly at 50 Hz from end of part 1 (aligned to a beat phase)
  const lastT = s1[s1.length - 1].ts;
  const s2 = synthesizePpg(Array(25).fill(800), 50).map((x) => ({ raw: x.raw, ts: lastT + 40 + x.ts }));

  const eng = createHrvEngine({ warmupMs: 3000 });
  let last = null;
  for (let i = 0; i < s1.length; i += 10) {
    const chunk = s1.slice(i, i + 10);
    const batchTs = chunk[chunk.length - 1].ts;
    for (const pt of chunk) last = eng.pushSample(pt.raw, batchTs);
  }
  for (let i = 0; i < s2.length; i += 20) {
    const chunk = s2.slice(i, i + 20);
    const batchTs = chunk[chunk.length - 1].ts;
    for (const pt of chunk) last = eng.pushSample(pt.raw, batchTs);
  }
  last = eng.flush();

  assert.ok(last.hz >= 47 && last.hz <= 53, `expected switched rate ~50 Hz, got ${last.hz}`);
  assert.ok(last.bpm >= 72 && last.bpm <= 78, `expected bpm ~75, got ${last.bpm}`);
  assert.ok(last.rmssd !== null && last.rmssd < 15, `expected rmssd < 15, got ${last.rmssd}`);
  assert.ok(last.sdnn !== null && last.sdnn < 25, `expected sdnn < 25, got ${last.sdnn}`);
});

test('Test 16: All 9 real sessions from 20:11 export avoid PLL gap deadlock and clean early SDNN outliers', (t) => {
  const rawPath = resolveExportFile(t, 'hrv_raw_20261212_201143.json');
  if (!rawPath) return;
  const payload = JSON.parse(fs.readFileSync(rawPath, 'utf8'));
  const sessions = payload.sessions.filter((s) => s.hasRaw);
  assert.equal(sessions.length, 9, 'expected 9 raw sessions');

  const replayed = sessions.map((s) => {
    const ppg = s.ppg;
    const ts = s.tsMs;
    const eng = createHrvEngine({ warmupMs: 3000 });
    let last = null;
    let i = 0;
    while (i < ppg.length) {
      const dtNow = i + 1 < ts.length ? ts[i + 1] - ts[i] : 40;
      const bSize = dtNow < 30 ? 20 : 10;
      const chunkEnd = Math.min(ppg.length, i + bSize);
      const batchTs = ts[chunkEnd - 1];
      for (let j = i; j < chunkEnd; j++) {
        last = eng.pushSample(ppg[j], batchTs);
      }
      i = chunkEnd;
    }
    last = eng.flush();
    return { last, out: eng.getRawSession(), old: s.metrics };
  });

  // Zero dt === 0 snapbacks across all 9 sessions
  for (let i = 0; i < replayed.length; i++) {
    const zeroDts = replayed[i].out.dt.filter((d) => d === 0).length;
    assert.equal(zeroDts, 0, `Session ${i + 1} had ${zeroDts} dt=0 snapbacks`);
  }

  // Sessions 1, 6, 7, 8, 9 had only 7..19 validPairs due to PLL deadlock; now >= 25 validPairs!
  for (const idx of [0, 5, 6, 7, 8]) {
    const vp = replayed[idx].last.validPairs;
    assert.ok(vp >= 25, `Session ${idx + 1} validPairs=${vp} (expected >= 25, was 7..19)`);
  }

  // Sessions 2, 4, 5 had SDNN inflated to 132..152 ms by early outliers; retroactive median filter fixes < 95 ms!
  for (const idx of [1, 3, 4]) {
    const sdnn = replayed[idx].last.sdnn;
    assert.ok(sdnn !== null && sdnn < 95, `Session ${idx + 1} sdnn=${sdnn} (expected < 95 ms)`);
  }
});

test('Test 17: Warmup-locked polarity prevents mid-session flips and passes all 9 sessions in 20:11 export', (t) => {
  const rawPath = resolveExportFile(t, 'hrv_raw_20261212_201143.json');
  if (!rawPath) return;
  const payload = JSON.parse(fs.readFileSync(rawPath, 'utf8'));
  const sessions = payload.sessions.filter((s) => s.hasRaw);
  assert.equal(sessions.length, 9, 'expected 9 raw sessions');

  let pairSum = 0;
  let passCount = 0;
  for (let idx = 0; idx < sessions.length; idx++) {
    const s = sessions[idx];
    const ppg = s.ppg;
    const ts = s.tsMs;
    const t0 = ts[0];
    const eng = createHrvEngine({ warmupMs: 3000 });
    let last = null;
    let lockedPol = null;
    let postWarmupFlips = 0;
    let i = 0;
    while (i < ppg.length) {
      const dtNow = i + 1 < ts.length ? ts[i + 1] - ts[i] : 40;
      const bSize = dtNow < 30 ? 20 : 10;
      const chunkEnd = Math.min(ppg.length, i + bSize);
      const batchTs = ts[chunkEnd - 1];
      for (let j = i; j < chunkEnd; j++) {
        last = eng.pushSample(ppg[j], batchTs);
      }
      if (batchTs - t0 >= 3000 && last) {
        if (lockedPol === null) {
          lockedPol = last.polarity;
        } else if (last.polarity !== lockedPol) {
          postWarmupFlips++;
          lockedPol = last.polarity;
        }
      }
      i = chunkEnd;
    }
    last = eng.flush();
    assert.equal(postWarmupFlips, 0, `Session ${idx + 1} flipped polarity ${postWarmupFlips} times after warmup`);
    assert.ok(last.bpm >= 55 && last.bpm <= 105, `Session ${idx + 1} bpm=${last.bpm} out of resting range`);
    assert.ok(
      last.validBeats >= 15 && last.validPairs >= 8,
      `Session ${idx + 1} failed quality gate (${last.validBeats} beats / ${last.validPairs} pairs)`
    );
    pairSum += last.validPairs;
    if (last.validBeats >= 15 && last.validPairs >= 8) passCount++;
  }

  const avgPairs = pairSum / sessions.length;
  assert.equal(passCount, 9, `expected 9/9 pass, got ${passCount}/9`);
  assert.ok(avgPairs >= 35, `expected avg validPairs >= 35, got ${avgPairs.toFixed(1)}`);
});

test('Test 18: Split FIFO bursts with trailing k<4 samples estimate true fs without rate bias', () => {
  const cases = [
    { fs: 50, k: 20, split: 1 },
    { fs: 50, k: 20, split: 2 },
    { fs: 25, k: 10, split: 1 },
  ];
  for (const { fs, k, split } of cases) {
    const e = createHrvEngine();
    const step = 1000 / fs;
    let n = 0;
    for (let b = 0; b < 150; b++) {
      const end = (b + 1) * k * step;
      for (let i = 0; i < k - split; i++) {
        e.pushSample(200000 + Math.round(8000 * Math.sin((n * 2 * Math.PI) / (fs * 0.9))), end);
        n++;
      }
      for (let i = 0; i < split; i++) {
        e.pushSample(200000 + Math.round(8000 * Math.sin((n * 2 * Math.PI) / (fs * 0.9))), end + 30 + i * 15);
        n++;
      }
    }
    const last = e.flush();
    assert.ok(
      last.hz >= fs - 1.5 && last.hz <= fs + 1.5,
      `fs=${fs} k=${k} split=${split}: expected hz in [${fs - 1.5},${fs + 1.5}], got ${last.hz}`
    );
    assert.ok(
      last.bpm >= 64 && last.bpm <= 69,
      `fs=${fs} k=${k} split=${split}: expected bpm in [64,69], got ${last.bpm}`
    );
  }
});
