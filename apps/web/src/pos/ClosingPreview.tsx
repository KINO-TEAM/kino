import { useClosingSession, locked, type ClosingSession } from "./closingAccess";
import {
  DialogRoot,
  DialogBackdrop,
  DialogPositioner,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogBody,
} from "@seed-design/react";
import { Icon } from "../shared/ui";
import { useState, useRef, useLayoutEffect } from "react";
import type { ApiClient } from "../shared/api/client";
import { closingPreviewInput, closingSample } from "../shared/api/closing";
import type { ClosingResult } from "../shared/api/types";
import { formatWon } from "../shared/format";
import "./closing-preview.css";

const won = (amount: number | null) =>
  amount === null ? "자료 없음" : formatWon({ amount, currency: "KRW" });
const signed = (n: number) => (n > 0 ? "+" : "") + won(n);
const valid = (value: string) => /^\d{1,16}$/.test(value) && Number.isSafeInteger(Number(value));

export function ClosingPreview({ api }: { api: ApiClient }) {
  const session = useClosingSession();
  if (session && (session.store !== api.storeId || session.status === "revoked"))
    return <p role="status">세션 종료 · 마감 자료를 닫았어요.</p>;
  return (
    <Comparison
      key={JSON.stringify([
        api.storeId,
        session?.actor,
        session?.disclosure,
        session?.source?.day,
        session?.source && session.epoch,
        session?.source?.pin?.expiresAt,
      ])}
      session={session}
      api={api}
    />
  );
}

function Comparison({ api, session }: { api: ApiClient; session: ClosingSession | null }) {
  const source = session?.source;
  const blocked = locked(session, api.storeId);
  const [manual, setManual] = useState(false);
  const [left, setLeft] = useState("");
  const [right, setRight] = useState("");
  const [result, setResult] = useState<ClosingResult | "busy" | "failed" | null>(null);
  const generation = useRef(0);
  function reset() {
    generation.current++;
    setResult(null);
  }
  useLayoutEffect(() => {
    reset();
    return () => {
      generation.current++;
    };
  }, [api, session?.status, session?.epoch, blocked, source?.read]);
  if (blocked)
    return (
      <section aria-label="세션 잠금">
        <p role="status">
          {session?.status === "expired"
            ? "세션 만료 · 다시 확인해 주세요."
            : "마감 자료를 보려면 추가 확인이 필요해요."}
        </p>
        <button className="wbtn" type="button" onClick={() => session?.confirm()}>
          {source ? "점주 PIN 다시 확인" : "추가 확인"}
        </button>
      </section>
    );
  const totalsOnly = session !== null && session.disclosure !== "orders";
  const businessDay = source?.day ?? closingSample(api.storeId).base.business_date;
  const ready = !manual || (valid(left) && valid(right));
  async function compare() {
    if (!ready || locked(session, api.storeId)) return;
    const id = ++generation.current;
    setResult("busy");
    try {
      if (source) {
        const value = await source.read(totalsOnly ? "totals" : "orders");
        if (id !== generation.current || locked(session, api.storeId)) return;
        if (value.scope === "unavailable") {
          setResult(value);
        } else if (
          (totalsOnly && value.scope !== "totals") ||
          (value.scope === "totals" && "differences" in value) ||
          value.delta !== value.other_total - value.base_total
        ) {
          setResult("failed");
        } else {
          setResult(value);
        }
        return;
      }
      const request = closingPreviewInput(
        api.storeId,
        manual ? [Number(left), Number(right)] : undefined,
        totalsOnly,
      );
      const expected =
        manual || totalsOnly ? [request.base.rows[0]!.total, request.other.rows[0]!.total] : null;
      const value = await api.previewClosing(request);
      if (id !== generation.current) return;
      if (
        expected &&
        value.scope !== "unavailable" &&
        (value.scope !== "totals" ||
          value.base_total !== expected[0] ||
          value.other_total !== expected[1] ||
          value.delta !== value.other_total - value.base_total)
      ) {
        setResult("failed");
        return;
      }
      setResult(value);
    } catch {
      if (id === generation.current) setResult("failed");
    }
  }
  return (
    <section className="closing-preview" aria-label="마감 비교 연습">
      <header>
        <strong>
          {source ? "합성 CSV" : manual ? "합계 입력" : totalsOnly ? "합계 비교" : "주문별 비교"}
        </strong>
        {!source && (
          <button
            type="button"
            className="wbtn"
            onClick={() => {
              reset();
              setManual(!manual);
            }}
          >
            {manual ? "합성 주문 예제" : "합계 직접 입력"}
          </button>
        )}
      </header>
      {session && (
        <p>
          매장 {session.store} · 영업일 {businessDay}
        </p>
      )}
      {source ? (
        <p>합성 POS 장부와 배달앱 자료만 비교합니다. Excel은 지원하지 않아요.</p>
      ) : manual ? (
        <>
          <p>같은 영업일의 연습 금액만 원 단위로 입력하세요.</p>
          <div className="closing-inputs">
            {(["POS 장부", "비교 자료"] as const).map((name, i) => (
              <label key={name}>
                {name}
                <input
                  inputMode="numeric"
                  autoComplete="off"
                  value={i ? right : left}
                  onChange={(e) => {
                    reset();
                    (i ? setRight : setLeft)(e.target.value);
                  }}
                />
              </label>
            ))}
          </div>
          {((left && !valid(left)) || (right && !valid(right))) && (
            <p role="alert">0원 이상의 정확한 정수를 입력하세요.</p>
          )}
        </>
      ) : (
        <p>합성 주문 2건 · POS 장부와 배달앱 자료</p>
      )}
      <button
        type="button"
        className="wbtn wbtn--brand"
        disabled={!ready || result === "busy"}
        onClick={compare}
      >
        {result === "busy"
          ? "비교 중…"
          : source
            ? "합성 CSV 비교"
            : manual
              ? "합계 비교"
              : "합성 주문 비교"}
      </button>
      <div aria-live="polite">
        {result === "failed" ? (
          <p>자료를 불러오지 못했어요. 다시 시도해 주세요.</p>
        ) : (
          result &&
          result !== "busy" &&
          (result.scope === "unavailable" ? (
            <p>두 자료의 기준을 확인해 주세요.</p>
          ) : (
            <>
              <div className="closing-line">
                <span>POS 장부</span>
                <b>{won(result.base_total)}</b>
              </div>
              <div className="closing-line">
                <span>{manual ? "비교 자료" : "배달앱 자료"}</span>
                <b>{won(result.other_total)}</b>
              </div>
              <div className="closing-line">
                <strong>차액 · 비교 − POS</strong>
                <strong>{signed(result.delta)}</strong>
              </div>
              {result.scope === "totals" && <p>합계만 비교했어요.</p>}
              {(result.delta !== 0 ||
                (result.scope === "orders" && result.differences.length > 0)) && (
                <p>원인 미확인 · 두 자료를 대조하세요.</p>
              )}
              {result.scope === "orders" && result.differences.length > 0 && (
                <details>
                  <summary>불일치 주문 {result.differences.length}건</summary>
                  {result.differences.map((row) => (
                    <div key={row.common_key} className="closing-line">
                      <span>
                        {row.common_key}
                        <br />
                        {won(row.base)} → {won(row.other)}
                      </span>
                      <b>{signed(row.delta)}</b>
                    </div>
                  ))}
                </details>
              )}
            </>
          ))
        )}
      </div>
    </section>
  );
}

export function ClosingDialog({ api, close }: { api: ApiClient; close: () => void }) {
  return (
    <DialogRoot open onOpenChange={(open) => !open && close()}>
      <DialogBackdrop />
      <DialogPositioner>
        <DialogContent className="sheet closing-sheet" aria-labelledby="closing-title">
          <DialogHeader className="sheet__header">
            <DialogTitle id="closing-title">마감 비교 연습</DialogTitle>
            <button className="icon-btn" type="button" aria-label="마감 비교 닫기" onClick={close}>
              <Icon name="close" />
            </button>
          </DialogHeader>
          <DialogBody className="sheet__body">
            <ClosingPreview api={api} />
          </DialogBody>
        </DialogContent>
      </DialogPositioner>
    </DialogRoot>
  );
}
