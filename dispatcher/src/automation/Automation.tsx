'use client';
import React,{useEffect,useRef,useState} from 'react';
import {Activity,CarFront,Clock3,Layers3,MapPin,RefreshCw,Search,Send,TriangleAlert,X} from 'lucide-react';
import {Candidate,DispatchAPI,DispatchFault,Order,group,labels,pending} from './contract';
import './automation.css';
type Props={api:DispatchAPI;scope:string;canAssign:boolean;onExit:()=>void;onLogout?:()=>void;training?:boolean};
const filters=[{id:'search',name:'В поиске',Icon:Activity},{id:'assigned',name:'На исполнении',Icon:CarFront},{id:'attention',name:'Без машины',Icon:TriangleAlert}];
const fmt=(v:string,full=false)=>new Intl.DateTimeFormat('ru-RU',{...(full?{day:'2-digit',month:'2-digit'} as const:{}),hour:'2-digit',minute:'2-digit',timeZone:'Europe/Moscow'}).format(new Date(v));
function reason(o:Order){
 if(o.diagnostics?.stage?.late)return 'Долгий этап поездки: поддержке необходимо проверить состояние. Автоматической отмены нет.';
 if(o.diagnostics?.search?.late)return 'Поиск задержался. Проверьте состояние автоподбора.';
 if(o.status==='accepted'&&pending(o.timeline))return 'Предложение отправлено. Ожидается ответ водителя.';
 return ({new:'Заказ в очереди на запуск подбора.',accepted:'Поиск продолжается. Назначение ещё не подтверждено.',assigned:'Водитель назначен на заказ.',arrived:'Машина прибыла на подачу.',in_progress:'Поездка выполняется.',no_driver_found:'Поиск завершён без назначения водителя.',completed:'Поездка завершена.',cancelled:'Заказ отменён.'})[o.status];
}
export default function Automation({api,scope,canAssign,onExit,onLogout,training=false}:Props){
 const [rows,setRows]=useState<Order[]>([]),[detail,setDetail]=useState<Order|null>(null),[sel,setSel]=useState(''),[filter,setFilter]=useState('all'),[query,setQuery]=useState('');
 const [updated,setUpdated]=useState(''),[error,setError]=useState(''),[cardError,setCardError]=useState(''),[info,setInfo]=useState(''),[busy,setBusy]=useState(false),[loading,setLoading]=useState(false);
 const [choices,setChoices]=useState<Candidate[]|null>(null),[vehicle,setVehicle]=useState(''),[detailTick,setDetailTick]=useState(0);
 const req=useRef(0),cardReq=useRef(0),chosen=useRef(''),lock=useRef(false),alive=useRef(true);
 async function refresh(){
  const n=++req.current;setLoading(true);
  try{const data=await api.list();if(!Array.isArray(data))throw Error('Неверный формат очереди.');
   if(alive.current&&n===req.current){setRows(data.filter(o=>group(o.status)!=='closed').sort((a,b)=>a.created_at.localeCompare(b.created_at)||a.id.localeCompare(b.id)));setError('');setUpdated(new Date().toISOString());setDetailTick(v=>v+1);}
  }catch(e){if(alive.current&&n===req.current){setError(e instanceof Error?e.message:'Связь потеряна.');if(e instanceof DispatchFault&&[401,403].includes(e.status)){setRows([]);setDetail(null);setChoices(null);}}}
  finally{if(alive.current&&n===req.current)setLoading(false);}
 }
 useEffect(()=>{alive.current=true;void refresh();const poll=()=>{if(!document.hidden&&!lock.current)void refresh();};const t=setInterval(poll,12000);document.addEventListener('visibilitychange',poll);return()=>{alive.current=false;++req.current;++cardReq.current;clearInterval(t);document.removeEventListener('visibilitychange',poll);};},[api]);
 const visible=rows.filter(o=>(filter==='all'||group(o.status)===filter)&&[o.public_number,o.pickup_address,o.destination_address].join(' ').toLocaleLowerCase().includes(query.trim().toLocaleLowerCase()));
 const id=visible.some(o=>o.id===sel)?sel:visible[0]?.id||'';chosen.current=id;
 useEffect(()=>{setChoices(null);setVehicle('');setInfo('');setCardError('');setDetail(null);},[id]);
 useEffect(()=>{const n=++cardReq.current;if(!id)return;api.detail(id).then(o=>{if(alive.current&&chosen.current===id&&n===cardReq.current){setDetail(o);setCardError('');if(o.status!=='accepted')setChoices(null);}}).catch(e=>{if(alive.current&&chosen.current===id&&n===cardReq.current){setCardError(e.message);setDetail(null);setChoices(null);}});},[id,api,detailTick]);
 const o=detail?.id===id?detail:null, events=(o?.timeline??[]).slice().sort((a,b)=>b.occurred_at.localeCompare(a.occurred_at));
 async function run(kind:'offer'|'list'|'assign'){
  if(!canAssign||!o||lock.current||error||cardError)return;const original=o.id;lock.current=true;setBusy(true);setInfo('');
  try{
   if(kind==='list'){const list=await api.candidates(original);if(chosen.current===original){setChoices(list);setVehicle('');}}
   else{const driver=choices?.find(d=>d.vehicle.id===vehicle);if(kind==='assign'&&!driver)return;
    const r=kind==='offer'?await api.offer(original,o.status):await api.assign(original,driver!);
    if(chosen.current===original){setInfo(r.message||(kind==='offer'?'Запрос подбора обработан.':'Водитель назначен.'));setChoices(null);}
    await refresh();
   }
  }catch(e){if(chosen.current===original){setInfo(e instanceof Error?e.message:'Не удалось выполнить операцию.');setChoices(null);}await refresh();}
  finally{lock.current=false;if(alive.current)setBusy(false);}
 }
 return <div className="vx-auto"><div className="vx-shell">
 <div className="vx-top"><div className="vx-logo"><span>V</span><strong>VEXA</strong><i/>Dispatcher</div><div><button className="vx-back" onClick={onExit}>К диспетчерской</button> {onLogout&&<button className="vx-back" onClick={onLogout}>Выйти</button>}</div></div>
 <div className="vx-title"><div><div className="vx-scope"><MapPin size={14}/>{scope}{training?' · Учебный контур':''}</div><h1>Автоматизация</h1></div><div className="vx-sync"><span className={error?'vx-off':''}><i/>{error?'Нет связи':updated?'Обновлено '+fmt(updated)+' МСК':'Загрузка'}</span><button aria-label="Обновить очередь" disabled={busy||loading} onClick={()=>void refresh()}><RefreshCw size={17}/></button></div></div>
 {error&&<div className="vx-alert" role="alert">{error} {rows.length?'Показаны последние полученные данные.':''}</div>}
 <div className="vx-stats">{filters.map(({id:k,name,Icon})=><button key={k} className={'vx-stat '+k} aria-pressed={filter===k} onClick={()=>setFilter(filter===k?'all':k)}><div className="vx-stat-icon"><Icon size={20}/></div><div><small>{name}</small><b>{updated?rows.filter(r=>group(r.status)===k).length:'—'}</b></div></button>)}</div>
 <div className="vx-grid"><section className="vx-panel"><div className="vx-panelhead"><h2>Очередь заказов</h2><button className="vx-text" disabled={filter==='all'&&!query} onClick={()=>{setFilter('all');setQuery('');}}>Показать все</button></div>
 <label className="vx-search"><Search size={16}/><input aria-label="Поиск по номеру или адресу" placeholder="Номер или адрес" value={query} onChange={e=>setQuery(e.target.value)}/>{query&&<button aria-label="Очистить поиск" onClick={()=>setQuery('')}><X size={14}/></button>}</label>
 <div className="vx-list">{visible.map(r=><button key={r.id} disabled={busy} className={'vx-record '+(r.id===id?'selected':'')} aria-pressed={r.id===id} onClick={()=>setSel(r.id)}><div className="vx-record-line"><strong>{r.public_number}</strong><span className={'vx-badge '+group(r.status)}>{labels[r.status]}</span></div><div className="vx-address">{r.pickup_address}</div><div className="vx-record-foot"><span>{r.destination_address}</span><time>{fmt(r.created_at)}</time></div></button>)}
 {!visible.length&&<div className="vx-empty">{!updated&&!error?'Получаем заказы…':query||filter!=='all'?'По этим условиям заказов нет.':'Очередь пуста.'}</div>}</div></section>
 <section className="vx-panel" aria-label="Детали заказа"><div className="vx-panelhead"><div className="vx-headicon"><Layers3 size={17}/><h2>Карточка заказа</h2></div></div>
 {!o?<div className="vx-empty">{cardError||(!id?'Выберите заказ из очереди.':'Загрузка карточки…')}</div>:<div className="vx-card"><div className="vx-number"><h3>{o.public_number}</h3><span className={'vx-badge '+group(o.status)}>{labels[o.status]}</span></div>
 <div className="vx-route"><div><i/><span><small>Подача</small><b>{o.pickup_address}</b></span></div><div><i/><span><small>Назначение</small><b>{o.destination_address}</b></span></div></div>
 <div className="vx-facts"><div><small>Создан, МСК</small><b>{fmt(o.created_at,true)}</b></div><div><small>Стоимость</small><b>{o.price_kopecks!=null||o.price_rub!=null?(o.price_kopecks!=null?o.price_kopecks/100:o.price_rub!).toLocaleString('ru-RU')+' ₽':'—'}</b></div></div>
 {o.driver_user_id&&<div className="vx-facts"><div><small>Назначенный водитель</small><b style={{overflowWrap:"anywhere"}}>{o.driver_label||o.driver_user_id}</b></div></div>}
 <div className="vx-reason"><Activity size={17}/><span>{reason(o)}</span></div>
 {canAssign&&['new','accepted'].includes(o.status)&&!o.driver_user_id&&<div className="vx-actions"><button className="vx-primary" disabled={busy||!!error||!!cardError||!!pending(o.timeline)} onClick={()=>void run('offer')}><Send size={15}/>{o.status==='new'?'Запустить подбор':'Предложить водителю'}</button>{o.status==='accepted'&&<button disabled={busy||!!error||!!cardError} onClick={()=>void run('list')}><CarFront size={16}/>Назначить вручную</button>}</div>}
 {choices!==null&&<div className="vx-picker"><div><strong>Доступные машины</strong><button aria-label="Закрыть список машин" onClick={()=>setChoices(null)}><X size={15}/></button></div>{choices.length?<><select aria-label="Выберите водителя и автомобиль" value={vehicle} onChange={e=>setVehicle(e.target.value)}><option value="">Выберите машину</option>{choices.map(d=><option key={d.vehicle.id} value={d.vehicle.id}>{d.username} · {d.vehicle.make} {d.vehicle.model} · {d.vehicle.license_plate}</option>)}</select><button className="vx-primary" disabled={!vehicle||busy||!!error} onClick={()=>void run('assign')}>Подтвердить назначение</button></>:<p>Сервер не вернул доступных машин.</p>}</div>}
 {info&&<p role="status" className="vx-message">{info}</p>}
 <div className="vx-history"><h4><Clock3 size={15}/>История подбора</h4>{events.length?<ol>{events.slice(0,8).map(e=><li key={e.event_id}><time>{fmt(e.occurred_at)}</time><div><b>{e.title}</b>{(e.description||e.actor)&&<small>{e.description||e.actor}</small>}</div></li>)}</ol>:<p>Событий пока нет.</p>}</div></div>}</section></div></div></div>;
}

