import { NavLink, useNavigate } from "react-router";
import { logout } from "../lib/auth";
import { BrandMark } from "./BrandMark";
import { Icon, type IconName } from "./Icon";
import "./Sidebar.css";

const NAV_ITEMS: { to: string; label: string; icon: IconName; end: boolean }[] = [
  { to: "/", label: "Dashboard", icon: "dashboard", end: true },
  { to: "/monitoring", label: "Monitoring", icon: "monitoring", end: false },
  { to: "/analytics", label: "Analytics", icon: "analytics", end: false },
  { to: "/settings", label: "Pengaturan", icon: "settings", end: false },
];

export function Sidebar() {
  const navigate = useNavigate();

  async function handleLogout() {
    await logout();
    navigate("/login", { replace: true });
  }

  return (
    <aside className="sidebar">
      <div className="sidebar__brand">
        <span className="sidebar__logo">
          <BrandMark size={19} />
        </span>
        <span className="sidebar__brand-text">
          <span className="sidebar__name">DevPulse</span>
          <span className="sidebar__tagline">Personal monitoring</span>
        </span>
      </div>

      <nav aria-label="Navigasi utama" className="sidebar__nav">
        <span className="sidebar__label">Menu</span>
        {NAV_ITEMS.map((item) => (
          <NavLink
            key={item.to}
            to={item.to}
            end={item.end}
            aria-label={item.label}
            title={item.label}
            className={({ isActive }) =>
              isActive ? "sidebar__link is-active" : "sidebar__link"
            }
          >
            <Icon name={item.icon} size={17} />
            <span>{item.label}</span>
          </NavLink>
        ))}
      </nav>

      <div className="sidebar__footer">
        <button
          type="button"
          className="sidebar__logout"
          onClick={handleLogout}
          aria-label="Keluar"
          title="Keluar"
        >
          <Icon name="logout" size={17} />
          <span>Keluar</span>
        </button>
      </div>
    </aside>
  );
}
