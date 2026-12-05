import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Activity, AlertTriangle, Clock3, Users, CarFront } from 'lucide-react';

type ForecastHour = {
  id: string;
  target_hour: string;
  forecast_orders: number;
  drivers_needed: number;
  drivers_available: number;
  shortage: number;
  confidence: 'low' | 'medium' | 'high';
  sample_days: number;
};

type ForecastResponse = {
  city: { id: string; code: string; name: string };
  branch_id: string | null;
  timezone: string;
  generated_at: string;
  history_days: number;
  model_version: string;
  service_time: { minutes: number; source: string; pickup_buffer_minutes: number };
  advisory_only: boolean;
  side_effects: string[];
  forecasts: ForecastHour[];
};

type AccuracyResponse = {
  evaluated_hours: number;
  mae_orders: number | null;
  mae_drivers: number | null;
  message?: string;
};

type Props = { token: string; cityCode: string };
const API_BASE = import.meta.env.VITE_API_BASE_URL || '';

const card: React.CSSProperties = {
  background: 'var(--vexa-surface)', border: '1px solid var(--vexa-border)',
  borderRadius: 12, padding: 16, minWidth: 0,
};
const muted: React.CSSProperties = {
  color: 'var(--vexa-text-secondary)', fontSize: 11, lineHeight: 1.5,
};
const number = (value: number) => value.toLocaleString('ru-RU', {maximumFractionDigits: 1});
const confidenceLabel = (value: ForecastHour['confidence']) =>
  value === 'high' ? 'Высокая' : value === 'medium' ? 'Средняя' : 'Низкая';

function Metric({label, value, note, icon, danger = false}: {
  label: string; value: string; note: string; icon: React.ReactNode; danger?: boolean;
}) {
  return <article style={card}>
    <div style={{display:'flex',justifyContent:'space-between',alignItems:'center',gap:8}}>
      <span style={{fontSize:12,fontWeight:600,color:'var(--vexa-text-secondary)'}}>{label}</span>
      <span style={{width:32,height:32,borderRadius:9,display:'grid',placeItems:'center',
        color:danger?'var(--vexa-danger)':'var(--vexa-primary)',
        background:danger?'rgba(239,68,68,.10)':'var(--vexa-primary-soft)'}}>{icon}</span>
    </div>
    <strong style={{display:'block',fontSize:25,lineHeight:1.2,marginTop:12,
      color:danger?'var(--vexa-danger)':'var(--vexa-text)',fontVariantNumeric:'tabular-nums'}}>{value}</strong>
    <p style={{...muted,margin:'5px 0 0'}}>{note}</p>
  </article>;
}

export default function DemandForecastPanel({token, cityCode}: Props) {
  const [data, setData] = useState<ForecastResponse | null>(null);
  const [accuracy, setAccuracy] = useState<AccuracyResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [updatedAt, setUpdatedAt] = useState('');
  const touchStartY = useRef<number | null>(null);
  const loadingRef = useRef(false);

  const load = useCallback(async () => {
    if (!token || !cityCode || loadingRef.current) return;
    loadingRef.current = true;
    setLoading(true);
    setError('');
    try {
      const params = new URLSearchParams({city_code:cityCode, hours_ahead:'24', history_days:'56'});
      const response = await fetch(`${API_BASE}/api/v1/dispatch/forecast?${params}`, {
        headers: {Authorization:`Bearer ${token}`},
      });
      const result = await response.json().catch(() => null);
      if (!response.ok) throw new Error(result?.detail || `Ошибка прогноза: ${response.status}`);
      setData(result as ForecastResponse);

      const accuracyResponse = await fetch(
        `${API_BASE}/api/v1/dispatch/forecast/accuracy?${new URLSearchParams({city_code:cityCode,days:'30'})}`,
        {headers:{Authorization:`Bearer ${token}`}},
      );
      const accuracyResult = await accuracyResponse.json().catch(() => null);
      if (accuracyResponse.ok) setAccuracy(accuracyResult as AccuracyResponse);
      setUpdatedAt(new Date().toLocaleTimeString('ru-RU',{hour:'2-digit',minute:'2-digit'}));
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Не удалось загрузить прогноз');
    } finally {
      loadingRef.current = false;
      setLoading(false);
    }
  }, [token, cityCode]);

  useEffect(() => { void load(); }, [load]);

  const onTouchStart = (event: React.TouchEvent<HTMLElement>) => {
    touchStartY.current = event.touches[0]?.clientY ?? null;
  };
  const onTouchEnd = (event: React.TouchEvent<HTMLElement>) => {
    const start = touchStartY.current;
    const end = event.changedTouches[0]?.clientY;
    touchStartY.current = null;
    if (start !== null && end !== undefined && end - start > 64 && window.scrollY <= 4) {
      void load();
    }
  };

  const forecasts = data?.forecasts || [];
  const totalOrders = forecasts.reduce((sum, item) => sum + item.forecast_orders, 0);
  const peakShortage = forecasts.reduce((peak, item) => Math.max(peak, item.shortage), 0);
  const shortageHours = forecasts.filter(item => item.shortage > 0).length;
  const maxOrders = Math.max(1, ...forecasts.map(item => item.forecast_orders));
  const dateFormatter = data ? new Intl.DateTimeFormat('ru-RU', {
    hour:'2-digit', minute:'2-digit', timeZone:data.timezone,
  }) : null;

  return <section onTouchStart={onTouchStart} onTouchEnd={onTouchEnd}
    style={{display:'grid',gap:14,marginBottom:24}}>
    <div style={{display:'flex',justifyContent:'space-between',alignItems:'center',gap:12,flexWrap:'wrap'}}>
      <div>
        <p style={{...muted,margin:0,letterSpacing:1,fontWeight:700}}>VEXA · OPERATIONS FORECAST</p>
        <h2 style={{fontSize:21,color:'var(--vexa-text)',margin:'5px 0 0'}}>Прогноз спроса и водителей</h2>
        <p style={{...muted,margin:'5px 0 0'}}>{data?.city.name || cityCode} · 24 часа · {data?.timezone || 'местное время города'}</p>
      </div>
      <div style={{textAlign:'right',...muted}}>
        <div>{loading ? 'Обновляем прогноз…' : updatedAt ? `Расчёт: ${updatedAt}` : 'Загружаем данные'}</div>
        <div>Потяните экран вниз для обновления</div>
      </div>
    </div>

    {error && <div role="alert" style={{...card,display:'flex',gap:8,alignItems:'center',
      borderColor:'var(--vexa-danger)',color:'var(--vexa-danger)',fontSize:12}}>
      <AlertTriangle size={16}/>{error}
    </div>}
    {!data && loading && <p style={muted}>Анализируем историю заказов и смен водителей…</p>}

    {data && <>
      <div style={{display:'grid',gridTemplateColumns:'repeat(auto-fit,minmax(170px,1fr))',gap:10}}>
        <Metric label="Прогноз заказов" value={number(totalOrders)} note="За следующие 24 часа" icon={<Activity size={17}/>}/>
        <Metric label="Нужно водителей" value={String(Math.max(0,...forecasts.map(item=>item.drivers_needed)))} note="Максимум за один час" icon={<Users size={17}/>}/>
        <Metric label="Ожидается на смене" value={number(Math.max(0,...forecasts.map(item=>item.drivers_available)))} note="Максимум за один час" icon={<CarFront size={17}/>}/>
        <Metric label="Дефицит" value={String(peakShortage)} note={shortageHours ? `Часов с нехваткой: ${shortageHours}` : 'Дефицит не прогнозируется'} icon={<AlertTriangle size={17}/>} danger={peakShortage>0}/>
      </div>

      <article style={card}>
        <div style={{display:'flex',justifyContent:'space-between',gap:12,alignItems:'baseline',flexWrap:'wrap'}}>
          <b style={{fontSize:14,color:'var(--vexa-text)'}}>Почасовой прогноз</b>
          <span style={muted}>Спрос и ожидаемая доступность водителей</span>
        </div>
        <div style={{display:'flex',gap:12,flexWrap:'wrap',margin:'12px 0',...muted}}>
          <span style={{display:'inline-flex',alignItems:'center',gap:6}}><i style={{width:9,height:9,borderRadius:2,background:'var(--vexa-primary)'}}/>Заказы</span>
          <span style={{display:'inline-flex',alignItems:'center',gap:6}}><i style={{width:9,height:9,borderRadius:2,background:'var(--vexa-success)'}}/>Водители на смене</span>
          <span style={{display:'inline-flex',alignItems:'center',gap:6}}><i style={{width:9,height:9,borderRadius:2,background:'var(--vexa-danger)'}}/>Дефицит</span>
        </div>
        <div style={{display:'grid',gridTemplateColumns:'repeat(12,minmax(0,1fr))',gap:6}}>
          {forecasts.map(item => <div key={item.id} title={`${dateFormatter?.format(new Date(item.target_hour))}: ${number(item.forecast_orders)} заказов, нужно ${item.drivers_needed}, доступно ${number(item.drivers_available)}`}
            style={{display:'grid',gap:5,minWidth:0}}>
            <div style={{height:92,display:'flex',alignItems:'end',justifyContent:'center',gap:2,borderBottom:'1px solid var(--vexa-border)'}}>
              <div style={{width:'43%',height:`${Math.max(item.forecast_orders?3:0,item.forecast_orders/maxOrders*100)}%`,
                background:'var(--vexa-primary)',borderRadius:'3px 3px 0 0'}}/>
              <div style={{width:'43%',height:`${Math.max(item.drivers_available?3:0,item.drivers_available/Math.max(1,...forecasts.map(row=>row.drivers_available))*100)}%`,
                background:'var(--vexa-success)',borderRadius:'3px 3px 0 0'}}/>
            </div>
            <span style={{fontSize:9,textAlign:'center',color:'var(--vexa-text-secondary)',whiteSpace:'nowrap'}}>
              {dateFormatter?.format(new Date(item.target_hour))}
            </span>
            {item.shortage>0 && <span style={{height:3,borderRadius:4,background:'var(--vexa-danger)'}}/>}
          </div>)}
        </div>
      </article>

      <article style={card}>
        <div style={{display:'flex',justifyContent:'space-between',alignItems:'center',gap:10,flexWrap:'wrap',marginBottom:10}}>
          <b style={{fontSize:14,color:'var(--vexa-text)'}}>Детализация по часам</b>
          <span style={muted}>Уверенность модели указана для каждой строки</span>
        </div>
        <div style={{maxHeight:440,overflowY:'auto'}}>
          <table style={{width:'100%',borderCollapse:'collapse',fontSize:12,minWidth:560}}>
            <thead><tr style={{textAlign:'left',color:'var(--vexa-text-secondary)',position:'sticky',top:0,background:'var(--vexa-surface)'}}>
              {['Время','Заказы','Нужно','На смене','Дефицит','Данные'].map(label=><th key={label} style={{padding:'9px 7px',borderBottom:'1px solid var(--vexa-border)',fontWeight:600}}>{label}</th>)}
            </tr></thead>
            <tbody>{forecasts.map(item=><tr key={item.id}>
              <td style={{padding:'9px 7px',borderBottom:'1px solid var(--vexa-border)',fontVariantNumeric:'tabular-nums'}}>{dateFormatter?.format(new Date(item.target_hour))}</td>
              <td style={{padding:'9px 7px',borderBottom:'1px solid var(--vexa-border)'}}>{number(item.forecast_orders)}</td>
              <td style={{padding:'9px 7px',borderBottom:'1px solid var(--vexa-border)'}}>{item.drivers_needed}</td>
              <td style={{padding:'9px 7px',borderBottom:'1px solid var(--vexa-border)'}}>{number(item.drivers_available)}</td>
              <td style={{padding:'9px 7px',borderBottom:'1px solid var(--vexa-border)',fontWeight:700,color:item.shortage?'var(--vexa-danger)':'var(--vexa-success)'}}>{item.shortage}</td>
              <td style={{padding:'9px 7px',borderBottom:'1px solid var(--vexa-border)',color:item.confidence==='low'?'var(--vexa-warning)':'var(--vexa-text-secondary)'}}>{confidenceLabel(item.confidence)} · {item.sample_days} дн.</td>
            </tr>)}</tbody>
          </table>
        </div>
      </article>

      <div style={{display:'grid',gridTemplateColumns:'repeat(auto-fit,minmax(220px,1fr))',gap:10}}>
        <article style={card}>
          <div style={{display:'flex',alignItems:'center',gap:8,color:'var(--vexa-text)',fontWeight:700,fontSize:13}}><Clock3 size={16}/>Параметры расчёта</div>
          <p style={{...muted,margin:'10px 0 0'}}>История: {data.history_days} дней · время обслуживания: {number(data.service_time.minutes)} мин на заказ</p>
          <p style={{...muted,margin:'5px 0 0'}}>Резерв пропускной способности: 15% · дополнительное время подачи: {number(data.service_time.pickup_buffer_minutes)} мин</p>
          <p style={{...muted,margin:'5px 0 0'}}>Источник времени: {data.service_time.source==='completed_route_estimates'?'завершённые маршруты':'базовая оценка до накопления истории'}</p>
        </article>
        <article style={card}>
          <div style={{fontSize:13,fontWeight:700,color:'var(--vexa-text)'}}>Точность прогноза</div>
          {accuracy && accuracy.evaluated_hours>0 ? <>
            <p style={{fontSize:21,fontWeight:700,color:'var(--vexa-text)',margin:'10px 0 2px'}}>{number(accuracy.mae_orders || 0)} заказа</p>
            <p style={muted}>Средняя абсолютная ошибка спроса · {accuracy.evaluated_hours} проверенных часов</p>
            <p style={{...muted,margin:'5px 0 0'}}>Ошибка оценки водителей: {number(accuracy.mae_drivers || 0)}</p>
          </> : <p style={{...muted,margin:'10px 0 0'}}>{accuracy?.message || 'Точность появится после завершения прогнозируемых часов и накопления факта'}</p>}
        </article>
      </div>

      <p style={{...muted,margin:0}}>
        Прогноз справочный. Он не меняет тарифы, не включает водителей на линию и не назначает заказы. Низкая уверенность означает, что исторических данных пока недостаточно.
      </p>
    </>}
  </section>;
}
