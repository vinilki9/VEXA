import { useCallback, useEffect, useState, type CSSProperties } from 'react';

type Props = { token: string; role: string; cityCode: string };
type BranchOption = { id: string; name: string };
type CityOption = { id: string; code: string; name: string };
type Mode = {
  enabled: boolean;
  scope: string;
  inherited: boolean;
  shadow_mode: boolean;
  city_id?: string | null;
  branch_id?: string | null;
};
type ApprovalItem = { id: string; pickup_address: string; destination_address: string; dynamic_pricing_multiplier: string; fare_dynamic_adjustment_kopecks: number; base_price_kopecks: number; proposed_price_kopecks: number; dynamic_pricing_breakdown?: { reasons?: string[] }; expires_at: string };
type ShadowDecision = {
  id: string;
  public_number: string;
  order_status: string;
  status: 'candidate_found' | 'no_candidate';
  candidate_driver_username?: string | null;
  distance_meters?: number | null;
  candidate_count: number;
  reason?: string | null;
  evaluated_at: string;
};
type HistoryItem = {
  id: string;
  action: string;
  changed_at: string;
  changed_by_user_id: string;
  new_values?: { enabled?: boolean; shadow_mode?: boolean };
};

const card: CSSProperties = {
  background: 'var(--vexa-surface,#fff)',
  border: '1px solid var(--vexa-border,#dce4e8)',
  borderRadius: 14,
  padding: 16,
  display: 'grid',
  gap: 12,
};
const muted: CSSProperties = {
  color: 'var(--vexa-text-secondary,#68777d)',
  fontSize: 12,
  margin: 0,
};

export default function DispatcherAutomationPanel({ token, role, cityCode }: Props) {
  const [mode, setMode] = useState<Mode | null>(null);
  const [cityOptions, setCityOptions] = useState<CityOption[]>([]);
  const [selectedCityCode, setSelectedCityCode] = useState(cityCode);
  const [branchOptions, setBranchOptions] = useState<BranchOption[]>([]);
  const [selectedBranchId, setSelectedBranchId] = useState('');
  const [draft, setDraft] = useState(true);
  const [draftShadow, setDraftShadow] = useState(false);
  const [shadowDecisions, setShadowDecisions] = useState<ShadowDecision[]>([]);
  const [history, setHistory] = useState<HistoryItem[]>([]);
  const [approvals, setApprovals] = useState<ApprovalItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const canEdit = role === 'chief_dispatcher';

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

  const load = useCallback(async () => {
    setLoading(true);
    setError('');
    setNotice('');
    try {
      let query = '';
      if (canEdit) {
        const response = await fetch(`${import.meta.env.VITE_API_BASE_URL || ''}/api/v1/cities`);
        const catalog = await response.json();
        if (!response.ok) throw new Error(catalog?.detail || 'Не удалось получить список городов');
        const options: CityOption[] = catalog?.cities || [];
        setCityOptions(options);
        const city = options.find(item => item.code === selectedCityCode);
        if (!city?.id) throw new Error(`Город ${cityCode} не найден`);
        const branchResult = await api('/api/v1/dispatch/automation/branches?city_id=' + encodeURIComponent(city.id));
        setBranchOptions(branchResult.items || []);
        query = `?city_id=${encodeURIComponent(city.id)}` +
          (selectedBranchId ? `&branch_id=${encodeURIComponent(selectedBranchId)}` : '');
      }
      const result = await api('/api/v1/dispatch/automation' + query);
      setMode(result);
      setDraft(Boolean(result.enabled));
      setDraftShadow(Boolean(result.shadow_mode));
      const shadowResult = await api('/api/v1/dispatch/automation/shadow-decisions' + query);
      setShadowDecisions(shadowResult.items || []);
      const historyResult = await api('/api/v1/dispatch/automation/history' + (query ? query + '&' : '?') + 'limit=20');
      setHistory(historyResult.items || []);
      const approvalResult = await api('/api/v1/dispatch/automation/price-approvals' + query);
      setApprovals(approvalResult.items || []);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Не удалось загрузить режим автоматизации');
    } finally {
      setLoading(false);
    }
  }, [api, canEdit, selectedCityCode, selectedBranchId]);

  useEffect(() => { void load(); }, [load]);

  useEffect(() => {
    if (!mode) return;
    const query = canEdit && mode.city_id
      ? '?city_id=' + encodeURIComponent(mode.city_id) +
        (selectedBranchId ? '&branch_id=' + encodeURIComponent(selectedBranchId) : '')
      : '';
    const refresh = async () => {
      try {
        const result = await api('/api/v1/dispatch/automation/price-approvals' + query);
        setApprovals(result.items || []);
        const shadowResult = await api('/api/v1/dispatch/automation/shadow-decisions' + query);
        setShadowDecisions(shadowResult.items || []);
      } catch {
        // Keep the last successfully loaded queue visible during transient outages.
      }
    };
    const timer = setInterval(() => { void refresh(); }, 5000);
    return () => clearInterval(timer);
  }, [api, canEdit, mode?.city_id, selectedBranchId]);

  async function decide(approvalId: string, decision: 'approve' | 'reject') {
    setSaving(true);
    setError('');
    setNotice('');
    try {
      await api('/api/v1/dispatch/automation/price-approvals/' + encodeURIComponent(approvalId) + '/decision', {
        method: 'POST',
        body: JSON.stringify({ decision }),
      });
      await load();
      setNotice(decision === 'approve' ? 'Повышающий коэффициент подтверждён' : 'Повышающий коэффициент отклонён');
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Не удалось обработать предложение');
    } finally {
      setSaving(false);
    }
  }

  async function save() {
    if (!canEdit || !mode?.city_id) return;
    setSaving(true);
    setError('');
    setNotice('');
    try {
      const query = '?city_id=' + encodeURIComponent(mode.city_id) +
        (selectedBranchId ? '&branch_id=' + encodeURIComponent(selectedBranchId) : '');
      const result = await api('/api/v1/dispatch/automation' + query, {
        method: 'PUT',
        body: JSON.stringify({ enabled: draft, shadow_mode: draftShadow }),
      });
      setMode(result);
      setDraft(Boolean(result.enabled));
      setDraftShadow(Boolean(result.shadow_mode));
      await load();
      setNotice(result.message || 'Режим автоматизации сохранён');
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Не удалось сохранить режим');
    } finally {
      setSaving(false);
    }
  }

  return (
    <section style={{ display: 'grid', gap: 12, marginBottom: 18 }}>
      <div>
        <p style={{ ...muted, letterSpacing: 1, fontWeight: 700 }}>VEXA · DISPATCH CONTROL</p>
        <h2 style={{ fontSize: 19, margin: '5px 0' }}>Автоматизация диспетчерской</h2>
        <p style={muted}>Один общий режим управляет автоматическим назначением водителей и подтверждением динамического коэффициента.</p>
      </div>
      {error && <div role="alert" style={{ padding: 10, borderRadius: 8, background: '#fff0f0', color: '#a52b35' }}>{error}</div>}
      {notice && <div role="status" style={{ padding: 10, borderRadius: 8, background: '#eaf7f2', color: '#176b53' }}>{notice}</div>}
      {canEdit && cityOptions.length > 0 && <label style={{ display: 'grid', gap: 5, maxWidth: 360, fontSize: 12 }}>
        Город
        <select value={selectedCityCode} onChange={event => { setSelectedCityCode(event.target.value); setSelectedBranchId(''); }} style={{ border: '1px solid var(--vexa-border,#dce4e8)', borderRadius: 8, padding: 9, background: 'var(--vexa-surface,#fff)', color: 'var(--vexa-text,#17272c)' }}>
          {cityOptions.map(city => <option key={city.id} value={city.code}>{city.name}</option>)}
        </select>
      </label>}
      {canEdit && branchOptions.length > 0 && <label style={{ display: 'grid', gap: 5, maxWidth: 360, fontSize: 12 }}>
        Область действия
        <select value={selectedBranchId} onChange={event => setSelectedBranchId(event.target.value)} style={{ border: '1px solid var(--vexa-border,#dce4e8)', borderRadius: 8, padding: 9, background: 'var(--vexa-surface,#fff)', color: 'var(--vexa-text,#17272c)' }}>
          <option value="">Весь город (наследуется филиалами)</option>
          {branchOptions.map(branch => <option key={branch.id} value={branch.id}>{branch.name}</option>)}
        </select>
      </label>}
      {loading || !mode ? <article style={card}>Загрузка режима…</article> : (
        <article style={card}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
            <div>
              <b>{draft ? 'Автоматизация включена' : 'Ручной режим'}</b>
              <p style={muted}>{mode.inherited ? 'Используется унаследованная настройка' : `Область действия: ${mode.scope === 'branch' ? 'филиал' : mode.scope === 'city' ? 'город' : 'системное значение'}`}</p>
            </div>
            <label style={{ display: 'flex', alignItems: 'center', gap: 8, fontWeight: 700 }}>
              <input type="checkbox" checked={draft} disabled={!canEdit || saving} onChange={event => { setDraft(event.target.checked); if (!event.target.checked) setDraftShadow(false); }} />
              {draft ? 'Включена' : 'Выключена'}
            </label>
          </div>
          <div style={{ borderTop: '1px solid var(--vexa-border,#dce4e8)', paddingTop: 10, display: 'grid', gap: 8 }}>
            <p style={muted}>При включении система автоматически согласует рассчитанный повышающий коэффициент и запускает автоматический подбор водителя.</p>
            <p style={muted}>При выключении коэффициент ожидает решения диспетчера, а водитель назначается вручную.</p>
            <label style={{ display: 'flex', alignItems: 'flex-start', gap: 9, fontWeight: 700 }}>
              <input type="checkbox" checked={draftShadow} disabled={!canEdit || saving || !draft} onChange={event => setDraftShadow(event.target.checked)} />
              <span>Тестовый режим автоназначения
                <small style={{ display: 'block', ...muted, fontWeight: 400, marginTop: 3 }}>Система подбирает наиболее подходящего водителя и показывает результат диспетчеру, но не отправляет предложение и не назначает водителя.</small>
              </span>
            </label>
            {draft && draftShadow && <p style={{ ...muted, color: '#946200' }}>Активен безопасный режим: новые предложения водителям не отправляются. Уже отправленные предложения продолжают действовать до ответа или истечения срока.</p>}
          </div>
          <div style={{ display: 'flex', justifyContent: 'space-between', gap: 10, alignItems: 'center', flexWrap: 'wrap' }}>
            <span style={muted}>Город: {selectedCityCode}</span>
            {canEdit && <button type="button" onClick={() => void save()} disabled={saving || (draft === mode.enabled && draftShadow === mode.shadow_mode)} style={{ border: 0, borderRadius: 8, padding: '9px 14px', background: '#087f80', color: '#fff', fontWeight: 700, cursor: 'pointer' }}>{saving ? 'Сохранение…' : 'Сохранить режим'}</button>}
          </div>
          {!canEdit && <p style={muted}>Режим просмотра. Изменить его может главный диспетчер.</p>}
        </article>
      )}
      {!loading && draft && draftShadow && <article style={card}>
        <div>
          <b>Результаты тестового автоназначения</b>
          <p style={muted}>Последний расчёт по каждому заказу. Эти результаты не являются отправленными предложениями.</p>
        </div>
        {shadowDecisions.length === 0 ? <p style={muted}>Пока нет рассчитанных кандидатов. Проверка выполняется фоновым обработчиком заказов.</p> : shadowDecisions.map(item => (
          <div key={item.id} style={{ borderTop: '1px solid var(--vexa-border,#dce4e8)', paddingTop: 9, display: 'grid', gap: 4 }}>
            <b>Заказ {item.public_number}</b>
            <span style={muted}>{item.status === 'candidate_found' ? 'Кандидат найден' : 'Подходящий водитель не найден'} · {item.order_status}</span>
            {item.candidate_driver_username && <span style={muted}>Предполагаемый водитель: {item.candidate_driver_username}</span>}
            <span style={muted}>Кандидатов: {item.candidate_count} · до подачи {item.distance_meters == null ? '—' : (Math.round(item.distance_meters / 100) / 10) + ' км'}</span>
            {item.reason && <span style={muted}>Причина: {item.reason}</span>}
            <time style={muted}>{new Date(item.evaluated_at).toLocaleString('ru-RU')}</time>
          </div>
        ))}
      </article>}
      {!loading && <article style={card}>
        <div>
          <b>Ожидают подтверждения цены</b>
          <p style={muted}>Коэффициент не попадёт в цену пассажира, пока диспетчер не примет решение.</p>
        </div>
        {approvals.length === 0 ? <p style={muted}>Нет предложений, ожидающих решения.</p> : approvals.map(item => {
          const rub = (kopecks: number) => (kopecks / 100).toLocaleString('ru-RU', { maximumFractionDigits: 2 }) + ' ₽';
          const remaining = Math.max(0, Math.ceil((new Date(item.expires_at).getTime() - Date.now()) / 1000));
          return <div key={item.id} style={{ borderTop: '1px solid var(--vexa-border,#dce4e8)', paddingTop: 10, display: 'grid', gap: 7 }}>
            <b>{item.pickup_address} → {item.destination_address}</b>
            <span style={muted}>Предложение ×{item.dynamic_pricing_multiplier} · надбавка {rub(item.fare_dynamic_adjustment_kopecks)}</span>
            <span style={muted}>Базовая цена {rub(item.base_price_kopecks)} · с коэффициентом {rub(item.proposed_price_kopecks)}</span>
            {item.dynamic_pricing_breakdown?.reasons?.length ? <span style={muted}>Основания: {item.dynamic_pricing_breakdown.reasons.join(' · ')}</span> : null}
            <span style={muted}>Осталось: {remaining} сек.</span>
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
              <button type="button" disabled={saving || remaining <= 0} onClick={() => void decide(item.id, 'approve')} style={{ border: 0, borderRadius: 8, padding: '8px 12px', background: '#087f80', color: '#fff', fontWeight: 700 }}>Подтвердить</button>
              <button type="button" disabled={saving || remaining <= 0} onClick={() => void decide(item.id, 'reject')} style={{ border: 0, borderRadius: 8, padding: '8px 12px', background: '#b83b43', color: '#fff', fontWeight: 700 }}>Отклонить</button>
            </div>
          </div>;
        })}
      </article>}
      {!loading && history.length > 0 && <article style={card}>
        <b>История режима</b>
        {history.map(item => <div key={item.id} style={{ display: 'flex', justifyContent: 'space-between', gap: 10, borderTop: '1px solid var(--vexa-border,#dce4e8)', paddingTop: 8, fontSize: 12 }}>
          <span>{item.action === 'created' ? 'Создание' : 'Изменение'} · {item.new_values?.enabled ? 'автоматизация включена' : 'ручной режим'}{item.new_values?.shadow_mode === undefined ? '' : item.new_values.shadow_mode ? ' · тестовый подбор' : ' · реальные предложения'}</span>
          <time style={muted}>{new Date(item.changed_at).toLocaleString('ru-RU')}</time>
        </div>)}
      </article>}
    </section>
  );
}
