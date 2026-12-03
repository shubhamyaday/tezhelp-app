import React, { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";

import { storage } from "@/src/utils/storage";
import hi from "./hi.json";
import hinglish from "./hinglish.json";

/** The languages the partner and crew app is shown in. Hinglish is Hindi written in English letters. */
export type Lang = "en" | "hi" | "hinglish";
export const LANGS: { key: Lang; label: string }[] = [{ key: "en", label: "English" }, { key: "hi", label: "हिन्दी" }, { key: "hinglish", label: "Hinglish" }];

// Text in the app is written in English, and the English text is the key. A missing translation simply shows the English, never a blank or a key.
const DICT: Record<Lang, Record<string, string>> = { en: {}, hi: hi as Record<string, string>, hinglish: hinglish as Record<string, string> };
const KEY = "tz_lang";
let current: Lang = "en";

export function translate(lang: Lang, en: string, vars?: Record<string, string | number>): string {
  const out = DICT[lang]?.[en] ?? en;
  return vars ? out.replace(/\{(\w+)\}/g, (m, k) => (k in vars ? String(vars[k]) : m)) : out;
}

/** Translate outside a component (a confirm dialog, say). Components should use useT() so they redraw when the language changes. */
export const tr = (en: string, vars?: Record<string, string | number>) => translate(current, en, vars);

/** Marks a string for translation without translating it yet: for labels kept in a table and translated where they are shown. */
export const mark = (en: string) => en;

type Ctx = { lang: Lang; setLang: (l: Lang) => void; t: (en: string, vars?: Record<string, string | number>) => string };
const LangContext = createContext<Ctx>({ lang: "en", setLang: () => {}, t: (en, vars) => translate("en", en, vars) });

export function LangProvider({ children }: { children: React.ReactNode }) {
  const [lang, set] = useState<Lang>("en");
  useEffect(() => {
    storage.getItem(KEY, "en").then((v: any) => { if (v === "hi" || v === "hinglish" || v === "en") { current = v; set(v); } }).catch(() => {});
  }, []);
  const setLang = useCallback((l: Lang) => { current = l; set(l); storage.setItem(KEY, l).catch(() => {}); }, []);
  const value = useMemo<Ctx>(() => ({ lang, setLang, t: (en, vars) => translate(lang, en, vars) }), [lang, setLang]);
  return <LangContext.Provider value={value}>{children}</LangContext.Provider>;
}

export const useT = () => useContext(LangContext);
