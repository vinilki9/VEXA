import LegalDocumentsPanel from './components/LegalDocumentsPanel';

import { useEffect, useState } from "react";
import Organizations from "./Organizations";
import Cities from "./Cities";
import Orders from "./Orders";
import OperationsCard from "./OperationsCard";
import Finance from "./Finance";
import Vehicles from "./Vehicles";
import Permissions from "./Permissions";
import Pricing from "./Pricing";
import Integrations from "./Integrations";

type AdminUser = {
  username: string;
};

const API_BASE = "/api/v1/platform-admin";

type Section = "organizations" | "cities" | "orders" | "finance" | "vehicles" | "permissions" | "pricing" | "integrations" | null;

function App() {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [token, setToken] = useState(
    () => sessionStorage.getItem("vexa_platform_admin_token") || "",
  );
  const [admin, setAdmin] = useState<AdminUser | null>(null);
  const [activeSection, setActiveSection] = useState<Section>(null);
  const [initialOrder, setInitialOrder] = useState<string | null>(null);
  const [sessionFailed, setSessionFailed] = useState(false);
  const [sessionRetry, setSessionRetry] = useState(0);

  useEffect(() => {
    if (!token) {
      setAdmin(null);
      setSessionFailed(false);
      return;
    }

    let cancelled = false;
    setSessionFailed(false);

    async function verifySession() {
      try {
        const response = await fetch(`${API_BASE}/auth/me`, {
          headers: {
            Authorization: `Bearer ${token}`,
          },
        });

        if (response.status === 401 || response.status === 403) {
          throw new Error("Сессия недействительна");
        }
        if (!response.ok) {
          throw new Error("Сервер временно недоступен");
        }

        const profile: AdminUser = await response.json();
        if (!profile.username) {
          throw new Error("Сервер не вернул профиль администратора");
        }

        if (!cancelled) {
          setAdmin({ username: profile.username });
          setSessionFailed(false);
          setError("");
        }
      } catch (err) {
        if (cancelled) return;
        if (err instanceof Error && err.message === "Сессия недействительна") {
          sessionStorage.removeItem("vexa_platform_admin_token");
          setToken("");
          setAdmin(null);
          setActiveSection(null);
          setInitialOrder(null);
          setError("Сессия завершена. Войдите снова.");
        } else {
          // Network outage is NOT an authorization failure.
          // Preserve encrypted transport session token and offer manual retry.
          setSessionFailed(true);
          setError("Не удалось связаться с сервером. Проверьте соединение.");
        }
      }
    }

    void verifySession();

    return () => {
      cancelled = true;
    };
  }, [token, sessionRetry]);

  async function handleLogin(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");

    if (!username.trim() || !password) {
      setError("Введите логин и пароль.");
      return;
    }

    setLoading(true);

    try {
      const response = await fetch(`${API_BASE}/auth/login`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          username: username.trim(),
          password,
        }),
      });

      const data = await response.json().catch(() => ({}));

      if (!response.ok) {
        throw new Error(
          data.detail || "Не удалось выполнить вход. Проверьте данные.",
        );
      }

      if (!data.access_token) {
        throw new Error("Сервер не вернул токен авторизации.");
      }

      sessionStorage.setItem("vexa_platform_admin_token", data.access_token);
      setToken(data.access_token);
      setPassword("");
      setActiveSection(null);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Ошибка соединения с сервером.",
      );
    } finally {
      setLoading(false);
    }
  }

  function handleLogout() {
    if (token) void fetch('/api/v1/auth/sessions/logout', {
      method: 'POST', headers: {Authorization: `Bearer ${token}`}, keepalive: true
    }).catch(() => {});
    sessionStorage.removeItem("vexa_platform_admin_token");
    setToken("");
    setAdmin(null);
    setPassword("");
    setError("");
    setInitialOrder(null);
    setActiveSection(null);
  }

  if (token && !admin) {
    return (
      <main className="auth-screen">
        <div className="auth-card loading-card">
          <div className="brand-mark">V</div>
          <h1>VEXA</h1>
          {sessionFailed ? (
            <>
              <p role="alert">{error || 'Сервер временно недоступен'}</p>
              <div className="session-actions">
                <button type="button" className="login-button" onClick={() => setSessionRetry(value => value + 1)}>
                  Повторить проверку
                </button>
                <button type="button" className="logout-button" onClick={handleLogout}>
                  Выйти
                </button>
              </div>
            </>
          ) : (
            <>
              <p>Проверяем доступ к панели управления...</p>
              <div className="loader" />
            </>
          )}
        </div>
      </main>
    );
  }

  if (admin && activeSection === "organizations") {
    return (
      <Organizations
        token={token}
        onBack={() => setActiveSection(null)}
      />
    );
  }

  if (admin && activeSection === "cities") {
    return (
      <Cities
        token={token}
        onBack={() => setActiveSection(null)}
      />
    );
  }

  if (admin && activeSection === "integrations") return <Integrations token={token} onBack={()=>setActiveSection(null)}/>;

  if (admin && activeSection === "permissions") return <Permissions token={token} onBack={()=>setActiveSection(null)}/>;
  if (admin && activeSection === "pricing") return <main className="admin-screen"><header className="admin-header"><button onClick={()=>setActiveSection(null)}>Назад</button><strong>VEXA · Цены</strong></header><section className="admin-content"><Pricing token={token}/></section></main>;

  if (admin && activeSection === "vehicles") {
    return <Vehicles token={token} onBack={() => setActiveSection(null)} />;
  }

  if (admin && activeSection === "finance") {
    return <Finance token={token} onBack={() => setActiveSection(null)} />;
  }

  if (admin && activeSection === "orders") {
    return <Orders token={token} initialOrder={initialOrder} onBack={() => {setInitialOrder(null); setActiveSection(null);}} />;
  }

  if (admin) {
    return (
      <main className="admin-screen">
        <header className="admin-header">
          <div className="brand">
            <div className="brand-mark">V</div>
            <div>
              <strong>VEXA</strong>
              <span>PLATFORM ADMIN</span>
            </div>
          </div>
          <button className="logout-button" onClick={handleLogout}>
            Выйти
          </button>
        </header>

        <nav className="v2-admin-nav" aria-label="Разделы управления">
          <button type="button" onClick={() => window.location.assign("/dispatch/?admin=1")}>Оперативное управление</button>
          {([['map','Карта'],['drivers','Водители'],['passengers','Пассажиры'],['support','Поддержка'],['automation','Автоматизация']] as const).map(([section,label]) => <button type="button" key={section} onClick={() => window.location.assign('/dispatch/?admin=1#' + section)}>{label}</button>)}
          <button type="button" aria-current="page" disabled>Обзор</button>
          {([
            ["orders", "Заказы"], ["vehicles", "Автомобили"],
            ["finance", "Финансы"], ["pricing", "Тарифы"],
            ["organizations", "Организации"], ["cities", "Города и филиалы"],
            ["permissions", "Разрешения"], ["integrations", "Интеграции"],
          ] as const).map(([section, label]) => (
            <button type="button" key={section} onClick={() => setActiveSection(section)}>{label}</button>
          ))}
        </nav>

        <section className="welcome-section">
          <span className="eyebrow">ЦЕНТРАЛЬНОЕ УПРАВЛЕНИЕ</span>
          <h1>Панель главного администратора</h1>
          <p>
            Управление платформой VEXA, организациями и развитием сервиса.
          </p>
        </section>

        <section className="admin-content">
          <div className="section-heading">
            <div>
              <h2>Рабочее пространство</h2>
              <p>Вы вошли как {admin.username}</p>
            </div>
            <span className="status-indicator">Доступ подтверждён</span>
          </div>

          <OperationsCard token={token} endpoint={API_BASE + "/orders/operations"}
            onOpenOrder={id => {setInitialOrder(id); setActiveSection("orders");}} />
          <details style={{marginBottom:16}}><summary>Юридические документы и история подтверждений</summary><LegalDocumentsPanel token={token} role="admin" /></details>
          <div className="module-grid">
            <button type="button" className="module-card module-card-clickable" onClick={()=>setActiveSection("integrations")}><h3>Интеграции</h3><p>Каталог внешних сервисов и этапы подготовки. Только чтение.</p><span className="module-status">Открыть интеграции →</span></button>
            <button type="button" className="module-card module-card-clickable" onClick={()=>setActiveSection("permissions")}><h3>Управление выданными разрешениями</h3><p>Выдача, отзыв, история прав изменения тарифных цен.</p></button>
            <button type="button" className="module-card module-card-clickable" onClick={()=>setActiveSection("pricing")}><h3>Настройка тарифов</h3><p>Стоимость и активация тарифов по городам.</p></button>
            <button type="button" className="module-card module-card-clickable" onClick={() => setActiveSection("vehicles")}><h3>Автомобили и тарифы</h3><p>Справочник, автопарк, подтверждение допуска по городам.</p><span className="module-status">Открыть автомобили →</span></button>
            <button type="button" className="module-card module-card-clickable" onClick={() => setActiveSection("finance")}>
              <h3>Финансы и выплаты</h3><p>Профили, кошельки, комиссии, заявки и сверка журнала.</p><span className="module-status">Открыть финансы →</span>
            </button>
            <button type="button" className="module-card module-card-clickable" onClick={() => setActiveSection("orders")}>
              <h3>Заказы платформы</h3>
              <p>Поиск поездок, автомобили, пожелания, история и поддержка.</p>
              <span className="module-status">Открыть заказы →</span>
            </button>
            <button
              type="button"
              className="module-card module-card-clickable"
              onClick={() => setActiveSection("organizations")}
            >
              <span className="module-icon">⌂</span>
              <h3>Организации</h3>
              <p>Таксопарки и партнёрские организации.</p>
              <span className="module-status">Открыть раздел →</span>
            </button>

            <button
              type="button"
              className="module-card module-card-clickable"
              onClick={() => setActiveSection("cities")}
            >
              <span className="module-icon">◎</span>
              <h3>Города и филиалы</h3>
              <p>
                Создание городов, изменение настроек и управление
                доступностью территорий.
              </p>
              <span className="module-status">Открыть управление городами →</span>
            </button>

          </div>
        </section>

        <footer className="admin-footer">
          VEXA Platform Admin · Централизованное управление платформой
        </footer>
      </main>
    );
  }

  return (
    <main className="auth-screen">
      <div className="auth-layout">
        <section className="auth-intro">
          <div className="brand">
            <div className="brand-mark">V</div>
            <div>
              <strong>VEXA</strong>
              <span>PLATFORM ADMIN</span>
            </div>
          </div>

          <div className="intro-copy">
            <span className="eyebrow">ЕДИНАЯ ПЛАТФОРМА УПРАВЛЕНИЯ</span>
            <h1>
              Управляйте
              <br />
              развитием VEXA.
            </h1>
            <p>
              Центральная административная система для управления городами,
              организациями, партнёрами и всей инфраструктурой сервиса.
            </p>
          </div>

          <div className="intro-bottom">
            <span className="intro-line" />
            <span>VEXA · МОБИЛЬНОСТЬ БЕЗ ГРАНИЦ</span>
          </div>
        </section>

        <section className="auth-panel">
          <form className="auth-card" onSubmit={handleLogin}>
            <div className="mobile-brand">
              <div className="brand-mark">V</div>
              <strong>VEXA</strong>
            </div>

            <span className="eyebrow">ЗАЩИЩЁННЫЙ ДОСТУП</span>
            <h2>Вход в систему</h2>
            <p className="auth-description">
              Авторизуйтесь для доступа к панели главного администратора.
            </p>

            <label htmlFor="username">Логин</label>
            <input
              id="username"
              type="text"
              autoComplete="username"
              placeholder="Введите логин"
              value={username}
              onChange={(event) => setUsername(event.target.value)}
              disabled={loading}
            />

            <label htmlFor="password">Пароль</label>
            <div className="password-field">
              <input
                id="password"
                type={showPassword ? "text" : "password"}
                autoComplete="current-password"
                placeholder="Введите пароль"
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                disabled={loading}
              />
              <button
                type="button"
                className="password-toggle"
                onClick={() => setShowPassword((value) => !value)}
                aria-label={showPassword ? "Скрыть пароль" : "Показать пароль"}
              >
                {showPassword ? "Скрыть" : "Показать"}
              </button>
            </div>

            {error && (
              <div className="error-message" role="alert">
                {error}
              </div>
            )}

            <button className="login-button" type="submit" disabled={loading}>
              {loading ? "Выполняется вход..." : "Войти в панель"}
            </button>

            <div className="security-note">
              <span>●</span>
              Доступ только для уполномоченного администратора
            </div>
          </form>
        </section>
      </div>
    </main>
  );
}

export default App;
