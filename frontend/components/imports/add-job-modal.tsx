"use client";

import { useEffect, useMemo, useState } from "react";
import {
  attachImportText,
  attachImportUrl,
  createImport,
  uploadImportFiles,
} from "@/lib/api";
import type { JobImport } from "@/types/import";

type Tab = "images" | "url" | "text";

type PendingImage = {
  id: string;
  file: File;
  previewUrl: string;
  sourceHint: "upload" | "clipboard";
};

type Props = {
  open: boolean;
  onClose: () => void;
  onCreated: (jobImport: JobImport) => void;
};

const ACCEPTED = "image/jpeg,image/jpg,image/png,image/webp,.jpg,.jpeg,.png,.webp";

function isAllowedImage(file: File): boolean {
  const type = file.type.toLowerCase();
  if (type === "image/jpeg" || type === "image/png" || type === "image/webp") return true;
  const name = file.name.toLowerCase();
  return name.endsWith(".jpg") || name.endsWith(".jpeg") || name.endsWith(".png") || name.endsWith(".webp");
}

export function AddJobModal({ open, onClose, onCreated }: Props) {
  const [tab, setTab] = useState<Tab>("images");
  const [pending, setPending] = useState<PendingImage[]>([]);
  const [url, setUrl] = useState("");
  const [text, setText] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [dragOver, setDragOver] = useState(false);

  useEffect(() => {
    if (!open) return;

    function onPaste(event: ClipboardEvent) {
      if (!open || tab !== "images") return;
      const items = event.clipboardData?.items;
      if (!items) return;
      const images: File[] = [];
      for (const item of Array.from(items)) {
        if (item.kind === "file" && item.type.startsWith("image/")) {
          const file = item.getAsFile();
          if (file) images.push(file);
        }
      }
      if (!images.length) return;
      event.preventDefault();
      addFiles(images, "clipboard");
    }

    window.addEventListener("paste", onPaste);
    return () => window.removeEventListener("paste", onPaste);
  }, [open, tab]);

  useEffect(() => {
    return () => {
      for (const item of pending) URL.revokeObjectURL(item.previewUrl);
    };
  }, [pending]);

  const charCount = text.length;

  const canSubmit = useMemo(() => {
    if (tab === "images") return pending.length > 0;
    if (tab === "url") return url.trim().length > 0;
    return text.trim().length > 0;
  }, [tab, pending.length, url, text]);

  function resetForm() {
    for (const item of pending) URL.revokeObjectURL(item.previewUrl);
    setPending([]);
    setUrl("");
    setText("");
    setError(null);
    setMessage(null);
    setTab("images");
  }

  function handleClose() {
    if (busy) return;
    resetForm();
    onClose();
  }

  function addFiles(fileList: File[] | FileList, sourceHint: "upload" | "clipboard") {
    const nextErrors: string[] = [];
    const accepted: PendingImage[] = [];
    for (const file of Array.from(fileList)) {
      if (!isAllowedImage(file)) {
        nextErrors.push(`Rejected ${file.name || "clipboard image"}: only JPG, PNG, WEBP allowed.`);
        continue;
      }
      accepted.push({
        id: crypto.randomUUID(),
        file,
        previewUrl: URL.createObjectURL(file),
        sourceHint,
      });
    }
    if (accepted.length) {
      setPending((current) => [...current, ...accepted]);
      setMessage(
        sourceHint === "clipboard"
          ? `Added ${accepted.length} image(s) from clipboard`
          : `Added ${accepted.length} image(s)`,
      );
    }
    setError(nextErrors.length ? nextErrors.join(" ") : null);
  }

  function removePending(id: string) {
    setPending((current) => {
      const target = current.find((item) => item.id === id);
      if (target) URL.revokeObjectURL(target.previewUrl);
      return current.filter((item) => item.id !== id);
    });
  }

  async function onSubmit() {
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      if (tab === "images") {
        const created = await createImport("image");
        const uploads = pending.filter((item) => item.sourceHint === "upload").map((item) => item.file);
        const clips = pending.filter((item) => item.sourceHint === "clipboard").map((item) => item.file);
        let latest = created;
        if (uploads.length) {
          latest = await uploadImportFiles(created.id, uploads, "upload");
        }
        if (clips.length) {
          latest = await uploadImportFiles(created.id, clips, "clipboard");
        }
        onCreated(latest);
        setMessage(`Import ${latest.id.slice(0, 8)} saved with ${latest.image_count} image(s).`);
      } else if (tab === "url") {
        const created = await createImport("url");
        const latest = await attachImportUrl(created.id, url.trim());
        onCreated(latest);
        setMessage("URL import saved (extraction comes in a later milestone).");
      } else {
        const created = await createImport("text");
        const latest = await attachImportText(created.id, text);
        onCreated(latest);
        setMessage("Text import saved (extraction comes in a later milestone).");
      }
      resetForm();
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create import");
    } finally {
      setBusy(false);
    }
  }

  if (!open) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-zinc-950/40 p-4">
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="add-job-title"
        className="max-h-[90vh] w-full max-w-2xl overflow-y-auto rounded-lg bg-white shadow-xl"
      >
        <div className="flex items-start justify-between gap-4 border-b border-zinc-200 px-5 py-4">
          <div>
            <h2 id="add-job-title" className="text-lg font-semibold tracking-tight">
              Add Job
            </h2>
            <p className="mt-1 text-sm text-zinc-600">
              Import a posting via images, URL, or pasted text. Extraction stays pending for now.
            </p>
          </div>
          <button
            type="button"
            onClick={handleClose}
            className="rounded-md px-2 py-1 text-sm text-zinc-500 hover:bg-zinc-100"
            disabled={busy}
          >
            Close
          </button>
        </div>

        <div className="flex gap-2 border-b border-zinc-200 px-5 pt-3">
          {(
            [
              ["images", "Images"],
              ["url", "Job URL"],
              ["text", "Paste Text"],
            ] as const
          ).map(([id, label]) => (
            <button
              key={id}
              type="button"
              onClick={() => setTab(id)}
              className={`border-b-2 px-3 py-2 text-sm ${
                tab === id
                  ? "border-zinc-900 font-medium text-zinc-900"
                  : "border-transparent text-zinc-500 hover:text-zinc-800"
              }`}
            >
              {label}
            </button>
          ))}
        </div>

        <div className="space-y-4 px-5 py-4">
          {error ? <p className="rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">{error}</p> : null}
          {message ? <p className="rounded-md bg-emerald-50 px-3 py-2 text-sm text-emerald-800">{message}</p> : null}

          {tab === "images" ? (
            <div className="space-y-3">
              <div
                onDragOver={(event) => {
                  event.preventDefault();
                  setDragOver(true);
                }}
                onDragLeave={() => setDragOver(false)}
                onDrop={(event) => {
                  event.preventDefault();
                  setDragOver(false);
                  if (event.dataTransfer.files?.length) {
                    addFiles(event.dataTransfer.files, "upload");
                  }
                }}
                className={`rounded-md border border-dashed px-4 py-8 text-center ${
                  dragOver ? "border-zinc-900 bg-zinc-100" : "border-zinc-300 bg-zinc-50"
                }`}
              >
                <p className="text-sm font-medium text-zinc-800">Drag and drop job screenshots</p>
                <p className="mt-1 text-xs text-zinc-500">
                  JPG, PNG, WEBP · or paste with Ctrl+V / Cmd+V · multiple images supported
                </p>
                <label className="mt-4 inline-flex cursor-pointer rounded-md bg-zinc-900 px-3 py-1.5 text-sm text-white">
                  Choose files
                  <input
                    type="file"
                    accept={ACCEPTED}
                    multiple
                    className="hidden"
                    onChange={(event) => {
                      if (event.target.files?.length) addFiles(event.target.files, "upload");
                      event.target.value = "";
                    }}
                  />
                </label>
              </div>

              {pending.length ? (
                <ul className="grid grid-cols-2 gap-3 sm:grid-cols-3">
                  {pending.map((item) => (
                    <li key={item.id} className="relative overflow-hidden rounded-md border border-zinc-200 bg-white">
                      {/* eslint-disable-next-line @next/next/no-img-element */}
                      <img src={item.previewUrl} alt="" className="h-28 w-full object-cover" />
                      <div className="flex items-center justify-between gap-2 px-2 py-1 text-[11px] text-zinc-600">
                        <span className="truncate">{item.sourceHint}</span>
                        <button
                          type="button"
                          className="text-red-600 hover:underline"
                          onClick={() => removePending(item.id)}
                        >
                          Remove
                        </button>
                      </div>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="text-xs text-zinc-500">No images queued yet.</p>
              )}
            </div>
          ) : null}

          {tab === "url" ? (
            <label className="flex flex-col gap-2 text-sm">
              <span className="font-medium text-zinc-800">Career page or ATS URL</span>
              <input
                type="url"
                value={url}
                onChange={(event) => setUrl(event.target.value)}
                placeholder="https://boards.greenhouse.io/..."
                className="rounded-md border border-zinc-300 px-3 py-2"
              />
              <span className="text-xs text-zinc-500">Only http/https URLs are accepted in this milestone.</span>
            </label>
          ) : null}

          {tab === "text" ? (
            <label className="flex flex-col gap-2 text-sm">
              <span className="font-medium text-zinc-800">Paste job description</span>
              <textarea
                value={text}
                onChange={(event) => setText(event.target.value)}
                rows={12}
                className="rounded-md border border-zinc-300 px-3 py-2 font-mono text-xs leading-5"
                placeholder="Paste the full job description or forwarded message..."
              />
              <span className="text-xs text-zinc-500">{charCount.toLocaleString()} characters</span>
            </label>
          ) : null}
        </div>

        <div className="flex items-center justify-end gap-2 border-t border-zinc-200 px-5 py-4">
          <button
            type="button"
            onClick={handleClose}
            className="rounded-md border border-zinc-300 bg-white px-3 py-1.5 text-sm"
            disabled={busy}
          >
            Cancel
          </button>
          <button
            type="button"
            onClick={() => void onSubmit()}
            className="rounded-md bg-zinc-900 px-3 py-1.5 text-sm text-white disabled:opacity-50"
            disabled={busy || !canSubmit}
          >
            {busy ? "Saving…" : "Save import"}
          </button>
        </div>
      </div>
    </div>
  );
}
