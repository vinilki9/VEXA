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
  shift_metrics: {
    shift_count: number; drivers_with_shifts: number; active_shifts: number; total_hours: number;
    trips_with_shift: number; trips_without_shift: number; revenue: MoneyValue; commission: MoneyValue;
    revenue_per_hour: MoneyValue; commission_per_hour: MoneyValue; trips_per_hour: number; timezone: string;
  };
  driver_shift_performance: Array<{
    driver_user_id: string; username: string; shift_count: number; hours_worked: number; trips: number;
    revenue_kopecks: number; commission_kopecks: number; revenue_per_hour: MoneyValue;
    commission_per_hour: MoneyValue; trips_per_hour: number;
  }>;
  revenue_by_day: Array<{ date: string; revenue: MoneyValue; commission: MoneyValue; trips: number }>;
  revenue_by_hour: Array<{ hour: number; revenue: MoneyValue; commission: MoneyValue; trips: number }>;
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

function TrendBars({ title, items, note }: {
  title: string;
  items: Array<{ key: string; label: string; revenue: number; commission: number; trips: number }>;
  labelFor: (value: number) => string;
  note: string;
}) {
  const maxRevenue = Math.max(1, ...items.map(item => item.revenue));
  const maxCommission = Math.max(1, ...items.map(item => item.commission));
  return <article style={card}>
    <div style={{display:'flex',justifyContent:'space-between',gap:12,alignItems:'baseline',flexWrap:'wrap'}}>
      <b style={{fontSize:14,color:'var(--vexa-text)'}}>{title}</b>
      <span style={muted}>{note}</span>
    </div>
    <div style={{display:'flex',gap:14,flexWrap:'wrap',margin:'12px 0 15px'}}>
      <span style={{display:'inline-flex',alignItems:'center',gap:6,...muted}}><i style={{width:9,height:9,borderRadius:2,background:'var(--vexa-primary)',display:'inline-block'}}/>Оборот</span>
      <span style={{display:'inline-flex',alignItems:'center',gap:6,...muted}}><i style={{width:9,height:9,borderRadius:2,background:'var(--vexa-success)',display:'inline-block'}}/>Комиссия</span>
    </div>
    <div style={{display:'grid',gridTemplateColumns:`repeat(${Math.max(items.length,1)},minmax(0,1fr))`,gap:5,alignItems:'end',minHeight:142}}>
      {items.map(item => <div key={item.key} title={`${item.label}: оборот ${item.revenue.toLocaleString('ru-RU')} ₽; комиссия ${item.commission.toLocaleString('ru-RU')} ₽; поездок ${item.trips}`}
        style={{display:'grid',gridTemplateRows:'110px auto',gap:6,minWidth:0}}>
        <div style={{height:110,display:'flex',alignItems:'end',justifyContent:'center',gap:3,borderBottom:'1px solid var(--vexa-border)'}}>
          <div style={{width:'38%',height:`${Math.max(item.revenue ? 3 : 0,item.revenue/maxRevenue*100)}%`,background:'var(--vexa-primary)',borderRadius:'4px 4px 0 0'}}/>
          <div style={{width:'38%',height:`${Math.max(item.commission ? 3 : 0,item.commission/maxCommission*100)}%`,background:'var(--vexa-success)',borderRadius:'4px 4px 0 0'}}/>
        </div>
        <span style={{fontSize:10,color:'var(--vexa-text-secondary)',textAlign:'center',whiteSpace:'nowrap',overflow:'hidden',textOverflow:'ellipsis'}}>{item.label}</span>
      </div>)}
    </div>
    <div style={{display:'flex',justifyContent:'space-between',gap:10,flexWrap:'wrap',marginTop:12,...muted}}>
      <span>Оборот: сумма завершённых поездок</span><span>Комиссия: начисления VEXA</span>
    </div>
  </article>;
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
        <p style={{...muted,margin:'5px 0 0'}}>Операционные и финансовые показатели выбранного периода · время в UTC</p>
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

      <article style={card}>
        <div style={{display:'flex',justifyContent:'space-between',gap:12,alignItems:'center',flexWrap:'wrap',marginBottom:14}}>
          <div>
            <h3 style={{fontSize:15,color:'var(--vexa-text)',margin:0}}>Эффективность рабочих смен</h3>
            <p style={{...muted,margin:'4px 0 0'}}>По фактическому времени между выходом на линию и уходом с линии · МСК</p>
          </div>
          <span style={{fontSize:11,color:'var(--vexa-text-secondary)'}}>Активных смен: {data.shift_metrics.active_shifts}</span>
        </div>
        <div style={{display:'grid',gridTemplateColumns:'repeat(auto-fit,minmax(150px,1fr))',gap:10}}>
          <div><strong style={{fontSize:22,color:'var(--vexa-text)'}}>{data.shift_metrics.total_hours.toLocaleString('ru-RU',{maximumFractionDigits:1})} ч</strong><p style={{...muted,margin:'4px 0 0'}}>Отработано часов</p></div>
          <div><strong style={{fontSize:22,color:'var(--vexa-text)'}}>{money(data.shift_metrics.revenue_per_hour)}</strong><p style={{...muted,margin:'4px 0 0'}}>Оборот за час</p></div>
          <div><strong style={{fontSize:22,color:'var(--vexa-success)'}}>{money(data.shift_metrics.commission_per_hour)}</strong><p style={{...muted,margin:'4px 0 0'}}>Комиссия за час</p></div>
          <div><strong style={{fontSize:22,color:'var(--vexa-text)'}}>{data.shift_metrics.trips_per_hour.toLocaleString('ru-RU',{maximumFractionDigits:2})}</strong><p style={{...muted,margin:'4px 0 0'}}>Поездок за час</p></div>
        </div>
        <div style={{overflowX:'auto',marginTop:16}}>
          <table style={{width:'100%',borderCollapse:'collapse',fontSize:12,minWidth:650}}>
            <thead><tr style={{textAlign:'left',color:'var(--vexa-text-secondary)'}}>
              {['Водитель','Смены','Часы','Поездки','Оборот/час','Комиссия/час','Поездок/час'].map(label=><th key={label} style={{padding:'9px 8px',borderBottom:'1px solid var(--vexa-border)',fontWeight:600}}>{label}</th>)}
            </tr></thead>
            <tbody>{data.driver_shift_performance.map(item=><tr key={item.driver_user_id}>
              <td style={{padding:'10px 8px',borderBottom:'1px solid var(--vexa-border)',color:'var(--vexa-text)',fontWeight:600}}>{item.username || item.driver_user_id.slice(0,8)}</td>
              <td style={{padding:'10px 8px',borderBottom:'1px solid var(--vexa-border)'}}>{item.shift_count}</td>
              <td style={{padding:'10px 8px',borderBottom:'1px solid var(--vexa-border)'}}>{item.hours_worked.toLocaleString('ru-RU',{maximumFractionDigits:1})}</td>
              <td style={{padding:'10px 8px',borderBottom:'1px solid var(--vexa-border)'}}>{item.trips}</td>
              <td style={{padding:'10px 8px',borderBottom:'1px solid var(--vexa-border)'}}>{money(item.revenue_per_hour)}</td>
              <td style={{padding:'10px 8px',borderBottom:'1px solid var(--vexa-border)'}}>{money(item.commission_per_hour)}</td>
              <td style={{padding:'10px 8px',borderBottom:'1px solid var(--vexa-border)'}}>{item.trips_per_hour.toLocaleString('ru-RU',{maximumFractionDigits:2})}</td>
            </tr>)}
            {!data.driver_shift_performance.length && <tr><td colSpan={7} style={{padding:14,color:'var(--vexa-text-secondary)'}}>За выбранный период смены ещё не зарегистрированы</td></tr>}</tbody>
          </table>
        </div>
        {data.shift_metrics.trips_without_shift > 0 && <p style={{...muted,margin:'12px 0 0',color:'var(--vexa-warning)'}}>Без привязки к смене: {data.shift_metrics.trips_without_shift} поездок. Это могут быть поездки до включения учёта смен или завершённые вне активной смены.</p>}
        <p style={{...muted,margin:'8px 0 0'}}>Показатели рассчитываются по завершённым поездкам, попавшим внутрь интервала смены. Текущие смены считаются до настоящего момента.</p>
      </article>

      <div style={{display:'grid',gridTemplateColumns:'repeat(auto-fit,minmax(300px,1fr))',gap:12}}>
        <TrendBars title="Оборот по дням" note="Динамика за выбранный период"
          items={data.revenue_by_day.map(item=>({key:item.date,label:new Date(item.date+'T00:00:00Z').toLocaleDateString('ru-RU',{day:'2-digit',month:'2-digit',timeZone:'UTC'}),revenue:item.revenue.rub,commission:item.commission.rub,trips:item.trips}))}
          labelFor={value=>String(value)}/>
        <TrendBars title="Оборот по часам" note="Суммарно за выбранный период · МСК"
          items={Array.from({length:24},(_,hour)=>{const item=data.revenue_by_hour.find(row=>row.hour===hour);return {key:String(hour),label:`${String(hour).padStart(2,'0')}:00`,revenue:item?.revenue.rub||0,commission:item?.commission.rub||0,trips:item?.trips||0};})}
          labelFor={value=>String(value)}/>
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
