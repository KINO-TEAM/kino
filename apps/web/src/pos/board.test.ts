import { describe, expect, it } from "vitest";
import { createApiClient } from "../shared/api/client";
import { createMockServer, MOCK_STORE_ID } from "../shared/api/mock/server";
import { baseName, buildBoard, shortGroupName } from "./board";

describe("메뉴판 묶기(화면 표시만)", () => {
  it("이름과 분류를 짧게 쓴다", () => {
    expect(shortGroupName("Regular(레귤러) 피자")).toBe("피자");
    expect(shortGroupName("반반피자(내맘대로2가지맛)")).toBe("반반피자");
    expect(shortGroupName("알뜰셋트 메뉴")).toBe("알뜰셋트");
    expect(baseName("포테이토베이컨피자(R)")).toBe("포테이토베이컨");
    expect(baseName("반반피자(L)")).toBe("반반피자");
  });

  it("R·L·F 피자 57개를 19칸으로 묶고, 각 사이즈는 원래 메뉴 그대로 둔다", async () => {
    const server = createMockServer();
    const api = createApiClient({
      baseUrl: "",
      storeId: MOCK_STORE_ID,
      token: "t",
      fetch: server.fetch,
    });
    const items = await api.listMenuItems();
    const board = buildBoard(await api.listMenuGroups(), items);
    const pizza = board.find((c) => c.label === "피자")!;
    expect(pizza.tiles).toHaveLength(19);
    expect(pizza.tiles[0]!.variants.map((v) => v.size)).toEqual(["R", "L", "F"]);
    expect(board.some((c) => c.label.includes("라지"))).toBe(false);
    const total = board.reduce((n, c) => n + c.tiles.reduce((m, t) => m + t.variants.length, 0), 0);
    expect(total).toBe(items.length);
  });
});
