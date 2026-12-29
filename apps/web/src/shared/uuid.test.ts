import { expect, it } from "vitest";
import { isCanonicalUuid } from "./uuid";

it("표준 소문자 식별자만 허용하고 배열을 문자열로 변환하지 않는다", () => {
  const id = "0193f0d1-4567-7890-8234-56789abcdef0";
  expect(isCanonicalUuid(id)).toBe(true);
  for (const bad of [id.toUpperCase(), id.replaceAll("-", ""), " " + id, [id], null, 1]) {
    expect(isCanonicalUuid(bad)).toBe(false);
  }
});
