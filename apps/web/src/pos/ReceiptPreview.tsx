import {
  ActionButton,
  DialogRoot,
  DialogBackdrop,
  DialogPositioner,
  DialogContent,
  DialogTitle,
  DialogHeader,
  DialogBody,
} from "@seed-design/react";
import { useState } from "react";
import type { Order } from "../shared/api/types";
import { formatWon, formatTime, FULFILLMENT_LABEL } from "../shared/format";
import { Icon } from "../shared/ui";

const copies = ["주방용", "고객용", "배달용"] as const;
export function ReceiptPreview({ order, close }: { order: Order; close: () => void }) {
  const [copy, setCopy] = useState<(typeof copies)[number]>("주방용");
  const kitchen = copy === "주방용";
  return (
    <DialogRoot
      open
      onOpenChange={(open) => {
        if (!open) close();
      }}
    >
      <DialogBackdrop />
      <DialogPositioner>
        <DialogContent className="sheet print-preview" aria-labelledby="preview-title">
          <DialogHeader className="sheet__header">
            <DialogTitle id="preview-title">출력 미리보기</DialogTitle>
            <button className="icon-btn" type="button" aria-label="미리보기 닫기" onClick={close}>
              <Icon name="close" />
            </button>
          </DialogHeader>
          <DialogBody className="sheet__body">
            <div className="size-bar">
              {copies.map((c) => (
                <ActionButton
                  key={c}
                  variant={copy === c ? "brandSolid" : "neutralWeak"}
                  size="medium"
                  aria-pressed={copy === c}
                  onClick={() => setCopy(c)}
                >
                  {c}
                </ActionButton>
              ))}
            </div>
            <article>
              <h3>
                #{order.order_no} · {FULFILLMENT_LABEL[order.fulfillment_type]} · {copy}
              </h3>
              <p>
                {order.business_date}　{formatTime(order.ordered_at)}
              </p>
              {copy === "배달용" && order.fulfillment_type === "delivery" && (
                <p>
                  {order.contact?.address} {order.contact?.address_detail}
                </p>
              )}
              {order.items.map((item) => (
                <div key={item.id}>
                  <b>
                    {item.name} ×{item.quantity}
                  </b>{" "}
                  {!kitchen && formatWon(item.line_total)}
                  {item.selected_options.map((o, i) => (
                    <p key={i}>
                      └ {o.name}
                      {o.quantity > 1 ? " ×" + o.quantity : ""}
                    </p>
                  ))}
                </div>
              ))}
              {order.utensils_needed && <p>수저 필요</p>}
              {!kitchen && (
                <div>
                  {order.adjustments.map((a, i) => (
                    <p key={i}>
                      {a.name} {a.kind === "discount" ? "−" : "+"}
                      {formatWon(a.amount)}
                    </p>
                  ))}
                  <b>합계　{formatWon(order.total)}</b>
                </div>
              )}
            </article>
            <p className="muted">연습용 미리보기 · 프린터로 전송되지 않아요.</p>
          </DialogBody>
        </DialogContent>
      </DialogPositioner>
    </DialogRoot>
  );
}
