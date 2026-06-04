"use client";

import { useState, type ReactNode } from "react";

export type TabKey = "preview" | "markdown" | "files" | "status";

type Tab = { key: TabKey; label: string; content: ReactNode; disabled?: boolean };

type Props = {
  tabs: Tab[];
  initial?: TabKey;
};

export function DocumentTabs({ tabs, initial }: Props) {
  const firstEnabled = tabs.find((t) => !t.disabled)?.key ?? tabs[0]?.key;
  const [active, setActive] = useState<TabKey>(initial ?? firstEnabled);
  // Track which tabs have been opened so their content mounts lazily (and stays
  // mounted afterwards, so switching back doesn't refetch).
  const [opened, setOpened] = useState<Set<TabKey>>(() => new Set([active]));

  const activate = (key: TabKey) => {
    setActive(key);
    setOpened((prev) => (prev.has(key) ? prev : new Set(prev).add(key)));
  };

  return (
    <div>
      <div className="flex flex-wrap gap-1 border-b border-slate-200">
        {tabs.map((tab) => {
          const selected = tab.key === active;
          return (
            <button
              key={tab.key}
              type="button"
              disabled={tab.disabled}
              onClick={() => activate(tab.key)}
              className={`-mb-px rounded-t-md px-4 py-2 text-sm font-medium transition-colors ${
                selected
                  ? "border-x border-t border-slate-200 bg-white text-blue-700"
                  : "text-slate-500 hover:text-slate-800 disabled:cursor-not-allowed disabled:text-slate-300 disabled:hover:text-slate-300"
              }`}
            >
              {tab.label}
            </button>
          );
        })}
      </div>
      <div className="pt-6">
        {tabs.map((tab) => (
          <div key={tab.key} hidden={tab.key !== active}>
            {opened.has(tab.key) ? tab.content : null}
          </div>
        ))}
      </div>
    </div>
  );
}
