import { useState } from "react";
import { useClosingSession } from "./closingAccess";

type Reference = Readonly<{ store: string; actor: string; request: string }>;
type Accepted = Reference & { status: "accepted"; id: string; number: number };
export type RecoveryResult = Accepted | { status: "missing" | "unknown" };
type Props = {
  reference: Reference;
  lookup: (ref: Reference) => Promise<RecoveryResult>;
  open: (id: string) => void;
  ledger: () => void;
};

export function TakeoutRecovery(props: Props) {
  const session = useClosingSession();
  const { store, actor, request } = props.reference;
  if (
    !session ||
    session.store !== store ||
    session.actor !== actor ||
    session.status === "revoked"
  )
    return null;
  if (session.status !== "verified")
    return <Reconfirm key={session.epoch} confirm={session.confirm} />;
  return <Lookup key={JSON.stringify([store, actor, request, session.epoch])} {...props} />;
}

function Reconfirm({ confirm }: { confirm: () => void }) {
  const [asked, setAsked] = useState(false);
  return (
    <button
      type="button"
      disabled={asked}
      onClick={async () => {
        setAsked(true);
        try {
          await confirm();
        } catch {
          // Only the verified session can unlock recovery.
        } finally {
          setAsked(false);
        }
      }}
    >
      {asked ? "인증 대기 중" : "다시 인증"}
    </button>
  );
}

function Lookup({ reference, lookup, open, ledger }: Props) {
  const [state, setState] = useState<"idle" | "busy" | "missing" | "unknown" | Accepted>("idle");
  async function check() {
    setState("busy");
    try {
      const result = await lookup(reference);
      if (result.status === "missing") {
        setState("missing");
        return;
      }
      if (
        result.status === "accepted" &&
        result.store === reference.store &&
        result.actor === reference.actor &&
        result.request === reference.request &&
        /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/.test(result.id) &&
        Number.isSafeInteger(result.number) &&
        result.number > 0
      ) {
        setState({ ...result });
        return;
      }
    } catch {
      /* Never display or log raw lookup errors. */
    }
    setState("unknown");
  }
  return (
    <section aria-label="포장 주문 복구">
      <h2>포장 주문 복구</h2>
      <p role="status">
        {typeof state === "object"
          ? "접수 완료"
          : state === "missing"
            ? "결과 없음"
            : state === "unknown"
              ? "결과 불명"
              : "기존 접수 내역을 확인하세요."}
      </p>
      {typeof state === "object" ? (
        <button type="button" onClick={() => open(state.id)}>
          {state.number}번 주문 열기
        </button>
      ) : (
        <>
          <button type="button" disabled={state === "busy"} onClick={check}>
            {state === "busy" ? "조회 중" : state === "idle" ? "접수 결과 조회" : "재조회"}
          </button>
          <button type="button" disabled={state === "busy"} onClick={ledger}>
            장부에서 대조
          </button>
        </>
      )}
    </section>
  );
}
