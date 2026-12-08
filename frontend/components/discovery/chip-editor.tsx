"use client";

import { useState, type KeyboardEvent } from "react";

export function ChipEditor({
  label,
  values,
  onChange,
  placeholder,
  suggestions,
}: {
  label: string;
  values: string[];
  onChange: (next: string[]) => void;
  placeholder?: string;
  suggestions?: string[];
}) {
  const [draft, setDraft] = useState("");

  function addValue(raw: string) {
    const value = raw.trim();
    if (!value) return;
    const exists = values.some((item) => item.toLowerCase() === value.toLowerCase());
    if (!exists) onChange([...values, value]);
    setDraft("");
  }

  function onKeyDown(event: KeyboardEvent<HTMLInputElement>) {
    if (event.key === "Enter" || event.key === ",") {
      event.preventDefault();
      addValue(draft.replace(/,/g, ""));
    } else if (event.key === "Backspace" && !draft && values.length) {
      onChange(values.slice(0, -1));
    }
  }

  return (
    <label className="block text-sm">
      <span className="mb-1 block text-zinc-600">{label}</span>
      <div className="rounded-md border border-zinc-300 bg-white px-2 py-2">
        <div className="flex flex-wrap gap-1.5">
          {values.map((value) => (
            <button
              key={value}
              type="button"
              onClick={() => onChange(values.filter((item) => item !== value))}
              className="inline-flex items-center gap-1 rounded-md bg-zinc-100 px-2 py-0.5 text-xs text-zinc-800 ring-1 ring-inset ring-zinc-200 hover:bg-zinc-200"
              title="Remove"
            >
              {value}
              <span aria-hidden className="text-zinc-500">
                ×
              </span>
            </button>
          ))}
          <input
            className="min-w-[8rem] flex-1 border-0 bg-transparent px-1 py-0.5 text-sm outline-none"
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
            onKeyDown={onKeyDown}
            onBlur={() => addValue(draft)}
            placeholder={placeholder ?? "Type and press Enter"}
          />
        </div>
      </div>
      {suggestions?.length ? (
        <div className="mt-2 flex flex-wrap gap-1.5">
          {suggestions.map((item) => (
            <button
              key={item}
              type="button"
              onClick={() => addValue(item)}
              className="rounded-md border border-dashed border-zinc-300 px-2 py-0.5 text-xs text-zinc-600 hover:bg-zinc-50"
            >
              + {item}
            </button>
          ))}
        </div>
      ) : null}
    </label>
  );
}
