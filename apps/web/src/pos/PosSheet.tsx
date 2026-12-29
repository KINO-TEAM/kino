import {
  ActionButton,
  DialogBackdrop,
  DialogBody,
  DialogContent,
  DialogHeader,
  DialogPositioner,
  DialogRoot,
  DialogTitle,
} from "@seed-design/react";
import type { ReactNode } from "react";
import { Icon } from "../shared/ui";

type Props = {
  className: string;
  titleId: string;
  title: string;
  onClose: () => void;
  closeButton: { size: "small" | "medium"; disabled?: boolean } | { label: string };
  children: ReactNode;
};

export function PosSheet({ className, titleId, title, onClose, closeButton, children }: Props) {
  return (
    <DialogRoot
      open
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
    >
      <DialogBackdrop />
      <DialogPositioner>
        <DialogContent className={`sheet ${className}`} aria-labelledby={titleId}>
          <DialogHeader className="sheet__header">
            <DialogTitle id={titleId}>{title}</DialogTitle>
            {"label" in closeButton ? (
              <button
                className="icon-btn"
                type="button"
                aria-label={closeButton.label}
                onClick={onClose}
              >
                <Icon name="close" />
              </button>
            ) : (
              <ActionButton
                size={closeButton.size}
                disabled={closeButton.disabled}
                variant="neutralWeak"
                onClick={onClose}
              >
                닫기
              </ActionButton>
            )}
          </DialogHeader>
          <DialogBody className="sheet__body">{children}</DialogBody>
        </DialogContent>
      </DialogPositioner>
    </DialogRoot>
  );
}

/** 옵션·고객·요청 창은 별도 본문과 하단 조작 영역을 유지한다. */
export function SheetTitleBar({
  id,
  onClose,
  children,
}: {
  id: string;
  onClose: () => void;
  children: ReactNode;
}) {
  return (
    <DialogHeader className="sheet__header">
      <DialogTitle id={id} className="sheet__title">
        {children}
      </DialogTitle>
      <button type="button" className="icon-btn" aria-label="닫기" onClick={onClose}>
        <Icon name="close" size={24} />
      </button>
    </DialogHeader>
  );
}
