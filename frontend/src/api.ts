async function request<T>(url: string, options?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    cache: 'no-store',
    headers: options?.body instanceof FormData ? undefined : { 'Content-Type': 'application/json' },
    ...options,
  });
  if (!res.ok) {
    let msg = `请求失败 (${res.status})`;
    try {
      const err = await res.json();
      msg = err.detail || JSON.stringify(err);
    } catch {
      msg = await res.text();
    }
    throw new Error(msg);
  }
  return res.json();
}

export const api = {
  // Meets
  listMeets: () => request<any[]>('/api/meets'),
  createMeet: (data: any) => request<any>('/api/meets', { method: 'POST', body: JSON.stringify(data) }),
  getMeet: (id: number) => request<any>(`/api/meets/${id}`),
  updateMeet: (id: number, data: any) => request<any>(`/api/meets/${id}`, { method: 'PUT', body: JSON.stringify(data) }),
  deleteMeet: (id: number) => request<any>(`/api/meets/${id}`, { method: 'DELETE' }),
  uploadCover: (meetId: number, kind: 'logo' | 'artwork', file: File) => {
    const fd = new FormData();
    fd.append('kind', kind);
    fd.append('file', file);
    return request<any>(`/api/meets/${meetId}/cover`, { method: 'POST', body: fd });
  },

  // Groups
  listGroups: (meetId: number) => request<any[]>(`/api/meets/${meetId}/groups`),
  createGroup: (meetId: number, data: any) => request<any>(`/api/meets/${meetId}/groups`, { method: 'POST', body: JSON.stringify(data) }),
  updateGroup: (meetId: number, id: number, data: any) => request<any>(`/api/meets/${meetId}/groups/${id}`, { method: 'PUT', body: JSON.stringify(data) }),
  deleteGroup: (meetId: number, id: number) => request<any>(`/api/meets/${meetId}/groups/${id}`, { method: 'DELETE' }),

  // Officials
  listOfficials: (meetId: number) => request<any[]>(`/api/meets/${meetId}/officials`),
  createOfficial: (meetId: number, data: any) => request<any>(`/api/meets/${meetId}/officials`, { method: 'POST', body: JSON.stringify(data) }),
  deleteOfficial: (meetId: number, id: number) => request<any>(`/api/meets/${meetId}/officials/${id}`, { method: 'DELETE' }),

  // Events
  listEvents: (meetId: number) => request<any[]>(`/api/meets/${meetId}/events`),
  createEvent: (meetId: number, data: any) => request<any>(`/api/meets/${meetId}/events`, { method: 'POST', body: JSON.stringify(data) }),
  updateEvent: (meetId: number, id: number, data: any) => request<any>(`/api/meets/${meetId}/events/${id}`, { method: 'PUT', body: JSON.stringify(data) }),
  deleteEvent: (meetId: number, id: number) => request<any>(`/api/meets/${meetId}/events/${id}`, { method: 'DELETE' }),
  reorderEvents: (meetId: number, event_ids: number[]) =>
    request<any>(`/api/meets/${meetId}/events/reorder`, { method: 'POST', body: JSON.stringify({ event_ids }) }),

  // Units
  listUnits: (meetId: number) => request<any[]>(`/api/meets/${meetId}/units`),
  createUnit: (meetId: number, data: any) => request<any>(`/api/meets/${meetId}/units`, { method: 'POST', body: JSON.stringify(data) }),
  updateUnit: (meetId: number, id: number, data: any) => request<any>(`/api/meets/${meetId}/units/${id}`, { method: 'PUT', body: JSON.stringify(data) }),
  deleteUnit: (meetId: number, id: number) => request<any>(`/api/meets/${meetId}/units/${id}`, { method: 'DELETE' }),
  autoBibs: (meetId: number) => request<any>(`/api/meets/${meetId}/units/auto-bibs`, { method: 'POST' }),

  // Athletes & Entries
  listAthletes: (meetId: number) => request<any[]>(`/api/meets/${meetId}/athletes`),
  createAthlete: (meetId: number, data: any) => request<any>(`/api/meets/${meetId}/athletes`, { method: 'POST', body: JSON.stringify(data) }),
  updateAthlete: (meetId: number, id: number, data: any) => request<any>(`/api/meets/${meetId}/athletes/${id}`, { method: 'PUT', body: JSON.stringify(data) }),
  deleteAthlete: (meetId: number, id: number) => request<any>(`/api/meets/${meetId}/athletes/${id}`, { method: 'DELETE' }),
  listEntries: (meetId: number, eventId = 0) => request<any[]>(`/api/meets/${meetId}/entries?event_id=${eventId}`),
  createEntry: (meetId: number, data: any) => request<any>(`/api/meets/${meetId}/entries`, { method: 'POST', body: JSON.stringify(data) }),
  updateEntry: (meetId: number, id: number, data: any) => request<any>(`/api/meets/${meetId}/entries/${id}`, { method: 'PUT', body: JSON.stringify(data) }),
  deleteEntry: (meetId: number, id: number) => request<any>(`/api/meets/${meetId}/entries/${id}`, { method: 'DELETE' }),
  splitRelay: (meetId: number, entryId: number, teamSize = 4) =>
    request<any>(`/api/meets/${meetId}/entries/${entryId}/split-relay?team_size=${teamSize}`, { method: 'POST' }),

  // Import & Audit & Conflicts
  previewUpload: (
    meetId: number,
    files: Array<{ file: File; relPath?: string }>,
    existingPreview?: any
  ) => {
    const fd = new FormData();
    files.forEach(({ file, relPath }) => fd.append('files', file, relPath || file.name));
    if (existingPreview) {
      fd.append('existing_preview_json', JSON.stringify(existingPreview));
    }
    return request<any>(`/api/meets/${meetId}/import/preview-upload`, { method: 'POST', body: fd });
  },
  previewFolder: (meetId: number, folder_path: string) =>
    request<any>(`/api/meets/${meetId}/import/preview-folder`, { method: 'POST', body: JSON.stringify({ folder_path }) }),
  reauditImportPreview: (meetId: number, preview_data: any, remove_files: string[]) =>
    request<{ preview: any }>(`/api/meets/${meetId}/import/reaudit`, {
      method: 'POST',
      body: JSON.stringify({ preview_data, remove_files }),
    }),
  commitImport: (meetId: number, preview_data: any, replace_existing: boolean, auto_split_relay_teams: boolean) =>
    request<any>(`/api/meets/${meetId}/import/commit`, {
      method: 'POST',
      body: JSON.stringify({ preview_data, replace_existing, auto_split_relay_teams }),
    }),
  getAudit: (meetId: number) => request<any>(`/api/meets/${meetId}/audit`),
  getConflicts: (meetId: number, minGap = 2) => request<any>(`/api/meets/${meetId}/conflicts?min_gap=${minGap}`),

  // Heats & Seeding
  getHeats: (meetId: number) => request<any>(`/api/meets/${meetId}/heats`),
  autoSeed: (meetId: number, data: any = {}) => request<any>(`/api/meets/${meetId}/heats/auto-seed`, { method: 'POST', body: JSON.stringify(data) }),
  swapLane: (meetId: number, source_lane_id: number, target_heat_id: number, target_lane_no: number) =>
    request<any>(`/api/meets/${meetId}/heats/swap-lane`, {
      method: 'POST',
      body: JSON.stringify({ source_lane_id, target_heat_id, target_lane_no }),
    }),
  addHeat: (meetId: number, eventId: number) => request<any>(`/api/meets/${meetId}/heats/${eventId}/add-heat`, { method: 'POST' }),
  deleteHeat: (meetId: number, heatId: number) => request<any>(`/api/meets/${meetId}/heats/${heatId}`, { method: 'DELETE' }),
  combineEvents: (meetId: number, primary_event_id: number, secondary_event_ids: number[]) =>
    request<any>(`/api/meets/${meetId}/heats/combine`, {
      method: 'POST',
      body: JSON.stringify({ primary_event_id, secondary_event_ids }),
    }),
  uncombineEvent: (meetId: number, eventId: number) =>
    request<any>(`/api/meets/${meetId}/heats/uncombine/${eventId}`, { method: 'POST' }),

  // Results & Standings & Print
  listResultEvents: (meetId: number) => request<any[]>(`/api/meets/${meetId}/results/events`),
  getEventResults: (meetId: number, eventId: number) => request<any>(`/api/meets/${meetId}/results/event/${eventId}`),
  saveEventResults: (meetId: number, eventId: number, results: any[]) =>
    request<any>(`/api/meets/${meetId}/results/event/${eventId}`, { method: 'PUT', body: JSON.stringify({ results }) }),
  recalculateMeet: (meetId: number) => request<any>(`/api/meets/${meetId}/results/recalculate`, { method: 'POST' }),
  getStandings: (meetId: number) => request<any>(`/api/meets/${meetId}/standings`),
  getAwards: (meetId: number, maxRank = 8) => request<any>(`/api/meets/${meetId}/awards?max_rank=${maxRank}`),
  getPrintData: (meetId: number, eventId?: number, maxRank?: number) => {
    const params = new URLSearchParams();
    if (eventId) params.set('event_id', String(eventId));
    if (maxRank) params.set('max_rank', String(maxRank));
    const qs = params.toString();
    return request<any>(`/api/meets/${meetId}/print-data${qs ? `?${qs}` : ''}`);
  },

  // Backup
  restoreBackup: (file: File) => {
    const fd = new FormData();
    fd.append('file', file);
    return request<any>('/api/backup/restore', { method: 'POST', body: fd });
  },
};
