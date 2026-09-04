import { Route, Routes } from "react-router-dom";
import { Layout } from "./components/Layout";
import { Overview } from "./pages/Overview";
import { Sessions } from "./pages/Sessions";
import { SessionDetail } from "./pages/SessionDetail";
import { Anomalies } from "./pages/Anomalies";
import { AnomalyDetail } from "./pages/AnomalyDetail";
import { Users } from "./pages/Users";
import { UserDetail } from "./pages/UserDetail";

export default function App() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route path="/" element={<Overview />} />
        <Route path="/sessions" element={<Sessions />} />
        <Route path="/sessions/:sessionId" element={<SessionDetail />} />
        <Route path="/anomalies" element={<Anomalies />} />
        <Route path="/anomalies/:sessionId" element={<AnomalyDetail />} />
        <Route path="/users" element={<Users />} />
        <Route path="/users/:userId" element={<UserDetail />} />
        <Route
          path="*"
          element={
            <div className="state-block">Page not found.</div>
          }
        />
      </Route>
    </Routes>
  );
}
