import { useListRefresh } from "./useListRefresh";
import {useEffect, useState, type FormEvent} from "react";
import "./orders.css";
import OperationsCard from "./OperationsCard";
import OrderDiagnostics, {type OrderDiagnosticsData} from "./OrderDiagnostics";

type OrderRow = {id: string; number: string; city: string; city_code: string; branch: string | null;
  status: string; price_kopecks: number | null; created_at: string};
type Summary = {total: number; searching: number; active: number; completed: number; waiting_support: number};
type References = {cities: {code: string; name: string; active: boolean}[];
  branches: {id: string; city_id: string; name: string; active: boolean}[];
  city_ids: Record<string,string>; truncated: boolean};
type Feedback = {stars: number | null; message: string | null; reply: string | null; reply_seen: boolean;
  history: {message: string; reply: string}[]};
type Detail = {diagnostics?: OrderDiagnosticsData; id: string; public_number: string; status: string; city_name: string; branch_name: string | null;
  pickup_address: string; destination_address: string; customer_name: string; comment: string | null;
  payment_method: string; price_kopecks: number | null; price_rub: number | null;
  child_seat: boolean; animal_transport: boolean; cargo_vehicle: string | null;
  cargo_loaders: number; cargo_description: string | null;
  vehicle: {make: string; model: string; color: string; license_plate: string} | null;
  timeline: {event_id: string; occurred_at: string; title: string; description: string | null}[];
  feedback: Feedback; driver_name: string | null; tariff_name: string | null;
  fare_components: {label: string; amount_kopecks: number}[]};
const statuses: Record<string, string> = {new: "Новый", accepted: "Поиск водителя",
  assigned: "Назначен", arrived: "На месте", in_progress: "В пути", completed: "Завершён",
  cancelled: "Отменён", no_driver_found: "Машина не найдена"};
const panel = {background: "#202A2F", borderRadius: 18, padding: 18, marginBottom: 14, overflowWrap: "anywhere" as const};
const money = (amount: number | null) => amount == null ? "—" : (amount / 100).toLocaleString("ru-RU", {maximumFractionDigits: 2}) + " ₽";
const date = (value: string) => {
  const utc = /(?:Z|[+-]\d{2}:\d{2})$/i.test(value) ? value : value + "Z";
  const parsed = new Date(utc);
  return Number.isNaN(parsed.getTime()) ? "—" : parsed.toLocaleString("ru-RU");
};
class MonitoringError extends Error {
  constructor(public code: number, message: string) {super(message);}
}
async function request<T>(path: string, token: string, signal: AbortSignal): Promise<T> {
  const response = await fetch("/api/v1/platform-admin/orders" + path, {
    headers: {Authorization: "Bearer " + token}, signal, cache: "no-store"});
  const data = await response.json().catch(() => null);
  if (!response.ok) throw new MonitoringError(response.status,
    typeof data?.detail === "string" ? data.detail : "Не удалось загрузить заказы");
  return data as T;
}

export default function Orders({token, onBack, initialOrder = null}: {token: string; onBack: () => void; initialOrder?: string | null}) {
  const [city, setCity] = useState("");
  const [number, setNumber] = useState("");
  const [status, setStatus] = useState("");
  const [branch, setBranch] = useState("");
  const [references, setReferences] = useState<References | null>(null);
  const [summary, setSummary] = useState<Summary | null>(null);
  const [withSupport, setWithSupport] = useState(false);
  const [filter, setFilter] = useState({city_code: "", number: "", status: "", support_only: "false", branch_id: ""});
  const [offset, setOffset] = useState(0);
  const [revision, setRevision] = useState(0);
  const [rows, setRows] = useState<OrderRow[]>([]);
  const [more, setMore] = useState(false);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [selected, setSelected] = useState<string | null>(initialOrder);
  const [detail, setDetail] = useState<Detail | null>(null);
  const [detailError, setDetailError] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    let closed = false;
    request<References>("/references", token, controller.signal)
      .then(data => {if (!closed) setReferences(data);})
      .catch(() => {if (!closed) setReferences(null);});
    return () => {closed = true; controller.abort();};
  }, [token, revision]);

  useEffect(() => {
    const controller = new AbortController();
    let closed = false;
    let timer: ReturnType<typeof setTimeout>;
    setLoading(true); setRows([]); setSummary(null); setMore(false); setError("");
    async function load() {
      if (!document.hidden) {
        try {
          const query = new URLSearchParams(Object.entries(filter).filter(([, value]) => value !== ""));
          const summaryQuery = query.toString();
          query.set("offset", String(offset));
          const [data, totals] = await Promise.all([
            request<{items: OrderRow[]; has_more: boolean}>("?" + query, token, controller.signal),
            request<Summary>("/summary?" + summaryQuery, token, controller.signal)]);
          if (!closed) {setRows(data.items); setSummary(totals); setMore(data.has_more); setError("");}
        } catch (e) {
          if (closed) return;
          setError(e instanceof Error ? e.message : "Ошибка соединения");
          if (e instanceof MonitoringError && [401,403].includes(e.code)) {
            setRows([]); setSummary(null); setMore(false); setLoading(false); return;
          }
        }
        if (!closed) setLoading(false);
      }
      if (!closed) timer = setTimeout(load, 15000);
    }
    void load();
    return () => {closed = true; controller.abort(); clearTimeout(timer);};
  }, [token, filter, offset, revision]);

  useEffect(() => {
    setDetail(null); setDetailError("");
    if (!selected) return;
    const controller = new AbortController();
    let closed = false;
    let timer: ReturnType<typeof setTimeout>;
    async function load() {
      if (!document.hidden) {
        try {
          const data = await request<Detail>("/" + encodeURIComponent(selected!), token, controller.signal);
          if (!closed) {setDetail(data); setDetailError("");}
        } catch (e) {
          if (closed) return;
          setDetailError(e instanceof Error ? e.message : "Ошибка загрузки");
          if (e instanceof MonitoringError && [401,403,404].includes(e.code)) {setDetail(null); return;}
        }
      }
      if (!closed) timer = setTimeout(load, 15000);
    }
    void load();
    return () => {closed = true; controller.abort(); clearTimeout(timer);};
  }, [selected, token, revision]);

  function search(event: FormEvent) {
    event.preventDefault();
    setOffset(0); setFilter({city_code: city.trim().toLowerCase(), number: number.trim(), status, support_only: String(withSupport), branch_id: branch});
  }
  const listRefresh = useListRefresh(() => setRevision(v => v + 1), loading || Boolean(selected));
  return <main {...listRefresh} className="admin-screen vexa-orders" style={{padding: 20, color: "#EDF5F4", background: "#151D21", minHeight: "100vh"}}>
    <header className="admin-header"><h1>Заказы платформы</h1><button onClick={onBack}>Назад</button></header>
    <p className="orders-caption">Автоматическое распределение · обзор поездок и обращений</p>
    <OperationsCard token={token} onOpenOrder={setSelected} revision={revision}
      endpoint={"/api/v1/platform-admin/orders/operations?" + new URLSearchParams(
        Object.entries({city_code: filter.city_code, branch_id: filter.branch_id}).filter(([, value]) => value !== ""))} />
    <section className="orders-summary" aria-label="Сводка выбранных заказов">
      {([["Всего",summary?.total],["В поиске",summary?.searching],["Активные",summary?.active],
        ["Завершены",summary?.completed],["Ждут поддержки",summary?.waiting_support]] as [string,number | undefined][]).map(([label,value]) =>
        <article key={label}><span>{label}</span><strong>{value == null ? "—" : value.toLocaleString("ru-RU")}</strong></article>)}
    </section>
    <form className="orders-filters" onSubmit={search} style={panel}>
      <label>Город (код)<input list="vexa-order-cities" value={city} maxLength={80}
        onChange={e => {setCity(e.target.value); setBranch("");}} placeholder="Все города" />
        <datalist id="vexa-order-cities">{references?.cities.map(c => <option key={c.code} value={c.code}>{c.name}{c.active ? "" : " · неактивен"}</option>)}</datalist></label>
      <label>Филиал<select value={branch} onChange={e => setBranch(e.target.value)}>
        <option value="">Все филиалы</option>{references?.branches.filter(b => !city.trim() ||
          references?.city_ids[b.city_id] === city.trim().toLowerCase()).map(b =>
            <option key={b.id} value={b.id}>{b.name} · {references?.city_ids[b.city_id] || "Другой город"}{b.active ? "" : " · неактивен"}</option>)}
      </select></label>
      <label>Номер заказа<input value={number} maxLength={80} onChange={e => setNumber(e.target.value)} /></label>
      <label>Статус<select value={status} onChange={e => setStatus(e.target.value)}>
        <option value="">Все статусы</option>{Object.entries(statuses).map(([key,label]) => <option key={key} value={key}>{label}</option>)}
      </select></label>
      <label><input type="checkbox" checked={withSupport} onChange={event => setWithSupport(event.target.checked)} />Только с обращениями</label>
      <button type="submit">Найти</button><button type="button" onClick={() => setRevision(v => v + 1)}>Обновить</button>
    </form>
    {references?.truncated && <p>Показана первая тысяча записей справочника. Для города можно ввести код вручную.</p>}
    {error && <p role="alert">{error}</p>}
    {loading && <p>Загружаем заказы…</p>}
    {!loading && !error && !rows.length && <p>Заказы не найдены</p>}
    {rows.map(row => <article className="orders-row" style={panel} key={row.id}>
      <button onClick={() => setSelected(row.id)}>№ {row.number}</button>
      <p><span className={"orders-badge state-" + row.status}>{statuses[row.status] || row.status}</span> <strong>{money(row.price_kopecks)}</strong></p>
      <p>{row.city} · {row.branch || "Филиал не указан"} · {date(row.created_at)}</p>
    </article>)}
    <nav className="orders-pagination"><button disabled={!offset || loading} onClick={() => setOffset(v => Math.max(0, v - 50))}>Назад</button>
      <span> Стр. {offset / 50 + 1} </span><button disabled={!more || loading} onClick={() => setOffset(v => v + 50)}>Далее</button></nav>
    {selected && <section className="orders-detail" role="dialog" aria-modal="true" aria-label="Карточка заказа"
      onKeyDown={event => {
        if (event.key === "Escape") setSelected(null);
        if (event.key === "Tab") {
          const elements = event.currentTarget.querySelectorAll<HTMLElement>("button, summary");
          const first = elements[0], last = elements[elements.length - 1];
          if (event.shiftKey && document.activeElement === first) {event.preventDefault(); last?.focus();}
          else if (!event.shiftKey && document.activeElement === last) {event.preventDefault(); first?.focus();}
        }
      }}
      style={{position:"fixed", inset:0, background:"#151D21", overflowY:"auto", padding:20, zIndex:100}}>
      <button autoFocus onClick={() => setSelected(null)}>Закрыть заказ</button>
      {detailError && <p role="alert">{detailError}</p>}
      {!detail && !detailError && <p>Загружаем карточку…</p>}
      {detail && <>
        <h2>№ {detail.public_number}</h2><p>{statuses[detail.status] || detail.status}</p>
        <OrderDiagnostics data={detail.diagnostics} />
        <article style={panel}>
          <p>{detail.city_name} · {detail.branch_name || "Филиал не указан"}</p>
          <p>Пассажир · {detail.customer_name}</p>
          <p>Откуда · {detail.pickup_address}</p><p>Куда · {detail.destination_address}</p>
          {detail.comment && <p>Комментарий · {detail.comment}</p>}
          {detail.tariff_name && <p>Тариф · {detail.tariff_name}</p>}
          <strong>{money(detail.price_kopecks ?? (detail.price_rub == null ? null : detail.price_rub * 100))}</strong>
          {detail.fare_components.length > 0 && <details><summary>Расчёт стоимости</summary>
            {detail.fare_components.map((part,index) => <p key={index}>{part.label} · {money(part.amount_kopecks)}</p>)}</details>}
          {detail.driver_name && <p>Водитель · {detail.driver_name}</p>}
          <p>Оплата · {({cash:"Наличные",driver_transfer:"Перевод водителю",card:"Карта",sbp:"СБП"} as Record<string,string>)[detail.payment_method] || detail.payment_method}</p>
          {detail.child_seat && <p>Детское кресло</p>}{detail.animal_transport && <p>Перевозка животного</p>}
          {detail.cargo_vehicle && <p>Грузовой автомобиль · {detail.cargo_vehicle} · Грузчики · {detail.cargo_loaders}</p>}
          {detail.cargo_description && <p>{detail.cargo_description}</p>}
          {detail.vehicle && <p>{[detail.vehicle.make,detail.vehicle.model,detail.vehicle.color,detail.vehicle.license_plate].filter(Boolean).join(" · ")}</p>}
        </article>
        <article style={panel}><h3>Поддержка и оценка</h3>
          {detail.feedback.stars != null && <p>Оценка · {detail.feedback.stars} / 5</p>}
          {detail.feedback.history.map((pair,index) => <div key={index}><p>Пассажир · {pair.message}</p><p>Поддержка · {pair.reply}</p></div>)}
          {detail.feedback.message ? <p>Пассажир · {detail.feedback.message}</p> : <p>Обращений нет</p>}
          {detail.feedback.reply && <><p>Поддержка · {detail.feedback.reply}</p>
            <p>{detail.feedback.reply_seen ? "Ответ открыт пассажиром" : "Ответ ожидает просмотра"}</p></>}
        </article>
        <article style={panel}><h3>Хронология заказа</h3>
          {detail.timeline.map(event => <div key={event.event_id}><p>{date(event.occurred_at)} · {event.title}</p>
            {event.description && <p>{event.description}</p>}</div>)}
        </article>
      </>}
    </section>}
  </main>;
}
