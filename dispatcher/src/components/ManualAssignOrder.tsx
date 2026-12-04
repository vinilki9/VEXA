import { useCallback, useEffect, useState, type CSSProperties } from 'react';

type Vehicle = { id: string; make: string; model: string; color?: string | null; license_plate: string };
type Candidate = {
  driver_user_id: string;
  username: string;
  phone?: string | null;
  rating: string;
  is_online: boolean;
  vehicle: Vehicle;
};
type Props = {
  orderId: string;
  status: string;
  driverUserId?: string | null;
  token: string;
  onRefresh: () => void;
};

const muted: CSSProperties = { color: 'var(--vexa-text-secondary,#68777d)', fontSize: 12, margin: 0 };
const primary: CSSProperties = { border: 0, borderRadius: 8, padding: '9px 14px', background: '#087f80', color: '#fff', fontWeight: 700, cursor: 'pointer' };

export default function ManualAssignOrder({ orderId, status, driverUserId, token, onRefresh }: Props) {
  const [items, setItems] = useState<Candidate[]>([]);
  const [selected, setSelected] = useState('');
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');

  const api = useCallback(async (path: string, options: RequestInit = {}) => {
    const response = await fetch(`${import.meta.env.VITE_API_BASE_URL || ''}${path}`, {
      ...options,
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${token}`,
        ...(options.headers || {}),
      },
    });
    const data = await response.json().catch(() => null);
    if (!response.ok) throw new Error(data?.detail || data?.message || `HTTP ${response.status}`);
    return data;
  }, [token]);

  const loadCandidates = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const result = await api(`/api/v1/dispatch/orders/${encodeURIComponent(orderId)}/available-drivers`);
      const candidates: Candidate[] = result.drivers || [];
      setItems(candidates);
      setSelected(current => candidates.some(item => item.vehicle.id === current) ? current : candidates[0]?.vehicle.id || '');
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Не удалось загрузить водителей');
    } finally {
      setLoading(false);
    }
  }, [api, orderId]);

  useEffect(() => {
    if (status === 'accepted' && !driverUserId) void loadCandidates();
  }, [status, driverUserId, loadCandidates]);

  async function acceptOrder() {
    setSaving(true);
    setError('');
    setMessage('');
    try {
      const result = await api(`/api/v1/dispatch/orders/${encodeURIComponent(orderId)}/accept`, { method: 'POST' });
      setMessage(result.message || 'Заказ принят');
      onRefresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Не удалось принять заказ');
    } finally {
      setSaving(false);
    }
  }

  async function assign() {
    const candidate = items.find(item => item.vehicle.id === selected);
    if (!candidate) return;
    setSaving(true);
    setError('');
    setMessage('');
    try {
      const result = await api(`/api/v1/dispatch/orders/${encodeURIComponent(orderId)}/assign`, {
        method: 'POST',
        body: JSON.stringify({ driver_user_id: candidate.driver_user_id, vehicle_id: candidate.vehicle.id }),
      });
      setMessage(result.message || 'Водитель назначен');
      onRefresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Не удалось назначить водителя');
      await loadCandidates();
    } finally {
      setSaving(false);
    }
  }

  if (driverUserId || !['new', 'accepted'].includes(status)) return null;

  return (
    <section style={{ display: 'grid', gap: 9, padding: 12, border: '1px solid var(--vexa-border,#dce4e8)', borderRadius: 10 }}>
      <b>Назначение водителя</b>
      {status === 'new' ? <>
        <p style={muted}>Примите заказ. При ручном режиме после этого можно выбрать водителя самостоятельно.</p>
        <button type="button" disabled={saving} onClick={() => void acceptOrder()} style={primary}>{saving ? 'Обработка…' : 'Принять заказ'}</button>
      </> : <>
        <p style={muted}>Выберите водителя и автомобиль. В списке только водители, доступные для назначения этому заказу.</p>
        {loading ? <p style={muted}>Загрузка водителей…</p> : items.length === 0 ? <p style={muted}>Подходящих водителей сейчас нет.</p> : <>
          <select value={selected} onChange={event => setSelected(event.target.value)} disabled={saving} style={{ width: '100%', border: '1px solid var(--vexa-border,#dce4e8)', borderRadius: 8, padding: 9, background: 'var(--vexa-surface,#fff)', color: 'var(--vexa-text,#17272c)' }}>
            {items.map(item => <option key={item.vehicle.id} value={item.vehicle.id}>
              {item.username} · {item.vehicle.make} {item.vehicle.model} · {item.vehicle.license_plate} · ★ {item.rating}
            </option>)}
          </select>
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            <button type="button" disabled={saving || !selected} onClick={() => void assign()} style={primary}>{saving ? 'Назначение…' : 'Назначить выбранного'}</button>
            <button type="button" disabled={loading || saving} onClick={() => void loadCandidates()} style={{ border: '1px solid var(--vexa-border,#dce4e8)', borderRadius: 8, padding: '9px 12px', background: 'transparent' }}>Обновить список</button>
          </div>
        </>}
      </>}
      {message && <p role="status" style={{ ...muted, color: '#176b53' }}>{message}</p>}
      {error && <p role="alert" style={{ ...muted, color: '#a52b35' }}>{error}</p>}
    </section>
  );
}
