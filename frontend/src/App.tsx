import { Route, Routes } from "react-router-dom";
import { Layout } from "./components/Layout";
import { Live } from "./pages/Live";
import { TryIt } from "./pages/TryIt";
import { ShopWatch } from "./pages/ShopWatch";
import { OpenShop } from "./shop/OpenShop";
import { Sessions } from "./pages/Sessions";
import { Anomalies } from "./pages/Anomalies";
import { VisitDetail } from "./pages/VisitDetail";
import { Users } from "./pages/Users";
import { UserDetail } from "./pages/UserDetail";
import { Data } from "./pages/Data";
import { Detection } from "./pages/Detection";
import { Evaluation } from "./pages/Evaluation";

export default function App() {
  return (
    <Routes>
      {/* the shop is its own website: no dashboard around it */}
      <Route path="/shop" element={<OpenShop />} />
      <Route element={<Layout />}>
        <Route path="/shop-watch" element={<ShopWatch />} />
        <Route path="/" element={<Live />} />
        <Route path="try" element={<TryIt />} />
        <Route path="/data" element={<Data />} />
        <Route path="/detection" element={<Detection />} />
        <Route path="/evaluation" element={<Evaluation />} />
        <Route path="/sessions" element={<Sessions />} />
        <Route path="/sessions/:sessionId" element={<VisitDetail />} />
        <Route path="/anomalies" element={<Anomalies />} />
        <Route path="/anomalies/:sessionId" element={<VisitDetail />} />
        <Route path="/users" element={<Users />} />
        <Route path="/users/:userId" element={<UserDetail />} />
        <Route
          path="*"
          element={
            <div className="state-block">That page does not exist. Press “Live” to start again.</div>
          }
        />
      </Route>
    </Routes>
  );
}
