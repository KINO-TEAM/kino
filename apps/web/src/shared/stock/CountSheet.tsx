import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { ActionButton, TextFieldInput, TextFieldRoot } from "@seed-design/react";
import "./count-sheet.css";

export type CountLine = {
  name: string;
  unit: string;
  expected: number;
  wasted: number;
  reserved: number;
  generation: number;
};

type Input = { basis: string; value: string };
type SheetProps = { lines: CountLine[]; day?: string };
const quantity = (n: number, unit: string) => n.toLocaleString("ko-KR") + " " + unit;

function compare(line: CountLine, drafts: Record<string, Input>) {
  const id = JSON.stringify([line.name, line.unit]);
  const basis = JSON.stringify([line.expected, line.wasted, line.generation, line.reserved]);
  const current = drafts[id];
  const changed = current?.basis === "" || (!!current?.value && current.basis !== basis);
  const value = changed ? "" : (current?.value ?? "");
  const delta = Number(value) - line.expected;
  const valid =
    /^[0-9]+$/.test(value) && Number.isSafeInteger(Number(value)) && Number.isSafeInteger(delta);
  return { id, basis, line, changed, value, delta, valid };
}

function CountDialog({ lines, day, close }: SheetProps & { close: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [values, setValues] = useState<Record<string, Input>>({});
  const [variance, setVariance] = useState(false);
  useEffect(() => {
    const el = dialog.current!;
    if (typeof el.showModal === "function") el.showModal();
    else el.open = true;
    return () => el.close?.();
  }, []);
  useEffect(() => {
    // Never restore a measurement after the ledger changed and then returned to its old value.
    setValues((previous) => {
      const next: Record<string, Input> = {};
      let changed = false;
      for (const line of lines) {
        const row = compare(line, previous);
        if (!previous[row.id]) continue;
        if (row.changed && previous[row.id]?.basis !== "") {
          next[row.id] = { basis: "", value: "" };
          changed = true;
        } else next[row.id] = previous[row.id]!;
      }
      return changed || Object.keys(next).length !== Object.keys(previous).length ? next : previous;
    });
  }, [lines]);
  const rows = lines.map((line) => compare(line, values));
  const checked = rows.filter((r) => r.valid).length;
  const different = rows.filter((r) => r.valid && r.delta !== 0);
  const changedRows = rows.filter((row) => row.changed).length;
  return createPortal(
    <dialog
      ref={dialog}
      className="count-sheet"
      aria-label="마감 실사"
      onCancel={(e) => {
        e.preventDefault();
        e.stopPropagation();
        close();
      }}
    >
      <header>
        <div>
          <strong>{day ? day + " 영업일" : "시연용 재고"}</strong>
          <h2>마감 실사</h2>
        </div>
        <ActionButton type="button" variant="neutralWeak" aria-label="실사 닫기" onClick={close}>
          닫기
        </ActionButton>
      </header>
      <div className="count-overview">
        <p role="status">
          실측{" "}
          <b>
            {checked} / {lines.length}
          </b>{" "}
          · 차이 <b>{different.length}건</b>
          {changedRows > 0 && <span className="count-variance"> · 재입력 {changedRows}건</span>}
        </p>
        <ActionButton
          type="button"
          variant={variance ? "brandSolid" : "neutralWeak"}
          aria-pressed={variance}
          onClick={() => setVariance(!variance)}
        >
          {variance ? "전체 보기" : "차이만 보기"}
        </ActionButton>
      </div>
      <p className="count-intro">
        실측량에는 예약된 재료도 포함하세요. 차이는 실측량에서 예상량을 뺀 값입니다.
      </p>
      <div className="count-scroll">
        <table aria-label="재료별 마감 실사표">
          <thead>
            <tr>
              <th>재료</th>
              <th>예상량</th>
              <th>실측량</th>
              <th>차이</th>
              <th>누적 폐기량</th>
            </tr>
          </thead>
          <tbody>
            {(variance ? different : rows).map(
              ({ id, basis, line, changed, value, delta, valid }) => (
                <tr key={id}>
                  <th scope="row">
                    {line.name}
                    <small>예약 {quantity(line.reserved, line.unit)}</small>
                  </th>
                  <td data-field="예상량">{quantity(line.expected, line.unit)}</td>
                  <td data-field="실측량">
                    <TextFieldRoot>
                      <TextFieldInput
                        inputMode="numeric"
                        autoComplete="off"
                        spellCheck={false}
                        readOnly={variance}
                        aria-label={line.name + " 실측량 (" + line.unit + ")"}
                        aria-invalid={!!value && !valid}
                        value={value}
                        placeholder={"입력 · " + line.unit}
                        onChange={(e) => {
                          const next = e.target.value;
                          setValues((prev) => ({ ...prev, [id]: { basis, value: next } }));
                        }}
                      />
                    </TextFieldRoot>
                  </td>
                  <td
                    data-field="차이"
                    className={
                      valid && delta === 0
                        ? ""
                        : valid || value || changed
                          ? "count-variance"
                          : "count-empty"
                    }
                  >
                    {valid
                      ? (delta > 0 ? "+" : delta < 0 ? "−" : "") +
                        quantity(Math.abs(delta), line.unit)
                      : value
                        ? "0 이상 정수"
                        : changed
                          ? "변경 · 재입력"
                          : "미입력"}
                  </td>
                  <td data-field="누적 폐기량">{quantity(line.wasted, line.unit)}</td>
                </tr>
              ),
            )}
          </tbody>
        </table>
        {variance && !different.length && (
          <p className="count-intro">비교 가능한 재료 중 수량 차이가 없어요.</p>
        )}
      </div>
      <footer>
        확정된 폐기량만 누적합니다. {variance ? "수정하려면 전체 보기를 누르세요. " : ""}입력값은
        비교용이며 닫으면 사라집니다.
      </footer>
    </dialog>,
    document.body,
  );
}

export function CountSheet({ lines, day }: SheetProps) {
  const [active, setActive] = useState(false);
  return (
    <>
      <ActionButton type="button" variant="neutralWeak" onClick={() => setActive(true)}>
        마감 실사
      </ActionButton>
      {active && <CountDialog key={day} lines={lines} day={day} close={() => setActive(false)} />}
    </>
  );
}
