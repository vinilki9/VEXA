export type Stage = 'new'|'accepted'|'assigned'|'arrived'|'in_progress'|'no_driver_found'|'completed'|'cancelled';
export type Order = {id:string;public_number:string;status:Stage;pickup_address:string;destination_address:string;created_at:string;driver_user_id?:string|null;driver_label?:string;price_kopecks?:number|null;price_rub?:number|null;route_distance_meters?:number|null;timeline?:EventItem[];diagnostics?:{search?:{phase:string;late:boolean;offer_expires_at?:string|null};location?:{state:string};stage?:{late:boolean;threshold_seconds?:number|null}}};
export type EventItem={event_id:string;event_type:string;occurred_at:string;title:string;description?:string|null;actor?:string|null};
export type Candidate={driver_user_id:string;username:string;vehicle:{id:string;make:string;model:string;license_plate:string}};
export type Reply={message?:string;offered?:boolean;expires_at?:string};
export interface DispatchAPI{
 list():Promise<Order[]>;detail(id:string):Promise<Order>;candidates(id:string):Promise<Candidate[]>;
 offer(id:string,stage:Stage):Promise<Reply>;assign(id:string,driver:Candidate):Promise<Reply>;
}
export class DispatchFault extends Error{constructor(public status:number,message:string){super(message);}}
export const labels:Record<Stage,string>={new:'Новый',accepted:'В поиске',assigned:'Назначен',arrived:'На подаче',in_progress:'В поездке',no_driver_found:'Без машины',completed:'Завершён',cancelled:'Отменён'};
export function group(s:Stage){return s==='new'||s==='accepted'?'search':s==='no_driver_found'?'attention':['assigned','arrived','in_progress'].includes(s)?'assigned':'closed';}
export function pending(events:EventItem[]=[]){
 const finished=new Set(events.filter(e=>e.event_id.endsWith(':response')).map(e=>e.event_id.slice(0,-9)));
 return [...events].reverse().find(e=>e.event_type==='driver_offer_sent'&&!finished.has(e.event_id.replace(/:sent$/,'')));
}
export function backendAPI(base:string,city:string,token:string):DispatchAPI{
 const root=base.replace(/\/$/,'')+'/api/v1/dispatch/orders',cityQuery='?city_code='+encodeURIComponent(city);
 async function request(path:string,method='GET',body?:unknown){
  const headers:Record<string,string>={Authorization:'Bearer '+token};if(body)headers['Content-Type']='application/json';
  const r=await fetch(root+path,{method,headers,cache:'no-store',body:body?JSON.stringify(body):undefined});
  let v;try{v=await r.json();}catch{throw new DispatchFault(r.status,'Backend вернул неожиданный ответ.');}
  if(!r.ok){const d=v.detail;const msg=typeof d==='string'?d:Array.isArray(d?.reasons)?'Назначение недоступно: '+d.reasons.join(', '):'Операция недоступна ('+r.status+').';throw new DispatchFault(r.status,msg);}
  return v;
 }
 const path=(id:string)=>'/'+encodeURIComponent(id);
 return {list:()=>request(cityQuery),detail:async id=>{
  const order:Order=await request(path(id)+cityQuery);
  if(order.driver_user_id){
   try {
    const data=await request('/../drivers/locations'+cityQuery);
    order.driver_label=data.drivers?.find((d:{user_id:string})=>d.user_id===order.driver_user_id)?.username;
   } catch { /* The order still identifies the driver when locations are unavailable. */ }
  }
  return order;
 },candidates:async id=>(await request(path(id)+'/available-drivers')).drivers,
 offer:(id,stage)=>request(path(id)+(stage==='new'?'/accept':'/auto-assign'),'POST'),
 assign:(id,d)=>request(path(id)+'/assign','POST',{driver_user_id:d.driver_user_id,vehicle_id:d.vehicle.id})};
}
