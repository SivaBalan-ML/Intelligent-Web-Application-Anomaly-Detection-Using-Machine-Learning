import { NavLink, Outlet } from "react-router-dom";
import { api } from "../api/client";
import { useAsync } from "../hooks/useAsync";
import "./Layout.css";

const NAV = [
  { to: "/", label: "Overview", n: "01", end: true },
  { to: "/sessions", label: "Sessions", n: "02" },
  { to: "/anomalies", label: "Anomalies", n: "03" },
  { to: "/users", label: "Users", n: "04" },
];

export function Layout() {
  const health = useAsync(() => api.health(), []);
  const summary = useAsync(() => api.summary(), []);

  const connected = health.data?.status === "ok" && health.data.database === "connected";

  return (
    <div className="shell">
      <nav className="rail">
        <div className="rail__brand">
          <svg width="22" height="22" viewBox="0 0 32 32" aria-hidden="true">
            <line x1="4" y1="24" x2="14" y2="24" stroke="var(--ink)" strokeWidth="2.5" />
            <line x1="14" y1="24" x2="20" y2="10" stroke="var(--ink)" strokeWidth="2.5" />
            <line x1="20" y1="10" x2="28" y2="10" stroke="var(--band-high)" strokeWidth="2.5" />
            <circle cx="20" cy="10" r="2.5" fill="var(--band-high)" />
          </svg>
          <div>
            <div className="rail__wordmark">DEVIANCE</div>
            <div className="rail__tagline">baseline deviation monitor</div>
          </div>
        </div>

        <ul className="rail__nav">
          {NAV.map((item) => (
            <li key={item.to}>
              <NavLink
                to={item.to}
                end={item.end}
                className={({ isActive }) => (isActive ? "rail__link rail__link--active" : "rail__link")}
              >
                <span className="rail__index">{item.n}</span>
                <span>{item.label}</span>
              </NavLink>
            </li>
          ))}
        </ul>

        <div className="rail__footer">
          <div className="rail__status">
            <span className={`status-dot ${connected ? "status-dot--ok" : "status-dot--down"}`} />
            <span className="type-label">{connected ? "API connected" : "API unreachable"}</span>
          </div>
          {summary.data?.model_version && (
            <div className="rail__model type-mono">{summary.data.model_version}</div>
          )}
        </div>
      </nav>

      <main className="content">
        <Outlet />
      </main>
    </div>
  );
}
