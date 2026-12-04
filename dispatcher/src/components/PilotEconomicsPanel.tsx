import React, { useCallback, useEffect, useState } from 'react';
import { Activity, AlertCircle, CarFront, CheckCircle2, RefreshCw, TrendingUp, Users, Wallet } from 'lucide-react';

type MoneyValue = { kopecks: number; rub: number };
type PilotEconomics = {
  city: { code: string; name: string };
  branch_id: string | null;
  period: { days: number; from: string; to: string; timezone: string };
  orders: { total: number; completed: number; cancelled: number; no_driver_found: number; finalized: number; pending: number };
  completion_rate_percent: number;
  gross_revenue: MoneyValue;
  commission_accrued: MoneyValue;
  accounted_completed_trips: number;
  drivers: { active: number; online_now: number; with_completed_trips: number; utilization_percent: number; trips_per_working_driver: number };
  metric_notes: { completion_rate: string; driver_utilization: string; gross_revenue: string; commission: string };
};

type Props = { token: string; cityCode: string };
const API_BASE = import.meta.env.VITE_API_BASE_URL || '';

const card: React.CSSProperties = {
  background: 'var(--vexa-surface)', border: '1px solid var(--vexa-border)',
  borderRadius: 12, padding: 17, minWidth: 0,
};
const muted: React.CSSProperties = { color: 'var(--vexa-text-secondary)', fontSize: 11, lineHeight: 1.5 };
const money = (value?: MoneyValue) => `${(Number(value?.kopecks || 0) / 100).toLocaleString('ru-RU', {minimumFractionDigits: 2, maximumFractionDigits: 2})} ₽`;

function MetricCard({ title, value, caption, icon, accent }: {
  title: string; value: string; caption: string; icon: React.ReactNode; accent?: string;
}) {
  return <article style={card}>
    <div style={{display:'flex', justifyContent:'space-between', alignItems:'center', gap:10}}>
      <span style={{color:'var(--vexa-text-secondary)',fontSize:12,fontWeight:600}}>{title}</span>
      <span style={{width:34,height:34,borderRadius:9,display:'grid',placeItems:'center',background:'var(--vexa-primary-soft)',color:accent || 'var(--vexa-primary)'}}>{icon}</span>
    </div>
    <strong style={{display:'block',fontSize:24,lineHeight:1.2,marginTop:14,color:accent || 'var(--vexa-text)',overflowWrap:'anywhere'}}>{value}</strong>
    <p style={{...muted,margin:'7px 0 0'}}>{caption}</p>
  </article>;
}

function ProgressMetric({ title, value, description, color = 'var(--vexa-primary)' }: {
  title: string; value: number; description: string; color?: string;
}) {
  const safe = Math.max(0, Math.min(100, value));
  return <div style={{display:'grid',gap:8}}>
    <div style={{display:'flex',justifyContent:'space-between',gap:12,alignItems:'baseline'}}>
      <b style={{fontSize:13,color:'var(--vexa-text)'}}>{title}</b>
      <strong style={{fontSize:18,color:'var(--vexa-text)',fontVariantNumeric:'tabular-nums'}}>{safe.toLocaleString('ru-RU',{maximumFractionDigits:1})}%</strong>
    </div>
    <div style={{height:9,borderRadius:20,background:'var(--vexa-surface-2)',overflow:'hidden'}}>
      <div style={{height:'100%',width:`${safe}%`,background:color,borderRadius:20,transition:'width .25s ease'}} />
    </div>
    <span style={muted}>{description}</span>
  </div>;
}

export default function PilotEconomicsPanel({ token, cityCode }: Props) {
  const [periodDays, setPeriodDays] = useState(30);
  const [data, setData] = useState<PilotEconomics | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [updatedAt, setUpdatedAt] = useState('');

  const load = useCallback(async () => {
    if (!token || !cityCode) return;
    setLoading(true); setError('');
    try {
      const params = new URLSearchParams({city_code:cityCode,period_days:String(periodDays)});
      const response = await fetch(`${API_BASE}/api/v1/dispatch/economics/pilot?${params}`, {
        headers: {Authorization:`Bearer ${token}`, 'Content-Type':'application/json'},
      });
      const result = await response.json().catch(() => null);
      if (!response.ok) throw new Error(result?.detail || result?.message || `Ошибка загрузки экономики: ${response.status}`);
      setData(result as PilotEconomics);
      setUpdatedAt(new Date().toLocaleTimeString('ru-RU',{hour:'2-digit',minute:'2-digit'}));
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Не удалось загрузить экономику пилота');
    } finally { setLoading(false); }
  }, [token, cityCode, periodDays]);

  useEffect(() => { void load(); }, [load]);

  return <section style={{display:'grid',gap:17,marginBottom:24}}>
    <div style={{display:'flex',justifyContent:'space-between',alignItems:'center',gap:12,flexWrap:'wrap'}}>
      <div>
        <p style={{...muted,margin:0,letterSpacing:1,fontWeight:700}}>VEXA · PILOT PERFORMANCE</p>
        <h2 style={{fontSize:21,color:'var(--vexa-text)',margin:'5px 0 0'}}>Экономика пилота — {data?.city.name || 'Оболенск'}</h2>
        <p style={{...muted,margin:'5px 0 0'}}>Операционные и финансовые показатели выбранного периода · UTC</p>
      </div>
      <div style={{display:'flex',gap:8,alignItems:'center',flexWrap:'wrap'}}>
        <select aria-label="Период отчёта" value={periodDays} onChange={e=>setPeriodDays(Number(e.target.value))}
          style={{height:39,border:'1px solid var(--vexa-border)',borderRadius:8,padding:'0 10px',background:'var(--vexa-surface)',color:'var(--vexa-text)',fontSize:12}}>
          <option value={7}>7 дней</option><option value={30}>30 дней</option><option value={90}>90 дней</option>
        </select>
        <button type="button" onClick={()=>void load()} disabled={loading}
          style={{height:39,border:0,borderRadius:8,padding:'0 12px',background:'var(--vexa-primary)',color:'var(--vexa-on-primary)',fontWeight:700,cursor:'pointer',display:'flex',gap:7,alignItems:'center'}}>
          <RefreshCw size={14}/>{loading?'Обновляем…':'Обновить'}
        </button>
      </div>
    </div>

    {error && <div role="alert" style={{display:'flex',gap:8,alignItems:'center',padding:12,borderRadius:9,background:'rgba(255,133,141,.12)',color:'var(--vexa-danger)',fontSize:12}}><AlertCircle size={16}/>{error}</div>}
    {!data && loading && <p style={muted}>Загружаем показатели пилота…</p>}
    {data && <>
      <div style={{display:'grid',gridTemplateColumns:'repeat(auto-fit,minmax(205px,1fr))',gap:12}}>
        <MetricCard title="Оборот поездок" value={money(data.gross_revenue)} caption="Стоимость завершённых поездок по финансовому журналу" icon={<Wallet size={17}/>}/>
        <MetricCard title="Комиссия VEXA" value={money(data.commission_accrued)} caption="Начисленная комиссия платформы" icon={<TrendingUp size={17}/>} accent="var(--vexa-success)"/>
        <MetricCard title="Завершённые заказы" value={data.orders.completed.toLocaleString('ru-RU')} caption={`Всего создано: ${data.orders.total}`} icon={<CheckCircle2 size={17}/>}/>
        <MetricCard title="Успешность заказов" value={`${data.completion_rate_percent.toLocaleString('ru-RU',{maximumFractionDigits:1})}%`} caption={`Из ${data.orders.finalized} закрытых заказов`} icon={<Activity size={17}/>}/>
      </div>

      <div style={{display:'grid',gridTemplateColumns:'repeat(auto-fit,minmax(260px,1fr))',gap:12}}>
        <article style={card}>
          <div style={{display:'flex',alignItems:'center',gap:8,marginBottom:16,color:'var(--vexa-text)'}}><Users size={18}/><b>Загрузка водительского состава</b></div>
          <ProgressMetric title="Водители с поездками" value={data.drivers.utilization_percent}
            description={`${data.drivers.with_completed_trips} из ${data.drivers.active} активных водителей выполнили хотя бы одну поездку за период`}/>
          <div style={{display:'grid',gridTemplateColumns:'1fr 1fr',gap:12,marginTop:18}}>
            <div><strong style={{fontSize:21,color:'var(--vexa-text)'}}>{data.drivers.online_now}</strong><p style={{...muted,margin:'4px 0 0'}}>На линии сейчас</p></div>
            <div><strong style={{fontSize:21,color:'var(--vexa-text)'}}>{data.drivers.trips_per_working_driver.toLocaleString('ru-RU',{maximumFractionDigits:1})}</strong><p style={{...muted,margin:'4px 0 0'}}>Поездок на работающего водителя</p></div>
          </div>
        </article>
        <article style={card}>
          <div style={{display:'flex',alignItems:'center',gap:8,marginBottom:16,color:'var(--vexa-text)'}}><CarFront size={18}/><b>Воронка заказов</b></div>
          <div style={{display:'grid',gap:10}}>
            {[['Завершено',data.orders.completed],['Отменено',data.orders.cancelled],['Не найден водитель',data.orders.no_driver_found],['Ожидают завершения',data.orders.pending]].map(([label,count])=><div key={String(label)} style={{display:'flex',justifyContent:'space-between',gap:12,borderBottom:'1px solid var(--vexa-border)',paddingBottom:8}}><span style={{...muted,fontSize:12}}>{label}</span><b style={{fontSize:13,color:'var(--vexa-text)'}}>{Number(count).toLocaleString('ru-RU')}</b></div>)}
          </div>
        </article>
      </div>

      <article style={card}>
        <h3 style={{fontSize:14,color:'var(--vexa-text)',margin:'0 0 12px'}}>Как читать показатели</h3>
        <ul style={{...muted,paddingLeft:18,margin:0,display:'grid',gap:7}}>
          <li>{data.metric_notes.completion_rate}</li>
          <li>{data.metric_notes.driver_utilization}</li>
          <li>{data.metric_notes.gross_revenue}</li>
          <li>{data.metric_notes.commission}</li>
        </ul>
        <p style={{...muted,margin:'12px 0 0'}}>Оборот и комиссия не являются чистой прибылью. Для расчёта прибыли нужно отдельно учитывать расходы на привлечение клиентов, поддержку, серверы, налоги и платёжные комиссии.</p>
      </article>
      <p style={{...muted,margin:0}}>Последнее обновление: {updatedAt || '—'} · Финансовые начисления учтены по журналу завершённых поездок.</p>
    </>}
  </section>;
}
