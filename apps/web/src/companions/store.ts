import { apply, decode, seed, type Action, type State } from "./model";

const key = "kino.companions.practice.v1";
type Command = Action | "reset";
export interface PracticePort {
  read(): Promise<State>;
  commit(expected: State | null, command: Command): Promise<State>;
  subscribe(refresh: () => void): () => void;
}

export function update(raw: string | null, expected?: State | null, command?: Command) {
  if (command === "reset" && !expected && raw !== null) {
    let intact = false;
    try {
      decode(raw);
      intact = true;
    } catch {
      /* explicit recovery of invalid data */
    }
    if (intact) throw new Error("다른 창에서 이미 복구했습니다.");
  }
  const current = raw === null || (!expected && command === "reset") ? null : decode(raw);
  if (
    command &&
    (expected
      ? current?.epoch !== expected.epoch || current?.rev !== expected.rev
      : command !== "reset")
  )
    throw new Error("다른 창에서 변경했습니다. 최신 전표를 확인하세요.");
  if (!command && current) return current;
  const next =
    current && command && command !== "reset"
      ? apply(current, command, Date.now())
      : seed(Date.now(), crypto.randomUUID());
  const encoded = JSON.stringify(next);
  decode(encoded);

  return next;
}

// Keep validation and the write in the same readwrite transaction across renderers.
function transact(expected?: State | null, command?: Command): Promise<State> {
  return navigator.locks.request(
    key,
    () =>
      new Promise<State>((resolve, reject) => {
        const open = indexedDB.open(key, 1);
        open.onupgradeneeded = () => open.result.createObjectStore("practice");
        open.onerror = () => reject(open.error);
        open.onblocked = () => {
          open.onsuccess = () => open.result.close();
          reject(new Error("연습 저장소가 사용 중입니다."));
        };
        open.onsuccess = () => {
          const db = open.result;
          try {
            const tx = db.transaction("practice", "readwrite");
            const table = tx.objectStore("practice");
            const read = table.get("state");
            let next: State;
            tx.onabort = () => reject(tx.error);
            tx.oncomplete = () => {
              resolve(next);
              if (command) {
                const signal = new BroadcastChannel(key);
                signal.postMessage("refresh");
                signal.close();
              }
            };
            read.onsuccess = () => {
              try {
                const raw = read.result === undefined ? null : read.result;
                next = update(raw, expected, command);
                if (command || raw === null) table.put(JSON.stringify(next), "state");
              } catch (error) {
                tx.abort();
                reject(error);
              }
            };
          } catch (error) {
            reject(error);
          } finally {
            db.close();
          }
        };
      }),
  );
}

export const practice: PracticePort = {
  read: () => transact(),
  commit: (expected, command) => transact(expected, command),
  subscribe(refresh) {
    const signal = new BroadcastChannel(key);
    signal.onmessage = refresh;
    window.addEventListener("pageshow", refresh);
    document.addEventListener("visibilitychange", refresh);
    return () => {
      signal.close();
      window.removeEventListener("pageshow", refresh);
      document.removeEventListener("visibilitychange", refresh);
    };
  },
};
