const phases: Record<string, string> = {
  queued: "В очереди автопоиска",
  searching: "Подбираем свободную машину",
  awaiting_driver: "Ожидаем ответа водителя",
};

const locations: Record<string, string> = {
  fresh: "Позиция актуальна",
  no_driver: "Заказ ожидает данных о назначенном водителе",
  profile_mismatch: "Профиль водителя недоступен для этого заказа",
  no_fix: "Координаты ещё не получены",
  stale: "Последняя позиция устарела",
  before_update: "Ждём позицию после смены состояния заказа",
  invalid: "Получены некорректные координаты",
  future: "Время GPS-позиции опережает время сервера",
};

export type OrderDiagnosticsData = {
  search?: {phase: string; late: boolean; since?: string; offer_expires_at?: string | null};
  location?: {state: string; last_fix_at?: string | null};
};

function localTime(value?: string | null) {
  if (!value) return null;
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime()) ? null : parsed.toLocaleString("ru-RU", {
    day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit",
  });
}

export default function OrderDiagnostics({data}: {data?: OrderDiagnosticsData}) {
  const search = data?.search;
  const location = data?.location;
  if (!search && !location) return null;
  const attention = search?.late || (location && location.state !== "fresh");
  const caption = search
    ? phases[search.phase] || "Этап поиска уточняется"
    : locations[location!.state] || "Положение машины уточняется";
  const since = localTime(search?.since);
  const expires = localTime(search?.offer_expires_at);
  const lastFix = localTime(location?.last_fix_at);
  return <section aria-label={search ? "Состояние автопоиска" : "Состояние GPS"}
    style={{padding:14, borderRadius:14, background:"#151d21", color:"#edf5f4",
      border:"1px solid #35494b", margin:"10px 0"}}>
    <strong style={{color:attention ? "#f4c38e" : "#91f4e4"}}>{caption}</strong>
    {search?.late && <div>Поиск задержался</div>}
    {since && <div>Заказ создан · {since}</div>}
    {expires && <div>Предложение действует до {expires}</div>}
    {lastFix && <div>Последняя позиция · {lastFix}</div>}
  </section>;
}
