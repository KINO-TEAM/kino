import type { ReactNode } from "react";
import shift from "../../../../fixtures/mvp/shift.json";
import type { Order as SchemaOrder } from "../shared/api/types";
import type { Order } from "./model";
import "./ticket.css";

const orders = { ...shift.pos, ...shift.external };
const channels = {
  pos: "전화",
  baemin: "배민",
  coupang_eats: "쿠팡이츠",
  yogiyo: "요기요",
  ddangyo: "땡겨요",
} satisfies Record<SchemaOrder["channel"], string>;
const fulfillment = { takeout: "포장", delivery: "배달", dine_in: "매장 식사" } satisfies Record<
  SchemaOrder["fulfillment_type"],
  string
>;

function key(id: string) {
  if (!shift.synthetic || !Object.hasOwn(orders, id)) throw new Error("연습 주문을 확인하세요.");
  return id as keyof typeof orders;
}

export function channel(id: string) {
  const ref = key(id);
  const row = orders[ref];
  const source: SchemaOrder["channel"] =
    ref === "phone" || ref === "courier" || ref === "hall" ? "pos" : ref;
  const method = "request" in row ? row.request.fulfillment_type : row.fulfillment_type;
  if (method !== "delivery" && method !== "takeout" && method !== "dine_in")
    throw new Error("잘못된 주문 유형");
  return method === "dine_in" ? fulfillment[method] : channels[source] + " " + fulfillment[method];
}

export function numberOf(id: string) {
  return "#" + orders[key(id)].order_no;
}

function pizza(id: string) {
  const recipes = orders[key(id)].recipe_counts;
  if ("beef_r" in recipes) return { name: "불고기피자 R", quantity: recipes.beef_r };
  if ("pepperoni_f" in recipes) return { name: "페퍼로니피자 F", quantity: recipes.pepperoni_f };
  return { name: "콤비네이션피자 L", quantity: recipes.combo_l };
}

export function count(id: string) {
  return pizza(id).quantity;
}

const progress = {
  queued: ["○", "조리 대기"],
  started: ["◐", "조리 중"],
  ready: ["✓", "조리 완료"],
  cancelled: ["×", "취소"],
} as const;

// 합성 메뉴 옵션만 표시한다. 원본 요청 문구와 배달 정보는 읽지 않는다.
function Details({ id }: { id: string }) {
  const { recipe_counts: recipes } = orders[key(id)];
  const { name, quantity } = pizza(id);
  const dough =
    id === "courier"
      ? "스크린 도우"
      : id === "ddangyo" || id === "yogiyo"
        ? "도우 미지정"
        : "팬 도우";
  return (
    <div className="ticket-items">
      <div className="ticket-line ticket-pizza">
        <span>{name}</span>
        <span>{quantity}판</span>
      </div>
      <div>
        {dough} · {"extra_cheese" in recipes ? "치즈 토핑 100g 추가" : "기본 토핑"}
      </div>
      {"pasta" in recipes && <div>치즈오븐스파게티 {recipes.pasta}개</div>}
      {id === "baemin" && <div>콜라 1.25L {orders.baemin.packing.cola_1250ml}병</div>}
      {id === "phone" && (
        <>
          <div>콜라 500mL {orders.phone.packing.cola_500ml}병</div>
          <strong className="ticket-note">분리 포장 · 피자 한 판씩</strong>
        </>
      )}
      {id === "hall" && <div>콜라 500mL 1병</div>}
      {id === "courier" && (
        <>
          <div>콜라 500mL 1병 · 갈릭·핫소스·치즈가루·피클 각 2개</div>
          <strong className="ticket-note">음식 요청 · 여덟 조각으로 자르기</strong>
        </>
      )}
    </div>
  );
}

export function Ticket({
  order,
  now,
  children,
}: {
  order: Order;
  now: number;
  children?: ReactNode;
}) {
  const { id, status, at } = order;
  const [icon, label] = progress[status];
  const elapsed = Math.max(0, Math.floor((now - at) / 60000));
  return (
    <article className="ticket-sheet" aria-label={numberOf(id) + " 주문"} data-status={status}>
      <div className="ticket-line">
        <strong className="ticket-number">{numberOf(id)}</strong>
        <strong className="ticket-state">
          <span aria-hidden="true">{icon}</span> {label}
        </strong>
      </div>
      <div className="ticket-line">
        <span>{channel(id)}</span>
        {(status === "queued" || status === "started") && <strong>{elapsed}분 경과</strong>}
      </div>
      <Details id={id} />
      {children}
    </article>
  );
}
