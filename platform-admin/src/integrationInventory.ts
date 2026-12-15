const ids = ['map','routing','payments','payouts','sms','push','documents','analytics'] as const;
export type IntegrationId = typeof ids[number];
export type IntegrationItem = {
  id: IntegrationId;
  title: string;
  preparation: 'local_candidate' | 'deferred' | 'unverified';
  live_status: 'not_verified';
  management_enabled: false;
  activation_deferred: boolean;
};
const deferred = new Set(['payments','payouts','sms']);
const local = new Set(['map','routing']);
function record(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}
export function parseIntegrationInventory(value: unknown): IntegrationItem[] {
  if (!record(value) || value.schema_version !== 'vexa.integration-inventory.v1' || value.read_only !== true || !Array.isArray(value.items) || value.items.length !== ids.length) throw new Error('Invalid inventory');
  const seen = new Set<string>();
  return value.items.map((row: unknown) => {
    if (!record(row) || typeof row.id !== 'string' || !ids.includes(row.id as IntegrationId) || seen.has(row.id) || typeof row.title !== 'string' || !row.title.trim() || row.title.length > 100 || row.live_status !== 'not_verified' || row.management_enabled !== false || row.activation_deferred !== deferred.has(row.id)) throw new Error('Invalid integration');
    const stage = deferred.has(row.id) ? 'deferred' : local.has(row.id) ? 'local_candidate' : 'unverified';
    if (row.preparation !== stage) throw new Error('Invalid preparation');
    seen.add(row.id);
    // Explicit field allowlist, never render additional properties returned by a server.
    return {id: row.id as IntegrationId, title: row.title, preparation: stage,
            live_status: 'not_verified', management_enabled: false, activation_deferred: deferred.has(row.id)};
  });
}
