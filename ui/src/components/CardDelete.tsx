import { useState } from "react";
import { Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";

/**
 * A delete button for a list card (sits beside the card's link, bottom-right) that asks first: the
 * confirmation covers the card, so one stray click never deletes anything.
 */
export function CardDelete({
  name,
  what,
  busyReason,
  onDelete,
}: {
  name: string;
  what: string; // "project and all its files"
  busyReason?: string; // set while it can't be deleted (a step is running)
  onDelete: () => Promise<unknown>;
}) {
  const [asking, setAsking] = useState(false);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");

  if (!asking)
    return (
      <Button
        size="icon"
        variant="ghost"
        className="absolute right-1.5 bottom-1.5 h-8 w-8 hover:text-danger"
        aria-label={`Delete ${name}`}
        title={busyReason ?? "Delete"}
        disabled={!!busyReason}
        onClick={() => setAsking(true)}
      >
        <Trash2 size={15} />
      </Button>
    );

  return (
    <div
      role="alertdialog"
      aria-label={`Delete ${name}?`}
      className="absolute inset-0 z-10 flex flex-col items-center justify-center gap-3 rounded-xl border border-danger/50 bg-surface/95 p-4 text-center text-sm"
    >
      <p>
        Delete <span className="font-medium break-words">“{name}”</span> and its {what}? This can't be undone.
      </p>
      <div className="flex gap-2">
        <Button
          size="sm"
          variant="danger"
          autoFocus
          disabled={pending}
          onClick={() => {
            setPending(true);
            setError("");
            onDelete()
              .catch((e: unknown) => {
                setError(e instanceof Error ? e.message : String(e));
              })
              .finally(() => setPending(false));
          }}
        >
          {pending ? "Deleting…" : "Delete"}
        </Button>
        <Button size="sm" variant="ghost" disabled={pending} onClick={() => setAsking(false)}>
          Cancel
        </Button>
      </div>
      {error && <p className="text-xs text-danger">{error}</p>}
    </div>
  );
}
