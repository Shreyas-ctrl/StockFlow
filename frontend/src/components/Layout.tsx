import { NavLink, Outlet, useNavigate } from "react-router-dom";
import { useAuth } from "../auth/context";

const NAV_ITEMS = [
  { to: "/", label: "Dashboard", end: true },
  { to: "/products", label: "Products" },
  { to: "/warehouses", label: "Warehouses" },
  { to: "/inventory", label: "Inventory" },
  { to: "/movements", label: "Movements" },
  { to: "/orders", label: "Orders" },
];

export function Layout() {
  const { user, logout, isAdmin } = useAuth();
  const navigate = useNavigate();

  const handleLogout = () => {
    logout();
    navigate("/login", { replace: true });
  };

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand">
          <span className="brand-mark">SF</span>
          <span className="brand-name">StockFlow</span>
        </div>
        <nav className="nav">
          {NAV_ITEMS.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.end}
              className={({ isActive }) => (isActive ? "nav-link active" : "nav-link")}
            >
              {item.label}
            </NavLink>
          ))}
          {isAdmin ? (
            <NavLink
              to="/users"
              className={({ isActive }) => (isActive ? "nav-link active" : "nav-link")}
            >
              Users
            </NavLink>
          ) : null}
        </nav>
      </aside>
      <div className="main">
        <header className="topbar">
          <div className="topbar-user">
            {user ? (
              <>
                <span className="topbar-name">{user.full_name}</span>
                <span className="topbar-roles">{user.roles.join(", ") || "no roles"}</span>
              </>
            ) : null}
          </div>
          <button type="button" className="btn btn-secondary" onClick={handleLogout}>
            Sign out
          </button>
        </header>
        <main className="content">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
