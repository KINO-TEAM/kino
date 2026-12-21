import { useState } from "react";
import { ActionButton } from "@seed-design/react";
import type { Order } from "../../shared/api/types";
import type { Cancellation } from "../../shared/practice";
import { formatWon } from "../../shared/format";
import { OrderWindow } from "../OrderWindow";
import "./cancel.css";

export function CancelWindow({
  order,
  service,
  close,
  refresh,
}: {
  order: Order;
  service: Cancellation;
  close: () => void;
  refresh: () => void;
}) {
  const [choice, choose] = useState("");
  const [custom, write] = useState("");
  const [approved, approve] = useState(false);
  const [failed, fail] = useState(false);
  const reason = choice === "직접 입력" ? custom.trim() : choice;
  const record = service.get(order.id);
  return (
    <OrderWindow
      geometryKey="cancellation"
      title={record ? "주문 취소 이력" : "주문 취소"}
      controls={
        <button className="owin__btn" onClick={close}>
          닫기
        </button>
      }
    >
      <div
        className="cancel-body"
        onKeyDown={(e) => {
          if (e.key === "Escape") close();
        }}
      >
        <strong>
          #{order.order_no} · {formatWon(order.total)} · {order.business_date}
        </strong>
        <span>Mock 연습 전용 · 실제 수금·환불이나 외부 취소는 처리하지 않습니다.</span>
        {record ? (
          <>
            <strong role="status">취소 완료 · {record.reason}</strong>
            <span>{new Date(record.at).toLocaleString("ko-KR")} · 점주 승인 모의</span>
            <small>원본 ID {order.id}</small>
            {record.history.map((item, i) => (
              <div key={item.version}>
                개정 {item.version} · {i === record.history.length - 1 ? "취소" : "접수"} ·{" "}
                {formatWon(item.total)}
                <br />
                {item.items.map((line) => line.name + " × " + line.quantity).join(", ")}
              </div>
            ))}
          </>
        ) : failed ? (
          <p role="alert">주문이 변경됐거나 취소할 수 없습니다. 닫고 최신 주문을 확인하세요.</p>
        ) : (
          <>
            <select
              autoFocus
              aria-label="취소 사유"
              value={choice}
              disabled={approved}
              onChange={(e) => choose(e.target.value)}
            >
              <option value="">취소 사유 선택</option>
              <option>고객 요청</option>
              <option>중복 접수</option>
              <option>품절</option>
              <option>직접 입력</option>
            </select>
            {choice === "직접 입력" && (
              <input
                aria-label="취소 사유 직접 입력"
                placeholder="개인정보 제외 · 100자 이내"
                maxLength={100}
                disabled={approved}
                value={custom}
                onChange={(e) => write(e.target.value)}
              />
            )}
            {approved ? (
              <>
                <span>점주 승인 모의 완료 · 이 주문 전체를 취소할까요?</span>
                <ActionButton
                  variant="criticalSolid"
                  onClick={() => {
                    try {
                      service.cancel(order.id, order.version, reason, approved);
                    } catch {
                      fail(true);
                    }
                    refresh();
                  }}
                >
                  #{order.order_no} 주문 취소 확정
                </ActionButton>
              </>
            ) : (
              <ActionButton variant="neutralWeak" disabled={!reason} onClick={() => approve(true)}>
                점주 PIN 승인 모의
              </ActionButton>
            )}
          </>
        )}
      </div>
    </OrderWindow>
  );
}
