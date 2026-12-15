import { useEffect, useState } from 'react';
import './finance.css';

const BASE='/api/v1/platform-admin/finance';
const types: Record<string,string>={self_employed:'Самозанятый',sole_proprietor:'ИП',fleet_driver:'Таксопарк'};
const states: Record<string,string>={pending:'Ожидает проверки',verified:'Проверен',rejected:'Отклонён',not_submitted:'Не заполнен',processing:'Обрабатывается',completed:'Выполнена',failed:'Ошибка'};
type Profile={driver_id:string;city_id:string;branch_id:string|null;payment_type:string|null;fleet_organization_id:string|null;verification_status:string;active:boolean;balance_kopecks:number|null;reserved_kopecks:number|null;available_kopecks:number|null;profile_updated_at:string|null};
type Payout={id:string;driver_id:string;amount_kopecks:number;status:string;provider:string|null;created_at:string};
type Ledger={id:string;order_id:string|null;kind:string;balance_change_kopecks:number;reserved_change_kopecks:number;balance_after_kopecks:number;reserved_after_kopecks:number;created_at:string};
type Audit={id:string;actor_id:string;created_at:string;after:{verification_status:string;reason:string;mode:string}};
type Report={profile:Profile;trip_count:number;fare_kopecks:number;commission_kopecks:number;calculated_earning_kopecks:number;ledger:Ledger[];has_more:boolean;audit:Audit[]};
type Page<T>={items:T[];has_more:boolean};
type Reconciliation={demo_enabled:boolean;real_payouts_enabled:boolean;commission_percent:number;counts:Record<string,number>};
const money=(n:number|null)=>n===null?'Нет кошелька':new Intl.NumberFormat('ru-RU',{style:'currency',currency:'RUB'}).format(n/100);
const date=(s:string)=>new Date(s).toLocaleString('ru-RU');
const pageSize=50;
const payoutStates:Record<string,string>={...states,pending:'Ожидает выплаты',completed:'Выполнена'};
const ledgerNames:Record<string,string>={electronic_earning_credit:'Электронное начисление',payout_reserve:'Резерв выплаты',payout_completed:'Выплата',payout_release:'Освобождение резерва',cash_commission:'Комиссия наличными'};
async function request<T>(token:string,path:string,signal?:AbortSignal,body?:object):Promise<T>{
  const res=await fetch(BASE+path,{signal,cache:'no-store',method:body?'POST':'GET',headers:{Authorization:`Bearer ${token}`,...(body?{'Content-Type':'application/json'}:{})},...(body?{body:JSON.stringify(body)}:{})});
  if(!res.ok){const error=await res.json().catch(()=>({})); throw new Error(typeof error.detail==='string'?error.detail:`Ошибка HTTP ${res.status}`);}
  return res.json() as Promise<T>;
}
export default function Finance({token,onBack}:{token:string;onBack:()=>void}){
  const [profiles,setProfiles]=useState<Page<Profile>|null>(null);
  const [payouts,setPayouts]=useState<Page<Payout>|null>(null);
  const [summary,setSummary]=useState<Reconciliation|null>(null);
  const [report,setReport]=useState<Report|null>(null);
  const [selected,setSelected]=useState('');
  const [type,setType]=useState('');const [status,setStatus]=useState('');const [payoutStatus,setPayoutStatus]=useState('');
  const [offset,setOffset]=useState(0);const [po,setPo]=useState(0);const [lo,setLo]=useState(0);
  const [refresh,setRefresh]=useState(0);const [error,setError]=useState('');const [detailError,setDetailError]=useState('');
  const [reason,setReason]=useState('');const [busy,setBusy]=useState(false);
  useEffect(()=>{
    const c=new AbortController();setProfiles(null);setPayouts(null);setSummary(null);setError('');
    const p=new URLSearchParams({limit:String(pageSize),offset:String(offset)});
    if(type)p.set('payment_type',type);if(status)p.set('verification_status',status);
    const q=new URLSearchParams({limit:String(pageSize),offset:String(po)});if(payoutStatus)q.set('status',payoutStatus);
    Promise.all([request<Page<Profile>>(token,'/profiles?'+p,c.signal),request<Page<Payout>>(token,'/payouts?'+q,c.signal),request<Reconciliation>(token,'/reconciliation',c.signal)])
      .then(([a,b,d])=>{if(!c.signal.aborted){setProfiles(a);setPayouts(b);setSummary(d);}}).catch(e=>{if(!c.signal.aborted)setError(String(e.message));});
    return ()=>c.abort();
  },[token,type,status,offset,po,payoutStatus,refresh]);
  useEffect(()=>{
    const c=new AbortController();setReport(null);setDetailError('');setReason('');
    if(selected)request<Report>(token,`/profiles/${encodeURIComponent(selected)}?limit=${pageSize}&offset=${lo}`,c.signal).then(r=>{if(!c.signal.aborted)setReport(r);}).catch(e=>{if(!c.signal.aborted)setDetailError(String(e.message));});
    return ()=>c.abort();
  },[token,selected,lo,refresh]);
  function open(id:string){setLo(0);setSelected(id);}
  async function review(decision:'verified'|'rejected'){
    const p=report?.profile;
    if(!p||!summary?.demo_enabled||!p.payment_type||!p.profile_updated_at||reason.trim().length<5||busy)return;
    if(!window.confirm('Изменить статус тестового профиля? Реальные документы и банк не проверяются.'))return;
    setBusy(true);setDetailError('');
    try{await request<Profile>(token,`/profiles/${p.driver_id}/demo-review`,undefined,{decision,expected_type:p.payment_type,expected_fleet_id:p.fleet_organization_id,expected_updated_at:p.profile_updated_at,reason:reason.trim()});setRefresh(v=>v+1);}
    catch(e){setDetailError(e instanceof Error?e.message:'Ошибка проверки');}
    finally{setBusy(false);}
  }
  return <main className="admin-screen finance-screen">
    <header className="admin-header"><div className="brand"><div className="brand-mark">V</div><div><strong>VEXA</strong><span>FINANCE ADMIN</span></div></div><button className="logout-button" onClick={onBack}>Назад</button></header>
    <section className="admin-content finance-content">
      <h1>Финансы и выплаты</h1><p>Учётные остатки, не банковские счета. Реальные выплаты отключены.</p>
      <button onClick={()=>setRefresh(v=>v+1)} disabled={busy}>Обновить данные</button>
      {error&&<p role="alert" className="error-message">{error}</p>}
      {summary&&<section><h2>Сверка финансов</h2><p>Комиссия по настройкам: {summary.commission_percent}%. {summary.demo_enabled?'Тестовый режим активен':'Тестовые изменения отключены'}.</p>
        <p>Показатели внутреннего журнала; это не банковская сверка.</p>
        <div className="finance-metrics">{Object.entries(summary.counts).map(([k,v])=><div key={k}><small>{({wallets:'Кошельки',missing_wallets:'Отсутствуют кошельки',balance_ledger_mismatches:'Расхождения баланса',reserve_ledger_mismatches:'Расхождения резерва',reserve_request_mismatches:'Расхождения заявок',credits_without_matching_finance_or_payment:'Неподтверждённые начисления',confirmed_completed_awaiting_credit:'Ожидают начисления',mock_confirmations:'Тестовые оплаты',mock_payouts:'Тестовые выплаты'} as Record<string,string>)[k]||k}</small><strong>{v}</strong></div>)}</div></section>}
      <section><h2>Финансовые профили</h2><div className="finance-controls"><label>Категория <select value={type} onChange={e=>{setType(e.target.value);setOffset(0);}}><option value="">Все</option>{Object.entries(types).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select></label><label>Проверка <select value={status} onChange={e=>{setStatus(e.target.value);setOffset(0);}}><option value="">Все</option>{['pending','verified','rejected','not_submitted'].map(k=><option key={k} value={k}>{states[k]}</option>)}</select></label></div>
      <div className="finance-table"><table><thead><tr><th>Водитель / ID</th><th>Статус</th><th>Баланс</th><th>Резерв</th><th>Доступно</th></tr></thead><tbody>{profiles?.items.map(p=><tr key={p.driver_id}><td><button onClick={()=>open(p.driver_id)}>{types[p.payment_type||'']||'Не выбран'} · {p.driver_id}</button></td><td>{states[p.verification_status]}{!p.active?' / неактивен':''}</td><td>{money(p.balance_kopecks)}</td><td>{money(p.reserved_kopecks)}</td><td>{money(p.available_kopecks)}</td></tr>)}</tbody></table></div>
      {profiles?.items.length===0&&<p>Нет профилей по фильтру.</p>}{!profiles&&!error&&<p>Загрузка…</p>}
      <div className="finance-controls"><button disabled={!offset} onClick={()=>setOffset(v=>Math.max(0,v-pageSize))}>Назад</button><button disabled={!profiles?.has_more} onClick={()=>setOffset(v=>v+pageSize)}>Далее</button></div></section>
      {selected&&<section><div className="finance-controls"><h2>Карточка водителя</h2><button disabled={busy} onClick={()=>setSelected('')}>Закрыть</button></div>{detailError&&<p role="alert" className="error-message">{detailError}</p>}{!report&&!detailError&&<p>Загрузка…</p>}{report&&<><p>ID: {report.profile.driver_id} · Город: {report.profile.city_id} · Филиал: {report.profile.branch_id||'—'}</p><p>Таксопарк: {report.profile.fleet_organization_id||'—'}. Статус: {states[report.profile.verification_status]}</p><p>Завершённых поездок: {report.trip_count} · Стоимость: {money(report.fare_kopecks)} · Комиссия: {money(report.commission_kopecks)} · Расчётный заработок: {money(report.calculated_earning_kopecks)} (не доступный баланс).</p>
      {summary?.demo_enabled&&report.profile.verification_status==='pending'&&<div className="finance-review"><strong>Ручная проверка только тестовых данных</strong><p>Не подтверждает юридический статус, документы или банковские реквизиты.</p><label>Причина (без персональных данных)<textarea value={reason} onChange={e=>setReason(e.target.value)} maxLength={500}/></label><div className="finance-controls"><button disabled={busy||reason.trim().length<5} onClick={()=>void review('verified')}>Подтвердить в тесте</button><button disabled={busy||reason.trim().length<5} onClick={()=>void review('rejected')}>Отклонить в тесте</button></div></div>}
      <h3>Журнал кошелька</h3><div className="finance-table"><table><thead><tr><th>Дата</th><th>Операция</th><th>Изменение</th><th>Резерв ±</th><th>Баланс после</th></tr></thead><tbody>{report.ledger.map(t=><tr key={t.id}><td>{date(t.created_at)}</td><td>{ledgerNames[t.kind]||t.kind}</td><td>{money(t.balance_change_kopecks)}</td><td>{money(t.reserved_change_kopecks)}</td><td>{money(t.balance_after_kopecks)}</td></tr>)}</tbody></table></div><div className="finance-controls"><button disabled={!lo} onClick={()=>setLo(v=>Math.max(0,v-pageSize))}>Назад</button><button disabled={!report.has_more} onClick={()=>setLo(v=>v+pageSize)}>Далее</button></div>
      <h3>Последние проверки (до 50)</h3>{report.audit.map(a=><p key={a.id}>{date(a.created_at)} · {states[a.after.verification_status]} · {a.after.reason} · администратор {a.actor_id}</p>)}{!report.audit.length&&<p>Записей пока нет.</p>}</>}</section>}
      <section><h2>Заявки на вывод</h2><label>Статус <select value={payoutStatus} onChange={e=>{setPayoutStatus(e.target.value);setPo(0);}}><option value="">Все</option>{['pending','processing','completed','rejected','failed'].map(k=><option key={k} value={k}>{payoutStates[k]}</option>)}</select></label><div className="finance-table"><table><thead><tr><th>ID заявки</th><th>Водитель</th><th>Сумма</th><th>Статус</th><th>Провайдер</th><th>Дата</th></tr></thead><tbody>{payouts?.items.map(p=><tr key={p.id}><td>{p.id}</td><td><button onClick={()=>open(p.driver_id)}>{p.driver_id}</button></td><td>{money(p.amount_kopecks)}</td><td>{payoutStates[p.status]}</td><td>{p.provider||'—'}</td><td>{date(p.created_at)}</td></tr>)}</tbody></table></div>{payouts?.items.length===0&&<p>Нет заявок.</p>}<div className="finance-controls"><button disabled={!po} onClick={()=>setPo(v=>Math.max(0,v-pageSize))}>Назад</button><button disabled={!payouts?.has_more} onClick={()=>setPo(v=>v+pageSize)}>Далее</button></div></section>
    </section></main>;
}
