/**
 * Sleep-aware adaptive scheduling state machine for REDMI Watch 5 eSIM HRV QuickApp.
 * In 'smart' mode:
 *   - Sleeping -> measure every 5 minutes
 *   - Awake    -> measure every 15 minutes
 * Uses sequential hardware pedometer delta steps + resting BPM + signal stillness + local hour
 * with hysteresis so brief wrist turns at night do not exit sleep mode.
 */

export const SLEEP_INTERVAL_MIN = 5;
export const AWAKE_INTERVAL_MIN = 15;
export const SCHED_OPTIONS = ['smart', 15, 5, 30, 60, 0];

export function getEffectiveIntervalMin(schedMode, isSleeping) {
  if (schedMode === 'smart') {
    return isSleeping ? SLEEP_INTERVAL_MIN : AWAKE_INTERVAL_MIN;
  }
  const num = Number(schedMode);
  return num > 0 ? num : 0;
}

export function formatSchedButton(schedMode, isSleeping) {
  if (schedMode === 'smart') {
    return isSleeping ? '睡5分' : '醒15分';
  }
  const num = Number(schedMode);
  return num > 0 ? `${num}分` : '关';
}

export function evaluateSleepState(prevState, sample) {
  const prev = prevState || { isSleeping: false, quietStreak: 0, failStreak: 0 };
  const s = sample || {};
  const nowMs = s.nowMs !== undefined ? s.nowMs : Date.now();
  const deltaSteps = s.deltaSteps !== undefined ? s.deltaSteps : null;
  const bpm = s.bpm !== undefined ? s.bpm : null;
  const validBeats = s.validBeats !== undefined ? s.validBeats : 0;
  const wasManual = Boolean(s.wasManual);

  if (wasManual) {
    return { isSleeping: false, quietStreak: 0, failStreak: 0 };
  }

  const hour = new Date(nowMs).getHours();
  const isNight = hour >= 22 || hour < 8;
  const isDeepNight = hour >= 23 || hour < 6;

  if (prev.isSleeping) {
    // Stay-asleep hysteresis: tolerate minor wrist movement (1-4 steps)
    if ((deltaSteps !== null && deltaSteps >= 5) || (bpm !== null && bpm >= 80)) {
      return { isSleeping: false, quietStreak: 0, failStreak: 0 };
    }
    if (validBeats < 15) {
      const nextFail = (prev.failStreak || 0) + 1;
      if (nextFail >= 2) {
        return { isSleeping: false, quietStreak: 0, failStreak: 0 };
      }
      return {
        isSleeping: true,
        quietStreak: prev.quietStreak || 0,
        failStreak: nextFail,
      };
    }
    return {
      isSleeping: true,
      quietStreak: Math.min((prev.quietStreak || 0) + 1, 99),
      failStreak: 0,
    };
  }

  // Currently awake -> check conditions to transition into sleep
  if ((deltaSteps !== null && deltaSteps >= 3) || (bpm !== null && bpm >= 82)) {
    return { isSleeping: false, quietStreak: 0, failStreak: 0 };
  }
  if (validBeats < 15) {
    return { isSleeping: false, quietStreak: 0, failStreak: 0 };
  }

  const nextQuiet = (prev.quietStreak || 0) + 1;
  let enterSleep = false;
  if (isDeepNight && bpm !== null && bpm <= 68 && nextQuiet >= 1) {
    enterSleep = true;
  } else if (isNight && bpm !== null && bpm <= 76 && nextQuiet >= 2) {
    enterSleep = true;
  } else if (!isNight && bpm !== null && bpm <= 68 && validBeats >= 30 && nextQuiet >= 2) {
    // Daytime nap detection
    enterSleep = true;
  }

  return {
    isSleeping: enterSleep,
    quietStreak: nextQuiet,
    failStreak: 0,
  };
}
