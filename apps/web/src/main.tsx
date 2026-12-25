import "@seed-design/css/all.css";
import "pretendard/dist/web/variable/pretendardvariable-dynamic-subset.css";
import { StrictMode, lazy, Suspense } from "react";
import { createRoot } from "react-dom/client";
import { PracticeApp, createPracticeSession } from "./PracticeApp";
import { SettingsProvider } from "./shared/settings";
import "./shared/styles/tokens.css";
import "./shared/styles/app.css";
import "./pos/workspace.css";
import "./pos/desktop.css";

const params = new URLSearchParams(window.location.search);
const local = params.has("core");
const DemoSession =
  import.meta.env.DEV && import.meta.env.MODE === "development" && params.has("demo")
    ? lazy(() => import("./shared/api/DemoSession").then((mod) => ({ default: mod.DemoSession })))
    : null;
const LocalSession =
  import.meta.env.DEV && import.meta.env.MODE === "development"
    ? lazy(() => import("./shared/api/LocalSession").then((mod) => ({ default: mod.LocalSession })))
    : null;
createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <SettingsProvider>
      {local ? (
        LocalSession && location.hostname === "127.0.0.1" ? (
          <Suspense fallback={<p>로컬 연결 준비 중…</p>}>
            <LocalSession />
          </Suspense>
        ) : (
          <p>로컬 Core는 127.0.0.1 개발 서버에서만 열 수 있어요.</p>
        )
      ) : DemoSession ? (
        location.origin === "http://127.0.0.1:5197" ? (
          <Suspense fallback={<p>데모 연결 준비 중…</p>}>
            <DemoSession />
          </Suspense>
        ) : (
          <p>데모는 http://127.0.0.1:5197/?demo 에서만 열 수 있어요.</p>
        )
      ) : (
        <PracticeApp session={createPracticeSession()} />
      )}
    </SettingsProvider>
  </StrictMode>,
);
