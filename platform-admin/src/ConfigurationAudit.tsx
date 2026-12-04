import { useEffect, useRef, useState, type TouchEvent } from 'react';

type Item = {
  id:string; city_id:string; city_code:string; city_name:string; branch_id:string|null;
  branch_name:string|null; scope:'city'|'branch'; is_active:boolean; max_multiplier:string;
  driver_radius_km:string; driver_distance_start_multiplier:string; driver_distance_threshold_km:string;
  driver_distance_threshold_multiplier:string; driver_distance_step_km:string; driver_distance_step_multiplier:string;
  weather_enabled:boolean; weather_addition:string; traffic_enabled:boolean; traffic_addition:string;
  demand_enabled:boolean; demand_addition:string; other_enabled:boolean; other_addition:string;
  updated_at:string; history_count:number;
};
type City = {id:string;code:string;name:string;timezone:string;has_city_settings:boolean;has_branch_overrides:boolean};
type ForecastSummary = {
  city_id:string;city_code:string;city_name:string;timezone:string;branch_id:string|null;branch_name:string|null;
  generated_at:string;forecast_orders:number;peak_shortage:number;shortage_hours:number;
  mae_orders:number|null;mae_drivers:number|null;evaluated_hours:number;
};
type AutomationItem = {id:string;city_code:string;city_name:string;branch_name:string|null;scope:'city'|'branch';enabled:boolean;shadow_mode:boolean;updated_at:string;history_count:number};
type AutomationHistoryItem = {id:string;city_name:string;branch_name:string|null;action:string;old_enabled:boolean|null;new_enabled:boolean;old_shadow_mode:boolean|null;new_shadow_mode:boolean|null;changed_by_username:string;changed_at:string};
type ApprovalItem = {id:string;city_name:string;branch_name:string|null;status:string;decision_source:string|null;decided_by_user_id:string|null;multiplier:string|number;adjustment_kopecks:number;created_at:string;decided_at:string|null;decision_reason:string|null};
type Props = {token:string;onBack:()=>void};
type Audit = {items:Item[];cities:City[];forecast_summary:ForecastSummary[];automation_items:AutomationItem[];automation_history_items:AutomationHistoryItem[];approval_items:ApprovalItem[];approval_summary:{total:number;pending:number;approved_automation:number;approved_dispatcher:number;rejected:number;expired:number};automation_summary:{explicit_settings:number;enabled_settings:number;manual_settings:number;history_entries:number;shadow_mode_settings:number;default_mode:string;default_shadow_mode:boolean};summary:{active_cities:number;configured_city_settings:number;branch_overrides:number;active_settings:number;disabled_settings:number}};
const card:React.CSSProperties={background:'var(--surface,#fff)',border:'1px solid var(--border,#dce4e8)',borderRadius:14,padding:16};
const muted:React.CSSProperties={color:'var(--text-muted,#68777d)',fontSize:12};
const status=(active:boolean)=>({display:'inline-block',padding:'4px 8px',borderRadius:20,fontSize:11,fontWeight:700,background:active?'#e7f6ef':'#fff1e8',color:active?'#16734e':'#a34a24'} as React.CSSProperties);
function date(value:string){const d=new Date(value);return Number.isNaN(d.getTime())?value:d.toLocaleString('ru-RU');}

export default function ConfigurationAudit({token,onBack}:Props){
  const [data,setData]=useState<Audit|null>(null);
  const [loading,setLoading]=useState(true);
  const [error,setError]=useState('');
  const [updated,setUpdated]=useState('');
  const touchStartY=useRef<number|null>(null);
  function onTouchStart(event:TouchEvent<HTMLElement>){touchStartY.current=event.touches[0]?.clientY??null;}
  function onTouchEnd(event:TouchEvent<HTMLElement>){
    const start=touchStartY.current;const end=event.changedTouches[0]?.clientY;touchStartY.current=null;
    if(start!==null&&end!==undefined&&end-start>64&&window.scrollY<=4)void load();
  }
  async function load(){
    setLoading(true);setError('');
    try{
      const response=await fetch('/api/v1/platform-admin/configuration/dynamic-pricing',{headers:{Authorization:'Bearer '+token}});
      const result=await response.json().catch(()=>null);
      if(!response.ok)throw new Error(result?.detail||'Ошибка сервера: '+response.status);
      setData(result);setUpdated(new Date().toLocaleTimeString('ru-RU'));
    }catch(e){setError(e instanceof Error?e.message:'Не удалось загрузить аудит конфигурации');}
    finally{setLoading(false);}
  }
  useEffect(()=>{void load();},[token]);
  return <main className="admin-screen" onTouchStart={onTouchStart} onTouchEnd={onTouchEnd}>
    <header className="admin-header"><div className="brand"><div className="brand-mark">V</div><div><strong>VEXA</strong><span>КОНТРОЛЬ КОНФИГУРАЦИИ</span></div></div><button className="logout-button" onClick={onBack}>Назад</button></header>
    <section className="welcome-section"><span className="eyebrow">CONFIGURATION AUDIT</span><h1>Контроль конфигурации VEXA</h1><p>Проверка динамического ценообразования, режима автоматизации и решений по ценовым предложениям по городам и филиалам. Раздел доступен только Platform Admin и работает в режиме просмотра.</p></section>
    <section className="admin-content" style={{display:'grid',gap:16}}>
      {error&&<div role="alert" style={{...card,color:'#a52b35'}}>{error}</div>}
      {loading&&!data&&<div style={card}>Загрузка данных из Backend…</div>}
      {data&&<>
        <div className="module-grid">
          {[
            ['Активные города',data.summary.active_cities],
            ['Городские конфигурации',data.summary.configured_city_settings],
            ['Переопределения филиалов',data.summary.branch_overrides],
            ['Включённые правила',data.summary.active_settings],
            ['Выключенные правила',data.summary.disabled_settings],
          ].map(([label,value])=><article className="module-card" key={String(label)}><h3>{value}</h3><p>{label}</p></article>)}
        </div>
        <article style={card}>
          <div style={{display:'flex',justifyContent:'space-between',gap:12,alignItems:'center',flexWrap:'wrap'}}><div><h2 style={{margin:0,fontSize:18}}>Покрытие по городам</h2><p style={muted}>Часовые пояса задаются в разделе «Города». Потяните экран вниз для обновления данных.</p></div></div>
          <div style={{overflowX:'auto',marginTop:12}}><table style={{width:'100%',borderCollapse:'collapse',fontSize:13}}><thead><tr>{['Город','Часовой пояс','Городские настройки','Переопределения филиалов'].map(x=><th key={x} style={{textAlign:'left',padding:10,borderBottom:'1px solid var(--border,#dce4e8)'}}>{x}</th>)}</tr></thead><tbody>
            {data.cities.map(city=><tr key={city.id}><td style={{padding:10,borderBottom:'1px solid var(--border,#dce4e8)'}}><b>{city.name}</b><div style={muted}>{city.code}</div></td><td style={{padding:10,borderBottom:'1px solid var(--border,#dce4e8)'}}>{city.timezone}</td><td style={{padding:10,borderBottom:'1px solid var(--border,#dce4e8)'}}><span style={status(city.has_city_settings)}>{city.has_city_settings?'Настроены':'Системные значения'}</span></td><td style={{padding:10,borderBottom:'1px solid var(--border,#dce4e8)'}}>{city.has_branch_overrides?'Есть отдельные правила':'Нет'}</td></tr>)}
          </tbody></table></div>
        </article>

        <article style={card}>
          <h2 style={{margin:'0 0 4px',fontSize:18}}>Прогноз спроса и обеспеченность водителями</h2>
          <p style={muted}>Последний сохранённый расчёт по каждому городу и филиалу. Данные не запускают автоматические действия.</p>
          {data.forecast_summary.length ? <div style={{overflowX:'auto',marginTop:10}}>
            <table style={{width:'100%',borderCollapse:'collapse',fontSize:12,minWidth:720}}>
              <thead><tr>{['Город / филиал','Часовой пояс','Заказы / 24 ч','Пиковый дефицит','Часов с дефицитом','Ошибка спроса','Проверено часов'].map(x=><th key={x} style={{textAlign:'left',padding:9,borderBottom:'1px solid var(--border,#dce4e8)'}}>{x}</th>)}</tr></thead>
              <tbody>{data.forecast_summary.map(item=><tr key={item.city_id+':'+(item.branch_id||'city')}>
                <td style={{padding:9,borderBottom:'1px solid var(--border,#dce4e8)'}}><b>{item.city_name}{item.branch_name?' · '+item.branch_name:''}</b><div style={muted}>{item.city_code} · {date(item.generated_at)}</div></td>
                <td style={{padding:9,borderBottom:'1px solid var(--border,#dce4e8)'}}>{item.timezone}</td>
                <td style={{padding:9,borderBottom:'1px solid var(--border,#dce4e8)'}}>{item.forecast_orders.toLocaleString('ru-RU',{maximumFractionDigits:1})}</td>
                <td style={{padding:9,borderBottom:'1px solid var(--border,#dce4e8)',fontWeight:700,color:item.peak_shortage?'#b4232f':'#16734e'}}>{item.peak_shortage}</td>
                <td style={{padding:9,borderBottom:'1px solid var(--border,#dce4e8)'}}>{item.shortage_hours}</td>
                <td style={{padding:9,borderBottom:'1px solid var(--border,#dce4e8)'}}>{item.mae_orders===null?'—':item.mae_orders.toLocaleString('ru-RU',{maximumFractionDigits:2})}</td>
                <td style={{padding:9,borderBottom:'1px solid var(--border,#dce4e8)'}}>{item.evaluated_hours}</td>
              </tr>)}</tbody>
            </table>
          </div>:<p style={{...muted,marginTop:10}}>Сохранённых прогнозов пока нет. Первый расчёт появится после открытия раздела «Прогноз» в диспетчерской.</p>}
        </article>
        <article style={card}>
          <h2 style={{margin:'0 0 4px',fontSize:18}}>Сохранённые конфигурации</h2><p style={muted}>Значения непосредственно из таблицы dynamic_pricing_settings; история — из dynamic_pricing_change_history.</p>
          {data.items.length?data.items.map(item=><div key={item.id} style={{borderTop:'1px solid var(--border,#dce4e8)',padding:'13px 0',display:'grid',gap:9}}>
            <div style={{display:'flex',justifyContent:'space-between',gap:10,flexWrap:'wrap'}}><div><b>{item.city_name}{item.branch_name?' · '+item.branch_name:''}</b><div style={muted}>{item.city_code} · {item.scope==='city'?'Городская настройка':'Переопределение филиала'}</div></div><span style={status(item.is_active)}>{item.is_active?'Включено':'Выключено'}</span></div>
            <div style={{display:'grid',gridTemplateColumns:'repeat(auto-fit,minmax(145px,1fr))',gap:9,fontSize:12}}>
              <div>Макс. коэффициент<br/><b>×{item.max_multiplier}</b></div><div>Радиус водителя<br/><b>{item.driver_radius_km} км</b></div><div>Порог расстояния<br/><b>{item.driver_distance_threshold_km} км</b></div><div>Стартовый коэффициент<br/><b>×{item.driver_distance_start_multiplier}</b></div><div>Коэффициент на пороге<br/><b>×{item.driver_distance_threshold_multiplier}</b></div><div>Шаг / прибавка<br/><b>{item.driver_distance_step_km} км / ×{item.driver_distance_step_multiplier}</b></div>
            </div>
            <div style={muted}>Факторы: {[[item.weather_enabled,'Погода'],[item.traffic_enabled,'Пробки'],[item.demand_enabled,'Спрос'],[item.other_enabled,'Другие']].filter(x=>x[0]).map(x=>x[1]).join(', ')||'не включены'} · записей истории: {item.history_count} · обновлено: {date(item.updated_at)}</div>
          </div>):<p style={muted}>Явных записей пока нет — все города используют значения по умолчанию.</p>}
        </article>
        <article style={card}>
          <h2 style={{margin:'0 0 4px',fontSize:18}}>Единый режим автоматизации диспетчерской</h2>
          <p style={muted}>Одна настройка управляет автоматическим назначением водителей и подтверждением динамического коэффициента. Отсутствующая запись означает системное значение: {data.automation_summary.default_mode==='enabled'?'автоматизация включена':'автоматизация выключена'}; тестовый подбор по умолчанию {data.automation_summary.default_shadow_mode?'включён':'выключен'}.</p>
          <div className="module-grid" style={{marginTop:10}}>
            {[
              ['Сохранённые настройки',data.automation_summary.explicit_settings],
              ['Автоматизация включена',data.automation_summary.enabled_settings],
              ['Ручной режим',data.automation_summary.manual_settings],
              ['Тестовый подбор включён',data.automation_summary.shadow_mode_settings],
              ['Записей истории',data.automation_summary.history_entries],
            ].map(([label,value])=><article className="module-card" key={String(label)}><h3>{value}</h3><p>{label}</p></article>)}
          </div>
          {data.automation_items.length ? data.automation_items.map(item=><div key={item.id} style={{borderTop:'1px solid var(--border,#dce4e8)',padding:'11px 0',display:'grid',gap:5}}>
            <div style={{display:'flex',justifyContent:'space-between',gap:10,flexWrap:'wrap'}}><div><b>{item.city_name}{item.branch_name?' · '+item.branch_name:''}</b><div style={muted}>{item.city_code} · {item.scope==='city'?'Городская настройка':'Переопределение филиала'} · истории: {item.history_count}</div></div>
            <span style={status(item.enabled)}>{item.enabled?'Автоматизация включена':'Ручной режим'}</span></div>
            <div style={muted}>Тестовый подбор: <b>{item.shadow_mode?'включён — без отправки предложений':'выключен'}</b> · обновлено: {date(item.updated_at)}</div>
          </div>):<p style={muted}>Явных записей нет. Все города и филиалы используют системное значение «включено».</p>}
          <div style={{borderTop:'1px solid var(--border,#dce4e8)',paddingTop:10,marginTop:4}}>
            <b>Последние изменения режима</b>
            {data.automation_history_items.length ? data.automation_history_items.map(item=><div key={item.id} style={{display:'flex',justifyContent:'space-between',gap:10,flexWrap:'wrap',padding:'8px 0',borderBottom:'1px solid var(--border,#dce4e8)',fontSize:12}}>
              <span>{item.city_name}{item.branch_name?' · '+item.branch_name:''} · {item.action==='created'?'Создано':'Изменено'} · {item.old_enabled===null?'—':item.old_enabled?'Авто':'Ручной'} → {item.new_enabled?'Авто':'Ручной'}{item.new_shadow_mode==null?'':item.new_shadow_mode?' · тестовый подбор включён':' · тестовый подбор выключен'}</span>
              <span style={muted}>{item.changed_by_username} · {new Date(item.changed_at).toLocaleString('ru-RU')}</span>
            </div>):<p style={muted}>Изменений пока нет.</p>}
          </div>
        </article>
        <article style={card}>
          <h2 style={{margin:'0 0 4px',fontSize:18}}>Журнал согласования динамических цен</h2>
          <p style={muted}>Последние 50 предложений. Источник решения и участник фиксируются Backend.</p>
          <div className="module-grid" style={{marginTop:10}}>
            {[
              ['В очереди',data.approval_summary.pending],
              ['Подтверждено автоматизацией',data.approval_summary.approved_automation],
              ['Подтверждено диспетчером',data.approval_summary.approved_dispatcher],
              ['Отклонено',data.approval_summary.rejected],
              ['Истекло',data.approval_summary.expired],
            ].map(([label,value])=><article className="module-card" key={String(label)}><h3>{value}</h3><p>{label}</p></article>)}
          </div>
          {data.approval_items.length ? <div style={{overflowX:'auto',marginTop:10}}>
            <table style={{width:'100%',borderCollapse:'collapse',fontSize:12}}>
              <thead><tr>{['Город / филиал','Коэффициент','Надбавка','Решение','Дата'].map(x=><th key={x} style={{textAlign:'left',padding:9,borderBottom:'1px solid var(--border,#dce4e8)'}}>{x}</th>)}</tr></thead>
              <tbody>{data.approval_items.map(item=><tr key={item.id}>
                <td style={{padding:9,borderBottom:'1px solid var(--border,#dce4e8)'}}><b>{item.city_name}{item.branch_name?' · '+item.branch_name:''}</b></td>
                <td style={{padding:9,borderBottom:'1px solid var(--border,#dce4e8)'}}>×{item.multiplier}</td>
                <td style={{padding:9,borderBottom:'1px solid var(--border,#dce4e8)'}}>{(item.adjustment_kopecks/100).toLocaleString('ru-RU')} ₽</td>
                <td style={{padding:9,borderBottom:'1px solid var(--border,#dce4e8)'}}>{item.status==='approved'?(item.decision_source==='automation'?'Автоматизация':'Диспетчер'):item.status==='pending'?'Ожидает':item.status==='rejected'?'Отклонено':'Истекло'}{item.decided_by_user_id?' · '+item.decided_by_user_id.slice(0,8):''}</td>
                <td style={{padding:9,borderBottom:'1px solid var(--border,#dce4e8)'}}>{new Date(item.decided_at||item.created_at).toLocaleString('ru-RU')}</td>
              </tr>)}</tbody>
            </table>
          </div>:<p style={muted}>Предложений пока нет.</p>}
        </article>
        <article style={card}><h2 style={{margin:'0 0 8px',fontSize:18}}>Связь настройки с приложениями</h2><div style={{display:'grid',gridTemplateColumns:'repeat(auto-fit,minmax(190px,1fr))',gap:10}}>
          {[
            ['Backend','Расчёт коэффициента, ограничения и история изменений','Работает'],
            ['Dispatcher','Главный диспетчер управляет параметрами; остальные роли просматривают','Работает'],
            ['Client','Показывает итоговую цену, применённый коэффициент и причины надбавки','Работает'],
            ['Driver','Показывает цену предложения, коэффициент и причину надбавки','Работает'],
            ['Platform Admin','Просмотр конфигураций и контроль городских/филиальных правил','Работает'],
            ['Подтверждение коэффициента','Ручное подтверждение при выключенной автоматизации; автоматическое решение при включённой','Реализовано'],
            ['Погода / пробки / спрос','Поля настроек есть в Backend, но источники фактических значений не подключены','Не подключено'],
          ].map(([name,description,state])=><div key={name} style={{border:'1px solid var(--border,#dce4e8)',borderRadius:10,padding:12}}><b>{name}</b><p style={muted}>{description}</p><span style={status(state==='Работает')}>{state}</span></div>)}
        </div></article>
      </>}
      <p style={muted}>Последнее обновление: {updated||'—'} · Изменение параметров выполняется главным диспетчером в Dispatcher.</p>
    </section>
  </main>;
}
