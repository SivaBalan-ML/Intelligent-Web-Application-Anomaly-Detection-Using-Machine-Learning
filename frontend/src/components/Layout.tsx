import { Link, NavLink, Outlet, useLocation } from "react-router-dom";
import { api } from "../api/client";
import { useAsync } from "../hooks/useAsync";
import "./Layout.css";

const VISIT_TABS = [
  { to: "/anomalies", label: "Strange visits" },
  { to: "/sessions", label: "All visits" },
];

export function Layout() {
  const health = useAsync(() => api.health(), []);
  const { pathname } = useLocation();
  const inVisits = VISIT_TABS.some((t) => pathname.startsWith(t.to));
  const onList = VISIT_TABS.some((t) => pathname === t.to);
  const connected = health.data?.database === "connected";

  const navClass = ({ isActive }: { isActive: boolean }) =>
    isActive ? "nav__link nav__link--active" : "nav__link";

  return (
    <div className="shell">
      <header className="topbar">
        <Link to="/" className="brand">
          <span className="brand__mark" aria-hidden="true">
            <i />
            <i />
            <i />
          </span>
          <span>
            <span className="brand__name">Deviance</span>
            <span className="brand__sub">Spots strange website visits</span>
          </span>
        </Link>

        <nav className="nav" aria-label="Main">
          <NavLink to="/" end className={navClass}>Live</NavLink>
          <NavLink to="/shop-watch" className={navClass}>Shop</NavLink>
          <NavLink to="/try" className={navClass}>Try to trick it</NavLink>
          <Link to="/anomalies" className={navClass({ isActive: inVisits })}>Visits</Link>
          <NavLink to="/users" className={navClass}>People</NavLink>
          <NavLink to="/data" className={navClass}>Our data</NavLink>
          <NavLink to="/detection" className={navClass}>How it works</NavLink>
          <NavLink to="/evaluation" className={navClass}>Is it right?</NavLink>
        </nav>

        <div className="status" role="status">
          <span className={`status__dot ${connected ? "status__dot--ok" : ""}`} />
          {health.loading ? "Starting…" : connected ? "Ready" : "Not connected"}
        </div>
      </header>

      <main className="content">
        {onList && (
          <nav className="subnav" aria-label="Visits">
            {VISIT_TABS.map((t) => (
              <NavLink
                key={t.to}
                to={t.to}
                className={({ isActive }) => (isActive ? "subnav__link subnav__link--active" : "subnav__link")}
              >
                {t.label}
              </NavLink>
            ))}
          </nav>
        )}
        <Outlet />
      </main>

      <footer className="foot">
        Web Application Anomaly Detection and Behavioral Analysis Using Data Science · Made-up practice data
      </footer>
    </div>
  );
}
