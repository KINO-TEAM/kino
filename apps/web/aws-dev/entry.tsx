import "@seed-design/css/all.css";
import "pretendard/dist/web/variable/pretendardvariable-dynamic-subset.css";
import { createRoot } from "react-dom/client";
import { SettingsProvider } from "../src/shared/settings";
import "../src/shared/styles/tokens.css";
import "../src/shared/styles/app.css";
import "../src/pos/workspace.css";
import "../src/pos/desktop.css";
import "./style.css";
import { Login } from "./Login";
createRoot(document.getElementById("root")!).render(
  <SettingsProvider>
    <Login />
  </SettingsProvider>,
);
