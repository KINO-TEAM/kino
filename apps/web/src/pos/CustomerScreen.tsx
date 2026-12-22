import { usePractice } from "../shared/practice";
import { ActionButton } from "@seed-design/react";
import { useCallback, useEffect, useRef, useState } from "react";
import { useApi } from "../shared/api/context";
import type { Customer, CustomerDetail, Uuid } from "../shared/api/types";
import {
  formatDay,
  formatPhone,
  formatWon,
  FULFILLMENT_LABEL,
  PAYMENT_LABEL,
} from "../shared/format";
import { errorMessage, Icon, Notice } from "../shared/ui";
import { parseCustomerQuery } from "./customer-query";
import { CustomerDialog } from "./CustomerDialog";

type Draft = { name: string; address: string; address_detail: string; memo: string };

const toDraft = (c: Customer): Draft => ({
  name: c.name ?? "",
  address: c.address ?? "",
  address_detail: c.address_detail ?? "",
  memo: c.memo ?? "",
});

/**
 * 단골 손님 관리(콜신저 회원관리 자리, 계약 3-3절 제안). 목록·찾기, 정보·메모 고치기,
 * 최근 주문 보기, 이 손님 주문 받기. 번호 보존·가리기 규칙은 D09라 연습용 가짜 번호만 쓴다.
 */
export function CustomerScreen({
  refreshKey = 0,
  onStartOrder,
}: {
  refreshKey?: number;
  onStartOrder: (customer: Customer) => void;
}) {
  const api = useApi();
  const practice = usePractice();
  const cancellation = api.local ? undefined : practice?.cancellation;
  const [query, setQuery] = useState("");
  const [list, setList] = useState<Customer[] | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [selected, setSelected] = useState<Uuid | null>(null);
  const [detail, setDetail] = useState<CustomerDetail | null>(null);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [saving, setSaving] = useState(false);
  const [adding, setAdding] = useState(false);
  const [saveNote, setSaveNote] = useState<{ ok: boolean; text: string; reload?: boolean } | null>(
    null,
  );
  const active = useRef<Uuid | null>(null);

  const load = useCallback(() => {
    const { term } = parseCustomerQuery(query);
    api.searchCustomers(term).then(
      (result) => {
        setList(result);
        setError(null);
        setSelected((prev) => prev ?? result[0]?.id ?? null);
      },
      (e: unknown) => setError(e),
    );
  }, [api, query]);

  useEffect(() => {
    const timer = setTimeout(load, 150);
    return () => clearTimeout(timer);
  }, [load, refreshKey]);

  useEffect(() => {
    active.current = selected;
    if (!selected) return;
    let current = true;
    setSaveNote(null);
    api.getCustomer(selected).then(
      (c) => {
        if (!current) return;
        setDetail(c);
        setDraft(toDraft(c));
      },
      (e: unknown) => current && setError(e),
    );
    return () => {
      current = false;
    };
  }, [api, selected, refreshKey]);

  async function save() {
    if (!detail || !draft || saving || detail.id !== selected) return;
    setSaving(true);
    try {
      if (!saveNote?.reload)
        await api.updateCustomer(detail.id, detail.version, {
          name: draft.name || null,
          address: draft.address || null,
          address_detail: draft.address_detail || null,
          memo: draft.memo || null,
        });
      const updated = await api.getCustomer(detail.id).catch(() => null);
      if (active.current !== detail.id) return;
      if (!updated) {
        setSaveNote({
          ok: false,
          reload: true,
          text: "저장했어요. 상세 정보를 다시 불러와 주세요.",
        });
        load();
        return;
      }
      setDetail(updated);
      setDraft(toDraft(updated));
      setList((prev) => prev?.map((c) => (c.id === updated.id ? updated : c)) ?? prev);
      setSaveNote({ ok: true, text: "저장했어요." });
    } catch (e) {
      if (active.current === detail.id) setSaveNote({ ok: false, text: errorMessage(e) });
    } finally {
      setSaving(false);
    }
  }

  const dirty = Boolean(
    detail && draft && JSON.stringify(toDraft(detail)) !== JSON.stringify(draft),
  );

  return (
    <div className="orders">
      <section className="orders__list" aria-label="손님 목록">
        <header className="orders__head">
          <h2 className="orders__title">손님</h2>
          <label className="cust__field cust__field--inline">
            <Icon name="search" size={18} />
            <input
              className="cust__input"
              value={query}
              placeholder="전화번호 / 이름 / 동"
              aria-label="손님 찾기"
              onChange={(e) => setQuery(e.target.value)}
            />
          </label>
          <span className="orders__updated muted">{list && `${list.length}명`}</span>
          <ActionButton variant="brandSolid" size="small" onClick={() => setAdding(true)}>
            손님 등록
          </ActionButton>
        </header>
        {error ? (
          <div className="pad-sm">
            <Notice tone="error">{errorMessage(error)}</Notice>
          </div>
        ) : null}
        {list && list.length === 0 && (
          <p className="muted pad">{query ? "없음" : "등록된 손님 없음"}</p>
        )}
        {list && list.length > 0 && (
          <div className="table-wrap">
            <table className="otable">
              <thead>
                <tr>
                  <th>이름</th>
                  <th>전화</th>
                  <th>주소</th>
                  <th className="num">주문</th>
                  <th className="num">누적</th>
                  <th className="num">미수</th>
                  <th>최근</th>
                  <th>메모</th>
                </tr>
              </thead>
              <tbody>
                {list.map((c) => (
                  <tr
                    key={c.id}
                    className="otable__row"
                    aria-selected={c.id === selected}
                    tabIndex={0}
                    onClick={() => setSelected(c.id)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" || e.key === " ") {
                        e.preventDefault();
                        setSelected(c.id);
                      }
                    }}
                  >
                    <td className="ctable__name">{c.name ?? "—"}</td>
                    <td className="num">{formatPhone(c.phone)}</td>
                    <td className="ctable__addr">
                      {c.address} {c.address_detail}
                    </td>
                    <td className="num">{c.order_count}회</td>
                    <td className="num">{formatWon(c.total_spent)}</td>
                    <td className="num" data-unpaid={c.unpaid_total.amount > 0 || undefined}>
                      {c.unpaid_total.amount > 0 ? formatWon(c.unpaid_total) : ""}
                    </td>
                    <td className="num">
                      {c.last_ordered_at ? formatDay(c.last_ordered_at) : "—"}
                    </td>
                    <td className="ctable__memo">{c.memo?.trim() ? "메모 있음" : "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="orders__detail" aria-label="손님 상세">
        {!detail || !draft ? null : (
          <article className="receipt">
            <header className="receipt__head">
              <span className="receipt__turn">{detail.name ?? "이름 없음"}</span>
              <span className="receipt__when num">{formatPhone(detail.phone)}</span>
              <span className="receipt__when muted">
                {detail.order_count}회 · {formatWon(detail.total_spent)}
                {detail.unpaid_total.amount > 0 && ` · 미수 ${formatWon(detail.unpaid_total)}`}
                {detail.last_ordered_at && ` · 최근 ${formatDay(detail.last_ordered_at)}`}
              </span>
            </header>
            <ActionButton
              variant="brandSolid"
              size="large"
              className="ticket__submit"
              onClick={() => onStartOrder(detail)}
            >
              이 손님 주문 받기
            </ActionButton>
            <form
              className="cnew"
              onSubmit={(e) => {
                e.preventDefault();
                void save();
              }}
            >
              {(
                [
                  ["name", "이름"],
                  ["address", "주소"],
                  ["address_detail", "상세 주소"],
                  ["memo", "메모"],
                ] as const
              ).map(([key, label]) => (
                <label key={key} className="cnew__row">
                  <span className="cnew__label">{label}</span>
                  <input
                    className="cnew__input"
                    disabled={saving || saveNote?.reload}
                    value={draft[key]}
                    maxLength={key === "memo" ? 200 : 100}
                    onChange={(e) => {
                      setSaveNote(null);
                      setDraft((d) => d && { ...d, [key]: e.target.value });
                    }}
                  />
                </label>
              ))}
              <div className="cnew__actions">
                {saveNote && (
                  <span className={saveNote.ok ? "muted" : "cnew__error"} role="status">
                    {saveNote.ok ? "저장됨" : saveNote.text}
                  </span>
                )}
                <ActionButton
                  type="submit"
                  variant="neutralWeak"
                  size="medium"
                  disabled={(!dirty && !saveNote?.reload) || saving || detail.id !== selected}
                >
                  {saveNote?.reload ? "상세 다시 조회" : saving ? "저장 중" : "저장"}
                </ActionButton>
              </div>
            </form>
            {detail.top_items.length > 0 && (
              <>
                <h3 className="cinfo__sub">많이 시킨 메뉴</h3>
                <p className="muted">
                  {detail.top_items.map((t) => `${t.name} ×${t.quantity}`).join(" · ")}
                </p>
              </>
            )}
            <h3 className="cinfo__sub">최근 주문</h3>
            {detail.recent_orders.length === 0 ? (
              <p className="muted">없음</p>
            ) : (
              <ul className="recent">
                {detail.recent_orders.map((o) => (
                  <li key={o.id} className="recent__row recent__row--plain">
                    <span className="recent__day num">{formatDay(o.ordered_at)}</span>
                    <span className="recent__kind">{FULFILLMENT_LABEL[o.fulfillment_type]}</span>
                    <span className="recent__menu">
                      {o.item_lines
                        .map((l) => `${l.name}${l.quantity > 1 ? ` ×${l.quantity}` : ""}`)
                        .join(", ")}
                    </span>
                    <span className="recent__total num">
                      {formatWon(o.total)}
                      <span
                        className="recent__pay"
                        data-unpaid={
                          (!cancellation?.has(o.id) && o.payment_status === "unpaid") || undefined
                        }
                      >
                        {cancellation?.has(o.id) ? (
                          "취소"
                        ) : (
                          <>
                            {o.payment_method ? PAYMENT_LABEL[o.payment_method] : ""}{" "}
                            {o.payment_status === "paid" ? "받음" : "미수"}
                          </>
                        )}
                      </span>
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </article>
        )}
      </section>
      {adding && (
        <CustomerDialog
          onClose={() => setAdding(false)}
          onPick={(c) => {
            setAdding(false);
            setSelected(c.id);
            load();
          }}
        />
      )}
    </div>
  );
}
