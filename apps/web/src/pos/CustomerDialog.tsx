import { usePractice } from "../shared/practice";
import {
  ActionButton,
  DialogBackdrop,
  DialogBody,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogPositioner,
  DialogRoot,
  DialogTitle,
} from "@seed-design/react";
import { useEffect, useRef, useState } from "react";
import { useApi } from "../shared/api/context";
import type { Customer, CustomerDetail, Order, OrderSummary } from "../shared/api/types";
import { formatDay, formatPhone, formatWon, FULFILLMENT_LABEL } from "../shared/format";
import { errorMessage, Icon, Notice } from "../shared/ui";

export type GuestContact = Pick<
  Customer,
  "phone" | "name" | "address" | "address_detail" | "memo"
> & { id: null };

const EMPTY_DRAFT = { name: "", address: "", address_detail: "", memo: "" };
const KEYS = ["1", "2", "3", "4", "5", "6", "7", "8", "9", "010", "0", "back"] as const;

/** 검색어. 번호는 하이픈을 빼고 비교한다. */
function parseQuery(query: string) {
  const text = query.trim();
  const digits = query.replace(/\D/g, "");
  const isNumber = text !== "" && /^[\d\s-]+$/.test(text);
  return { digits, isNumber, term: isNumber ? digits : text };
}

function orderLine(o: OrderSummary) {
  const first = o.item_lines[0];
  if (!first) return "";
  const rest = o.item_lines.length - 1;
  return `${first.name}${first.quantity > 1 ? ` ×${first.quantity}` : ""}${rest > 0 ? ` 외 ${rest}` : ""}`;
}

/**
 * 손님 찾기 창. 전화번호(끝 4자리도 됨)나 이름으로 찾고, 고르면 주소·메모·최근 주문을 보여 준다.
 * 전화가 왔을 때(incoming)도 같은 창을 번호가 채워진 채로 연다(콜신저 CID 팝업 자리).
 * 손님 정보는 D09(보존·가리기) 전이라 연습용 가짜 번호만 쓴다.
 */
export function CustomerDialog({
  initialQuery = "",
  incoming = false,
  onClose,
  onPick,
  onGuest,
}: {
  initialQuery?: string;
  incoming?: boolean;
  onClose: () => void;
  onPick: (customer: Customer, reorder?: Order) => void;
  onGuest?: (guest: GuestContact) => void;
}) {
  const api = useApi();
  const practice = usePractice();
  const cancellation = api.local ? undefined : practice?.cancellation;
  const [query, setQuery] = useState(initialQuery);
  const [results, setResults] = useState<Customer[] | null>(null);
  const [searchError, setSearchError] = useState<unknown>(null);
  const [selected, setSelected] = useState<CustomerDetail | null>(null);
  const [draft, setDraft] = useState(EMPTY_DRAFT);
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState<unknown>(null);

  // 응답을 잃으면 같은 키로 재시도한다. 등록 뒤 조회만 실패했다면 조회만 다시 한다.
  const registration = useRef<{ input: string; key: string } | null>(null);
  const [savedId, setSavedId] = useState<string | null>(null);
  // 찾는 손님이 바뀌거나 창이 닫히면 올라간다. 값이 달라졌으면 늦게 온 응답이니 버린다.
  const turn = useRef(0);
  useEffect(
    () => () => {
      turn.current += 1;
    },
    [],
  );

  const { digits, isNumber, term } = parseQuery(query);
  const searchable = isNumber ? digits.length >= 4 : term.length >= 1;

  function changeQuery(next: string) {
    setQuery(next);
    if (parseQuery(next).term === term) return;
    turn.current += 1;
    setResults(null);
    setSelected(null);
    setActionError(null);
    setBusy(false);
    // 주문 전용 입력도 다른 번호에 넘기지 않는다.
    if (registration.current || onGuest) {
      registration.current = null;
      setSavedId(null);
      setDraft(EMPTY_DRAFT);
    }
  }

  useEffect(() => {
    if (!searchable) {
      setResults(null);
      return;
    }
    let current = true;
    const timer = setTimeout(() => {
      api.searchCustomers(term).then(
        (list) => {
          if (!current) return;
          setResults(list);
          setSearchError(null);
          // 전체 번호가 정확히 맞으면 바로 그 손님을 연다(전화 수신과 같은 흐름).
          const exact = list.find((c) => c.phone === digits);
          if (exact && digits.length >= 8) void open(exact);
        },
        (e: unknown) => current && setSearchError(e),
      );
    }, 150);
    return () => {
      current = false;
      clearTimeout(timer);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [api, term]);

  async function open(customer: Customer) {
    const mine = ++turn.current;
    setActionError(null);
    try {
      const found = await api.getCustomer(customer.id);
      if (mine === turn.current) setSelected(found);
    } catch (e) {
      if (mine === turn.current) setActionError(e);
    }
  }

  function press(key: (typeof KEYS)[number]) {
    changeQuery(key === "back" ? digits.slice(0, -1) : (digits + key).slice(0, 12));
  }

  async function reorder(summary: OrderSummary) {
    if (!selected) return;
    const mine = turn.current;
    setBusy(true);
    try {
      const order = await api.getOrder(summary.id);
      if (mine === turn.current) onPick(selected, order);
    } catch (e) {
      if (mine !== turn.current) return;
      setActionError(e);
      setBusy(false);
    }
  }

  function pickGuest() {
    if (!onGuest || busy || savedId || !canRegister) return;
    onGuest({
      id: null,
      phone: digits,
      name: draft.name.trim() || null,
      address: draft.address.trim() || null,
      address_detail: draft.address_detail.trim() || null,
      memo: draft.memo.trim() || null,
    });
  }

  async function register() {
    const mine = turn.current;
    setBusy(true);
    setActionError(null);
    try {
      const body = {
        phone: digits,
        name: draft.name || null,
        address: draft.address || null,
        address_detail: draft.address_detail || null,
        memo: draft.memo || null,
      };
      const input = JSON.stringify(body);
      if (registration.current?.input !== input)
        registration.current = { input, key: crypto.randomUUID() };
      const id = savedId ?? (await api.createCustomer(body, registration.current.key)).id;
      if (mine !== turn.current) return;
      setSavedId(id);
      const customer = await api.getCustomer(id);
      if (mine === turn.current) onPick(customer);
    } catch (e) {
      if (mine === turn.current) setActionError(e);
    } finally {
      if (mine === turn.current) setBusy(false);
    }
  }

  const noMatch = results !== null && results.length === 0;
  const canRegister = isNumber && digits.length >= 8 && digits.length <= 12 && noMatch;

  return (
    <DialogRoot open onOpenChange={(open) => !open && onClose()}>
      <DialogBackdrop />
      <DialogPositioner>
        <DialogContent className="sheet sheet--customer" aria-labelledby="customer-title">
          <DialogHeader className="sheet__header">
            <DialogTitle id="customer-title" className="sheet__title">
              {incoming ? (
                <>
                  <span className="ring" aria-hidden="true">
                    <Icon name="phone" size={22} />
                  </span>
                  전화 왔어요
                  <span className="sheet__price num">{formatPhone(initialQuery)}</span>
                </>
              ) : (
                "손님 찾기"
              )}
            </DialogTitle>
            <button type="button" className="icon-btn" aria-label="닫기" onClick={onClose}>
              <Icon name="close" size={24} />
            </button>
          </DialogHeader>

          <DialogBody className="cust">
            <div className="cust__pad">
              <label className="cust__field">
                <Icon name="search" size={18} />
                <input
                  className="cust__input"
                  value={isNumber && digits.length >= 8 ? formatPhone(digits) : query}
                  placeholder="전화번호 / 이름"
                  aria-label="손님 찾기"
                  onChange={(e) => changeQuery(e.target.value)}
                />
              </label>
              <div className="keypad" role="group" aria-label="번호 누르기">
                {KEYS.map((k) => (
                  <button
                    key={k}
                    type="button"
                    className="keypad__key"
                    aria-label={k === "back" ? "한 자리 지우기" : k}
                    onClick={() => press(k)}
                  >
                    {k === "back" ? <Icon name="back" size={24} /> : k}
                  </button>
                ))}
              </div>
            </div>

            <div className="cust__main">
              {searchError ? <Notice tone="error">{errorMessage(searchError)}</Notice> : null}
              {actionError ? <Notice tone="error">{errorMessage(actionError)}</Notice> : null}

              {selected ? (
                <article className="cinfo">
                  <header className="cinfo__head">
                    <span className="cinfo__name">{selected.name ?? "이름 없음"}</span>
                    <span className="cinfo__phone num">{formatPhone(selected.phone)}</span>
                    <span className="cinfo__tag">
                      {selected.order_count > 0 ? `${selected.order_count}회` : "신규"}
                    </span>
                  </header>
                  {selected.address && (
                    <p className="cinfo__addr">
                      <Icon name="pin" size={16} /> {selected.address} {selected.address_detail}
                    </p>
                  )}
                  {selected.memo && <p className="cinfo__memo">{selected.memo}</p>}
                  <p className="cinfo__stats muted">
                    누적 <span className="num">{formatWon(selected.total_spent)}</span>
                    {selected.last_ordered_at && ` · 최근 ${formatDay(selected.last_ordered_at)}`}
                  </p>
                  <h3 className="cinfo__sub">최근 주문</h3>
                  {selected.recent_orders.length === 0 ? (
                    <p className="muted">없음</p>
                  ) : (
                    <ul className="recent">
                      {selected.recent_orders.map((o) => (
                        <li key={o.id} className="recent__row">
                          <span className="recent__day num">{formatDay(o.ordered_at)}</span>
                          <span className="recent__kind">
                            {FULFILLMENT_LABEL[o.fulfillment_type]}
                          </span>
                          <span className="recent__menu">{orderLine(o)}</span>
                          <span className="recent__total num">{formatWon(o.total)}</span>
                          <button
                            type="button"
                            className="wbtn"
                            disabled={busy || cancellation?.has(o.id)}
                            onClick={() => void reorder(o)}
                          >
                            {cancellation?.has(o.id) ? "취소" : "다시 담기"}
                          </button>
                        </li>
                      ))}
                    </ul>
                  )}
                </article>
              ) : results && results.length > 0 ? (
                <ul className="cresults" aria-label="찾은 손님">
                  {results.map((c) => (
                    <li key={c.id}>
                      <button type="button" className="cresult" onClick={() => void open(c)}>
                        <span className="cresult__name">{c.name ?? "이름 없음"}</span>
                        <span className="cresult__phone num">{formatPhone(c.phone)}</span>
                        <span className="cresult__addr">{c.address}</span>
                        <span className="cresult__count num">{c.order_count}회</span>
                      </button>
                    </li>
                  ))}
                </ul>
              ) : canRegister ? (
                <form
                  className="cnew"
                  onSubmit={(e) => {
                    e.preventDefault();
                    if (onGuest && !savedId) pickGuest();
                    else void register();
                  }}
                >
                  <p className="cnew__title">
                    신규 <span className="num">{formatPhone(digits)}</span>
                  </p>
                  {(
                    [
                      ["name", "이름", ""],
                      ["address", "주소", ""],
                      ["address_detail", "상세 주소", ""],
                      ["memo", "메모", ""],
                    ] as const
                  ).map(([key, label, hint]) => (
                    <label key={key} className="cnew__row">
                      <span className="cnew__label">{label}</span>
                      <input
                        className="cnew__input"
                        disabled={busy || savedId !== null}
                        value={draft[key]}
                        placeholder={hint}
                        maxLength={key === "memo" ? 200 : 100}
                        onChange={(e) => setDraft((d) => ({ ...d, [key]: e.target.value }))}
                      />
                    </label>
                  ))}
                  {savedId && !busy && <p className="muted">등록했어요. 정보를 불러와 주세요.</p>}
                  <div className="cnew__actions">
                    {onGuest && !savedId && (
                      <ActionButton type="submit" variant="brandSolid" size="large" disabled={busy}>
                        이번 주문만
                      </ActionButton>
                    )}
                    <ActionButton
                      type={onGuest && !savedId ? "button" : "submit"}
                      variant={onGuest && !savedId ? "neutralWeak" : "brandSolid"}
                      size="large"
                      disabled={busy}
                      onClick={onGuest && !savedId ? () => void register() : undefined}
                    >
                      {savedId ? "손님 정보 다시 조회" : "등록 후 주문"}
                    </ActionButton>
                  </div>
                  {onGuest && !savedId && (
                    <p className="muted">‘등록 후 주문’을 선택하면 손님 명부에도 저장돼요.</p>
                  )}
                </form>
              ) : (
                <p className="muted cust__hint">{noMatch ? "없음" : "끝 4자리"}</p>
              )}
            </div>
          </DialogBody>

          <DialogFooter className="sheet__footer">
            <span className="sheet__status muted"></span>
            <ActionButton variant="neutralWeak" size="large" onClick={onClose}>
              닫기
            </ActionButton>
            <ActionButton
              variant="brandSolid"
              size="large"
              className="sheet__add"
              disabled={!selected || busy}
              onClick={() => selected && onPick(selected)}
            >
              이 손님 주문 받기
            </ActionButton>
          </DialogFooter>
        </DialogContent>
      </DialogPositioner>
    </DialogRoot>
  );
}
