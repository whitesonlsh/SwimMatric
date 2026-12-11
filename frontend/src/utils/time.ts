export function previewFormatTime(raw: string): { formatted: string; error: string } {
  const s = (raw || '').trim();
  if (!s) return { formatted: '', error: '' };
  const norm = s
    .replace(/：/g, ':')
    .replace(/[′']/g, ':')
    .replace(/[″"。，,]/g, '.')
    .replace(/\s+/g, '');

  // Pure-digit shorthand: 2537 -> 25.37, 10757 -> 1:07.57
  if (/^\d+$/.test(norm)) {
    if (norm.length < 4) return { formatted: '', error: '至少4位数字，如 2537 → 25.37' };
    const cs = parseInt(norm.slice(-2), 10);
    const sec = parseInt(norm.slice(-4, -2), 10);
    const mins = norm.length > 4 ? parseInt(norm.slice(0, -4), 10) : 0;
    if (sec >= 60) return { formatted: '', error: '秒数需 < 60' };
    if (mins > 0) {
      return { formatted: `${mins}:${String(sec).padStart(2, '0')}.${String(cs).padStart(2, '0')}`, error: '' };
    }
    return { formatted: `${sec}.${String(cs).padStart(2, '0')}`, error: '' };
  }

  let mins = 0;
  let secPart = norm;
  if (norm.includes(':')) {
    const parts = norm.split(':');
    if (parts.length === 2) {
      if (!/^\d+$/.test(parts[0])) return { formatted: '', error: '格式错误' };
      mins = parseInt(parts[0], 10);
      secPart = parts[1];
    } else if (parts.length === 3) {
      // Swimming xx:xx:xx -> min:sec:centisec (e.g. 1:07:57 -> 1:07.57)
      if (!/^\d+$/.test(parts[0]) || !/^\d+$/.test(parts[1]) || !/^\d+$/.test(parts[2])) {
        return { formatted: '', error: '格式错误' };
      }
      mins = parseInt(parts[0], 10);
      secPart = `${parts[1]}.${parts[2]}`;
    } else {
      return { formatted: '', error: '格式错误' };
    }
  }
  const m = secPart.match(/^(\d+)(?:\.(\d+))?$/);
  if (!m) return { formatted: '', error: '格式错误' };
  const sec = parseInt(m[1], 10);
  if (mins > 0 && sec >= 60) return { formatted: '', error: '秒数需 < 60' };
  const frac = m[2] || '0';
  const cs = frac.length === 1 ? parseInt(frac, 10) * 10 : Math.round(parseFloat('0.' + frac) * 100);
  const totalSec = mins * 60 + sec + Math.floor(cs / 100);
  const outMin = Math.floor(totalSec / 60);
  const outSec = totalSec % 60;
  const outCs = cs % 100;
  if (outMin > 0) {
    return {
      formatted: `${outMin}:${String(outSec).padStart(2, '0')}.${String(outCs).padStart(2, '0')}`,
      error: '',
    };
  }
  return {
    formatted: `${outSec}.${String(outCs).padStart(2, '0')}`,
    error: '',
  };
}
