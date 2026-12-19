import { expect, it } from "vitest";
import { createApiClient } from "../shared/api/client";
import { createMockServer, MOCK_STORE_ID } from "../shared/api/mock/server";
import { pizzaChoices } from "./pizzaChoices";

function setup() {
  const mock = createMockServer();
  const api = createApiClient({
    baseUrl: "",
    storeId: MOCK_STORE_ID,
    token: "dev",
    fetch: mock.fetch,
  });
  return { api, links: mock.pizzaSets };
}

it("메뉴·그룹·옵션명을 변경해도 같은 ID로 단품과 세트를 양방향 연결한다", async () => {
  const { api, links } = setup();
  const items = await api.listMenuItems();
  const pizza = items.find((i) => i.name === "콤비네이션피자(L)")!;
  const set = items.find((i) => i.name === "4인셋트")!;
  const flavor = (await api.getMenuItem(set.id)).option_groups
    .flatMap((g) => g.options)
    .find((o) => o.name === "콤비네이션피자")!;
  const renamed = items.map((i) => ({ ...i, name: "새 이름" }));
  const load = async (id: string) => {
    const item = await api.getMenuItem(id);
    return {
      ...item,
      name: "새 이름",
      option_groups: item.option_groups.map((g) => ({
        ...g,
        name: "분류",
        options: g.options.map((o) => ({ ...o, name: "선택" })),
      })),
    };
  };
  const choices = await pizzaChoices(await load(pizza.id), renamed, {}, load, links);
  expect(choices.find((c) => c.item.id === set.id)?.flavorId).toBe(flavor.id);
  const reverse = await pizzaChoices(await load(set.id), renamed, { [flavor.id]: 1 }, load, links);
  expect(reverse[0]?.item.id).toBe(pizza.id);
});

it("등록되지 않은 동명 메뉴와 품절된 맛은 연결하지 않는다", async () => {
  const { api, links } = setup();
  const items = await api.listMenuItems();
  const pizza = await api.getMenuItem(items.find((i) => i.name === "불고기피자(L)")!.id);
  const set = items.find((i) => i.name === "4인셋트")!;
  expect(await pizzaChoices({ ...pizza, id: "other" }, items, {}, api.getMenuItem, links)).toEqual(
    [],
  );
  const load = async (id: string) => {
    const item = await api.getMenuItem(id);
    for (const g of item.option_groups)
      for (const o of g.options) if (o.name === "불고기피자") o.sale_status = "sold_out";
    return item;
  };
  expect(await pizzaChoices(pizza, [pizza, set], {}, load, links)).toEqual([]);
});

it("연습용 연결표가 없으면 이름이 같아도 세트를 제안하지 않는다", async () => {
  const { api } = setup();
  const items = await api.listMenuItems();
  const pizza = await api.getMenuItem(items.find((i) => i.name === "불고기피자(L)")!.id);
  expect(await pizzaChoices(pizza, items, {}, api.getMenuItem, undefined)).toEqual([]);
});

it("피자뉴스 시드의 17개 맛을 크기별로 등록한 여섯 세트와 연결한다", async () => {
  const { api, links } = setup();
  const items = await api.listMenuItems();
  const expected = {
    R: ["3인셋트", "B형셋트"],
    L: ["4인셋트", "5인셋트", "A형셋트"],
    F: ["패밀리셋트"],
  };
  const byId = new Map(items.map((i) => [i.id, i]));
  const flavorGroup = (await api.getMenuItem(links.sizes.L.setIds[0]!)).option_groups.find(
    (g) => g.id === links.flavorGroupId,
  )!;
  expect(links.flavors).toHaveLength(17);
  expect(new Set(links.flavors.map((f) => f.optionId))).toEqual(
    new Set(flavorGroup.options.map((o) => o.id)),
  );
  for (const size of ["R", "L", "F"] as const) {
    const { setIds, toppingGroupId } = links.sizes[size];
    expect(setIds.map((id) => byId.get(id)?.name)).toEqual(expected[size]);
    for (const id of setIds)
      expect(byId.get(id)?.option_group_ids).toEqual(
        expect.arrayContaining([toppingGroupId, links.flavorGroupId]),
      );
    for (const link of links.flavors) {
      const pizza = byId.get(link[size])!;
      const flavor = flavorGroup.options.find((o) => o.id === link.optionId)!;
      expect(pizza.name).toBe(flavor.name + "(" + size + ")");
      expect(pizza.option_group_ids).toContain(toppingGroupId);
    }
  }
});
