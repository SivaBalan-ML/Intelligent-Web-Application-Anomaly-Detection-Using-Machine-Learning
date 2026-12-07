import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import "./design/global.css";
import App from "./App";
// Last on purpose: restyles surfaces defined by the component stylesheets.
import "./design/glass.css";
import "./design/simple.css";
import "./design/live.css";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <BrowserRouter>
      <App />
    </BrowserRouter>
  </StrictMode>,
);
