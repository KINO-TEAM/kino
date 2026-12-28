import {
  ActionButton,
  DialogRoot,
  DialogBackdrop,
  DialogPositioner,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogBody,
} from "@seed-design/react";
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { useApi } from "../shared/api/context";
import type { MenuItem } from "../shared/api/types";
import hours from "../../../../fixtures/mvp/store-hours.json";
import "./opening-stock.css";

type List = { items: MenuItem[]; groups: Map<string, string> };
type Props = { changed: () => void };

export function OpeningStock({ changed }: Props) {
  const api = useApi();
  if (api.local || api.storeId !== hours.mock.storeId || api.connection) return null;
  return <OpeningList changed={changed} />;
}

function OpeningList({ changed }: Props) {
  const api = useApi();
  const [list, setList] = useState<List | null>(null);
  const [open, show] = useState(false);
  const [selected, select] = useState<string[]>([]);
  const [busy, wait] = useState(false);
  const [error, fail] = useState("");
  const [attempt, reload] = useState(0);
  const active = useRef(0);
  const sending = useRef(false);
  useLayoutEffect(() => {
    const request = ++active.current;
    sending.current = false;
    show(false);
    wait(false);
    setList(null);
    select([]);
    fail("");
    Promise.all([api.listMenuItems(), api.listMenuGroups()]).then(
      ([items, groups]) => {
        if (request === active.current)
          setList({
            items: items.filter((i) => i.sale_status === "sold_out"),
            groups: new Map(groups.map((g) => [g.id, g.name])),
          });
      },
      () => {
        if (request === active.current) fail("품절 목록을 불러오지 못했어요.");
      },
    );
    return () => {
      active.current++;
    };
  }, [api, attempt]);
  useEffect(() => {
    // Refresh an unattended home screen at the mock store's next business-day boundary.
    const current = Date.now();
    const today = new Date(current + 9 * 3600000).toISOString().slice(0, 10);
    const end = Date.parse(today + "T" + hours.mock.cutoff + ":00+09:00");
    const timer = window.setTimeout(
      () => reload((n) => n + 1),
      end - current + (end <= current ? 86400000 : 0),
    );
    return () => clearTimeout(timer);
  }, [attempt]);
  async function resume() {
    if (!list || sending.current || !selected.length) return;
    const request = active.current;
    const chosen = list.items.filter((i) => selected.includes(i.id));
    sending.current = true;
    wait(true);
    fail("");
    let sent = false;
    try {
      const latest = await api.listMenuItems();
      if (request !== active.current) return;
      const current = latest.filter((i) => i.sale_status === "sold_out");
      if (
        chosen.some((row) => !current.some((i) => i.id === row.id && i.version === row.version))
      ) {
        setList({ ...list, items: current });
        fail("품절 목록이 변경됐어요. 다시 선택하세요.");
        return;
      }
      for (const row of chosen) {
        if (request !== active.current) return;
        sent = true;
        const next = await api.updateMenuItem(row.id, row.version, { sale_status: "on_sale" });
        if (
          next.id !== row.id ||
          next.version !== row.version + 1 ||
          next.sale_status !== "on_sale"
        )
          throw new Error();
      }
      if (request === active.current) {
        setList({ ...list, items: current.filter((i) => !selected.includes(i.id)) });
        show(false);
      }
    } catch {
      if (request !== active.current) return;
      try {
        const items = await api.listMenuItems();
        if (request !== active.current) return;
        setList({ ...list, items: items.filter((i) => i.sale_status === "sold_out") });
        fail("처리를 멈췄어요. 다시 조회한 품절 목록에서 결과를 확인하세요.");
      } catch {
        if (request !== active.current) return;
        show(false);
        setList(null);
        fail("판매 재개 결과를 조회하지 못했어요.");
      }
    } finally {
      if (request === active.current) {
        sending.current = false;
        wait(false);
        select([]);
        if (sent) changed();
      }
    }
  }
  if (!list)
    return error ? (
      <div role="alert">
        {error}{" "}
        <ActionButton size="small" onClick={() => reload((n) => n + 1)}>
          다시 조회
        </ActionButton>
      </div>
    ) : null;
  if (!list.items.length && !open) return null;
  const close = () => {
    if (!sending.current) {
      show(false);
      select([]);
      fail("");
    }
  };
  return (
    <>
      <div className="opening-line">
        <strong>영업 시작 · 연습 매장</strong>
        <ActionButton size="small" variant="neutralWeak" onClick={() => show(true)}>
          품절 {list.items.length}개 확인
        </ActionButton>
      </div>
      {open && (
        <DialogRoot
          open
          onOpenChange={(v) => {
            if (!v) close();
          }}
        >
          <DialogBackdrop />
          <DialogPositioner>
            <DialogContent className="sheet opening-sheet" aria-labelledby="opening-title">
              <DialogHeader className="sheet__header">
                <DialogTitle id="opening-title">영업 시작 · 품절 메뉴</DialogTitle>
                <ActionButton size="small" disabled={busy} variant="neutralWeak" onClick={close}>
                  닫기
                </ActionButton>
              </DialogHeader>
              <DialogBody className="sheet__body">
                <p>재료를 확인하고 다시 판매할 메뉴만 선택하세요.</p>
                {error && <p role="alert">{error}</p>}
                <div className="opening-items">
                  {list.items.map((row) => (
                    <label key={row.id}>
                      <input
                        type="checkbox"
                        disabled={busy}
                        checked={selected.includes(row.id)}
                        onChange={(e) =>
                          select(
                            e.target.checked
                              ? [...selected, row.id]
                              : selected.filter((id) => id !== row.id),
                          )
                        }
                      />
                      <span>{row.name}</span>
                      <small>{list.groups.get(row.menu_group_id ?? "") ?? "기타"}</small>
                    </label>
                  ))}
                </div>
                <ActionButton
                  variant="brandSolid"
                  disabled={busy || !selected.length}
                  onClick={() => void resume()}
                >
                  {busy ? "확인 중…" : "선택 " + selected.length + "개 판매 재개"}
                </ActionButton>
              </DialogBody>
            </DialogContent>
          </DialogPositioner>
        </DialogRoot>
      )}
    </>
  );
}
