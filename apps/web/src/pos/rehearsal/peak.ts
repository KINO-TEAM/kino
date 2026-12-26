// One synthetic observation. All times are whole minutes on the rehearsal clock.
export const stages = ["제조", "오븐", "포장"] as const;
export type LoadTicket = {
  store: string;
  order: string;
  version: number;
  stage: (typeof stages)[number] | "종료";
  pies: number;
  since: number;
};

export function loadAt(store: string, observed: number, tickets: readonly LoadTicket[]) {
  const versions = new Map<string, Map<number, LoadTicket>>();
  const latest = new Map<string, LoadTicket>();
  for (const ticket of tickets) {
    if (ticket.store !== store) continue;
    const { order, version, pies, since, stage } = ticket;
    if (
      !order ||
      ![version, pies, since, observed].every((n) => Number.isSafeInteger(n) && n >= 0) ||
      since > observed
    )
      throw Error("합성 주문과 시각을 확인해 주세요.");
    // A newer ticket must not conceal a conflicting replay of an earlier version.
    const history = versions.get(order) ?? new Map<number, LoadTicket>();
    const prior = history.get(version);
    if (prior && (prior.pies !== pies || prior.since !== since || prior.stage !== stage))
      throw Error("같은 주문 버전의 내용이 달라요.");
    history.set(version, ticket);
    versions.set(order, history);
    const old = latest.get(order);
    if (!old || version > old.version) latest.set(order, ticket);
  }
  const empty = () => ({ pies: 0, wait: 0 });
  const load = { 제조: empty(), 오븐: empty(), 포장: empty() };
  for (const { stage, pies, since } of latest.values()) {
    if (stage === "종료" || !pies) continue;
    load[stage].pies += pies;
    load[stage].wait = Math.max(load[stage].wait, observed - since);
  }
  return load;
}

export function notice(input: {
  load: ReturnType<typeof loadAt>;
  threshold: number | null;
  now: number;
  observed: number;
  validFor: number;
  declined: boolean;
  required: readonly string[];
  peak: boolean;
  ordinary: readonly string[];
}) {
  const { threshold, now, observed, validFor, declined, load } = input;
  const pies = stages.reduce((n, stage) => n + load[stage].pies, 0);
  const fresh = now >= observed && now - observed < validFor;
  return {
    suggest: threshold !== null && threshold > 0 && pies >= threshold && !declined && fresh,
    alerts: [...new Set([...input.required, ...(input.peak || !fresh ? [] : input.ordinary)])],
  };
}
