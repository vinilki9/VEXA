import { useCallback, useEffect, useState } from 'react';

type Settings = {
  max_multiplier: string; driver_radius_km: string;
  driver_distance_start_multiplier: string; driver_distance_threshold_km: string;
  driver_distance_threshold_multiplier: string; driver_distance_step_km: string;
  driver_distance_step_multiplier: string; weather_enabled: boolean; weather_addition: string;
  traffic_enabled: boolean; traffic_addition: string; demand_enabled: boolean;
  demand_addition: string; other_enabled: boolean; other_addition: string;
  is_active: boolean; scope?: string; inherited?: boolean;
};
type Props = { token: string; role: string; cityCode: string };
type HistoryItem = { id: string; action: string; changed_at: string; changed_by_user_id: string };
const defaults: Settings = {
  max_multiplier:'2.50', driver_radius_km:'4.00', driver_distance_start_multiplier:'1.50',
  driver_distance_threshold_km:'20.00', driver_distance_threshold_multiplier:'2.00',
  driver_distance_step_km:'3.00', driver_distance_step_multiplier:'0.20',
  weather_enabled:false, weather_addition:'0.00', traffic_enabled:false, traffic_addition:'0.00',
  demand_enabled:false, demand_addition:'0.00', other_enabled:false, other_addition:'0.00', is_active:true,
};
const numbers: Array<[keyof Settings,string,string]> = [
  ['max_multiplier','Максимальный коэффициент','1'], ['driver_radius_km','Первый радиус водителя, км','0'],
  ['driver_distance_start_multiplier','Коэффициент за первым радиусом','1'],
  ['driver_distance_threshold_km','Порог расстояния, км','0.1'],
  ['driver_distance_threshold_multiplier','Коэффициент на пороге','1'],
  ['driver_distance_step_km','Шаг расстояния, км','0.1'],
  ['driver_distance_step_multiplier','Прибавка за шаг','0'],
];
const factors: Array<[keyof Settings,keyof Settings,string]> = [
  ['weather_enabled','weather_addition','Погодные условия'], ['traffic_enabled','traffic_addition','Пробки'],
  ['demand_enabled','demand_addition','Повышенный спрос'], ['other_enabled','other_addition','Другие факторы'],
];
const card: React.CSSProperties = {background:'var(--vexa-surface,#fff)',border:'1px solid var(--vexa-border,#dce4e8)',borderRadius:14,padding:16,display:'grid',gap:13};
const muted: React.CSSProperties = {color:'var(--vexa-text-secondary,#68777d)',fontSize:12,margin:0};
const input: React.CSSProperties = {width:'100%',boxSizing:'border-box',border:'1px solid var(--vexa-border,#dce4e8)',borderRadius:8,padding:9,background:'var(--vexa-surface,#fff)',color:'var(--vexa-text,#17272c)'};

export default function DynamicPricingPanel({token,role,cityCode}:Props) {
  const [values,setValues] = useState<Settings>(defaults);
  const [cityId,setCityId] = useState('');
  const [history,setHistory] = useState<HistoryItem[]>([]);
  const [loading,setLoading] = useState(true);
  const [saving,setSaving] = useState(false);
  const [error,setError] = useState('');
  const [notice,setNotice] = useState('');
  const canEdit = role === 'chief_dispatcher';
  const api = useCallback(async (path:string, options:RequestInit={}) => {
    const response = await fetch(`${import.meta.env.VITE_API_BASE_URL || ''}${path}`,{
      ...options,headers:{'Content-Type':'application/json',Authorization:`Bearer ${token}`,...(options.headers||{})}
    });
    const data = await response.json().catch(()=>null);
    if(!response.ok) throw new Error(data?.detail || data?.message || `HTTP ${response.status}`);
    return data;
  },[token]);
  const load = useCallback(async () => {
    setLoading(true);setError('');setNotice('');
    try {
      let query='';
      if(canEdit){
        const catalog=await fetch(`${import.meta.env.VITE_API_BASE_URL || ''}/api/v1/cities`).then(r=>r.json());
        const city=(catalog?.cities||[]).find((x:{code:string;id:string})=>x.code===cityCode);
        if(!city?.id) throw new Error(`Город ${cityCode} не найден`);
        setCityId(city.id);query=`?city_id=${encodeURIComponent(city.id)}`;
      }
      const result=await api('/api/v1/dispatch/dynamic-pricing'+query);
      setValues({...defaults,...result});
      const historyResult=await api('/api/v1/dispatch/dynamic-pricing/history'+(query?query+'&':'?')+'limit=20');
      setHistory(historyResult.items||[]);
    } catch(e){setError(e instanceof Error?e.message:'Не удалось загрузить настройки');}
    finally{setLoading(false);}
  },[api,canEdit,cityCode]);
  useEffect(()=>{void load();},[load]);
  const change=(key:keyof Settings,value:string|boolean)=>setValues(v=>({...v,[key]:value}));
  async function save(){
    if(!canEdit||!cityId)return;
    setSaving(true);setError('');setNotice('');
    try{
      const payload:Record<string,string|boolean>={};
      const keys: Array<keyof Settings> = [...numbers.map(([key])=>key), 'is_active'];
      keys.forEach(key=>{
        const value=values[key];
        if(typeof value==='string'||typeof value==='boolean')payload[key]=value;
      });
      const result=await api('/api/v1/dispatch/dynamic-pricing?city_id='+encodeURIComponent(cityId),{method:'PUT',body:JSON.stringify(payload)});
      setValues({...defaults,...result.settings});await load();setNotice(result.message||'Настройки сохранены');
    }catch(e){setError(e instanceof Error?e.message:'Не удалось сохранить настройки');}
    finally{setSaving(false);}
  }
  return <section style={{display:'grid',gap:15,marginBottom:24}}>
    <div><p style={{...muted,letterSpacing:1,fontWeight:700}}>VEXA · PRICING CONTROL</p><h2 style={{fontSize:22,margin:'5px 0'}}>Динамическое ценообразование</h2><p style={muted}>Город: {cityCode}. Сервер рассчитывает коэффициент по расстоянию до свободных водителей и переданным факторам.</p></div>
    {error&&<div role="alert" style={{padding:11,borderRadius:8,background:'#fff0f0',color:'#a52b35'}}>{error}</div>}
    <div role="note" style={{padding:12,borderRadius:9,background:'#fff7e8',color:'#87530a',fontSize:12}}>
      Важно: действующий Backend автоматически применяет рассчитанный коэффициент к предварительной цене. Требуемое бизнес-правилом подтверждение коэффициента диспетчером пока не реализовано. Перед включением динамического ценообразования в production этот процесс необходимо согласовать и внедрить.
    </div>
    {notice&&<div role="status" style={{padding:11,borderRadius:8,background:'#eaf7f2',color:'#176b53'}}>{notice}</div>}
    {loading?<article style={card}>Загрузка настроек из Backend…</article>:<>
      <article style={card}>
        <div style={{display:'flex',justifyContent:'space-between',gap:10,alignItems:'center',flexWrap:'wrap'}}><div><b>Механизм повышения стоимости</b><p style={muted}>Изменения применяются к новым расчётам цены.</p></div><label style={{display:'flex',gap:8,alignItems:'center'}}><input type="checkbox" checked={values.is_active} disabled={!canEdit} onChange={e=>change('is_active',e.target.checked)}/>{values.is_active?'Включён':'Выключен'}</label></div>
        <div style={{display:'grid',gridTemplateColumns:'repeat(auto-fit,minmax(210px,1fr))',gap:12}}>
          {numbers.map(([key,label,min])=><label key={key} style={{display:'grid',gap:5,fontSize:12}}>{label}<input style={input} type="number" min={min} step="0.01" value={String(values[key]??'')} disabled={!canEdit} onChange={e=>change(key,e.target.value)}/></label>)}
        </div>
      </article>
      <article style={card}>
        <b>Дополнительные факторы · интеграция не завершена</b>
        <p style={muted}>Погода, пробки, спрос и прочие надбавки пока не получают подтверждённые значения из внешних источников или диспетчерской. Поэтому эти поля нельзя редактировать здесь и они не должны считаться действующими условиями тарифа.</p>
        {factors.map(([enabled,amount,label])=><div key={enabled} style={{display:'flex',justifyContent:'space-between',gap:10,borderTop:'1px solid var(--vexa-border,#dce4e8)',paddingTop:9,fontSize:12}}>
          <span>{label}</span><b style={{color:values[enabled]?'#a34a24':'var(--vexa-text-secondary)'}}>{values[enabled]?'Включено в записи, но источник данных не подключён':'Выключено'}</b>
        </div>)}
      </article>
      <div style={{display:'flex',justifyContent:'space-between',gap:10,alignItems:'center',flexWrap:'wrap'}}><span style={muted}>{values.inherited?'Используются унаследованные значения':`Область действия: ${values.scope==='branch'?'филиал':values.scope==='city'?'город':'системные значения'}`}</span><div style={{display:'flex',gap:8}}><button type="button" onClick={()=>void load()} disabled={saving} style={input}>Обновить</button>{canEdit&&<button type="button" onClick={()=>void save()} disabled={saving} style={{...input,width:'auto',background:'#087f80',color:'#fff',borderColor:'#087f80',fontWeight:700}}>{saving?'Сохранение…':'Сохранить настройки'}</button>}</div></div>
      {!canEdit&&<p style={muted}>Режим просмотра. Изменять коэффициент может только главный диспетчер.</p>}
      <article style={card}><div><b>История изменений</b><p style={muted}>Журнал последних 20 изменений из Backend.</p></div>{history.length?history.map(item=><div key={item.id} style={{display:'flex',justifyContent:'space-between',gap:10,borderTop:'1px solid var(--vexa-border,#dce4e8)',paddingTop:9,fontSize:12}}><span>{item.action==='created'?'Создание':'Изменение'} · {item.changed_by_user_id.slice(0,8)}</span><time style={muted}>{new Date(item.changed_at).toLocaleString('ru-RU')}</time></div>):<p style={muted}>Записей пока нет.</p>}</article>
    </>}
  </section>;
}
