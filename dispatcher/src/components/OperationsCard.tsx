import {useEffect, useState} from "react";

type AttentionOrder = {id: string; number: string; city: string; status: string; since: string};
type Snapshot = {searching: number; late_searches: number; active: number; awaiting_location: number; late_active_stages?: number;
  attention?: {late_searches: AttentionOrder[]; awaiting_location: AttentionOrder[]; late_active_stages?: AttentionOrder[]};
  oldest_search_at: string | null; checked_at: string; automation: {state: string; last_seen_at: string | null;
  last_success_at: string | null; fresh_workers: number}};
const titles: Record<string,string> = {ok: "Автопоиск работает", degraded: "Автопоиск с ошибками",
  stale: "Нет свежей отметки автопоиска", unknown: "Ожидаем отметку автопоиска"};
function stamp(value: string | null | undefined, includeDate = false) {
  if (!value) return "—";
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return "—";
  return includeDate
    ? parsed.toLocaleString("ru-RU", {dateStyle:"short", timeStyle:"short"})
    : parsed.toLocaleTimeString("ru-RU");
}
const orderStatuses: Record<string, string> = {
  new: "В очереди", accepted: "Поиск водителя", assigned: "Водитель назначен",
  arrived: "Водитель на месте", in_progress: "В пути",
};

export default function OperationsCard({endpoint, token, revision = 0, onOpenOrder}:
    {endpoint: string; token: string; revision?: number; onOpenOrder: (id: string) => void}) {
  const [snapshot, setSnapshot] = useState<Snapshot | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    let closed = false, running = false, denied = false;
    let timer: ReturnType<typeof setTimeout>;
    setSnapshot(null); setLoading(true); setError("");
    async function refresh() {
      if (closed || running) return;
      running = true;
      if (!document.hidden) {
        try {
          const response = await fetch(endpoint, {headers: {Authorization: "Bearer " + token},
            cache: "no-store", signal: controller.signal});
          const data = await response.json().catch(() => null);
          if (!response.ok) {
            if ([401,403].includes(response.status)) {denied = true; if (!closed) setSnapshot(null);}
            throw new Error(typeof data?.detail === "string" ? data.detail : "Не удалось обновить состояние системы");
          }
          if (!closed) {setSnapshot(data as Snapshot); setError("");}
        } catch (e) {
          if (!closed) setError(e instanceof Error ? e.message : "Нет соединения");
        } finally {if (!closed) setLoading(false);}
      }
      running = false;
      if (!closed && !denied) timer = setTimeout(refresh, 10000);
    }
    function visible() {
      if (!document.hidden && !denied) {clearTimeout(timer); void refresh();}
    }
    void refresh();
    document.addEventListener("visibilitychange", visible);
    return () => {closed = true; controller.abort(); clearTimeout(timer); document.removeEventListener("visibilitychange",visible);};
  }, [endpoint,token,revision,attempt]);

  const health = snapshot?.automation.state;
  const color = error ? "#f4c38e" : health === "ok" ? "#91f4e4" : health === "degraded" || health === "stale" ? "#f4c38e" : "#aabdbc";
  return <section aria-label="Оперативное состояние системы" style={{padding:18,borderRadius:18,
    background:"#202a2f",color:"#edf5f4",border:"1px solid #35494b",marginBottom:16}}>
    <header style={{display:"flex",gap:12,alignItems:"center",justifyContent:"space-between",flexWrap:"wrap"}}>
      <div><h2 style={{fontSize:18,margin:"0 0 6px"}}>Автопоиск и GPS</h2>
        <span style={{color,fontSize:13}}>{error ? "Состояние не обновлено" : health ? titles[health] || "Состояние уточняется" : loading ? "Проверяем состояние…" : "Нет данных"}</span></div>
      <button disabled={loading} onClick={() => setAttempt(v => v + 1)}>Обновить состояние</button>
    </header>
    <p style={{fontSize:12,color:"#aabdbc"}}>Оперативное состояние выбранного города и филиала</p>
    {error && <p role="alert" style={{color:"#ffafb5"}}>{error}</p>}
    <div style={{display:"grid",gridTemplateColumns:"repeat(auto-fit,minmax(140px,1fr))",gap:10}}>
      {([["Ищут машину",snapshot?.searching],["Поиск задержался",snapshot?.late_searches],
        ["Активные поездки",snapshot?.active],["Ждут свежего GPS",snapshot?.awaiting_location],
        ["Долгий этап поездки",snapshot?.late_active_stages]] as [string,number | undefined][]).map(([label,value]) =>
        <div key={label} style={{padding:12,borderRadius:12,background:"#151d21"}}>
          <span style={{display:"block",fontSize:12,color:"#aabdbc"}}>{label}</span>
          <strong style={{display:"block",fontSize:26,marginTop:6}}>{value == null ? "—" : value}</strong>
        </div>)}
    </div>
    {snapshot?.attention && (
      <div style={{display:"grid",gridTemplateColumns:"repeat(auto-fit,minmax(min(100%,260px),1fr))",gap:12,marginTop:16}}>
        {([
          {title:"Задержавшиеся поиски", rows:snapshot.attention.late_searches,
            total:snapshot.late_searches, timeLabel:"Заказ создан"},
          {title:"Поездки без свежего GPS", rows:snapshot.attention.awaiting_location,
            total:snapshot.awaiting_location, timeLabel:"Заказ обновлён"},
          ...(snapshot.attention.late_active_stages ? [{title:"Долгий этап: проверить, не отменять", rows:snapshot.attention.late_active_stages,
            total:snapshot.late_active_stages ?? 0, timeLabel:"Заказ обновлён"}] : []),
        ]).map(({title, rows, total, timeLabel}) => (
          <details key={title} style={{padding:12,borderRadius:12,background:"#151d21"}}>
            <summary style={{cursor:"pointer",color:"#91f4e4"}}>{title} · {total}</summary>
            {rows.length === 0 && <p>Нет заказов в списке</p>}
            {rows.length > 0 && <ul style={{listStyle:"none",padding:0,margin:"10px 0 0"}}>
              {rows.map(row => <li key={row.id} style={{padding:"8px 0",borderTop:"1px solid #35494b",overflowWrap:"anywhere"}}>
                <button type="button" onClick={() => onOpenOrder(row.id)}>Открыть № {row.number}</button>
                <div style={{color:"#aabdbc",fontSize:12,marginTop:4}}>
                  {row.city} · {orderStatuses[row.status] || row.status}
                </div>
                <div style={{color:"#aabdbc",fontSize:12}}>{timeLabel} · {stamp(row.since, true)}</div>
              </li>)}
            </ul>}
            {total > rows.length && <p style={{color:"#aabdbc",fontSize:12}}>Показано {rows.length} из {total}</p>}
          </details>
        ))}
      </div>
    )}
    <p style={{fontSize:12,color:"#aabdbc",marginBottom:0}}>
      Проверено · {stamp(snapshot?.checked_at)} · Последний цикл автопоиска · {stamp(snapshot?.automation.last_seen_at, true)}
    </p>
  </section>;
}
