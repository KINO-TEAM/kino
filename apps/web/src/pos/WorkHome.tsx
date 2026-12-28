import type { ReactNode } from "react";
import type { OrderPage } from "../shared/api/types";
import { formatBusinessDate, formatWon } from "../shared/format";
import { Icon, type IconName } from "../shared/ui";
import { characters, useSettings } from "../shared/settings";

export function Tile({ icon, title, hint }: { icon: IconName; title: string; hint: string }) {
  return (
    <>
      <span className="task-icon">
        <Icon name={icon} size={26} />
      </span>
      <Icon name="arrow" size={18} />
      <strong>{title}</strong>
      <small>{hint}</small>
    </>
  );
}
export function WorkHome({
  today,
  opening,
  open,
  ask,
  settings,
  sales,
}: {
  opening?: ReactNode;
  today: OrderPage | null | undefined;
  open: (screen: "list" | "kitchen" | "menus" | "customers") => void;
  ask?: () => void;
  settings: ReactNode;
  sales: ReactNode;
}) {
  const [prefs] = useSettings();
  const character = characters.find((c) => c.id === prefs.character) ?? characters[0];
  const summary = today?.summary;
  return (
    <section className="work-home" aria-label="업무 선택">
      <div className="work-home__inner">
        <header>
          <h1>업무 선택</h1>
          <span>{today && formatBusinessDate(today.business_date) + " 영업일"}</span>
        </header>
        {opening}
        <div className="work-tiles">
          <button type="button" onClick={() => open("list")}>
            <Tile icon="receipt" title="주문·판매" hint="주문 장부 · 포장 · 홀" />
          </button>
          <button type="button" onClick={() => open("kitchen")}>
            <Tile icon="bike" title="주방·배달" hint="오더 대기창 · 접수 내역" />
          </button>
          <button type="button" disabled={!ask} onClick={() => open("customers")}>
            <Tile
              icon="user"
              title="고객·예약"
              hint={ask ? "손님 관리 · 주문 내역" : "연습 모드에서 이용 가능"}
            />
          </button>
          <button type="button" onClick={() => open("menus")}>
            <Tile icon="pizza" title="메뉴·재고" hint="메뉴 등록 · 가격 · 품절" />
          </button>
          {sales}
          {settings}
        </div>
        <div className="work-summary">
          {ask && <img src={"/buddies/kino-" + character.id + ".png"} alt="" />}
          <div>
            <strong>
              {summary
                ? "오늘 접수한 주문은 " + summary.order_count + "건이에요."
                : today === undefined
                  ? "주문 장부에서 새로고침해 주세요."
                  : "오늘 주문을 확인하고 있어요."}
            </strong>
            {summary && (
              <p>
                주문 합계 {formatWon(summary.total)} · 미수 {summary.unpaid.order_count}건{" "}
                {formatWon(summary.unpaid.total)}
              </p>
            )}
          </div>
          {ask && (
            <button type="button" onClick={ask}>
              <Icon name="send" size={16} /> 키노에게 묻기
            </button>
          )}
        </div>
      </div>
    </section>
  );
}
