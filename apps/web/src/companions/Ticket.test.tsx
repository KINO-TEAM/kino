import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import shift from "../../../../fixtures/mvp/shift.json";
import { Ticket, count, numberOf } from "./Ticket";

it("피자 판수와 분리 포장, 콜라를 보여 주고 원문을 제외한다", () => {
  render(<Ticket order={{ id: "phone", status: "started", at: 0 }} now={840000} />);
  const ticket = screen.getByRole("article", { name: "#41 주문" });
  for (const text of [
    "14분 경과",
    "조리 중",
    "불고기피자 R",
    "2판",
    "분리 포장",
    "콜라 500mL 2병",
  ]) {
    expect(ticket).toHaveTextContent(text);
  }
  expect(ticket).not.toHaveTextContent(shift.pos.phone.request.store_request);
});

it("기사 요청 대신 정해진 음식 요청만 보여 준다", () => {
  render(<Ticket order={{ id: "courier", status: "queued", at: 0 }} now={0} />);
  const ticket = screen.getByRole("article", { name: "#43 주문" });
  expect(ticket).toHaveTextContent("여덟 조각");
  expect(ticket).not.toHaveTextContent(shift.pos.courier.request.rider_request);
});

it("중복된 외부 ID로 주문을 합치거나 사이드와 토핑을 판수로 세지 않는다", () => {
  const ids = Object.keys({ ...shift.pos, ...shift.external });
  expect(new Set(ids.map(numberOf)).size).toBe(7);
  expect(ids.reduce((n, id) => n + count(id), 0)).toBe(8);
});

it.each(["ready", "cancelled"] as const)("처리 이력(%s)은 경과 시간을 숨긴다", (status) => {
  const order = { id: "phone", status, at: 0 };
  const { rerender } = render(<Ticket order={order} now={60000} />);
  rerender(<Ticket order={order} now={120000} />);
  expect(screen.getByRole("article")).not.toHaveTextContent("분 경과");
});
