import { useLayoutEffect, type Dispatch, type SetStateAction } from "react";

// Local identity only. Neither a request payload nor permission to perform a write.
export type OrderFocus =
  | { surface: "draft"; sheet: number; line: number | null }
  | { surface: "order"; order: string; version: number; line: number | null; item: string | null };

export type PublishFocus = Dispatch<SetStateAction<OrderFocus | null>>;

export function useOrderFocus(snapshot: OrderFocus | null, publish?: PublishFocus) {
  useLayoutEffect(() => {
    if (!publish || !snapshot) return;
    publish(snapshot);
    return () => publish((current) => (current === snapshot ? null : current));
  }, [publish, snapshot]);
  return Boolean(publish);
}

export function LineTarget({
  name,
  index,
  selected,
  disabled,
  toggle,
}: {
  name: string;
  index: number;
  selected: boolean;
  disabled: boolean;
  toggle: () => void;
}) {
  return (
    <button
      type="button"
      className="line-target"
      disabled={disabled}
      aria-label={`비서 대상 ${index + 1}번 줄 ${name}`}
      aria-pressed={selected}
      title="키노에게 물어볼 메뉴 선택"
      onClick={toggle}
    >
      {selected && <span aria-hidden="true">✓ </span>}
      {name}
    </button>
  );
}

export function additionHint(target: OrderFocus | null) {
  if (!target) return "주문서나 접수한 주문을 먼저 열어 주세요.";
  const where = target.surface === "draft" ? "새 주문서" : "접수한 주문";
  if (target.line === null) return where + "에서 메뉴 줄을 선택해 주세요.";
  return (
    where +
    " " +
    target.line +
    "번 줄" +
    (target.surface === "draft"
      ? "에서 + 버튼으로 수량을 직접 늘려 주세요. 아직 변경하지 않았어요."
      : "의 수량을 늘리려면 주문 수정에서 견적을 확인해 주세요. 아직 변경하지 않았어요.")
  );
}
