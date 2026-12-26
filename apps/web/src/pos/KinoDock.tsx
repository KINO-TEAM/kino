import { QuestionGate } from "./questionWire";
import { PizzaRig } from "./PizzaRig";
import { ActionButton } from "@seed-design/react";
import { additionHint, type OrderFocus } from "./assistantFocus";
import { useLayoutEffect, useEffect, useRef, useState } from "react";
import { useApi } from "../shared/api/context";
import { formatWon } from "../shared/format";
import { characters, useSettings } from "../shared/settings";
import { Icon } from "../shared/ui";
import type { Filter } from "./OrderListScreen";

export type Destination = Filter | "menus" | "customers" | "new";
const shortcuts = [
  ["오늘 매출", "sales"],
  ["미수 주문", "unpaid"],
  ["배달 주문", "delivery"],
  ["포장 주문", "takeout"],
] as const;

// 연습 모드의 제한된 명령만 처리한다. 자유 입력은 전송하거나 저장하지 않는다.
function command(input: string) {
  const key = input
    .replace(/[\s?!.,]/g, "")
    .replace(/(보여줘|알려줘|열어줘|보여주세요|알려주세요|조회|보기|열기|얼마야|얼마|해줘)$/, "");
  if (/^(오늘)?(매출|매출액|매출합계|주문건수)$/.test(key)) return "sales";
  if (/^(오늘)?(미수|미수금|미결제)(주문|내역|목록)?$/.test(key)) return "unpaid";
  if (/^(오늘)?배달(주문)?$/.test(key)) return "delivery";
  if (/^(오늘)?포장(주문)?$/.test(key)) return "takeout";
  if (/^(오늘)?홀(주문)?$/.test(key)) return "dine_in";
  if (/^(오늘|전체)?주문(현황|목록)?$/.test(key)) return "all";
  if (/^(메뉴|상품)(관리)?$/.test(key)) return "menus";
  if (/^(손님|고객)(관리)?$/.test(key)) return "customers";
  if (/^새주문서?$/.test(key)) return "new";
  return null;
}

export function KinoDock({
  navigate,
  ask = 0,
  surface,
  focus,
  orderOpen,
}: {
  ask?: number;
  surface: string;
  focus: OrderFocus | null;
  orderOpen: boolean;
  navigate: (dest: Destination) => void;
}) {
  const api = useApi();
  const [input, setInput] = useState("");
  const [reply, setReply] = useState("");
  const [busy, setBusy] = useState(false);
  const [questions] = useState(() => new QuestionGate());
  // A new draft revision must invalidate pending answers. Reading the same order version again need not.
  const selection =
    focus?.surface === "order"
      ? JSON.stringify([focus.order, focus.version, focus.item, focus.line])
      : focus;
  // Each selection or session change invalidates all older replies, even A → B → A.
  useLayoutEffect(() => {
    setInput("");
    setReply("");
    setBusy(false);
    return () => {
      questions.invalidate();
    };
  }, [api, selection, surface, orderOpen]);
  const [settings] = useSettings();
  const current = characters.find((c) => c.id === settings.character) ?? characters[0];
  const [open, setOpen] = useState(false);

  useEffect(() => {
    if (ask) setOpen(true);
  }, [ask]);
  useLayoutEffect(() => {
    function discard() {
      questions.invalidate();
      setInput("");
      setBusy(false);
      setReply("");
      setOpen(false);
    }
    function hidden() {
      if (document.hidden) discard();
    }
    window.addEventListener("pagehide", discard);
    document.addEventListener("visibilitychange", hidden);
    return () => {
      window.removeEventListener("pagehide", discard);
      document.removeEventListener("visibilitychange", hidden);
    };
  }, [questions]);
  const panel = useRef<HTMLElement>(null);
  const launch = useRef<HTMLButtonElement>(null);
  const drag = useRef<{ x: number; y: number } | null>(null);
  const [expanded, setExpanded] = useState(false);
  useEffect(() => {
    if (orderOpen) {
      setOpen(false);
    }
  }, [orderOpen]);
  function minimize() {
    setOpen(false);

    launch.current?.focus();
  }
  useEffect(() => {
    if (open) field.current?.focus();
  }, [open]);
  useEffect(() => {
    const reset = () => {
      panel.current?.style.removeProperty("left");
      panel.current?.style.removeProperty("top");
    };
    window.addEventListener("resize", reset);
    const node = panel.current;
    const observer =
      typeof ResizeObserver === "undefined"
        ? null
        : new ResizeObserver(() => {
            if (!node || node.hidden || node.dataset.expanded) return;
            const box = node.getBoundingClientRect();
            if (box.right > innerWidth)
              node.style.left = Math.max(0, innerWidth - box.width) + "px";
            if (box.bottom > innerHeight)
              node.style.top = Math.max(0, innerHeight - box.height) + "px";
          });
    if (node) observer?.observe(node);
    return () => {
      window.removeEventListener("resize", reset);
      observer?.disconnect();
    };
  }, []);
  const buddy = useRef<HTMLSpanElement>(null);
  const field = useRef<HTMLInputElement>(null);
  const flight = useRef<Animation | null>(null);
  const frame = useRef(0);
  useEffect(
    () => () => {
      cancelAnimationFrame(frame.current);
      flight.current?.cancel();
    },
    [],
  );
  function visit(target: string) {
    cancelAnimationFrame(frame.current);
    flight.current?.cancel();
    frame.current = requestAnimationFrame(() => {
      const el = buddy.current;
      const dest = document.querySelector<HTMLElement>(`[data-kino-target="${target}"]`);
      if (!el?.animate || !dest || window.matchMedia("(prefers-reduced-motion: reduce)").matches)
        return;
      el.dataset.trip = "true";
      const from = el.getBoundingClientRect(),
        to = dest.getBoundingClientRect();
      const x = to.left + to.width / 2 - from.left - from.width / 2,
        y = to.bottom - from.top + from.height * 0.17;
      const there = `translate(${x}px,${y}px) scale(1.32)`;
      flight.current = el.animate(
        [
          { transform: "none" },
          { transform: `translate(${x * 0.45}px,${y * 0.68}px) rotate(12deg)`, offset: 0.22 },
          { transform: there, offset: 0.42 },
          { transform: there + " translateY(-8%)", offset: 0.53 },
          { transform: there, offset: 0.64 },
          { transform: "none" },
        ],
        { duration: 1900, easing: "ease-in-out" },
      );
      const trip = flight.current;
      trip.onfinish = trip.oncancel = () => {
        if (flight.current === trip) delete el.dataset.trip;
      };
      dest.animate(
        [
          { outline: "3px solid transparent" },
          { outline: "3px solid var(--kino-brand-on-ink)" },
          { outline: "3px solid transparent" },
        ],
        { duration: 1100, delay: 300 },
      );
    });
  }
  async function send(value: string) {
    if (busy || !value.trim()) return;
    const intent = command(value);

    setInput("");
    if (/^(이거)?(한판|하나)더(해줘|추가해줘)?$/.test(value.replace(/[\s?!.,]/g, ""))) {
      setOpen(true);
      setReply(additionHint(focus));
      return;
    }
    if (!intent) {
      setOpen(true);
      setReply(
        "오늘 매출, 미수·배달·포장·홀 주문, 메뉴 관리, 손님 관리, 새 주문을 입력해 보세요. 주문 변경과 수금은 직접 확인해 주세요.",
      );
      return;
    }
    if (intent === "sales") {
      const isCurrent = questions.begin();
      setOpen(true);
      setBusy(true);
      setReply("오늘 매출을 확인하고 있어요…");
      visit("sales");
      try {
        const { summary: s } = await api.listOrders();
        if (!isCurrent()) return;

        setReply(
          `오늘 주문 ${s.order_count}건 · 합계 ${formatWon(s.total)} (미수 포함)\n미수 ${s.unpaid.order_count}건 · ${formatWon(s.unpaid.total)}`,
        );
      } catch {
        if (!isCurrent()) return;
        setReply("매출을 불러오지 못했어요. 잠시 후 다시 조회해 주세요.");
      } finally {
        if (isCurrent()) setBusy(false);
      }
    } else {
      setOpen(false);
      navigate(intent);
      visit(intent);
      setReply("");
    }
  }
  return (
    <aside
      aria-label="키노 비서"
      className="kino-dock"
      onKeyDown={(e) => {
        if (e.key === "Escape") {
          minimize();
        }
        if (e.key === "F11" || e.key === "F12") e.preventDefault();
        e.stopPropagation();
      }}
    >
      <div className="dock-quick">
        {shortcuts.map(([label, id]) => (
          <ActionButton
            type="button"
            key={id}
            variant="neutralWeak"
            size="medium"
            disabled={busy}
            onClick={() => void send(label)}
          >
            <Icon
              name={
                id === "sales"
                  ? "chart"
                  : id === "unpaid"
                    ? "receipt"
                    : id === "delivery"
                      ? "bike"
                      : "bag"
              }
              size={18}
            />
            {label}
          </ActionButton>
        ))}
      </div>
      <button
        type="button"
        className="buddy-launch"
        ref={launch}
        aria-label="키노 비서 열기"
        aria-expanded={open}
        onClick={() => (open ? minimize() : setOpen(true))}
      >
        <span className="dock-label">
          <strong>키노 비서</strong>
          <small>연습용 · AI 미연결</small>
        </span>
        <span className="buddy-flight" ref={buddy}>
          {current.id === "pizza" ? (
            <span role="img" aria-label={current.name}>
              <PizzaRig />
            </span>
          ) : (
            <img className="buddy" src={`/buddies/kino-${current.id}.png`} alt={current.name} />
          )}
        </span>
      </button>
      <section
        className="buddy-panel"
        data-order-focus={focus?.surface}
        ref={panel}
        hidden={!open}
        aria-label="키노 비서 창"
        data-expanded={expanded || undefined}
      >
        <header
          onPointerDown={(e) => {
            if (
              expanded ||
              e.button !== 0 ||
              !e.isPrimary ||
              (e.target as HTMLElement).closest("button")
            )
              return;
            const box = panel.current!.getBoundingClientRect();
            drag.current = { x: e.clientX - box.left, y: e.clientY - box.top };
            e.currentTarget.setPointerCapture(e.pointerId);
          }}
          onPointerMove={(e) => {
            if (!drag.current || !e.currentTarget.hasPointerCapture(e.pointerId)) return;
            const node = panel.current!;
            node.style.left =
              Math.max(0, Math.min(innerWidth - node.offsetWidth, e.clientX - drag.current.x)) +
              "px";
            node.style.top =
              Math.max(0, Math.min(innerHeight - node.offsetHeight, e.clientY - drag.current.y)) +
              "px";
          }}
          onLostPointerCapture={() => {
            drag.current = null;
          }}
        >
          <strong>키노 비서</strong>
          <button type="button" aria-label="비서 창 최소화" onClick={minimize}>
            <Icon name="minus" />
          </button>
          <button
            type="button"
            aria-label={expanded ? "비서 창 복원" : "비서 창 최대화"}
            onClick={() => setExpanded(!expanded)}
          >
            <Icon name={expanded ? "restore" : "expand"} size={17} />
          </button>
          <button type="button" aria-label="비서 창 닫기" onClick={minimize}>
            <Icon name="close" />
          </button>
        </header>
        <div className="buddy-content">
          <div className="buddy-intro">
            {current.id === "pizza" ? (
              <PizzaRig writing={busy || !!input.trim()} />
            ) : (
              <img src={`/buddies/kino-${current.id}.png`} alt="" />
            )}
            <div>
              <b>{current.name}</b>
            </div>
          </div>
          <div className="buddy-message" role="status">
            {reply ||
              (focus
                ? "주문 내역에서 메뉴 이름을 누른 다음 ‘한 판 더’라고 입력해 보세요."
                : "오늘 매출을 조회하거나 미수 주문을 찾아드릴게요.")}
          </div>
        </div>
        <div className="buddy-input">
          <form
            onSubmit={(e) => {
              e.preventDefault();
              void send(input);
            }}
          >
            <input
              ref={field}
              value={input}
              readOnly={busy}
              autoComplete="off"
              maxLength={80}
              onChange={(e) => setInput(e.target.value)}
              aria-label="키노에게 명령"
              placeholder="키노에게 요청해 보세요. 예) 미수 주문 보여줘"
            />
            <ActionButton
              type="submit"
              aria-label="명령 보내기"
              variant="brandSolid"
              size="medium"
              disabled={busy || !input.trim()}
            >
              <Icon name="send" />
            </ActionButton>
          </form>
        </div>
      </section>
    </aside>
  );
}
