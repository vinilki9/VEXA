import {useEffect, useState} from 'react';
import {parseIntegrationInventory, type IntegrationItem} from './integrationInventory';

const stages = {
  local_candidate: 'Локальная разработка',
  deferred: 'Отложено до приёмки',
  unverified: 'Требует проверки',
};
export default function Integrations({token, onBack}: {token: string; onBack: () => void}) {
  const [items, setItems] = useState<IntegrationItem[]>([]);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    setLoading(true); setError(''); setItems([]);
    async function read() {
      try {
        const response = await fetch('/api/v1/platform-admin/integrations', {
          method: 'GET', cache: 'no-store', signal: controller.signal,
          headers: {Authorization: `Bearer ${token}`},
        });
        if (response.status === 401 || response.status === 403) {
          if (!controller.signal.aborted) setError('Доступ запрещён или сессия завершена. Войдите снова.');
          return;
        }
        if (!response.ok) throw new Error('Inventory unavailable');
        const rows = parseIntegrationInventory(await response.json());
        if (!controller.signal.aborted) setItems(rows);
      } catch {
        if (!controller.signal.aborted) setError('Не удалось получить каталог интеграций.');
      } finally {
        if (!controller.signal.aborted) setLoading(false);
      }
    }
    void read();
    return () => controller.abort();
  }, [token, revision]);
  return <main className="admin-screen">
    <header className="admin-header"><button onClick={onBack}>Назад</button><strong>VEXA · Интеграции</strong></header>
    <section className="admin-content" aria-busy={loading}>
      <h2>Каталог внешних интеграций</h2>
      <p>Только чтение. Отображается этап разработки, а не фактическая доступность сервисов. Подключение и изменение настроек пока заблокированы.</p>
      <button type="button" disabled={loading} onClick={() => setRevision(x => x + 1)}>Обновить каталог</button>
      {loading && <p role="status">Загрузка каталога…</p>}
      {error && <p role="alert">{error}</p>}
      {!loading && !error && <div className="module-grid">
        {items.map(item => <article key={item.id} className="module-card">
          <h3>{item.title}</h3><p>{stages[item.preparation]}</p>
          <p>Доступность: не проверена</p>
          <span className="module-status">{item.activation_deferred ? 'Активация отложена' : 'Настройки недоступны'}</span>
        </article>)}
      </div>}
    </section>
  </main>;
}
