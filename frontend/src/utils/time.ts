export function parseTimePreviewMs(raw: string): { ms: number | null; formatted: string; error: string } {
  const s = (raw || '').trim();
  if (!s) return { ms: null, formatted: '', error: '' };
  let norm = s
    .replace(/：/g, ':')
    .replace(/[′']/g, ':')
    .replace(/[″"。，,]/g, '.')
    .replace(/\s+/g, '');

  if (norm.endsWith('.') && norm.includes(':') && norm.indexOf('.') === norm.length - 1) {
    norm = norm.slice(0, -1);
  }

  // Pure-digit shorthand: 2537 -> 25.37, 10757 -> 1:07.57
  if (/^\d+$/.test(norm)) {
    if (norm.length < 4) return { ms: null, formatted: '', error: '至少4位数字，如 2537 → 25.37' };
    const cs = parseInt(norm.slice(-2), 10);
    const sec = parseInt(norm.slice(-4, -2), 10);
    const mins = norm.length > 4 ? parseInt(norm.slice(0, -4), 10) : 0;
    if (sec >= 60) return { ms: null, formatted: '', error: '秒数需 < 60' };
    const ms = (mins * 60 + sec) * 1000 + cs * 10;
    const formatted =
      mins > 0
        ? `${mins}:${String(sec).padStart(2, '0')}.${String(cs).padStart(2, '0')}`
        : `${sec}.${String(cs).padStart(2, '0')}`;
    return { ms, formatted, error: '' };
  }

  let mins = 0;
  let secPart = norm;
  if (norm.includes(':')) {
    const parts = norm.split(':');
    if (parts.length === 2) {
      if (!/^\d+$/.test(parts[0])) return { ms: null, formatted: '', error: '格式错误' };
      mins = parseInt(parts[0], 10);
      secPart = parts[1];
    } else if (parts.length === 3) {
      // Swimming xx:xx:xx -> min:sec:centisec (e.g. 1:07:57 -> 1:07.57)
      if (!/^\d+$/.test(parts[0]) || !/^\d+$/.test(parts[1]) || !/^\d+$/.test(parts[2])) {
        return { ms: null, formatted: '', error: '格式错误' };
      }
      mins = parseInt(parts[0], 10);
      secPart = `${parts[1]}.${parts[2]}`;
    } else {
      return { ms: null, formatted: '', error: '格式错误' };
    }
  }
  const m = secPart.match(/^(\d+)(?:\.(\d+))?$/);
  if (!m) return { ms: null, formatted: '', error: '格式错误' };
  const sec = parseInt(m[1], 10);
  if (sec >= 60) return { ms: null, formatted: '', error: '秒数需 < 60' };
  const frac = m[2] || '0';
  const cs = frac.length === 1 ? parseInt(frac, 10) * 10 : Math.round(parseFloat('0.' + frac) * 100);
  const totalSec = mins * 60 + sec + Math.floor(cs / 100);
  const outMin = Math.floor(totalSec / 60);
  const outSec = totalSec % 60;
  const outCs = cs % 100;
  const ms = totalSec * 1000 + outCs * 10;
  const formatted =
    outMin > 0
      ? `${outMin}:${String(outSec).padStart(2, '0')}.${String(outCs).padStart(2, '0')}`
      : `${outSec}.${String(outCs).padStart(2, '0')}`;
  return { ms, formatted, error: '' };
}

export function formatMsToSwimTime(ms: number | null): string {
  if (ms === null || ms === undefined) return '';
  const totalCs = Math.round(ms / 10);
  const cs = totalCs % 100;
  const totalSec = Math.floor(totalCs / 100);
  const sec = totalSec % 60;
  const mins = Math.floor(totalSec / 60);
  if (mins > 0) {
    return `${mins}:${String(sec).padStart(2, '0')}.${String(cs).padStart(2, '0')}`;
  }
  return `${sec}.${String(cs).padStart(2, '0')}`;
}

export function previewFormatTime(raw: string): { formatted: string; error: string } {
  const { formatted, error } = parseTimePreviewMs(raw);
  return { formatted, error };
}

export function previewMultiWatches(
  watches: Array<string | undefined>
): { formatted: string; hasError: boolean } {
  const valid: number[] = [];
  for (const raw of watches) {
    if (!raw || !raw.trim()) continue;
    const p = parseTimePreviewMs(raw);
    if (p.error) return { formatted: '', hasError: true };
    if (p.ms !== null) valid.push(p.ms);
  }
  if (valid.length === 0) return { formatted: '', hasError: false };
  valid.sort((a, b) => a - b);
  const n = valid.length;
  let outMs: number;
  if (n % 2 === 1) {
    outMs = valid[Math.floor(n / 2)];
  } else {
    const avg = (valid[n / 2 - 1] + valid[n / 2]) / 2.0;
    outMs = Math.floor((avg + 5.0) / 10.0) * 10;
  }
  return { formatted: formatMsToSwimTime(outMs), hasError: false };
}

export function previewHandWatches(
  w1?: string,
  w2?: string,
  w3?: string
): { formatted: string; hasError: boolean } {
  return previewMultiWatches([w1, w2, w3]);
}

export function parseRtPreview(raw: string): { ms: number | null; formatted: string; error: string } {
  const s = (raw || '').trim();
  if (!s) return { ms: null, formatted: '', error: '' };
  let norm = s.replace(/[。，,]/g, '.').replace(/\s+/g, '');
  let sign = 1;
  if (norm.startsWith('-')) {
    sign = -1;
    norm = norm.slice(1);
  } else if (norm.startsWith('+')) {
    norm = norm.slice(1);
  }
  if (!norm) return { ms: null, formatted: '', error: '格式有误' };
  let ms: number;
  if (/^\d{2}$/.test(norm)) {
    ms = sign * parseInt(norm, 10) * 10;
  } else {
    if (norm.startsWith('.')) norm = '0' + norm;
    const m = norm.match(/^(\d+)(?:\.(\d+))?$/);
    if (!m) return { ms: null, formatted: '', error: '如 0.68 或 68' };
    const sec = parseInt(m[1], 10);
    const frac = m[2] || '0';
    const msFrac =
      frac.length === 1
        ? parseInt(frac, 10) * 100
        : frac.length === 2
        ? parseInt(frac, 10) * 10
        : Math.round(parseFloat('0.' + frac) * 1000);
    ms = sign * (sec * 1000 + msFrac);
  }
  if (ms < -1000 || ms > 9990) {
    return { ms: null, formatted: '', error: '超出 -1.00~9.99' };
  }
  const absCs = Math.round(Math.abs(ms) / 10);
  const outSec = Math.floor(absCs / 100);
  const outCs = absCs % 100;
  const formatted = `${ms < 0 ? '-' : ''}${outSec}.${String(outCs).padStart(2, '0')}`;
  return { ms, formatted, error: '' };
}

export function getEventSplitDistances(poolLength: number, distance: number, longStep = 50): number[] {
  const pool = poolLength === 25 ? 25 : 50;
  const dist = Number(distance || 0);
  if (dist <= pool) return [];
  let step = pool;
  if (dist >= 400) {
    step = [25, 50, 100].includes(longStep) ? longStep : pool;
    if (pool === 50 && step === 25) step = 50;
  }
  const pts: number[] = [];
  for (let d = step; d <= dist; d += step) {
    pts.push(d);
  }
  if (pts.length === 0 || pts[pts.length - 1] !== dist) {
    pts.push(dist);
  }
  return pts;
}

export interface ComputedSplitPreview {
  distance: number;
  cumMs: number | null;
  cumFormatted: string;
  lapMs: number | null;
  lapFormatted: string;
  error: string;
}

export function previewSplits(
  distances: number[],
  splitMap: Record<number, string>
): ComputedSplitPreview[] {
  let prevMs: number | null = null;
  let prevHadVal = true;
  return distances.map((dist, idx) => {
    const raw = (splitMap?.[dist] || '').trim();
    if (!raw) {
      prevHadVal = false;
      return { distance: dist, cumMs: null, cumFormatted: '', lapMs: null, lapFormatted: '', error: '' };
    }
    const parsed = parseTimePreviewMs(raw);
    if (parsed.error || parsed.ms === null) {
      prevHadVal = false;
      return { distance: dist, cumMs: null, cumFormatted: '', lapMs: null, lapFormatted: '', error: parsed.error || '格式有误' };
    }
    if (prevMs !== null && parsed.ms < prevMs) {
      prevHadVal = false;
      return {
        distance: dist,
        cumMs: parsed.ms,
        cumFormatted: parsed.formatted,
        lapMs: null,
        lapFormatted: '',
        error: '需 ≥ 上一段',
      };
    }
    let lapMs: number | null = null;
    if (idx === 0) {
      lapMs = parsed.ms;
    } else if (prevHadVal && prevMs !== null) {
      lapMs = parsed.ms - prevMs;
    }
    prevMs = parsed.ms;
    prevHadVal = true;
    return {
      distance: dist,
      cumMs: parsed.ms,
      cumFormatted: parsed.formatted,
      lapMs,
      lapFormatted: lapMs !== null ? formatMsToSwimTime(lapMs) : '',
      error: '',
    };
  });
}
