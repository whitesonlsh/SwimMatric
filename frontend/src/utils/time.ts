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

export function previewHandWatches(
  w1?: string,
  w2?: string,
  w3?: string
): { formatted: string; hasError: boolean } {
  const valid: number[] = [];
  for (const raw of [w1, w2, w3]) {
    if (!raw || !raw.trim()) continue;
    const p = parseTimePreviewMs(raw);
    if (p.error) return { formatted: '', hasError: true };
    if (p.ms !== null) valid.push(p.ms);
  }
  if (valid.length === 0) return { formatted: '', hasError: false };
  valid.sort((a, b) => a - b);
  let outMs = valid[0];
  if (valid.length === 2) {
    const avg = (valid[0] + valid[1]) / 2.0;
    outMs = Math.floor((avg + 5.0) / 10.0) * 10;
  } else if (valid.length === 3) {
    outMs = valid[1];
  }
  return { formatted: formatMsToSwimTime(outMs), hasError: false };
}
