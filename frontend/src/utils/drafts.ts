export function loadDraft<T>(key: string): T | null {
  try {
    const raw = sessionStorage.getItem(`swimmatric_draft_${key}`);
    return raw ? (JSON.parse(raw) as T) : null;
  } catch {
    return null;
  }
}

export function saveDraft<T>(key: string, value: T): void {
  try {
    sessionStorage.setItem(`swimmatric_draft_${key}`, JSON.stringify(value));
  } catch {
    // Ignore storage quota errors
  }
}

export function clearDraft(key: string): void {
  try {
    sessionStorage.removeItem(`swimmatric_draft_${key}`);
  } catch {
    // Ignore
  }
}
