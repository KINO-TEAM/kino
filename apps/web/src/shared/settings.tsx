import { createContext, type ReactNode, useContext, useEffect, useState } from "react";

// 기기마다 다르게 쓰는 화면 설정(오케이포스식). 이 기기에만 저장하고 서버로 보내지 않는다.
export type TextSize = "normal" | "large" | "xlarge";
export type Theme = "light" | "dark";

export const characters = [
  { id: "pizza", name: "피자 키노" },
  { id: "poki", name: "포키" },
  { id: "rice", name: "라이스" },
] as const;

export interface Settings {
  character: (typeof characters)[number]["id"];
  textSize: TextSize;
  tileCols: 4 | 5 | 6;
  theme: Theme;
  hideSoldOut: boolean;
}

export const DEFAULT_SETTINGS: Settings = {
  character: "pizza",
  textSize: "normal",
  tileCols: 5,
  theme: "light",
  hideSoldOut: false,
};

// v2: 기존 단말기에서 선택한 테마는 유지한다.
const KEY = "kino.pos.settings.v2";

function read(): Settings {
  try {
    const raw = window.localStorage.getItem(KEY);
    return raw
      ? { ...DEFAULT_SETTINGS, ...(JSON.parse(raw) as Partial<Settings>) }
      : DEFAULT_SETTINGS;
  } catch {
    return DEFAULT_SETTINGS;
  }
}

/** 열 수에 맞춘 줄 수. 글자가 커지면 한 줄을 덜 둔다. */
export function tileRows(settings: Settings): number {
  const base = settings.tileCols === 6 ? 7 : settings.tileCols === 5 ? 6 : 5;
  return settings.textSize === "normal" ? base : base - 1;
}

type Ctx = [Settings, (patch: Partial<Settings>) => void];
const SettingsContext = createContext<Ctx>([DEFAULT_SETTINGS, () => {}]);

export function SettingsProvider({ children }: { children: ReactNode }) {
  const [settings, setSettings] = useState<Settings>(read);

  useEffect(() => {
    const root = document.documentElement;
    root.dataset.kinoText = settings.textSize;
    root.dataset.seedColorMode = settings.theme === "dark" ? "dark-only" : "light-only";
    root.dataset.seedUserColorScheme = settings.theme;
    root.style.setProperty("--tile-cols", String(settings.tileCols));
    root.style.setProperty("--tile-rows", String(tileRows(settings)));
    try {
      window.localStorage.setItem(KEY, JSON.stringify(settings));
    } catch {
      // 저장이 막힌 기기에서는 이번 화면에만 적용한다.
    }
  }, [settings]);

  return (
    <SettingsContext.Provider
      value={[settings, (patch) => setSettings((prev) => ({ ...prev, ...patch }))]}
    >
      {children}
    </SettingsContext.Provider>
  );
}

export function useSettings(): Ctx {
  return useContext(SettingsContext);
}
