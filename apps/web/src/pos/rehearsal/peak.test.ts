import { expect, it } from "vitest";
import { loadAt, notice, type LoadTicket } from "./peak";

const pie: LoadTicket = { store: "A", order: "42", version: 1, stage: "제조", pies: 2, since: 3 };
it("매장 안에서 같은 주문의 최신 단계만 세고 가장 긴 대기를 표시한다", () => {
  const newer = { ...pie, version: 2, stage: "오븐" as const, since: 6 };
  expect(
    loadAt("A", 10, [
      newer,
      pie,
      newer,
      { ...pie, store: "B" },
      { ...pie, order: "43", pies: 3 },
      { ...pie, order: "44", pies: 1, since: 2 },
    ]),
  ).toEqual({
    제조: { pies: 4, wait: 8 },
    오븐: { pies: 2, wait: 4 },
    포장: { pies: 0, wait: 0 },
  });
  expect(loadAt("A", 10, [{ ...newer, stage: "종료" }, pie]).제조.pies).toBe(0);
  expect(() => loadAt("A", 10, [pie, { ...pie, pies: 3 }])).toThrow();
});
it("필수 알림만 남기고 오래된 근거와 설정 미달·거절·만료 제안을 숨긴다", () => {
  const input = {
    load: loadAt("A", 10, [pie]),
    threshold: 2,
    peak: true,
    ordinary: ["일반"],
    now: 10,
    observed: 10,
    validFor: 3,
    declined: false,
    required: ["미접수", "미접수", "배차 실패"],
  };
  expect(notice(input).suggest).toBe(true);
  for (const edit of [
    { threshold: null },
    { threshold: 3 },
    { declined: true },
    { now: 13 },
    { now: 9 },
  ]) {
    expect(notice({ ...input, ...edit })).toEqual({
      suggest: false,
      alerts: ["미접수", "배차 실패"],
    });
  }
});

it("피크에는 일반 제안을 걸러내고 같은 알림은 한 번만 보인다", () => {
  const base = {
    load: loadAt("A", 10, [pie]),
    threshold: null,
    now: 10,
    observed: 10,
    validFor: 3,
    declined: false,
    required: ["미접수"],
    ordinary: ["정리 제안", "정리 제안"],
  };
  expect(notice({ ...base, peak: true }).alerts).toEqual(["미접수"]);
  expect(notice({ ...base, peak: false }).alerts).toEqual(["미접수", "정리 제안"]);
});

it("종료된 주문의 이전 버전 충돌도 수신 순서와 무관하게 거부한다", () => {
  const conflict = { ...pie, pies: 3 };
  const ended: LoadTicket = { ...pie, version: 2, stage: "종료" };
  for (const order of [
    [pie, conflict, ended],
    [pie, ended, conflict],
    [conflict, pie, ended],
    [conflict, ended, pie],
    [ended, pie, conflict],
    [ended, conflict, pie],
  ]) {
    expect(() => loadAt("A", 10, order)).toThrow("같은 주문 버전");
    const duplicate = order.map((row) => (row === conflict ? { ...pie } : row));
    const foreign = order.map((row) => (row === conflict ? { ...row, store: "B" } : row));
    expect(loadAt("A", 10, duplicate)).toEqual(loadAt("A", 10, []));
    expect(loadAt("A", 10, foreign)).toEqual(loadAt("A", 10, []));
  }
});
