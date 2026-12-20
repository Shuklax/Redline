"use client";

import { FileUp, X } from "lucide-react";
import { useRouter } from "next/navigation";
import { useRef, useState, type FormEvent } from "react";
import { api, errorMessage } from "@/lib/api";
import { modelLabel } from "@/lib/format";
import { useResource } from "@/lib/hooks";
import type { ComparisonSummary, ModelOption } from "@/lib/types";
import { Button, Card, ErrorNote, Field, cx, inputClass } from "./ui";

const KEY_FOR: Record<string, string> = { anthropic: "ANTHROPIC_API_KEY", openai: "OPENAI_API_KEY" };

function FilePick({ label, file, onChange }: { label: string; file: File | null; onChange: (f: File | null) => void }) {
  const ref = useRef<HTMLInputElement>(null);
  const [over, setOver] = useState(false);
  return (
    <div>
      <span className="mb-1 block text-xs font-medium text-zinc-700">{label}</span>
      <div
        role="button"
        tabIndex={0}
        onClick={() => ref.current?.click()}
        onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && ref.current?.click()}
        onDragOver={(e) => {
          e.preventDefault();
          setOver(true);
        }}
        onDragLeave={() => setOver(false)}
        onDrop={(e) => {
          e.preventDefault();
          setOver(false);
          const f = e.dataTransfer.files[0];
          if (f) onChange(f);
        }}
        className={cx(
          "flex h-16 cursor-pointer items-center gap-2 rounded-md border border-dashed px-3 text-sm",
          over ? "border-brand-500 bg-brand-50" : "border-zinc-300 bg-zinc-50 hover:bg-zinc-100",
        )}
      >
        <FileUp className="size-4 shrink-0 text-zinc-400" />
        {file ? (
          <>
            <span className="truncate font-medium text-zinc-800">{file.name}</span>
            <span className="shrink-0 text-xs text-zinc-400">{(file.size / 1024).toFixed(0)} KB</span>
            <button
              type="button"
              className="ml-auto rounded p-1 text-zinc-400 hover:bg-zinc-200 hover:text-zinc-700"
              onClick={(e) => {
                e.stopPropagation();
                onChange(null);
                if (ref.current) ref.current.value = "";
              }}
              aria-label={`Remove ${label}`}
            >
              <X className="size-3.5" />
            </button>
          </>
        ) : (
          <span className="text-zinc-500">Drop a PDF or click to choose</span>
        )}
        <input
          ref={ref}
          type="file"
          accept="application/pdf,.pdf"
          className="hidden"
          onChange={(e) => onChange(e.target.files?.[0] ?? null)}
        />
      </div>
    </div>
  );
}

export function NewComparison({ workspaceId, onCreated }: { workspaceId: string; onCreated?: (c: ComparisonSummary) => void }) {
  const router = useRouter();
  const models = useResource<ModelOption[]>("/api/models");
  const [oldFile, setOldFile] = useState<File | null>(null);
  const [newFile, setNewFile] = useState<File | null>(null);
  const [title, setTitle] = useState("");
  const [model, setModel] = useState<string>("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const options = models.data ?? [];
  const chosen = model || options.find((m) => m.default)?.spec || options[0]?.spec || "";

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!oldFile || !newFile) {
      setError("Choose both the original and the revised PDF.");
      return;
    }
    setBusy(true);
    setError(null);
    const form = new FormData();
    form.append("old_file", oldFile);
    form.append("new_file", newFile);
    form.append("title", title);
    if (chosen) form.append("model", chosen);
    try {
      const c = await api<ComparisonSummary>(`/api/workspaces/${workspaceId}/comparisons`, { method: "POST", form });
      onCreated?.(c);
      router.push(`/w/${workspaceId}/c/${c.id}`);
    } catch (err) {
      setError(errorMessage(err));
      setBusy(false);
    }
  }

  return (
    <Card className="p-4">
      <h2 className="mb-1 text-sm font-semibold text-zinc-900">New comparison</h2>
      <p className="mb-4 text-xs text-zinc-500">Text-based PDFs only (no scans). Up to 25 MB each.</p>
      <form onSubmit={(e) => void submit(e)} className="space-y-3">
        <FilePick label="Original version" file={oldFile} onChange={setOldFile} />
        <FilePick label="Revised version" file={newFile} onChange={setNewFile} />
        <Field label="Title (optional)">
          <input className={inputClass} value={title} onChange={(e) => setTitle(e.target.value)} placeholder="e.g. Tender corrigendum 2" />
        </Field>
        <Field label="Model">
          <select className={inputClass} value={chosen} onChange={(e) => setModel(e.target.value)} disabled={!options.length}>
            {options.map((m) => (
              <option
                key={m.spec}
                value={m.spec}
                disabled={!m.available}
                title={m.available ? undefined : `Set ${KEY_FOR[m.vendor] ?? "the API key"} on the backend to enable`}
              >
                {modelLabel(m.spec)}
                {m.available ? "" : ` (set ${KEY_FOR[m.vendor] ?? "API key"})`}
              </option>
            ))}
          </select>
        </Field>
        {error && <ErrorNote>{error}</ErrorNote>}
        <Button type="submit" variant="primary" className="w-full" loading={busy}>
          Compare documents
        </Button>
      </form>
    </Card>
  );
}
