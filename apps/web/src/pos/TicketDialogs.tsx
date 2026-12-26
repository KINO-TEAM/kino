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
import { type ReactNode, useState } from "react";
import { Icon } from "../shared/ui";

export interface Requests {
  store: string;
  rider: string;
  utensils: boolean;
}

export interface Extras {
  deliveryFee: number;
  discount: number;
}

export function SmallDialog({
  title,
  onClose,
  onDone,
  doneLabel = "적용",
  secondary,
  children,
}: {
  title: string;
  onClose: () => void;
  onDone: () => void;
  doneLabel?: string;
  secondary?: ReactNode;
  children: ReactNode;
}) {
  return (
    <DialogRoot open onOpenChange={(open) => !open && onClose()}>
      <DialogBackdrop />
      <DialogPositioner>
        <DialogContent className="sheet sheet--small" aria-labelledby="small-title">
          <DialogHeader className="sheet__header">
            <DialogTitle id="small-title" className="sheet__title">
              {title}
            </DialogTitle>
            <button type="button" className="icon-btn" aria-label="닫기" onClick={onClose}>
              <Icon name="close" size={24} />
            </button>
          </DialogHeader>
          <DialogBody className="sheet__body">{children}</DialogBody>
          <DialogFooter className="sheet__footer">
            {secondary ?? <span className="sheet__status" />}
            <ActionButton variant="brandSolid" size="large" className="sheet__add" onClick={onDone}>
              {doneLabel}
            </ActionButton>
          </DialogFooter>
        </DialogContent>
      </DialogPositioner>
    </DialogRoot>
  );
}

/** 자주 쓰는 문구를 눌러서 붙이고, 직접 고칠 수도 있는 입력 칸. */
function TextWithChips({
  label,
  value,
  chips,
  onChange,
}: {
  label: string;
  value: string;
  chips: string[];
  onChange: (value: string) => void;
}) {
  return (
    <div className="field">
      <label className="field__label">
        {label}
        <input
          className="field__input"
          value={value}
          maxLength={500}
          onChange={(e) => onChange(e.target.value)}
        />
      </label>
      <div className="chips">
        {chips.map((c) => (
          <button
            key={c}
            type="button"
            className="chip"
            aria-pressed={value.includes(c)}
            onClick={() =>
              onChange(
                value.includes(c)
                  ? value
                      .split(", ")
                      .filter((v) => v !== c)
                      .join(", ")
                  : value
                    ? `${value}, ${c}`
                    : c,
              )
            }
          >
            {c}
          </button>
        ))}
      </div>
    </div>
  );
}

export function RequestDialog({
  value,
  delivery,
  onClose,
  onApply,
}: {
  value: Requests;
  delivery: boolean;
  onClose: () => void;
  onApply: (value: Requests) => void;
}) {
  const [draft, setDraft] = useState(value);
  return (
    <SmallDialog title="요청사항" onClose={onClose} onDone={() => onApply(draft)}>
      <TextWithChips
        label="가게 요청"
        value={draft.store}
        chips={["덜 맵게", "피클 많이", "소스 따로", "치즈 많이", "잘라 주세요"]}
        onChange={(store) => setDraft((d) => ({ ...d, store }))}
      />
      {delivery && (
        <TextWithChips
          label="배달 요청"
          value={draft.rider}
          chips={["문 앞에 두고 벨", "도착하면 전화", "경비실에 맡기기", "벨 누르지 않기"]}
          onChange={(rider) => setDraft((d) => ({ ...d, rider }))}
        />
      )}
      <div className="field">
        <span className="field__label">수저·포크</span>
        <div className="chips">
          {[
            [false, "안 넣음"],
            [true, "필요"],
          ].map(([v, label]) => (
            <button
              key={String(v)}
              type="button"
              className="chip"
              aria-pressed={draft.utensils === v}
              onClick={() => setDraft((d) => ({ ...d, utensils: v as boolean }))}
            >
              {label}
            </button>
          ))}
        </div>
      </div>
    </SmallDialog>
  );
}

function AmountPicker({
  label,
  value,
  presets,
  onChange,
}: {
  label: string;
  value: number;
  presets: number[];
  onChange: (value: number) => void;
}) {
  return (
    <div className="field">
      <label className="field__label">
        {label}
        <span className="field__amount">
          <input
            className="field__input num"
            inputMode="numeric"
            value={value ? value.toLocaleString("ko-KR") : ""}
            placeholder="0"
            onChange={(e) => onChange(Number(e.target.value.replace(/\D/g, "").slice(0, 7)) || 0)}
          />
          원
        </span>
      </label>
      <div className="chips">
        {presets.map((p) => (
          <button
            key={p}
            type="button"
            className="chip num"
            aria-pressed={value === p}
            onClick={() => onChange(p)}
          >
            {p === 0 ? "없음" : `${p.toLocaleString("ko-KR")}원`}
          </button>
        ))}
      </div>
    </div>
  );
}

/** 할인·배달비. 금액만 받고 합계는 서버 미리 계산이 정한다. */
export function ExtrasDialog({
  value,
  delivery,
  onClose,
  onApply,
}: {
  value: Extras;
  delivery: boolean;
  onClose: () => void;
  onApply: (value: Extras) => void;
}) {
  const [draft, setDraft] = useState(value);
  return (
    <SmallDialog title="할인·배달비" onClose={onClose} onDone={() => onApply(draft)}>
      {delivery && (
        <AmountPicker
          label="배달비"
          value={draft.deliveryFee}
          presets={[0, 1000, 2000, 3000, 4000]}
          onChange={(deliveryFee) => setDraft((d) => ({ ...d, deliveryFee }))}
        />
      )}
      <AmountPicker
        label="할인"
        value={draft.discount}
        presets={[0, 1000, 2000, 3000, 5000]}
        onChange={(discount) => setDraft((d) => ({ ...d, discount }))}
      />
    </SmallDialog>
  );
}
