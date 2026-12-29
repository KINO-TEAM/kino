import { ActionButton, TextFieldInput, TextFieldRoot } from "@seed-design/react";
import { useLayoutEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { PizzaSetLinks } from "../src/shared/practice";
import pizzaSets from "../../../fixtures/seed/pizzanews-sets.json";
import { VerifiedPos } from "../src/shared/api/VerifiedPos";
import { isCanonicalUuid } from "../src/shared/uuid";
import { ApiProvider } from "../src/shared/api/context";
import { createWorkspace, checkAccess } from "./transport";

function LockScreen({ children }: { children: ReactNode }) {
  const dialog = useRef<HTMLDialogElement>(null);
  useLayoutEffect(() => {
    const node = dialog.current!;
    // SEED watches Escape on document capture, even behind a native modal.
    function guard(event: KeyboardEvent) {
      if (event.key === "Escape" || /^F\d+$/.test(event.key)) {
        event.preventDefault();
        event.stopImmediatePropagation();
      }
    }
    window.addEventListener("keydown", guard, true);
    node.showModal();
    return () => {
      window.removeEventListener("keydown", guard, true);
      node.close();
    };
  }, []);
  return (
    <dialog
      className="aws-lock"
      aria-label="세션 잠금"
      aria-modal="true"
      ref={dialog}
      onPointerDown={(e) => e.stopPropagation()}
      onFocus={(e) => e.stopPropagation()}
      onCancel={(e) => e.preventDefault()}
      onKeyDown={(e) => e.stopPropagation()}
    >
      {children}
    </dialog>
  );
}

export function Login() {
  const [workspace, setWorkspace] = useState<ReturnType<typeof createWorkspace> | null>(null);
  const [expiresAt, setExpiresAt] = useState(0);
  useLayoutEffect(() => {
    if (!workspace || !expiresAt) return;
    function check() {
      if (Date.now() >= expiresAt) workspace?.lock();
    }
    const timer = window.setTimeout(workspace.lock, Math.max(0, expiresAt - Date.now()));
    window.addEventListener("focus", check);
    document.addEventListener("visibilitychange", check);
    return () => {
      clearTimeout(timer);
      window.removeEventListener("focus", check);
      document.removeEventListener("visibilitychange", check);
    };
  }, [workspace, expiresAt]);
  const [isPizzaNews, setPizzaNews] = useState(false);
  const [challenge, setChallenge] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  function reset(msg = "") {
    setChallenge(false);
    setError(msg);
  }
  async function clearSession() {
    const response = await fetch("/logout", { method: "POST" });
    if (!response.ok) throw new Error("Session reset failed");
  }
  async function logout() {
    if (busy) return;
    if (
      (!expiresAt || document.querySelector('section[aria-label="주문서 창"]')) &&
      !window.confirm(
        "열린 창을 닫고 로그아웃할까요? 보관된 초안은 같은 계정으로 다시 열 수 있어요.",
      )
    )
      return;
    workspace?.close();
    setWorkspace(null);
    setExpiresAt(0);
    reset();
    setBusy(true);
    try {
      await clearSession();
    } catch {
      reset("로그아웃을 확인하지 못했어요. 다음 로그인 전에 세션을 다시 초기화할게요.");
    } finally {
      setBusy(false);
    }
  }
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (busy) return;
    const f = e.currentTarget;
    const data = Object.fromEntries(new FormData(f));
    f.reset();
    setBusy(true);
    setError("");
    try {
      // Fresh login only. Never drop the owner while a locked workspace exists.
      if (!workspace && !challenge) await clearSession();
      const response = await fetch(challenge ? "/verify" : "/login", {
        method: "POST",
        body: JSON.stringify(data),
      });
      if (!response.ok) {
        reset(
          response.status === 403
            ? "작성 중인 주문을 열려면 처음 로그인한 계정을 사용해 주세요."
            : "로그인에 실패했어요. 계정 정보와 새 인증번호를 확인해 주세요.",
        );
        return;
      }
      const result = await response.json();
      if (result.challenge) {
        setChallenge(true);
        return;
      }
      if (
        !isCanonicalUuid(result.actor) ||
        !isCanonicalUuid(result.store) ||
        !Number.isFinite(result.expiresAt) ||
        result.expiresAt <= Date.now() ||
        (workspace && (workspace.actor !== result.actor || workspace.api.storeId !== result.store))
      )
        throw Error("identity");
      await checkAccess(result.store);
      if (workspace) workspace.resume(result.expiresAt);
      else
        setWorkspace(
          createWorkspace(result.store, () => setExpiresAt(0), result.actor, result.expiresAt),
        );
      reset();
      setExpiresAt(result.expiresAt);
      setPizzaNews(result.store === "00000000-0000-0000-0000-000000000001");
    } catch {
      // A failed store check must not detach the draft from its original owner.
      await fetch(workspace ? "/lock" : "/logout", { method: "POST" }).catch(() => {});
      reset("매장 연결에 실패했어요. AWS 서버 연결을 확인해 주세요.");
    } finally {
      setBusy(false);
    }
  }
  const form = (
    <main className="aws-sign">
      <form onSubmit={submit} autoComplete="off">
        <strong>KINO · 서울 개발 서버</strong>
        <h1>{challenge ? "2단계 인증" : "매장 로그인"}</h1>
        {workspace && (
          <p>로그인 시간이 끝났어요. 같은 계정으로 로그인하면 작성하던 주문을 이어갈 수 있어요.</p>
        )}
        {challenge ? (
          <div>
            <label htmlFor="otp">인증번호</label>
            <TextFieldRoot>
              <TextFieldInput
                id="otp"
                aria-label="인증번호"
                name="otp"
                type="text"
                required
                inputMode="numeric"
                pattern="[0-9]{6}"
                maxLength={6}
                autoFocus
                disabled={busy}
              />
            </TextFieldRoot>
          </div>
        ) : (
          <>
            <div>
              <label htmlFor="email">매장 이메일</label>
              <TextFieldRoot>
                <TextFieldInput
                  id="email"
                  aria-label="매장 이메일"
                  name="email"
                  type="email"
                  required
                  autoFocus
                  autoComplete="off"
                  disabled={busy}
                />
              </TextFieldRoot>
            </div>
            <div>
              <label htmlFor="password">비밀번호</label>
              <TextFieldRoot>
                <TextFieldInput
                  id="password"
                  aria-label="비밀번호"
                  name="password"
                  type="password"
                  required
                  autoComplete="off"
                  disabled={busy}
                />
              </TextFieldRoot>
            </div>
          </>
        )}
        {error && <p role="alert">{error}</p>}
        <ActionButton type="submit" variant="brandSolid" disabled={busy}>
          {busy ? "확인 중…" : challenge ? "인증하고 매장 열기" : "로그인"}
        </ActionButton>
        {challenge && (
          <ActionButton type="button" variant="neutralWeak" disabled={busy} onClick={() => reset()}>
            다시 입력
          </ActionButton>
        )}
        {workspace && (
          <ActionButton type="button" variant="neutralWeak" disabled={busy} onClick={logout}>
            주문서 닫고 로그아웃
          </ActionButton>
        )}
        <span className="muted">시험용 · 실제 고객 정보 입력 금지</span>
      </form>
    </main>
  );
  if (!workspace) return form;
  return (
    <>
      <ApiProvider value={workspace.api}>
        <div className="aws-bar">
          <strong>서울 개발 서버 · {isPizzaNews ? "피자뉴스" : "기존 시험 매장"}</strong>
          <span>시험용 · 실제 고객 정보 입력 금지</span>
          <ActionButton type="button" variant="neutralWeak" disabled={busy} onClick={logout}>
            로그아웃
          </ActionButton>
        </div>
        <PizzaSetLinks.Provider value={isPizzaNews ? pizzaSets : undefined}>
          <VerifiedPos actor={workspace.actor} epoch={workspace.epoch} store="A" externalHeader />
        </PizzaSetLinks.Provider>
      </ApiProvider>
      {!expiresAt && <LockScreen>{form}</LockScreen>}
    </>
  );
}
