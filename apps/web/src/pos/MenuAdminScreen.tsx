import { ActionButton } from "@seed-design/react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useApi } from "../shared/api/context";
import type { MenuGroup, MenuItem, MenuItemDetail, SaleStatus, Uuid } from "../shared/api/types";
import { formatDelta, formatWon } from "../shared/format";
import { errorMessage, Notice } from "../shared/ui";
import { useSaleWindow } from "./useSaleWindow";
import { PizzaQuote } from "./PizzaQuote";
import { shortGroupName } from "./board";

/** 관리 화면은 사이즈별 분류를 구분해야 한다: "Regular(레귤러) 피자" → "레귤러 피자". */
function adminGroupName(name: string): string {
  const sized = /^[A-Za-z]+\(([^)]*)\)\s*(.*)$/.exec(name);
  return sized ? `${sized[1]} ${sized[2]}`.trim() : shortGroupName(name);
}

type Filter =
  { kind: "group"; id: string } | { kind: "all" } | { kind: "sold_out" } | { kind: "new_group" };
type Draft = { name: string; price: string; groupId: string };
const NEW = "new";

// Keep the same intent across uncertain responses, including edits reverted in this form.
function useRegistration() {
  const keys = useRef(new Map<string, string>());
  const sending = useRef(false);
  return {
    reset: () => keys.current.clear(),
    async submit(body: unknown, send: (key: string) => Promise<void>) {
      if (sending.current) return;
      const input = JSON.stringify(body);
      const key = keys.current.get(input) ?? crypto.randomUUID();
      keys.current.set(input, key);
      sending.current = true;
      try {
        await send(key);
      } finally {
        sending.current = false;
      }
    },
  };
}

/**
 * 메뉴 관리(계약 2·2-1절 조회·등록 + 3-4절 제안 고치기·품절). 분류별 메뉴 표, 이름·가격 고치기,
 * 메뉴·옵션 품절 켜고 끄기, 메뉴 추가. 옵션 그룹 만들기·연결 바꾸기는 아직 없다.
 */
export function MenuAdminScreen({ onChanged }: { onChanged?: () => void }) {
  const api = useApi();
  const saleWindow = useSaleWindow(api.storeId, !api.local);
  const newItem = useRegistration();
  const newGroup = useRegistration();
  const [groups, setGroups] = useState<MenuGroup[]>([]);
  const [items, setItems] = useState<MenuItem[] | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [quoting, setQuoting] = useState(false);
  const [filter, setFilter] = useState<Filter>({ kind: "all" });
  const [query, setQuery] = useState("");
  const [selected, setSelected] = useState<Uuid | typeof NEW | null>(null);
  const [detail, setDetail] = useState<MenuItemDetail | null>(null);
  const [draft, setDraft] = useState<Draft>({ name: "", price: "", groupId: "" });
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<{ ok: boolean; text: string } | null>(null);
  const [groupName, setGroupName] = useState("");
  const [groupNote, setGroupNote] = useState<string | null>(null);

  const load = useCallback(() => {
    Promise.all([api.listMenuGroups(), api.listMenuItems()]).then(
      ([g, i]) => {
        setGroups(g);
        setItems(i);
        setError(null);
      },
      (e: unknown) => setError(e),
    );
  }, [api]);
  useEffect(load, [load]);

  useEffect(() => {
    setNote(null);
    if (!selected || selected === NEW) {
      setDetail(null);
      if (selected === NEW) {
        setDraft({ name: "", price: "", groupId: filter.kind === "group" ? filter.id : "" });
      }
      return;
    }
    let current = true;
    api.getMenuItem(selected).then(
      (d) => {
        if (!current) return;
        setDetail(d);
        setDraft({ name: d.name, price: String(d.price.amount), groupId: d.menu_group_id ?? "" });
      },
      (e: unknown) => current && setError(e),
    );
    return () => {
      current = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [api, selected]);

  const shown = useMemo(
    () =>
      (items ?? []).filter(
        (m) =>
          (filter.kind === "all" ||
            (filter.kind === "sold_out" && m.sale_status === "sold_out") ||
            (filter.kind === "group" && m.menu_group_id === filter.id)) &&
          (!query.trim() || m.name.includes(query.trim())),
      ),
    [items, filter, query],
  );
  const soldOutCount = items?.filter((m) => m.sale_status === "sold_out").length ?? 0;
  const group = filter.kind === "group" ? groups.find((g) => g.id === filter.id) : undefined;
  const groupIndex = group ? groups.indexOf(group) : -1;
  const groupCount = group ? (items ?? []).filter((m) => m.menu_group_id === group.id).length : 0;

  useEffect(() => {
    setGroupNote(null);
    setGroupName(group?.name ?? "");
    // 분류를 바꿀 때만 입력칸을 다시 채운다.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [filter]);

  async function groupAction(run: () => Promise<Filter>) {
    setBusy(true);
    setGroupNote(null);
    try {
      const next = await run();
      setGroups(await api.listMenuGroups());
      setFilter(next);
      onChanged?.();
    } catch (e) {
      setGroupNote(errorMessage(e));
      // Invalidate the open order sheets too. This does not confirm the write.
      onChanged?.();
      load();
    } finally {
      setBusy(false);
    }
  }

  const createGroup = () =>
    newGroup.submit(groupName.trim(), (key) =>
      groupAction(async () => {
        const created = await api.createMenuGroup(groupName.trim(), key);
        return { kind: "group", id: created.id };
      }),
    );
  const renameGroup = () =>
    groupAction(async () => {
      await api.updateMenuGroup(group!.id, group!.version, { name: groupName.trim() });
      return filter;
    });
  const moveGroup = (step: -1 | 1) =>
    groupAction(async () => {
      const other = groups[groupIndex + step]!;
      await api.updateMenuGroup(group!.id, group!.version, { sort_order: other.sort_order });
      await api.updateMenuGroup(other.id, other.version, { sort_order: group!.sort_order });
      return filter;
    });
  const deleteGroup = () =>
    groupAction(async () => {
      await api.deleteMenuGroup(group!.id, group!.version);
      return { kind: "all" };
    });

  function replace(next: MenuItem) {
    setItems((prev) => prev?.map((m) => (m.id === next.id ? next : m)) ?? prev);
    if (detail?.id === next.id) setDetail({ ...detail, ...next });
    onChanged?.();
  }

  async function toggleSale(item: MenuItem) {
    const due = item.sale_status === "on_sale" ? saleWindow.deadline() : null;
    if (due !== null && !(due > Date.now())) {
      setNote({ ok: false, text: "판매 재개 확인 시각을 다시 선택하세요." });
      return;
    }
    setBusy(true);
    try {
      const updated = await api.updateMenuItem(item.id, item.version, {
        sale_status: item.sale_status === "on_sale" ? "sold_out" : "on_sale",
      });
      replace(updated);
      saleWindow.remember(updated, due);
    } catch (e) {
      setNote({ ok: false, text: errorMessage(e) });
      load();
    } finally {
      setBusy(false);
    }
  }

  async function toggleOption(groupId: Uuid, optionId: Uuid, status: SaleStatus) {
    if (!detail) return;
    setBusy(true);
    try {
      const group = await api.setOptionSaleStatus(
        groupId,
        optionId,
        status === "on_sale" ? "sold_out" : "on_sale",
      );
      setDetail({
        ...detail,
        option_groups: detail.option_groups.map((g) => (g.id === group.id ? group : g)),
      });
    } catch (e) {
      setNote({ ok: false, text: errorMessage(e) });
    } finally {
      setBusy(false);
    }
  }

  async function save() {
    const amount = Number(draft.price.replace(/\D/g, ""));
    const body = {
      name: draft.name.trim(),
      price: { amount, currency: "KRW" as const },
      menu_group_id: draft.groupId || null,
    };
    if (selected === NEW) {
      return newItem.submit(body, async (key) => {
        setBusy(true);
        setNote(null);
        try {
          const created = await api.createMenuItem(body, key);
          setItems((prev) => [...(prev ?? []).filter((row) => row.id !== created.id), created]);
          setSelected(created.id);
          onChanged?.();
        } catch (e) {
          setNote({ ok: false, text: errorMessage(e) });
          onChanged?.();
          // The write may have committed. Keep this form's key even if the refresh fails.
          try {
            setItems(await api.listMenuItems());
          } catch (refreshError) {
            setError(refreshError);
          }
        } finally {
          setBusy(false);
        }
      });
    }
    setBusy(true);
    setNote(null);
    try {
      if (detail) {
        replace(await api.updateMenuItem(detail.id, detail.version, body));
        setNote({ ok: true, text: "저장됨" });
      }
    } catch (e) {
      setNote({ ok: false, text: errorMessage(e) });
    } finally {
      setBusy(false);
    }
  }

  const dirty =
    selected === NEW
      ? Boolean(draft.name.trim() && draft.price)
      : Boolean(
          detail &&
          (draft.name !== detail.name ||
            Number(draft.price.replace(/\D/g, "")) !== detail.price.amount ||
            draft.groupId !== (detail.menu_group_id ?? "")),
        );

  return (
    <div className="admin">
      <nav className="rail" aria-label="메뉴 분류">
        <button
          type="button"
          className="rail__btn"
          aria-pressed={filter.kind === "all"}
          onClick={() => setFilter({ kind: "all" })}
        >
          전체 <span className="num">{items?.length ?? 0}</span>
        </button>
        <button
          type="button"
          className="rail__btn rail__btn--warn"
          aria-pressed={filter.kind === "sold_out"}
          onClick={() => setFilter({ kind: "sold_out" })}
        >
          품절 <span className="num">{soldOutCount}</span>
        </button>
        <button
          type="button"
          className="rail__btn rail__btn--add"
          aria-pressed={filter.kind === "new_group"}
          disabled={busy || filter.kind === "new_group"}
          onClick={() => {
            newGroup.reset();
            setGroupName("");
            setGroupNote(null);
            setFilter({ kind: "new_group" });
          }}
        >
          + 분류
        </button>
        {groups.map((g) => (
          <button
            key={g.id}
            type="button"
            className="rail__btn"
            aria-pressed={filter.kind === "group" && filter.id === g.id}
            onClick={() => setFilter({ kind: "group", id: g.id })}
          >
            {adminGroupName(g.name)}{" "}
            <span className="num">
              {items?.filter((m) => m.menu_group_id === g.id).length ?? 0}
            </span>
          </button>
        ))}
      </nav>

      <section className="orders__list" aria-label="메뉴 목록">
        <header className="orders__head">
          <h2 className="orders__title">메뉴 관리</h2>
          <ActionButton
            disabled={busy || !items?.length || dirty}
            variant="neutralWeak"
            size="small"
            onClick={() => setQuoting(true)}
          >
            피자 가격 견적
          </ActionButton>
          {quoting && items && (
            <PizzaQuote
              key={api.storeId}
              items={items}
              groups={groups}
              close={() => setQuoting(false)}
            />
          )}
          <label className="cust__field cust__field--inline">
            <input
              className="cust__input"
              value={query}
              placeholder="메뉴 이름"
              aria-label="메뉴 찾기"
              onChange={(e) => setQuery(e.target.value)}
            />
          </label>
          <ActionButton
            variant="brandSolid"
            size="small"
            disabled={busy || selected === NEW}
            onClick={() => {
              newItem.reset();
              setDraft({ name: "", price: "", groupId: filter.kind === "group" ? filter.id : "" });
              setNote(null);
              setSelected(NEW);
            }}
          >
            메뉴 추가
          </ActionButton>
        </header>
        {saleWindow.controls}
        {(filter.kind === "new_group" || group) && (
          <form
            className="gbar"
            aria-label={group ? "분류 고치기" : "분류 만들기"}
            onSubmit={(e) => {
              e.preventDefault();
              void (group ? renameGroup() : createGroup());
            }}
          >
            <span className="gbar__label">{group ? "분류" : "새 분류"}</span>
            <input
              className="cust__input gbar__input"
              value={groupName}
              maxLength={40}
              placeholder="예: 알뜰셋트"
              aria-label="분류 이름"
              autoFocus={!group}
              onChange={(e) => setGroupName(e.target.value)}
            />
            <button
              type="submit"
              className="gbar__btn gbar__btn--main"
              disabled={
                (api.local && !!group) ||
                busy ||
                !groupName.trim() ||
                groupName.trim() === group?.name
              }
            >
              {group ? "이름 저장" : "만들기"}
            </button>
            {group && (
              <>
                <button
                  type="button"
                  className="gbar__btn"
                  disabled={api.local || busy || groupIndex <= 0}
                  onClick={() => void moveGroup(-1)}
                >
                  ▲ 위로
                </button>
                <button
                  type="button"
                  className="gbar__btn"
                  disabled={api.local || busy || groupIndex >= groups.length - 1}
                  onClick={() => void moveGroup(1)}
                >
                  ▼ 아래로
                </button>
                <button
                  type="button"
                  className="gbar__btn gbar__btn--danger"
                  disabled={api.local || busy || groupCount > 0}
                  title={groupCount > 0 ? "메뉴를 옮긴 뒤 지울 수 있어요" : undefined}
                  onClick={() => void deleteGroup()}
                >
                  분류 지우기
                </button>
              </>
            )}
            {groupNote && <span className="gbar__note">{groupNote}</span>}
          </form>
        )}
        {error ? (
          <div className="pad-sm">
            <Notice tone="error">{errorMessage(error)}</Notice>
          </div>
        ) : null}
        <div className="table-wrap">
          <table className="otable">
            <thead>
              <tr>
                <th>메뉴</th>
                <th>분류</th>
                <th className="num">가격</th>
                <th className="num">옵션</th>
                <th>판매</th>
              </tr>
            </thead>
            <tbody>
              {shown.map((m) => (
                <tr
                  key={m.id}
                  className="otable__row"
                  aria-selected={m.id === selected}
                  data-sold-out={m.sale_status === "sold_out" || undefined}
                  tabIndex={0}
                  onClick={() => setSelected(m.id)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter") setSelected(m.id);
                  }}
                >
                  <td className="ctable__name">{m.name}</td>
                  <td className="muted">
                    {adminGroupName(groups.find((g) => g.id === m.menu_group_id)?.name ?? "기타")}
                  </td>
                  <td className="num">{formatWon(m.price)}</td>
                  <td className="num">{m.option_group_ids.length || ""}</td>
                  <td>
                    <button
                      type="button"
                      className="sale"
                      aria-pressed={m.sale_status === "sold_out"}
                      aria-label={`${m.name} ${m.sale_status === "on_sale" ? "품절로 바꾸기" : "판매로 바꾸기"}`}
                      disabled={
                        api.local || busy || (m.sale_status === "on_sale" && saleWindow.invalid)
                      }
                      onClick={(e) => {
                        e.stopPropagation();
                        void toggleSale(m);
                      }}
                    >
                      {m.sale_status === "on_sale" ? "판매" : "품절"}
                    </button>
                    {saleWindow.hint(m)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section className="orders__detail" aria-label="메뉴 상세">
        {selected === null ? null : (
          <article className="receipt">
            <header className="receipt__head">
              <span className="receipt__turn">
                {selected === NEW ? "새 메뉴" : (detail?.name ?? "")}
              </span>
              {detail && (
                <span className="receipt__when muted">
                  v{detail.version} · 옵션 그룹 {detail.option_groups.length}
                </span>
              )}
            </header>
            <form
              className="cnew"
              onSubmit={(e) => {
                e.preventDefault();
                void save();
              }}
            >
              <label className="cnew__row">
                <span className="cnew__label">이름</span>
                <input
                  className="cnew__input"
                  value={draft.name}
                  maxLength={40}
                  onChange={(e) => setDraft((d) => ({ ...d, name: e.target.value }))}
                />
              </label>
              <label className="cnew__row">
                <span className="cnew__label">가격</span>
                <input
                  className="cnew__input num"
                  inputMode="numeric"
                  value={
                    draft.price
                      ? Number(draft.price.replace(/\D/g, "")).toLocaleString("ko-KR")
                      : ""
                  }
                  onChange={(e) =>
                    setDraft((d) => ({
                      ...d,
                      price: e.target.value.replace(/\D/g, "").slice(0, 7),
                    }))
                  }
                />
              </label>
              <label className="cnew__row">
                <span className="cnew__label">분류</span>
                <select
                  className="cnew__input"
                  value={draft.groupId}
                  onChange={(e) => setDraft((d) => ({ ...d, groupId: e.target.value }))}
                >
                  <option value="">기타</option>
                  {groups.map((g) => (
                    <option key={g.id} value={g.id}>
                      {adminGroupName(g.name)}
                    </option>
                  ))}
                </select>
              </label>
              <div className="cnew__actions">
                {note && (
                  <span className={note.ok ? "muted" : "cnew__error"} role="status">
                    {note.text}
                  </span>
                )}
                <ActionButton
                  type="submit"
                  variant={selected === NEW ? "brandSolid" : "neutralWeak"}
                  size="medium"
                  disabled={(api.local && selected !== NEW) || !dirty || busy}
                >
                  {selected === NEW ? "등록" : "저장"}
                </ActionButton>
              </div>
            </form>
            {detail?.option_groups.map((g) => (
              <section key={g.id} className="ogroup" aria-label={g.name}>
                <h3 className="cinfo__sub">
                  {g.name}{" "}
                  <span className="muted">
                    {g.min_select > 0 ? "필수" : "선택"} {g.min_select}~{g.max_select}
                  </span>
                </h3>
                <ul className="olist">
                  {g.options.map((o) => (
                    <li
                      key={o.id}
                      className="olist__row"
                      data-sold-out={o.sale_status === "sold_out" || undefined}
                    >
                      <span className="olist__name">{o.name}</span>
                      <span className="num muted">{formatDelta(o.price_delta)}</span>
                      <button
                        type="button"
                        className="sale"
                        aria-pressed={o.sale_status === "sold_out"}
                        aria-label={`${o.name} ${o.sale_status === "on_sale" ? "품절로 바꾸기" : "판매로 바꾸기"}`}
                        disabled={api.local || busy}
                        onClick={() => void toggleOption(g.id, o.id, o.sale_status)}
                      >
                        {o.sale_status === "on_sale" ? "판매" : "품절"}
                      </button>
                    </li>
                  ))}
                </ul>
              </section>
            ))}
          </article>
        )}
      </section>
    </div>
  );
}
