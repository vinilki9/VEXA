import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import {
  LayoutDashboard, Map, CarFront, Users, Wallet, Bell,
  RefreshCw, LogOut, Clock, AlertCircle, X,
  MapPin, Radio,
} from 'lucide-react';
import Automation from './automation/Automation';
import { backendAPI } from './automation/contract';
import VexaMap from './components/VexaMap';
import OperationsCard from './components/OperationsCard';
import OrderDiagnostics, {type OrderDiagnosticsData} from './components/OrderDiagnostics';
import DriverFinancePanel from './components/DriverFinancePanel';
import FinanceSummaryPanel from './components/FinanceSummaryPanel';
import './style.css';
import { useListRefresh } from './useListRefresh';
import LegalDocumentsPanel from './components/LegalDocumentsPanel';
import Pricing from './components/Pricing';

const ADMIN_MODE = new URLSearchParams(window.location.search).get('admin') === '1';
const API_BASE = ADMIN_MODE ? '' : (import.meta.env.VITE_API_BASE_URL || '').replace(/\/+$/, '');
const requestedCity = new URLSearchParams(window.location.search).get('city');
const CITY_CODE = (ADMIN_MODE && requestedCity && /^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(requestedCity) && requestedCity.length <= 80 ? requestedCity : null) || import.meta.env.VITE_CITY_CODE?.trim() || 'obolensk';

function AdminCitySelector({token}: {token: string}) {
  const [cities, setCities] = useState<{code:string;name:string}[]>([]);
  const [error, setError] = useState('');
  const [retry, setRetry] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    setError('');
    fetch('/api/v1/platform-admin/cities?active_only=true', {
      headers: {Authorization: `Bearer ${token}`}, signal: controller.signal,
    }).then(async response => {
      if (!response.ok) throw new Error('Не удалось загрузить города');
      const data = await response.json();
      if (!Array.isArray(data.items)) throw new Error('Некорректный справочник городов');
      if (!controller.signal.aborted) setCities(data.items.filter((c: any) => typeof c.code === 'string' && typeof c.name === 'string'));
    }).catch(() => { if (!controller.signal.aborted) setError('Не удалось загрузить города'); });
    return () => controller.abort();
  }, [token, retry]);
  return <div className="admin-city-selector">
    <label htmlFor="admin-city">Рабочий город</label>
    <select id="admin-city" value={CITY_CODE} onChange={event => {
      const url = new URL(window.location.href);
      url.searchParams.set('city', event.target.value);
      window.location.assign(url.toString());
    }}>
      {!cities.some(c => c.code === CITY_CODE) && <option value={CITY_CODE}>{CITY_CODE}</option>}
      {cities.map(c => <option key={c.code} value={c.code}>{c.name}</option>)}
    </select>
    {error && <div role="alert">{error} <button onClick={() => setRetry(v => v + 1)}>Повторить</button></div>}
  </div>;
}

const TOKEN_KEY = ADMIN_MODE ? 'vexa_platform_admin_token' : 'vexa_dispatch_token';
const tokenStorage = ADMIN_MODE ? sessionStorage : localStorage;

type OrderTimelineEvent = {
  event_id: string;
  event_type: string;
  occurred_at: string;
  title: string;
  description?: string | null;
  actor?: string | null;
};
type VexaOrder = {
  id: string;
  public_number: string;
  city_code: string;
  customer_name?: string | null;
  customer_phone?: string | null;
  pickup_address: string;
  destination_address: string;
  status: string;
  diagnostics?: OrderDiagnosticsData;
  payment_method: string;
  price_rub?: number | null;
  price_kopecks?: number | null;
  created_at: string;
  driver_user_id?: string | null;
  feedback?: {reply_seen?: boolean; message_at?: string | null; reply_at?: string | null; turn?: number; history?: {message: string; reply: string}[]; reply?: string | null; stars: number | null; message: string | null};
  timeline?: OrderTimelineEvent[];
};

type DispatcherProfile = {
  id: string;
  username: string;
  role: string;
  branch_id?: string | null;
};

type OnlineDriver = {
  user_id: string;
  username: string;
  phone?: string | null;
  is_online: boolean;
  rating: string;
  city?: { code: string; name: string };
  branch?: { name: string } | null;
  location?: {
    latitude: number;
    longitude: number;
    accuracy_meters?: number | null;
    recorded_at?: string | null;
    updated_at?: string | null;
  } | null;
};

type PassengerLiveLocation = {
  order_id: string;
  order_number: string;
  location: {
    latitude: number;
    longitude: number;
    accuracy_meters?: number | null;
    updated_at: string;
    age_seconds: number;
    stale: boolean;
  };
};

type InboxRow = {id: string; number: string; message: string; message_at?: string | null};
function SupportInbox({token, onOpen}: {token: string; onOpen: (id: string) => void}) {
  const [answered, setAnswered] = useState(false);
  const [input, setInput] = useState('');
  const [number, setNumber] = useState('');
  const [offset, setOffset] = useState(0);
  const [rows, setRows] = useState<InboxRow[]>([]);
  const [more, setMore] = useState(false);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);
  useEffect(() => {
    let active = true;
    let denied = false;
    let timer: ReturnType<typeof setTimeout>;
    setLoading(true);
    setRows([]);
    setMore(false);
    async function refresh() {
      try {
        if (document.hidden) return;
        const data = await apiRequest('/api/v1/dispatch/support/inbox?' + new URLSearchParams({
          city_code: CITY_CODE, answered: String(answered), offset: String(offset), number}), token);
        if (active) { setRows(data.items); setMore(data.has_more); setError(''); }
      } catch (e) {
        if (active) {
          setError(e instanceof Error ? e.message : 'Ошибка загрузки');
          if (e instanceof ApiError && [401,403].includes(e.status)) {
            denied = true; setRows([]); setMore(false);
          }
        }
      } finally {
        if (active) { setLoading(false); if (!denied) timer = setTimeout(refresh, 10000); }
      }
    }
    void refresh();
    return () => {active = false; clearTimeout(timer);};
  }, [answered, offset, token, number]);
  return <article className="orders"><h2>Обращения пассажиров</h2>
    <form onSubmit={event => {event.preventDefault(); setNumber(input.trim()); setOffset(0);}}>
      <input aria-label="Номер заказа" placeholder="Номер заказа" value={input} maxLength={80}
        onChange={event => setInput(event.target.value)} />
      <button type="submit">Найти</button>
      {number && <button type="button" onClick={() => {setNumber(''); setInput(''); setOffset(0);}}>Сбросить</button>}
    </form>
    <div>{[false, true].map(done => <button key={String(done)} disabled={answered === done}
      onClick={() => {setOffset(0); setAnswered(done);}}>{done ? 'С ответом' : 'Ждут ответа'}</button>)}</div>
    {error && <p role="alert">{error}</p>}
    {loading ? <p>Загружаем…</p> : !error && !rows.length && <p>Обращений на этой странице нет</p>}
    {rows.map(row => <div className="order" key={row.id}><button onClick={() => onOpen(row.id)}>№ {row.number}</button>
      <span style={{overflowWrap:'anywhere'}}>{row.message.slice(0, 140)}<small>{formatDate(row.message_at)}</small></span></div>)}
    {offset > 0 && <button onClick={() => setOffset(offset - 25)}>Назад</button>}
    {more && <button onClick={() => setOffset(offset + 25)}>Далее</button>}
  </article>;
}

function FeedbackAnswer({id, message, token, initial, turn}: {turn: number; id: string; message: string; token: string; initial?: string | null}) {
  const [draft, setDraft] = useState('');
  const [sent, setSent] = useState(initial || '');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  async function send() {
    setBusy(true);
    setError('');
    try {
      const result = await apiRequest('/api/v1/dispatch/orders/' + encodeURIComponent(id) + '/feedback/reply', token,
        {method: 'PUT', body: JSON.stringify({message, turn, reply: draft.trim()})});
      setSent(result.reply);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Ошибка отправки');
    } finally { setBusy(false); }
  }
  if (sent || initial) return <p style={{whiteSpace: 'pre-wrap'}}>Ответ поддержки · {sent || initial}</p>;
  return <div><textarea aria-label="Ответ пассажиру" placeholder="Ответ пассажиру" value={draft} maxLength={1500}
    disabled={busy} onChange={event => setDraft(event.target.value)} />
    <button disabled={busy || !draft.trim()} onClick={send}>{busy ? 'Отправляем…' : 'Ответить'}</button>
    {error && <p role="alert">{error}</p>}</div>;
}

class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

async function apiRequest(
  path: string,
  token?: string,
  options: RequestInit = {},
) {
  const headers = new Headers(options.headers || {});
  headers.set('Content-Type', 'application/json');

  if (token) headers.set('Authorization', `Bearer ${token}`);

  const response = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers,
  });

  const data = await response.json().catch(() => null);

  if (!response.ok) {
    throw new ApiError(response.status,
      data?.detail || data?.message || `Ошибка сервера: ${response.status}`,
    );
  }

  return data;
}

function formatDate(value?: string | null) {
  if (!value) return '—';

  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return '—';

  return date.toLocaleString('ru-RU', {
    day: '2-digit',
    month: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  });
}

function formatFare(order: VexaOrder) {
  const rubles = order.price_kopecks == null ? order.price_rub : order.price_kopecks / 100;
  return rubles == null ? '—' : rubles.toLocaleString('ru-RU', {maximumFractionDigits: 2}) + ' ₽';
}

function getStatusLabel(status: string) {
  const labels: Record<string, string> = {
    new: 'Новый',
    accepted: 'Поиск водителя',
    assigned: 'Водитель назначен',
    arrived: 'Водитель на месте',
    in_progress: 'В пути',
    completed: 'Завершён',
    cancelled: 'Отменён',
    no_driver_found: 'Свободных машин не найдено',
  };

  return labels[status] || status;
}

function getStatusClass(status: string) {
  if (status === 'new' || status === 'accepted') return 'amber';
  if (status === 'assigned' || status === 'arrived') return 'blue';
  if (status === 'in_progress') return 'teal';
  return 'gray';
}

function getPaymentLabel(method: string) {
  const labels: Record<string, string> = {
    cash: 'Наличные',
    driver_transfer: 'Перевод водителю',
    card: 'Банковская карта',
    sbp: 'СБП',
  };

  return labels[method] || method || 'Не указан';
}

const inputStyle: React.CSSProperties = {
  width: '100%',
  height: 43,
  border: '1px solid var(--vexa-border)',
  borderRadius: 8,
  padding: '0 12px',
  fontSize: 13,
  outline: 'none',
  background: 'var(--vexa-surface)',
};

const primaryButtonStyle: React.CSSProperties = {
  border: 0,
  borderRadius: 8,
  background: 'var(--vexa-primary)',
  color: 'var(--vexa-on-primary)',
  padding: '11px 15px',
  fontSize: 12,
  fontWeight: 700,
  cursor: 'pointer',
};

const secondaryButtonStyle: React.CSSProperties = {
  border: '1px solid var(--vexa-border)',
  borderRadius: 8,
  background: 'var(--vexa-surface)',
  color: 'var(--vexa-text-secondary)',
  padding: '10px 14px',
  fontSize: 12,
  fontWeight: 600,
  cursor: 'pointer',
};

const errorStyle: React.CSSProperties = {
  display: 'flex',
  alignItems: 'center',
  gap: 8,
  color: 'var(--vexa-danger)',
  background: 'rgba(255, 133, 141, 0.13)',
  borderRadius: 8,
  padding: 10,
  fontSize: 11,
  marginTop: 15,
};

function LoginScreen({
  onLogin,
}: {
  onLogin: (username: string, password: string) => Promise<void>;
}) {
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setError('');
    setLoading(true);

    try {
      await onLogin(username.trim(), password);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Не удалось войти');
    } finally {
      setLoading(false);
    }
  }

  return <main className="signin"><form onSubmit={submit}>
    <div className="signin-brand"><span>V</span> VEXA <small>DISPATCHER</small></div>
    <h1>Вход диспетчера</h1><p>Войдите с учётной записью вашего филиала.</p>
    <label htmlFor="desk-user">Логин</label>
    <input id="desk-user" autoComplete="username" required maxLength={100} value={username} onChange={e=>setUsername(e.target.value)}/>
    <label htmlFor="desk-pass">Пароль</label>
    <input id="desk-pass" type="password" autoComplete="current-password" required maxLength={256} value={password} onChange={e=>setPassword(e.target.value)}/>
    {error && <p role="alert" className="signin-error">{error}</p>}
    <button disabled={loading}>{loading?'Проверяем…':'Войти'}</button>
    <a href="/admin/">Вход администратора</a>
  </form></main>;
}

function App() {
  const [token, setToken] = useState<string | null>(null);
  const [activeSection, setActiveSection] = useState<
    'overview' | 'map' | 'orders' | 'drivers' | 'passengers' | 'finance' | 'support' | 'automation' | 'legal' | 'pricing'
  >(() => {
    const section = window.location.hash.slice(1);
    switch (section) {
      case 'automation': case 'map': case 'orders': case 'drivers': case 'passengers': case 'finance': case 'support': case 'legal': case 'pricing': return section;
      default: return 'overview';
    }
  });
  const automationApi = useMemo(() => backendAPI(API_BASE, CITY_CODE, token || ''), [token]);
  const automationOpen = activeSection === 'automation';
  useEffect(() => {
    const sync = () => {
      const section = window.location.hash.slice(1);
      if (section === 'automation' || section === 'overview' || section === 'map' ||
          section === 'orders' || section === 'drivers' || section === 'passengers' || section === 'finance' || section === 'support' || section === 'legal' || section === 'pricing') {
        setActiveSection(section);
      }
    };
    window.addEventListener('hashchange', sync);
    return () => window.removeEventListener('hashchange', sync);
  }, []);
  const [dispatcher, setDispatcher] = useState<DispatcherProfile | null>(null);
  const [orderQuery, setOrderQuery] = useState('');
  const [driverQuery, setDriverQuery] = useState('');
  const [passengerQuery, setPassengerQuery] = useState('');
  const [orderFilter, setOrderFilter] = useState('all');
  const [paymentFilter, setPaymentFilter] = useState('all');
  const [orderSort, setOrderSort] = useState('newest');
  const [orders, setOrders] = useState<VexaOrder[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [serverOnline, setServerOnline] = useState<boolean | null>(null);

  const [drivers, setDrivers] = useState<OnlineDriver[]>([]);
  const [driversLoading, setDriversLoading] = useState(false);
  const [driversError, setDriversError] = useState('');
  const [passengerLocations, setPassengerLocations] = useState<PassengerLiveLocation[]>([]);

  const [selectedOrder, setSelectedOrder] = useState<VexaOrder | null>(null);
  const liveToken = useRef<string | null>(null);
  liveToken.current = token;
  const authEpoch = useRef(0);
  const requestEpoch = useRef({orders: 0, drivers: 0, passengers: 0});
  const [sessionChecking, setSessionChecking] = useState(false);
  const [sessionError, setSessionError] = useState('');
  const [sessionRetry, setSessionRetry] = useState(0);
  const [refreshRevision, setRefreshRevision] = useState(0);
  const loadOrders = useCallback(async (accessToken: string) => {
    if (liveToken.current !== accessToken) return;
    const generation = ++requestEpoch.current.orders;
    const current = () => liveToken.current === accessToken && requestEpoch.current.orders === generation;
    setLoading(true);
    setError('');

    try {
      const data = await apiRequest(
        `/api/v1/dispatch/orders?city_code=${CITY_CODE}`,
        accessToken,
      );

      if (current()) setOrders(Array.isArray(data) ? data : []);
    } catch (err) {
      if (!current()) return;
      if (err instanceof ApiError && [401, 403].includes(err.status)) {
        logout();
        setSessionError('Сессия завершилась. Войдите в поддержку заново.');
        return;
      }
      setError(
        err instanceof Error ? err.message : 'Не удалось загрузить заказы',
      );
    } finally {
      if (current()) setLoading(false);
    }
  }, []);

  const loadDriverLocations = useCallback(async (accessToken: string) => {
    if (liveToken.current !== accessToken) return;
    const generation = ++requestEpoch.current.drivers;
    const current = () => liveToken.current === accessToken && requestEpoch.current.drivers === generation;
    setDriversLoading(true);
    setDriversError('');

    try {
      const data = await apiRequest(
        `/api/v1/dispatch/drivers/locations?city_code=${CITY_CODE}`,
        accessToken,
      );

      if (current()) setDrivers(Array.isArray(data?.drivers) ? data.drivers : []);
    } catch (err) {
      if (!current()) return;
      if (err instanceof ApiError && [401, 403].includes(err.status)) {
        logout();
        setSessionError('Сессия завершилась. Войдите в поддержку заново.');
        return;
      }
      setDriversError(
        err instanceof Error
          ? err.message
          : 'Не удалось загрузить водителей',
      );
    } finally {
      if (current()) setDriversLoading(false);
    }
  }, []);

  const loadPassengerLocations = useCallback(async (accessToken: string) => {
    if (liveToken.current !== accessToken) return;
    const generation = ++requestEpoch.current.passengers;
    const current = () => liveToken.current === accessToken && requestEpoch.current.passengers === generation;
    try {
      const data = await apiRequest(
        `/api/v1/dispatch/passenger-locations?city_code=${CITY_CODE}`,
        accessToken,
      );
      if (current()) setPassengerLocations(Array.isArray(data?.locations) ? data.locations : []);
    } catch (err) {
      if (!current()) return;
      if (err instanceof ApiError && [401, 403].includes(err.status)) {
        logout();
        setSessionError('Сессия завершилась. Войдите в поддержку заново.');
        return;
      }
      // Keep the last known point visible, but visibly mark it stale.
      setPassengerLocations(items => items.map(item => ({
        ...item,
        location: {
          ...item.location,
          stale: Date.now() - new Date(item.location.updated_at).getTime() > 20000,
        },
      })));
    }
  }, []);

  useEffect(() => {
    let active = true;
    const checkHealth = async () => {
      if (document.hidden) return;
      try {
        const response = await fetch(`${API_BASE}/health`, { cache: 'no-store' });
        const body = await response.json().catch(() => null);
        if (active) setServerOnline(response.ok && body?.service === 'vexa-api');
      } catch {
        if (active) setServerOnline(false);
      }
    };
    void checkHealth();
    const timer = window.setInterval(() => void checkHealth(), 15000);
    return () => { active = false; window.clearInterval(timer); };
  }, []);

  useEffect(() => {
    const savedToken = tokenStorage.getItem(TOKEN_KEY);
    if (!savedToken) return;
    let cancelled = false;
    const generation = ++authEpoch.current;
    setSessionChecking(true);
    setSessionError('');
    apiRequest('/api/v1/dispatch/auth/me', savedToken)
      .then((profile: DispatcherProfile) => {
        if (cancelled || generation !== authEpoch.current) return;
        liveToken.current = savedToken;
        setDispatcher(profile);
        setToken(savedToken);
      })
      .catch((e: unknown) => {
        if (cancelled || generation !== authEpoch.current) return;
        if (e instanceof ApiError && [401,403].includes(e.status)) {
          tokenStorage.removeItem(TOKEN_KEY);
          setSessionError('Сессия завершилась. Войдите снова.');
        } else setSessionError('Сервер недоступен. Сохранённую сессию можно проверить повторно.');
        setToken(null); setDispatcher(null);
      })
      .finally(() => {if (!cancelled && generation === authEpoch.current) setSessionChecking(false);});
    return () => {cancelled = true;};
  }, [sessionRetry]);

  useEffect(() => {
    if (!token || !dispatcher || automationOpen) return;
    let closed = false;
    let running = false;
    let timer: ReturnType<typeof setTimeout>;
    let passengerTimer: ReturnType<typeof setInterval>;
    async function refresh() {
      if (running || closed) return;
      running = true;
      if (!document.hidden) await Promise.all([loadOrders(token!), loadDriverLocations(token!)]);
      running = false;
      if (!closed) timer = setTimeout(refresh, 15000);
    }
    function visible() {
      if (!document.hidden) {
        clearTimeout(timer);
        void refresh();
        void loadPassengerLocations(token!);
      }
    }
    void refresh();
    void loadPassengerLocations(token);
    passengerTimer = window.setInterval(() => {
      if (!document.hidden) void loadPassengerLocations(token);
    }, 5000);
    document.addEventListener('visibilitychange', visible);
    return () => {
      closed = true;
      clearTimeout(timer);
      clearInterval(passengerTimer);
      document.removeEventListener('visibilitychange', visible);
    };
  }, [token, dispatcher, automationOpen, loadOrders, loadDriverLocations, loadPassengerLocations]);

  async function login(username: string, password: string) {
    const generation = ++authEpoch.current;
    setSessionChecking(true); setSessionError('');
    try {
      const result = await apiRequest('/api/v1/dispatch/auth/login', undefined,
        {method: 'POST', body: JSON.stringify({username,password})});
      if (!result?.access_token) throw new Error('Сервер не вернул токен авторизации');
      const accessToken = result.access_token;
      const profile = await apiRequest('/api/v1/dispatch/auth/me', accessToken);
      if (generation !== authEpoch.current) return;
      tokenStorage.setItem(TOKEN_KEY, accessToken);
      liveToken.current = accessToken;
      setOrders([]); setDrivers([]); setPassengerLocations([]); setDispatcher(profile); setToken(accessToken);
    } finally {if (generation === authEpoch.current) setSessionChecking(false);}
  }

  const [detailId, setDetailId] = useState<string | null>(null);
  const [detailError, setDetailError] = useState('');
  const detailEpoch = useRef(0);
  function openOrderDetails(id: string) {
    if (id === detailId) return;
    detailEpoch.current++;
    setError('');
    setDetailError('');
    setSelectedOrder(null);
    setDetailId(id);
  }
  function closeDetails() {
    detailEpoch.current++;
    setDetailId(null);
    setDetailError('');
    setSelectedOrder(null);
  }
  useEffect(() => {
    if (!detailId || !token) return;
    let active = true;
    const generation = detailEpoch.current;
    let timer: ReturnType<typeof setTimeout>;
    async function refresh() {
      try {
        const data = await apiRequest('/api/v1/dispatch/orders/' + encodeURIComponent(detailId!) +
          '?city_code=' + encodeURIComponent(CITY_CODE), token!);
        if (active && generation === detailEpoch.current && liveToken.current === token) { setSelectedOrder(data); setDetailError(''); }
      } catch (e) {
        if (!active || generation !== detailEpoch.current || liveToken.current !== token) return;
        const message = e instanceof Error ? e.message : 'Не удалось обновить заказ';
        if (e instanceof ApiError && [401, 403].includes(e.status)) {
          logout();
          setSessionError('Сессия завершилась. Войдите в поддержку заново.');
          return;
        }
        if (e instanceof ApiError && e.status === 404) {
          closeDetails();
          setError(message);
          return;
        }
        setDetailError(message);
      }
      if (active) timer = setTimeout(refresh, 10000);
    }
    void refresh();
    return () => {active = false; clearTimeout(timer);};
  }, [detailId, token]);

  function logout() {
    const oldToken = liveToken.current;
    if (oldToken) void fetch(`${API_BASE}/api/v1/auth/sessions/logout`, {
      method: 'POST', headers: {Authorization: `Bearer ${oldToken}`}, keepalive: true
    }).catch(() => {});
    authEpoch.current++;
    liveToken.current = null;
    requestEpoch.current.orders++;
    requestEpoch.current.drivers++;
    requestEpoch.current.passengers++;
    setLoading(false); setDriversLoading(false); setSessionChecking(false);
    setActiveSection('overview');
    window.location.hash = 'overview';
    setOrderQuery(''); setDriverQuery(''); setPassengerQuery(''); setOrderFilter('all');
    tokenStorage.removeItem(TOKEN_KEY);
    setToken(null);
    setDispatcher(null);
    setOrders([]);
    setDrivers([]);
    setPassengerLocations([]);
    setError('');
    closeDetails();
  }

  const listRefresh = useListRefresh(() => {
    if (!token || loading || driversLoading) return;
    void Promise.all([loadOrders(token), loadDriverLocations(token)]);
    setRefreshRevision(v => v + 1);
  }, !token || !dispatcher || loading || driversLoading || Boolean(detailId) || (activeSection === "support" || automationOpen));

  if (!token || !dispatcher) {
    return <>
      {(sessionChecking || sessionError) && <div role="status" style={{padding:16,background:'#202a2f',color:'#edf5f4'}}>
        {sessionChecking ? 'Проверяем доступ поддержки…' : sessionError}
        {!sessionChecking && tokenStorage.getItem(TOKEN_KEY) &&
          <button onClick={() => setSessionRetry(v => v + 1)}>Повторить подключение</button>}
      </div>}
      {ADMIN_MODE ? <a href="/platform-admin/">Вернуться в панель администратора</a> : <LoginScreen onLogin={login} />}
    </>;
  }

  if (automationOpen) {
    return <Automation api={automationApi} scope={CITY_CODE} canAssign={dispatcher.role === 'chief_dispatcher'}
      onExit={() => {window.location.hash = 'overview'; setActiveSection('overview');}} onLogout={logout}/>;
  }

  const newOrders = orders.filter(o => o.status === 'new');
  const acceptedOrders = orders.filter(o => o.status === 'accepted');

  const activeOrders = orders.filter(o =>
    ['assigned', 'arrived', 'in_progress'].includes(o.status),
  );

  const completedOrders = orders.filter(o => o.status === 'completed');
  const matchesDriver = (d: OnlineDriver) => [d.username, d.phone, d.branch?.name, d.user_id].some(v => String(v ?? '').toLocaleLowerCase('ru-RU').includes(driverQuery.trim().toLocaleLowerCase('ru-RU')));
  const passengerOrders = orders.filter(o => [o.customer_name, o.customer_phone, o.public_number].some(v => String(v ?? '').toLocaleLowerCase('ru-RU').includes(passengerQuery.trim().toLocaleLowerCase('ru-RU'))));
  const onlineDrivers = drivers.filter(d => d.is_online);
  const offlineDrivers = drivers.filter(d => !d.is_online);
  const query = orderQuery.trim().toLocaleLowerCase('ru-RU');
  const operationalStatuses = ['new', 'accepted', 'assigned', 'arrived', 'in_progress'];
  const paymentMethods = Array.from(new Set(orders.map(o => o.payment_method).filter(Boolean)));
  const visibleOrders = orders.filter(o => (orderFilter === 'all' ||
    (orderFilter === 'operational' ? operationalStatuses.includes(o.status) : o.status === orderFilter)) &&
    (paymentFilter === 'all' || o.payment_method === paymentFilter) &&
    (!query || [o.id, o.public_number, o.pickup_address, o.destination_address, o.customer_name, o.customer_phone, o.driver_user_id].some(v => String(v ?? '').toLocaleLowerCase('ru-RU').includes(query))))
    .sort((a,b) => (orderSort === 'oldest' ? 1 : -1) * ((Date.parse(a.created_at) || 0) - (Date.parse(b.created_at) || 0)));
  const overview = activeSection === 'overview';
  const showMap = overview || activeSection === 'map';
  const showOrders = overview || activeSection === 'orders';

  return (
    <div className="shell">
      <aside>
        <div className="brand">
          <span className="mark">V</span>
          <b>VEXA</b>
          <small>DISPATCH</small>
        </div>

        <nav>
          {ADMIN_MODE && <a href="/platform-admin/">← Администрирование</a>}
          <a href="#automation" className={activeSection === 'automation' ? 'active' : ''} onClick={() => setActiveSection('automation')}><Radio />Автоматизация</a>
          <a
            href="#overview"
            className={activeSection === 'overview' ? 'active' : ''}
            onClick={() => setActiveSection('overview')}
          >
            <LayoutDashboard />Обзор
          </a>

          <a
            href="#map"
            className={activeSection === 'map' ? 'active' : ''}
            onClick={() => setActiveSection('map')}
          >
            <Map />Карта
          </a>

          <a
            href="#orders"
            className={activeSection === 'orders' ? 'active' : ''}
            onClick={() => setActiveSection('orders')}
          >
            <CarFront />Заказы
          </a>

          <a
            href="#drivers"
            className={activeSection === 'drivers' ? 'active' : ''}
            onClick={() => setActiveSection('drivers')}
          >
            <Users />Водители
          </a>

          <a href="#passengers" className={activeSection === 'passengers' ? 'active' : ''} onClick={() => setActiveSection('passengers')}><Users />Пассажиры</a>
          <a href="#support" className={activeSection === 'support' ? 'active' : ''}
            onClick={() => setActiveSection('support')}><Bell />Поддержка</a>
          <a
            href="#finance"
            className={activeSection === 'finance' ? 'active' : ''}
            onClick={() => setActiveSection('finance')}
          >
            <Wallet />Финансы
          </a>

          <a href="#pricing" className={activeSection === 'pricing' ? 'active' : ''} onClick={()=>setActiveSection('pricing')}><Wallet />Тарифы</a>
          <a href="#legal" className={activeSection === 'legal' ? 'active' : ''}
            onClick={() => setActiveSection('legal')}><Radio />Документы</a>
        </nav>

        <div className="branch">
          <span className="dot" />
          {ADMIN_MODE ? <AdminCitySelector token={token} /> : <>{CITY_CODE} · Рабочий город</>}
        </div>
      </aside>

      <main {...listRefresh}>
        <header id="overview">
          <div>
            <p className="eyebrow">ПАНЕЛЬ УПРАВЛЕНИЯ</p>
            <h1>Диспетчерская панель</h1>
            <p style={{
              color: 'var(--vexa-text-secondary)',
              fontSize: 11,
              marginTop: 7,
            }}>
              {dispatcher?.username || 'Поддержка'} · {CITY_CODE}
            </p>
          </div>

          <div className="headright">
            <span className={`online ${serverOnline === false ? 'offline' : ''}`} aria-live="polite">
              <i />{serverOnline === null ? 'Проверка сервера' : serverOnline ? 'Сервер подключён' : 'Сервер недоступен'}
            </span>

            <button
              onClick={() => {
                loadOrders(token);
                loadDriverLocations(token);
                setRefreshRevision(v => v + 1);
              }}
              title="Обновить данные" aria-label="Обновить данные"
              style={iconButtonStyle}
            >
              <RefreshCw size={17} />
            </button>

            <button type="button" title="Поддержка" aria-label="Открыть поддержку" style={iconButtonStyle} onClick={() => {window.location.hash = "support"; setActiveSection("support");}}><Bell /></button>

            <button
              onClick={logout}
              title="Выйти из системы"
              style={iconButtonStyle}
            >
              <LogOut size={17} />
            </button>
          </div>
        </header>

        {error && (
          <div style={errorStyle}>
            <AlertCircle size={16} />
            {error}
          </div>
        )}

        {overview && <OperationsCard token={token} revision={refreshRevision} onOpenOrder={openOrderDetails}
          endpoint={API_BASE + '/api/v1/dispatch/operations?' + new URLSearchParams({city_code: CITY_CODE})} />}
        {activeSection === 'pricing' ? <section style={panelStyle}><Pricing token={token} apiBase={API_BASE}/></section> : activeSection === 'legal' ? <section style={panelStyle}><LegalDocumentsPanel token={token} role={ADMIN_MODE ? "admin" : "dispatcher"} apiBase={API_BASE} /></section> : activeSection === 'support' ? <SupportInbox token={token} onOpen={openOrderDetails} /> : activeSection === 'finance' ? (
          <>
            <FinanceSummaryPanel
              refreshRevision={refreshRevision}
              token={token}
              cityCode={CITY_CODE}
            />
            <DriverFinancePanel
              refreshRevision={refreshRevision}
              token={token}
              cityCode={CITY_CODE}
              onOpenOrder={openOrderDetails}
            />
          </>
        ) : (
          <>
            {overview && <section className="stats">
              <article>
                <label>Новые заказы</label>
                <strong>{newOrders.length}</strong>
                <small>В очереди автопоиска</small>
              </article>

              <article>
                <label>Ожидают водителя</label>
                <strong>{acceptedOrders.length}</strong>
                <small>Идёт автоматический подбор</small>
              </article>

              <article>
                <label>Активные поездки</label>
                <strong>{activeOrders.length}</strong>
                <small>Назначены водители</small>
              </article>

              <article>
                <label>Завершённые</label>
                <strong>{completedOrders.length}</strong>
                <small>В загруженном списке</small>
              </article>
            </section>}

            {activeSection === 'passengers' && <section style={panelStyle}>
              <h2>Пассажиры по доступным заказам</h2>
              <p>Рабочий город: {CITY_CODE}. Это список поездок, а не полный реестр аккаунтов.</p>
              <label>Поиск <input value={passengerQuery} onChange={e => setPassengerQuery(e.target.value)} placeholder="Имя, телефон, номер заказа" /></label>
              <button disabled={loading} onClick={() => loadOrders(token)}>Обновить</button>
              {error && <p role="alert">{error}</p>}
              {loading && <p>Загрузка…</p>}
              {!loading && !error && !passengerOrders.length && <p>Нет доступных поездок по запросу.</p>}
              <div style={onlineListStyle}>{passengerOrders.map(o => <article key={o.id} style={onlineDriverCardStyle}>
                <b>{o.customer_name || 'Имя не указано'}</b><p>{o.customer_phone || 'Телефон не указан'}</p>
                <p>Заказ №{o.public_number} · {formatDate(o.created_at)}</p>
                <button onClick={() => openOrderDetails(o.id)}>Открыть заказ</button>
              </article>)}</div>
            </section>}
            {(overview || activeSection === "drivers") && <section id="drivers" style={panelStyle}>
              <div style={panelHeaderStyle}>
                <div>
                  <h2 style={panelTitleStyle}>Водители на линии</h2>
                  <p style={mutedTextStyle}>

                    Последние сохранённые сведения о водителях · {CITY_CODE}
                  </p>
                </div>

                <button
                  onClick={() => loadDriverLocations(token)}
                  disabled={driversLoading}
                  style={secondaryButtonStyle}
                >
                  <RefreshCw
                    size={14}
                    style={{ marginRight: 6, verticalAlign: 'middle' }}
                  />
                  {driversLoading ? 'Обновление...' : 'Обновить'}
                </button>
              </div>

              <label>Поиск водителей <input value={driverQuery} onChange={e => setDriverQuery(e.target.value)} placeholder="Имя, телефон, филиал" /></label>
              {driverQuery.trim() && !drivers.some(matchesDriver) && <p>Совпадений нет.</p>}
              <div style={driverStatsStyle}>
                <div style={driverStatCardStyle}>
                  <span style={statLabelStyle}>На линии</span>
                  <strong style={{
                    ...statNumberStyle,
                    color: 'var(--vexa-primary)',
                  }}>
                    {onlineDrivers.length}
                  </strong>
                </div>

                <div style={driverStatCardStyle}>
                  <span style={statLabelStyle}>Не на линии</span>
                  <strong style={statNumberStyle}>
                    {offlineDrivers.length}
                  </strong>
                </div>

                <div style={driverStatCardStyle}>
                  <span style={statLabelStyle}>Всего водителей</span>
                  <strong style={statNumberStyle}>
                    {drivers.length}
                  </strong>
                </div>
              </div>

              {driversError && (
                <div style={errorStyle}>
                  <AlertCircle size={16} />
                  {driversError}
                </div>
              )}

              {driversLoading && drivers.length === 0 && (
                <p style={mutedTextStyle}>
                  Загрузка списка водителей...
                </p>
              )}

              {!driversLoading && drivers.length === 0 && !driversError && (
                <div style={emptyDriversStyle}>
                  <Users size={27} />
                  <p>В этом городе пока нет зарегистрированных водителей.</p>
                </div>
              )}

              {onlineDrivers.length > 0 && (
                <>
                  <h3 style={subheadingStyle}>
                    На линии ({onlineDrivers.length})
                  </h3>

                  <div style={onlineListStyle}>
                    {onlineDrivers.filter(matchesDriver).map(driver => (
                      <div
                        key={driver.user_id}
                        style={onlineDriverCardStyle}
                      >
                        <div style={onlineDriverTopStyle}>
                          <div style={driverAvatarStyle}>
                            <CarFront size={19} />
                          </div>

                          <div style={{ flex: 1, minWidth: 0 }}>
                            <b style={driverNameStyle}>
                              {driver.username}
                            </b>

                            <span style={driverPhoneStyle}>
                              {driver.phone || 'Телефон не указан'}
                            </span>
                          </div>

                          <span style={onlineBadgeStyle}>
                            <i />
                            На линии
                          </span>
                        </div>

                        <div style={driverMetaStyle}>
                          <span>
                            Рейтинг: ★ {Number(driver.rating || 0).toFixed(1)}
                          </span>
                          <span>Город: {driver.city?.name || '—'}</span>
                          <span>Филиал: {driver.branch?.name || 'Не указан'}</span>
                        </div>

                        <div style={locationInfoStyle}>
                          <MapPin size={15} />

                          {driver.location ? (
                            <div>
                              <b>
                                {Number(driver.location.latitude).toFixed(5)},{' '}
                                {Number(driver.location.longitude).toFixed(5)}
                              </b>

                              <small>
                                Последние координаты: {formatDate(
                                  driver.location.recorded_at ||
                                  driver.location.updated_at,
                                )}

                                {driver.location.accuracy_meters != null
                                  ? ` · точность ±${Math.round(driver.location.accuracy_meters)} м`
                                  : ''}
                              </small>
                            </div>
                          ) : (
                            <div>
                              <b>Координаты не получены</b>
                              <small>Последнее местоположение пока неизвестно</small>
                            </div>
                          )}
                        </div>
                      </div>
                    ))}
                  </div>
                </>
              )}

              {offlineDrivers.length > 0 && (
                <details style={{ marginTop: 14 }}>
                  <summary style={offlineSummaryStyle}>
                    Не на линии ({offlineDrivers.length})
                  </summary>

                  <div style={onlineListStyle}>
                    {offlineDrivers.filter(matchesDriver).map(driver => (
                      <div
                        key={driver.user_id}
                        style={{
                          ...onlineDriverCardStyle,
                          opacity: 0.72,
                        }}
                      >
                        <div style={onlineDriverTopStyle}>
                          <div style={{
                            ...driverAvatarStyle,
                            background: 'var(--vexa-surface-2)',
                            color: 'var(--vexa-text-secondary)',
                          }}>
                            <CarFront size={19} />
                          </div>

                          <div style={{ flex: 1, minWidth: 0 }}>
                            <b style={driverNameStyle}>
                              {driver.username}
                            </b>

                            <span style={driverPhoneStyle}>
                              {driver.phone || 'Телефон не указан'}
                            </span>
                          </div>

                          <span style={offlineBadgeStyle}>
                            Не на линии
                          </span>
                        </div>

                        <div style={driverMetaStyle}>
                          <span>Город: {driver.city?.name || '—'}</span>
                          <span>Филиал: {driver.branch?.name || 'Не указан'}</span>
                        </div>

                        <div style={locationInfoStyle}>
                          <MapPin size={15} />

                          {driver.location ? (
                            <div>
                              <b>
                                {Number(driver.location.latitude).toFixed(5)},{' '}
                                {Number(driver.location.longitude).toFixed(5)}
                              </b>

                              <small>
                                Последние сохранённые координаты: {formatDate(
                                  driver.location.recorded_at ||
                                  driver.location.updated_at,
                                )}
                              </small>
                            </div>
                          ) : (
                            <div>
                              <b>Координаты не получены</b>
                            </div>
                          )}
                        </div>
                      </div>
                    ))}
                  </div>
                </details>
              )}

              <p style={gpsNoticeStyle}>
                <Radio size={13} />
                Панель показывает последние сохранённые координаты. Сам факт
                нахождения водителя на линии не означает непрерывную передачу GPS.
              </p>
            </section>}

            {(showMap || showOrders) && <section className={overview ? "content" : "content vx-single-section"}>
              {showMap && <article id="map" className="mapcard">
                <div className="cardhead">
                  <div>
                    <h2>Карта города</h2>
                    <p>VEXA MAP · Местоположение водителей</p>
                  </div>

                  <span className="live">
                    <i />
                    {CITY_CODE}
                  </span>
                </div>

                <div className="maparea" style={{
                  padding: 0,
                  minHeight: 300,
                }}>
                  <VexaMap
                    cityCode={CITY_CODE}
                    drivers={drivers}
                    passengerLocations={passengerLocations}
                    height={430}
                  />
                </div>
              </article>}

              {showOrders && <article id="orders" className="orders">
                <div className="cardhead">
                  <div>
                    <h2>Заказы</h2>
                    <p>{visibleOrders.length} из {orders.length} загруженных заказов</p>
                  </div>

                  <button onClick={() => loadOrders(token)}>
                    Обновить
                  </button>
                </div>

                <div className="vx-order-filters">
                  <input aria-label="Поиск заказов" placeholder="Номер, адрес, клиент, водитель" value={orderQuery} onChange={e => setOrderQuery(e.target.value)} />
                  <select aria-label="Статус заказа" value={orderFilter} onChange={e => setOrderFilter(e.target.value)}>
                    <option value="all">Все статусы</option>
                    <option value="operational">В работе</option>
                    {['new','accepted','assigned','arrived','in_progress','completed','cancelled','no_driver_found'].map(status => <option key={status} value={status}>{getStatusLabel(status)}</option>)}
                  </select>
                  <select aria-label="Способ оплаты" value={paymentFilter} onChange={e => setPaymentFilter(e.target.value)}>
                    <option value="all">Все способы оплаты</option>
                    {paymentMethods.map(method => <option key={method} value={method}>{getPaymentLabel(method)}</option>)}
                  </select>
                  <select aria-label="Сортировка заказов" value={orderSort} onChange={e => setOrderSort(e.target.value)}>
                    <option value="newest">Сначала новые</option><option value="oldest">Сначала старые</option>
                  </select>
                  <button onClick={() => {setOrderQuery(''); setOrderFilter('all'); setPaymentFilter('all'); setOrderSort('newest');}}>Сбросить фильтры</button>
                  <button onClick={() => {window.location.hash = 'automation'; setActiveSection('automation');}}>Автоматизация</button>
                </div>
                {error && <p role="alert">{error}</p>}
                {!loading && !error && orders.length > 0 && !visibleOrders.length && <p>Нет заказов по выбранным условиям.</p>}
                {loading && orders.length === 0 && (
                  <p style={mutedTextStyle}>Загрузка заказов...</p>
                )}

                {!loading && !error && orders.length === 0 && (
                  <p style={mutedTextStyle}>Заказов пока нет.</p>
                )}

                {visibleOrders.map(order => (
                  <div className="order" key={order.id}>
                    <div className="ordericon">
                      <CarFront />
                    </div>

                    <div className="orderinfo">
                      <button onClick={() => openOrderDetails(order.id)} aria-label={`Открыть заказ ${order.public_number}`}>{order.public_number}</button>

                      <span>
                        {order.pickup_address} → {order.destination_address}
                      </span>

                      <small>
                        {formatDate(order.created_at)}
                        {' · '}
                        {getPaymentLabel(order.payment_method)}
                        {' · '}
                        {formatFare(order)}
                      </small>

                      <small>
                        Клиент: {order.customer_name || 'Имя не указано'}
                        {order.customer_phone ? ` · ${order.customer_phone}` : ''}
                      </small>

                      <span
                        className={`status ${getStatusClass(order.status)}`}
                        style={{
                          display: 'inline-block',
                          width: 'fit-content',
                          marginTop: 5,
                        }}
                      >
                        {getStatusLabel(order.status)}
                      </span>

                    </div>
                  </div>
                ))}
              </article>}
            </section>}

            <section className="bottom">
              <div>
                <Clock />
                <b>Обновление данных</b>
                <span>
                  Заказы и список водителей автоматически обновляются каждые 15 секунд.
                </span>
              </div>
            </section>
          </>
        )}
      </main>

      {detailId && !selectedOrder && <div style={modalOverlayStyle}><div style={modalStyle} role="dialog">
        <p>{detailError || 'Загружаем карточку заказа…'}</p><button onClick={closeDetails}>Закрыть</button>
      </div></div>}
      {selectedOrder && (
        <div
          style={modalOverlayStyle}
          onClick={closeDetails}
        >
          <div
            style={modalStyle}
            onClick={event => event.stopPropagation()}
          >
            <div style={modalHeaderStyle}>
              <div>
                <h2 style={{ margin: 0, fontSize: 18 }}>
                  Карточка заказа
                </h2>

                <p style={{
                  margin: '6px 0 0',
                  color: 'var(--vexa-text-secondary)',
                  fontSize: 12,
                }}>
                  Заказ №{selectedOrder.public_number}
                </p>
              </div>

              <button
                onClick={closeDetails}
                style={iconButtonStyle}
                title="Закрыть карточку заказа"
              >
                <X size={20} />
              </button>
            </div>

            <div style={{
              display: 'grid',
              gap: 13,
              marginTop: 20,
            }}>
              <div>
                <span style={orderDetailLabelStyle}>Статус заказа</span>
                <span
                  className={`status ${getStatusClass(selectedOrder.status)}`}
                  style={{
                    display: 'inline-block',
                    width: 'fit-content',
                    marginTop: 5,
                  }}
                >

                  {getStatusLabel(selectedOrder.status)}
                </span>
              </div>

              <div><span style={orderDetailLabelStyle}>Назначенный водитель</span><b style={orderDetailValueStyle}>{selectedOrder.driver_user_id ? (drivers.find(d => d.user_id === selectedOrder.driver_user_id)?.username || selectedOrder.driver_user_id) : 'Не назначен'}</b></div>
              <OrderDiagnostics data={selectedOrder.diagnostics} />
              {detailError && <p role="alert">{detailError}</p>}
              <div style={modalDividerStyle} />

              <div>
                <span style={orderDetailLabelStyle}>Клиент</span>
                <b style={orderDetailValueStyle}>
                  {selectedOrder.customer_name || 'Имя не указано'}
                </b>
                {selectedOrder.customer_phone && (
                  <span style={orderDetailSecondaryStyle}>
                    {selectedOrder.customer_phone}
                  </span>
                )}
              </div>

              <div>
                <span style={orderDetailLabelStyle}>Откуда</span>
                <b style={orderDetailValueStyle}>
                  {selectedOrder.pickup_address}
                </b>
              </div>

              <div>
                <span style={orderDetailLabelStyle}>Куда</span>
                <b style={orderDetailValueStyle}>
                  {selectedOrder.destination_address}
                </b>
              </div>

              <div style={modalDividerStyle} />

              {selectedOrder.feedback?.history?.map((pair, i) => <div key={i} style={{whiteSpace:'pre-wrap', overflowWrap:'anywhere'}}>
                <p>Пассажир · {pair.message}</p><p>Поддержка · {pair.reply}</p></div>)}
              {selectedOrder.feedback?.stars && <div>Оценка пассажира · {selectedOrder.feedback.stars} / 5</div>}
              {selectedOrder.feedback?.message && <div style={{whiteSpace: 'pre-wrap', overflowWrap: 'anywhere'}}>Обращение пассажира · {selectedOrder.feedback.message}</div>}
              {selectedOrder.feedback?.reply && <p style={orderDetailSecondaryStyle}>
                {selectedOrder.feedback.reply_seen ? 'Ответ открыт пассажиром' : 'Ответ ожидает просмотра'}
                {selectedOrder.feedback.reply_at ? ' · ' + formatDate(selectedOrder.feedback.reply_at) : ''}
              </p>}
              {selectedOrder.feedback?.message && <FeedbackAnswer key={selectedOrder.id + ":" + (selectedOrder.feedback.turn ?? 0)} id={selectedOrder.id}
                turn={selectedOrder.feedback.turn ?? 0} message={selectedOrder.feedback.message} initial={selectedOrder.feedback.reply} token={token} />}
              <div style={orderDetailGridStyle}>
                <div>
                  <span style={orderDetailLabelStyle}>Стоимость</span>
                  <b style={orderDetailValueStyle}>
                    {formatFare(selectedOrder)}
                  </b>
                </div>

                <div>
                  <span style={orderDetailLabelStyle}>Способ оплаты</span>
                  <b style={orderDetailValueStyle}>
                    {getPaymentLabel(selectedOrder.payment_method)}
                  </b>
                </div>

                <div>
                  <span style={orderDetailLabelStyle}>Дата создания</span>
                  <b style={orderDetailValueStyle}>
                    {formatDate(selectedOrder.created_at)}
                  </b>
                </div>

                <div>
                  <span style={orderDetailLabelStyle}>Город</span>
                  <b style={orderDetailValueStyle}>
                    {selectedOrder.city_code}
                  </b>
                </div>
              </div>

              <div style={modalDividerStyle} />

              <section style={{ display: 'grid', gap: 12 }}>
                <div>
                  <span style={orderDetailLabelStyle}>Хронология событий</span>
                  <p style={{
                    margin: '5px 0 0',
                    color: 'var(--vexa-text-secondary)',
                    fontSize: 11,
                    lineHeight: 1.5,
                  }}>
                    История создания заказа, изменения статусов и предложений водителям.
                  </p>
                </div>

                {Array.isArray(selectedOrder.timeline) && selectedOrder.timeline.length > 0 ? (
                  <div style={{ display: 'grid', gap: 0 }}>
                    {selectedOrder.timeline.map((event, index) => (
                      <div
                        key={event.event_id}
                        style={{
                          display: 'grid',
                          gridTemplateColumns: '14px minmax(0, 1fr)',
                          columnGap: 10,
                        }}
                      >
                        <div style={{
                          display: 'flex',
                          flexDirection: 'column',
                          alignItems: 'center',
                        }}>
                          <span style={{
                            width: 9,
                            height: 9,
                            marginTop: 4,
                            borderRadius: '50%',
                            background: event.event_type === 'order_status'
                              ? 'var(--vexa-primary)'
                              : event.event_type === 'order_created'
                                ? 'var(--vexa-text-secondary)'
                                : '#89C6ED',
                            flexShrink: 0,
                          }} />
                          {index < selectedOrder.timeline!.length - 1 && (
                            <span style={{
                              width: 1,
                              flex: 1,
                              minHeight: 28,
                              background: 'var(--vexa-surface-2)',
                              marginTop: 4,
                            }} />
                          )}
                        </div>

                        <div style={{
                          display: 'grid',
                          gap: 3,
                          paddingBottom: index < selectedOrder.timeline!.length - 1 ? 15 : 0,
                          minWidth: 0,
                        }}>
                          <b style={{
                            color: 'var(--vexa-text)',
                            fontSize: 12,
                            lineHeight: 1.4,
                          }}>
                            {event.title}
                          </b>
                          <span style={{
                            color: 'var(--vexa-text-secondary)',
                            fontSize: 10,
                          }}>
                            {formatDate(event.occurred_at)}
                          </span>
                          {event.description && (
                            <span style={{
                              color: 'var(--vexa-text-secondary)',
                              fontSize: 11,
                              lineHeight: 1.5,
                              overflowWrap: 'anywhere',
                            }}>
                              {event.description}
                            </span>
                          )}
                          {event.actor && (
                            <span style={{
                              color: 'var(--vexa-text-secondary)',
                              fontSize: 10,
                            }}>
                              Участник: {event.actor}
                            </span>
                          )}
                        </div>
                      </div>
                    ))}
                  </div>
                ) : (
                  <p style={{
                    margin: 0,
                    padding: '12px',
                    borderRadius: 10,
                    background: 'var(--vexa-surface-2)',
                    color: 'var(--vexa-text-secondary)',
                    fontSize: 11,
                  }}>
                    События пока не записаны.
                  </p>
                )}
              </section>

              <div style={modalDividerStyle} />

              <span style={orderDetailSecondaryStyle}>
                ID заказа: {selectedOrder.id}
              </span>
            </div>

            <div style={modalActionsStyle}>
              <button
                onClick={closeDetails}
                style={secondaryButtonStyle}
              >
                Закрыть
              </button>
            </div>
          </div>
        </div>
      )}

    </div>
  );
}

const iconButtonStyle: React.CSSProperties = {
  border: 0,
  background: 'transparent',
  color: 'var(--vexa-text-secondary)',
  padding: 5,
  cursor: 'pointer',
  display: 'grid',
  placeItems: 'center',
};

const panelStyle: React.CSSProperties = {
  background: 'var(--vexa-surface)',
  border: '1px solid #e8edf2',
  borderRadius: 14,
  padding: 20,
  marginBottom: 20,
};

const panelHeaderStyle: React.CSSProperties = {
  display: 'flex',
  justifyContent: 'space-between',
  alignItems: 'center',
  gap: 12,
  flexWrap: 'wrap',
};

const panelTitleStyle: React.CSSProperties = {
  margin: 0,
  fontSize: 17,
  color: 'var(--vexa-text)',
};

const mutedTextStyle: React.CSSProperties = {
  color: 'var(--vexa-text-secondary)',
  fontSize: 12,
};

const driverStatsStyle: React.CSSProperties = {
  display: 'grid',
  gridTemplateColumns: 'repeat(auto-fit, minmax(130px, 1fr))',
  gap: 10,
  margin: '17px 0',
};

const driverStatCardStyle: React.CSSProperties = {
  background: 'var(--vexa-surface-2)',
  borderRadius: 10,
  padding: 13,
  display: 'grid',
  gap: 5,
};

const statLabelStyle: React.CSSProperties = {
  fontSize: 11,
  color: 'var(--vexa-text-secondary)',
};

const statNumberStyle: React.CSSProperties = {
  fontSize: 24,
  color: 'var(--vexa-text)',
};

const subheadingStyle: React.CSSProperties = {
  fontSize: 13,
  color: 'var(--vexa-text-secondary)',
  margin: '18px 0 10px',
};

const onlineListStyle: React.CSSProperties = {
  display: 'grid',
  gridTemplateColumns: 'repeat(auto-fit, minmax(250px, 1fr))',
  gap: 10,
};

const onlineDriverCardStyle: React.CSSProperties = {
  border: '1px solid #e8edf2',
  borderRadius: 11,
  padding: 13,
  background: 'var(--vexa-surface)',
  minWidth: 0,
};

const onlineDriverTopStyle: React.CSSProperties = {
  display: 'flex',
  alignItems: 'center',
  gap: 9,
};

const driverAvatarStyle: React.CSSProperties = {
  width: 36,
  height: 36,
  flexShrink: 0,
  borderRadius: 9,
  background: 'var(--vexa-primary-soft)',
  color: 'var(--vexa-primary)',
  display: 'grid',
  placeItems: 'center',
};

const driverNameStyle: React.CSSProperties = {
  display: 'block',
  fontSize: 13,
  color: 'var(--vexa-text)',
  overflow: 'hidden',
  textOverflow: 'ellipsis',
};

const driverPhoneStyle: React.CSSProperties = {
  display: 'block',
  fontSize: 11,
  color: 'var(--vexa-text-secondary)',
  marginTop: 3,
};

const onlineBadgeStyle: React.CSSProperties = {
  display: 'inline-flex',
  alignItems: 'center',
  gap: 5,
  color: 'var(--vexa-primary)',
  background: 'var(--vexa-primary-soft)',
  borderRadius: 20,
  padding: '5px 8px',
  fontSize: 10,
  fontWeight: 700,
  whiteSpace: 'nowrap',
};

const offlineBadgeStyle: React.CSSProperties = {
  color: 'var(--vexa-text-secondary)',
  background: 'var(--vexa-surface-2)',
  borderRadius: 20,
  padding: '5px 8px',
  fontSize: 10,
  whiteSpace: 'nowrap',
};

const driverMetaStyle: React.CSSProperties = {
  display: 'flex',
  flexWrap: 'wrap',
  gap: '6px 12px',
  color: 'var(--vexa-text-secondary)',
  fontSize: 10,
  marginTop: 12,
};

const locationInfoStyle: React.CSSProperties = {
  display: 'flex',
  alignItems: 'flex-start',
  gap: 7,
  borderTop: '1px solid #edf0f3',
  marginTop: 11,
  paddingTop: 10,
  color: 'var(--vexa-primary)',
  fontSize: 11,
};

const gpsNoticeStyle: React.CSSProperties = {
  display: 'flex',
  alignItems: 'center',
  gap: 6,
  color: 'var(--vexa-text-secondary)',
  fontSize: 10,
  lineHeight: 1.5,
  marginTop: 16,
};

const offlineSummaryStyle: React.CSSProperties = {
  cursor: 'pointer',
  color: 'var(--vexa-text-secondary)',
  fontSize: 12,
  fontWeight: 600,
  padding: '8px 0',
};

const emptyDriversStyle: React.CSSProperties = {
  padding: 25,
  textAlign: 'center',
  color: 'var(--vexa-text-secondary)',
  background: 'var(--vexa-surface-2)',
  borderRadius: 10,
  fontSize: 12,
};

const modalOverlayStyle: React.CSSProperties = {
  position: 'fixed',
  inset: 0,
  zIndex: 1000,
  background: 'rgba(15, 23, 42, 0.55)',
  display: 'grid',
  placeItems: 'center',
  padding: 16,
};

const modalStyle: React.CSSProperties = {
  width: '100%',
  maxWidth: 540,
  maxHeight: '90vh',
  overflowY: 'auto',
  background: 'var(--vexa-surface)',
  borderRadius: 16,
  padding: 22,
  boxShadow: '0 20px 60px #0003',
};

const modalHeaderStyle: React.CSSProperties = {
  display: 'flex',
  justifyContent: 'space-between',
  alignItems: 'center',
};

const modalDividerStyle: React.CSSProperties = {
  height: 1,
  background: 'var(--vexa-border)',
};






const modalActionsStyle: React.CSSProperties = {
  display: 'flex',
  justifyContent: 'flex-end',
  gap: 9,
  marginTop: 20,
  paddingTop: 15,
  borderTop: '1px solid #edf0f3',
};

const orderDetailLabelStyle: React.CSSProperties = {
  display: 'block',
  color: 'var(--vexa-text-secondary)',
  fontSize: 11,
  marginBottom: 4,
};

const orderDetailValueStyle: React.CSSProperties = {
  display: 'block',
  color: 'var(--vexa-text)',
  fontSize: 13,
  lineHeight: 1.5,
  overflowWrap: 'anywhere',
};

const orderDetailSecondaryStyle: React.CSSProperties = {
  display: 'block',
  color: 'var(--vexa-text-secondary)',
  fontSize: 11,
  marginTop: 4,
  overflowWrap: 'anywhere',
};

const orderDetailGridStyle: React.CSSProperties = {
  display: 'grid',
  gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))',
  gap: 14,
};

createRoot(document.getElementById('root')!).render(<App />);
