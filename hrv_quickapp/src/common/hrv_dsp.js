/**
 * Pure ES6 HRV DSP engine for Xiaomi Vela QuickJS runtime & Node.js tests.
 * Processes unsigned 32-bit raw PPG samples via cascaded 2nd-order Butterworth
 * 0.5-3.5 Hz bandpass filter, auto-polarity systolic slope detection, strict
 * adaptive refractory + anti-harmonic guard, 8-batch sliding PLL de-jittering,
 * and [350, 1500] ms +/-20% outlier-rejected RR statistics.
 */

function medianOf(arr) {
  if (!arr.length) return 0;
  const s = arr.slice().sort((a, b) => a - b);
  const mid = s.length >> 1;
  return s.length % 2 === 1 ? s[mid] : 0.5 * (s[mid - 1] + s[mid]);
}

function biquadHighPass(fc, fs) {
  const safeFc = Math.min(fc, 0.4 * fs);
  const w0 = (2 * Math.PI * safeFc) / fs;
  const cosw = Math.cos(w0);
  const alpha = Math.sin(w0) / Math.SQRT2;
  const a0 = 1 + alpha;
  return {
    b0: (1 + cosw) / (2 * a0),
    b1: -(1 + cosw) / a0,
    b2: (1 + cosw) / (2 * a0),
    a1: (-2 * cosw) / a0,
    a2: (1 - alpha) / a0,
  };
}

function biquadLowPass(fc, fs) {
  const safeFc = Math.min(fc, 0.45 * fs);
  const w0 = (2 * Math.PI * safeFc) / fs;
  const cosw = Math.cos(w0);
  const alpha = Math.sin(w0) / Math.SQRT2;
  const a0 = 1 + alpha;
  return {
    b0: (1 - cosw) / (2 * a0),
    b1: (1 - cosw) / a0,
    b2: (1 - cosw) / (2 * a0),
    a1: (-2 * cosw) / a0,
    a2: (1 - alpha) / a0,
  };
}

export function createHrvEngine(opts = {}) {
  const warmupMs = opts.warmupMs !== undefined ? opts.warmupMs : 3000;
  const refractoryMs = opts.refractoryMs !== undefined ? opts.refractoryMs : 350;
  const minRrMs = opts.minRrMs !== undefined ? opts.minRrMs : 350;
  const maxRrMs = opts.maxRrMs !== undefined ? opts.maxRrMs : 1500;
  const minRmssdBeats = opts.minRmssdBeats !== undefined ? opts.minRmssdBeats : 5;
  const maxHistory = opts.maxHistory !== undefined ? opts.maxHistory : 240;
  const maxRawSamples = opts.maxRawSamples !== undefined ? opts.maxRawSamples : 3600;
  const burstGapMs = opts.burstGapMs !== undefined ? opts.burstGapMs : 12;
  const hpCutoffHz = opts.hpCutoffHz !== undefined ? opts.hpCutoffHz : 0.5;
  const lpCutoffHz = opts.lpCutoffHz !== undefined ? opts.lpCutoffHz : 3.5;

  let totalSamples = 0;
  let firstSampleTs = null;
  let prevSampleTs = null;
  let rawBase = 0;
  let lastRaw = 0;

  // Cascaded 2nd-order Butterworth 0.5-3.5 Hz bandpass state
  let filterFs = 50;
  let hpCoefs = biquadHighPass(hpCutoffHz, filterFs);
  let lpCoefs = biquadLowPass(lpCutoffHz, filterFs);
  let hpX1 = 0;
  let hpX2 = 0;
  let hpY1 = 0;
  let hpY2 = 0;
  let lpX1 = 0;
  let lpX2 = 0;
  let lpY1 = 0;
  let lpY2 = 0;

  // Peak detection history (y2, y1, y0 with timestamps t2, t1, t0)
  let y2 = 0;
  let y1 = 0;
  let y0 = 0;
  let t2 = 0;
  let t1 = 0;
  let t0 = 0;

  let env = 0;
  let posSkew = 0;
  let negSkew = 0;
  let polarity = 1;
  let polarityLocked = false;
  let lastPeakTs = null;
  let gapBeforeNext = true;
  let rrList = [];
  let recentMedianWindow = [];
  let pendingOutliers = [];

  // Sample rate estimation over trailing timestamps
  let tsRing = [];
  let avgSamplePeriodMs = 20;

  // 8-batch sliding-window burst PLL state
  let burstBuf = [];
  let burstStartArrivalMs = null;
  let lastArrivalMs = null;
  let prevBatchEndMs = null;
  let batchRing = [];
  let virtualEndMs = null;
  let lastEmittedTs = null;
  let smoothedStepMs = 20;
  let seenBatch = false;
  let batchCount = 0;
  let lastBatchSize = 1;
  let cumSamples = 0;
  let prevBatchCum = 0;
  let lastMetrics = null;

  // Bounded lossless raw-session capture (first value + delta PPG + delta ts)
  let rawStartTs = 0;
  let rawPpg0 = 0;
  let rawPrevVal = 0;
  let rawPrevTs = 0;
  let rawDppg = [];
  let rawDt = [];
  let rawCount = 0;

  function resetFilters(fs) {
    filterFs = fs;
    hpCoefs = biquadHighPass(hpCutoffHz, filterFs);
    lpCoefs = biquadLowPass(lpCutoffHz, filterFs);
  }

  function reset() {
    totalSamples = 0;
    firstSampleTs = null;
    prevSampleTs = null;
    rawBase = 0;
    lastRaw = 0;
    resetFilters(50);
    hpX1 = 0;
    hpX2 = 0;
    hpY1 = 0;
    hpY2 = 0;
    lpX1 = 0;
    lpX2 = 0;
    lpY1 = 0;
    lpY2 = 0;
    y2 = 0;
    y1 = 0;
    y0 = 0;
    t2 = 0;
    t1 = 0;
    t0 = 0;
    env = 0;
    posSkew = 0;
    negSkew = 0;
    polarity = 1;
    polarityLocked = false;
    lastPeakTs = null;
    gapBeforeNext = true;
    rrList = [];
    recentMedianWindow = [];
    pendingOutliers = [];
    tsRing = [];
    avgSamplePeriodMs = 20;
    burstBuf = [];
    burstStartArrivalMs = null;
    lastArrivalMs = null;
    prevBatchEndMs = null;
    batchRing = [];
    virtualEndMs = null;
    lastEmittedTs = null;
    smoothedStepMs = 20;
    seenBatch = false;
    batchCount = 0;
    lastBatchSize = 1;
    cumSamples = 0;
    prevBatchCum = 0;
    lastMetrics = null;
    rawStartTs = 0;
    rawPpg0 = 0;
    rawPrevVal = 0;
    rawPrevTs = 0;
    rawDppg = [];
    rawDt = [];
    rawCount = 0;
  }

  function pushRrItem(rr, contiguous) {
    rrList.push({ rr, contiguous });
    if (rrList.length > maxHistory) rrList.shift();
  }

  function tryAcceptRr(rr) {
    if (rr < minRrMs || rr > maxRrMs) {
      gapBeforeNext = true;
      return 'gap';
    }
    if (recentMedianWindow.length >= 3) {
      const med = medianOf(recentMedianWindow);
      if (med > 0 && Math.abs(rr - med) > 0.20 * med) {
        // Block 2x harmonic doubling (dicrotic notch ~0.5x med RR): do NOT advance lastPeakTs!
        if (rr >= 0.38 * med && rr <= 0.62 * med) {
          gapBeforeNext = true;
          return 'ignore_peak';
        }
        // Require 4 consistent consecutive beats to accept a genuine HR regime transition
        if (pendingOutliers.length > 0) {
          const prevOut = pendingOutliers[pendingOutliers.length - 1];
          if (Math.abs(rr - prevOut) > 0.18 * prevOut) {
            pendingOutliers = [rr];
            gapBeforeNext = true;
            return 'outlier';
          }
        }
        pendingOutliers.push(rr);
        if (pendingOutliers.length < 4) {
          gapBeforeNext = true;
          return 'outlier';
        }
        for (let i = 0; i < pendingOutliers.length; i++) {
          const prevRr = i > 0 ? pendingOutliers[i - 1] : null;
          const adjOk = prevRr !== null && Math.abs(pendingOutliers[i] - prevRr) <= 0.20 * Math.max(pendingOutliers[i], prevRr);
          pushRrItem(pendingOutliers[i], i > 0 && adjOk);
        }
        recentMedianWindow = pendingOutliers.slice(-7);
        pendingOutliers = [];
        gapBeforeNext = false;
        return 'accepted';
      }
    }
    pendingOutliers = [];
    const prevAccepted = rrList.length > 0 ? rrList[rrList.length - 1].rr : null;
    const adjOk = prevAccepted !== null && Math.abs(rr - prevAccepted) <= 0.20 * Math.max(rr, prevAccepted);
    pushRrItem(rr, !gapBeforeNext && adjOk);
    gapBeforeNext = false;
    recentMedianWindow.push(rr);
    if (recentMedianWindow.length > 7) recentMedianWindow.shift();
    return 'accepted';
  }

  function computeMetrics(hz) {
    let reportedHz = hz;
    if (seenBatch && batchCount >= 2 && smoothedStepMs > 0) {
      reportedHz = 1000 / smoothedStepMs;
    }

    const n = rrList.length;
    let bpm = null;
    const allRrs = [];
    for (let i = 0; i < n; i++) allRrs.push(rrList[i].rr);
    const sessionMed = n >= 3 ? medianOf(allRrs) : 0;

    const cleanFlags = [];
    const cleanRrs = [];
    for (let i = 0; i < n; i++) {
      const rr = rrList[i].rr;
      const ok = sessionMed > 0 ? Math.abs(rr - sessionMed) <= 0.20 * sessionMed : true;
      cleanFlags.push(ok);
      if (ok) cleanRrs.push(rr);
    }

    if (cleanRrs.length >= 3) {
      const med = medianOf(cleanRrs);
      if (med > 0) bpm = Math.round(60000 / med);
    } else if (sessionMed > 0) {
      bpm = Math.round(60000 / sessionMed);
    } else if (recentMedianWindow.length > 0) {
      const med = medianOf(recentMedianWindow);
      if (med > 0) bpm = Math.round(60000 / med);
    }

    let rmssd = null;
    let sdnn = null;
    let pnn50 = null;
    let validPairs = 0;

    if (cleanRrs.length >= minRmssdBeats + 1) {
      let sum = 0;
      for (let i = 0; i < cleanRrs.length; i++) sum += cleanRrs[i];
      const mean = sum / cleanRrs.length;

      let varSum = 0;
      for (let i = 0; i < cleanRrs.length; i++) {
        const d = cleanRrs[i] - mean;
        varSum += d * d;
      }
      sdnn = Math.round(Math.sqrt(varSum / (cleanRrs.length - 1)) * 10) / 10;

      let diffSqSum = 0;
      let nn50 = 0;
      for (let i = 1; i < n; i++) {
        if (!rrList[i].contiguous || !cleanFlags[i] || !cleanFlags[i - 1]) continue;
        const diff = rrList[i].rr - rrList[i - 1].rr;
        diffSqSum += diff * diff;
        if (Math.abs(diff) > 50) nn50++;
        validPairs++;
      }
      if (validPairs >= minRmssdBeats) {
        rmssd = Math.round(Math.sqrt(diffSqSum / validPairs) * 10) / 10;
        pnn50 = Math.round((nn50 * 1000) / validPairs) / 10;
      }
    }

    const signalOk = totalSamples >= 10 && env > 1e-6 && reportedHz >= 5;
    return {
      rmssd,
      sdnn,
      pnn50,
      bpm,
      validBeats: n,
      validPairs,
      totalSamples,
      hz: Math.round(reportedHz * 10) / 10,
      lastRaw,
      acAmp: Math.round(env),
      polarity: polarity > 0 ? '+' : '-',
      lastBatchSize,
      signalOk,
    };
  }

  function processSample(raw, ts) {
    lastRaw = raw;
    lastEmittedTs = ts;

    if (rawCount < maxRawSamples) {
      const tsInt = Math.round(ts);
      if (rawCount === 0) {
        rawStartTs = tsInt;
        rawPpg0 = raw;
        rawPrevVal = raw;
        rawPrevTs = tsInt;
        rawCount = 1;
      } else {
        const dt = tsInt - rawPrevTs;
        rawDppg.push(raw - rawPrevVal);
        rawDt.push(dt >= 0 ? dt : 0);
        rawPrevVal = raw;
        rawPrevTs = tsInt;
        rawCount++;
      }
    }

    if (totalSamples === 0) {
      firstSampleTs = ts;
      prevSampleTs = ts;
      rawBase = raw;
      t2 = ts;
      t1 = ts;
      t0 = ts;
      tsRing.push(ts);
      totalSamples = 1;
      return computeMetrics(0);
    }

    const dtMs = ts - prevSampleTs;
    prevSampleTs = ts;
    let dtSec = dtMs / 1000;
    if (dtSec < 0.01) dtSec = 0.01;
    if (dtSec > 0.2) dtSec = 0.2;
    let decay = Math.exp(-dtSec / 2.2);
    if (decay < 0.95) decay = 0.95;
    if (decay > 0.995) decay = 0.995;

    tsRing.push(ts);
    while (tsRing.length > 2 && ts - tsRing[0] > 2000) {
      tsRing.shift();
    }
    let hz = 0;
    if (tsRing.length >= 2) {
      const span = tsRing[tsRing.length - 1] - tsRing[0];
      if (span > 0) {
        hz = ((tsRing.length - 1) * 1000) / span;
        avgSamplePeriodMs = span / (tsRing.length - 1);
      }
    }

    // Retune Butterworth bandpass if effective hardware sample rate changed meaningfully
    const activeFs = (seenBatch && batchCount >= 2 && smoothedStepMs > 0) ? (1000 / smoothedStepMs) : hz;
    if (totalSamples >= 5 && activeFs >= 10 && activeFs <= 120 && Math.abs(activeFs - filterFs) > 4) {
      resetFilters(activeFs);
    }

    // Zero-referenced PPG passed through cascaded 0.5-3.5 Hz Butterworth biquads
    const x = raw - rawBase;
    const hpY = hpCoefs.b0 * x + hpCoefs.b1 * hpX1 + hpCoefs.b2 * hpX2 - hpCoefs.a1 * hpY1 - hpCoefs.a2 * hpY2;
    hpX2 = hpX1;
    hpX1 = x;
    hpY2 = hpY1;
    hpY1 = hpY;

    const bp = lpCoefs.b0 * hpY + lpCoefs.b1 * lpX1 + lpCoefs.b2 * lpX2 - lpCoefs.a1 * lpY1 - lpCoefs.a2 * lpY2;
    lpX2 = lpX1;
    lpX1 = hpY;
    lpY2 = lpY1;
    lpY1 = bp;

    // Accumulate warmup cubic skewness on bandpassed PPG, then lock polarity once
    if (!polarityLocked && totalSamples >= 2) {
      const magBp = Math.abs(bp);
      if (bp > 0) {
        posSkew += magBp * magBp * magBp;
      } else {
        negSkew += magBp * magBp * magBp;
      }
      const lockMs = warmupMs > 0 ? Math.max(1500, Math.min(2500, warmupMs - 500)) : 1500;
      if (ts - firstSampleTs >= lockMs) {
        const nextPol = negSkew > posSkew ? -1 : 1;
        polarityLocked = true;
        if (nextPol !== polarity) {
          polarity = nextPol;
          y2 = -y2;
          y1 = -y1;
          y0 = -y0;
          lastPeakTs = null;
          gapBeforeNext = true;
        }
      }
    }

    const s = polarity * bp;

    y2 = y1;
    y1 = y0;
    y0 = s;
    t2 = t1;
    t1 = t0;
    t0 = ts;

    if (totalSamples >= 10) {
      const mag = s > 0 ? s : 0;
      const clampedMag = env > 0 ? Math.min(mag, 2.5 * env) : mag;
      if (clampedMag > env) {
        env = 0.75 * env + 0.25 * clampedMag;
      } else {
        env = decay * env + (1 - decay) * clampedMag;
      }
    }

    totalSamples++;

    if (totalSamples >= 15 && env > 0) {
      const threshold = 0.22 * env;
      if (y1 > threshold && y1 > y2 && y1 >= y0) {
        const denom = y2 - 2 * y1 + y0;
        let deltaSamples = 0;
        if (Math.abs(denom) > 1e-9) {
          deltaSamples = (0.5 * (y2 - y0)) / denom;
          if (deltaSamples > 0.5) deltaSamples = 0.5;
          if (deltaSamples < -0.5) deltaSamples = -0.5;
        }
        const dtLocal = 0.5 * (t0 - t2);
        const stepMs = dtLocal > 0 && dtLocal < 250 ? dtLocal : avgSamplePeriodMs;
        const peakTs = t1 + deltaSamples * stepMs;

        if (lastPeakTs === null) {
          lastPeakTs = peakTs;
          gapBeforeNext = true;
        } else if (peakTs - firstSampleTs < warmupMs) {
          lastPeakTs = peakTs;
          gapBeforeNext = true;
        } else {
          const rr = peakTs - lastPeakTs;
          const medRef = recentMedianWindow.length >= 3 ? medianOf(recentMedianWindow) : 0;
          const refrac = medRef > 0 ? Math.max(refractoryMs, 0.58 * medRef) : refractoryMs;
          if (rr >= refrac) {
            let status = 'gap';
            if (rr <= maxRrMs) {
              status = tryAcceptRr(rr);
            } else {
              gapBeforeNext = true;
            }
            if (status !== 'ignore_peak') {
              lastPeakTs = peakTs;
            }
          }
        }
      }
    }

    return computeMetrics(hz);
  }

  function flushBurst() {
    const k = burstBuf.length;
    if (k === 0) {
      return lastMetrics || computeMetrics(0);
    }
    const cumAtStart = cumSamples;
    cumSamples += k;
    lastBatchSize = k;
    const endTs = burstStartArrivalMs;
    if (k < 4) {
      for (let i = 0; i < k; i++) {
        let sampleTs = endTs;
        if (i === 0) {
          if (seenBatch && virtualEndMs !== null && Math.abs(endTs - (virtualEndMs + smoothedStepMs)) <= 600) {
            sampleTs = virtualEndMs + smoothedStepMs;
          }
          if (lastEmittedTs !== null && sampleTs <= lastEmittedTs) {
            sampleTs = lastEmittedTs + (seenBatch ? smoothedStepMs : 1);
          }
        } else {
          sampleTs = lastEmittedTs + (seenBatch ? smoothedStepMs : 1);
        }
        virtualEndMs = sampleTs;
        lastMetrics = processSample(burstBuf[i], sampleTs);
      }
    } else {
      seenBatch = true;
      if (batchCount === 0 || virtualEndMs === null || lastEmittedTs === null) {
        batchRing = [{ endTs, k, cum: cumAtStart }];
        smoothedStepMs = k >= 15 ? 20 : 40;
        batchCount = 1;
        for (let i = 0; i < k; i++) {
          const sampleTs = endTs - (k - 1 - i) * smoothedStepMs;
          lastMetrics = processSample(burstBuf[i], sampleTs);
        }
        virtualEndMs = lastEmittedTs;
      } else {
        const batchDt = prevBatchEndMs !== null ? endTs - prevBatchEndMs : 0;
        if (batchDt >= 2500 || batchDt <= 0) {
          batchRing = [{ endTs, k, cum: cumAtStart }];
          gapBeforeNext = true;
          const startPause = Math.max(lastEmittedTs + smoothedStepMs, endTs - (k - 1) * smoothedStepMs);
          for (let i = 0; i < k; i++) {
            const sampleTs = startPause + i * smoothedStepMs;
            lastMetrics = processSample(burstBuf[i], sampleTs);
          }
          virtualEndMs = lastEmittedTs;
        } else {
          const spanSamples = cumAtStart - prevBatchCum;
          const instStep = Math.max(8, Math.min(100, batchDt / (spanSamples > 0 ? spanSamples : k)));
          const preErr = endTs - (lastEmittedTs + k * smoothedStepMs);
          if (Math.abs(instStep - smoothedStepMs) > 12 && Math.abs(preErr) > 250) {
            // Instant hardware rate switch (e.g. 25 Hz <-> 50 Hz mid-session)
            batchRing = [{ endTs, k, cum: cumAtStart }];
            smoothedStepMs = instStep;
            gapBeforeNext = true;
          } else {
            batchRing.push({ endTs, k, cum: cumAtStart });
            if (batchRing.length > 8) batchRing.shift();
            const winSpan = endTs - batchRing[0].endTs;
            const winSamples = cumAtStart - batchRing[0].cum;
            if (winSpan > 0 && winSamples >= 15) {
              let winStep = winSpan / winSamples;
              if (winStep < 8) winStep = 8;
              if (winStep > 100) winStep = 100;
              if (Math.abs(winStep - smoothedStepMs) > 6) {
                smoothedStepMs = winStep;
                gapBeforeNext = true;
              } else {
                smoothedStepMs = 0.85 * smoothedStepMs + 0.15 * winStep;
              }
            }
          }

          // Smooth step-modulating PLL: monotonically advance from lastEmittedTs (zero deadlock/snapback)
          const predEnd = lastEmittedTs + k * smoothedStepMs;
          const err = endTs - predEnd;
          const maxAdj = 0.08 * smoothedStepMs;
          let adj = (0.12 * err) / k;
          if (adj > maxAdj) adj = maxAdj;
          if (adj < -maxAdj) adj = -maxAdj;
          const effStep = smoothedStepMs + adj;
          const baseTs = lastEmittedTs;
          for (let i = 0; i < k; i++) {
            const sampleTs = baseTs + (i + 1) * effStep;
            lastMetrics = processSample(burstBuf[i], sampleTs);
          }
          virtualEndMs = lastEmittedTs;
        }
        batchCount++;
      }
      prevBatchEndMs = endTs;
      prevBatchCum = cumAtStart;
    }
    return lastMetrics;
  }

  function pushSample(rawSignedInt32, timestampMs) {
    const raw = rawSignedInt32 >>> 0;
    const ts = Number(timestampMs);

    if (burstBuf.length > 0 && (ts - lastArrivalMs > burstGapMs || burstBuf.length >= 25)) {
      flushBurst();
      burstBuf = [raw];
      burstStartArrivalMs = ts;
      lastArrivalMs = ts;
      return lastMetrics;
    }

    burstBuf.push(raw);
    if (burstStartArrivalMs === null) {
      burstStartArrivalMs = ts;
    }
    lastArrivalMs = ts;

    if (lastMetrics) {
      return lastMetrics;
    }
    return {
      rmssd: null,
      sdnn: null,
      pnn50: null,
      bpm: null,
      validBeats: 0,
      validPairs: 0,
      totalSamples: burstBuf.length,
      hz: 0,
      lastRaw: raw,
      acAmp: 0,
      polarity: polarity > 0 ? '+' : '-',
      lastBatchSize: burstBuf.length,
      signalOk: false,
    };
  }

  function flush() {
    if (burstBuf.length > 0) {
      flushBurst();
      burstBuf = [];
      burstStartArrivalMs = null;
      lastArrivalMs = null;
    }
    return lastMetrics || computeMetrics(0);
  }

  function getRawSession() {
    const rr = [];
    const rrContig = [];
    for (let i = 0; i < rrList.length; i++) {
      rr.push(Math.round(rrList[i].rr));
      rrContig.push(rrList[i].contiguous ? 1 : 0);
    }
    return {
      startTs: rawStartTs,
      sampleCount: rawCount,
      hz: lastMetrics ? lastMetrics.hz : 0,
      polarity: polarity > 0 ? '+' : '-',
      rr,
      rrContig,
      ppg0: rawPpg0,
      dppg: rawDppg.slice(),
      dt: rawDt.slice(),
    };
  }

  return {
    pushSample,
    flush,
    reset,
    getRawSession,
  };
}

/**
 * Losslessly reconstruct full PPG samples and timestamps from a delta-encoded raw session.
 */
export function decodeRawSession(sess) {
  if (!sess || !sess.sampleCount) {
    return { ppg: [], ts: [] };
  }
  const ppg = [sess.ppg0];
  const ts = [sess.startTs];
  const dppg = Array.isArray(sess.dppg) ? sess.dppg : [];
  const dt = Array.isArray(sess.dt) ? sess.dt : [];
  const n = Math.min(dppg.length, dt.length);
  for (let i = 0; i < n; i++) {
    ppg.push(ppg[i] + dppg[i]);
    ts.push(ts[i] + dt[i]);
  }
  return { ppg, ts };
}
