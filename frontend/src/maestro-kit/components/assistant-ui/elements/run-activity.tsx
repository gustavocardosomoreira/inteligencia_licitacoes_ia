"use client";

import type { ReactNode } from "react";
import { useEffect, useState } from "react";
import { ChevronRightIcon } from "lucide-react";
import { cn } from "@/lib/utils";
import {
  CollapsibleRoot as Collapsible,
  CollapsibleContent,
  CollapsibleTrigger,
} from "./collapsible-root";
import { collapsePanel, labelSwap, labelSwapIn, labelSwapOut, ShimmerLabel } from "./surfaces";

export type RunActivityStatus =
  | "running"
  | "requires-action"
  | "complete"
  | "cancelled"
  | "incomplete"
  | "error";

export type RunActivityEntry = {
  id: string;
  kind: "commentary" | "tool";
  content: ReactNode;
};

export type RunActivityProps = {
  status: RunActivityStatus;
  statusLabel: string;
  /** Formatted from the caller's persisted run timing. */
  durationLabel?: ReactNode;
  startedAt?: number;
  actionLabel?: string;
  actionInProgress?: boolean;
  entries: readonly RunActivityEntry[];
  open: boolean;
  onOpenChange: (open: boolean) => void;
  /** Pending decisions and recovery controls remain outside the disclosure. */
  attention?: ReactNode;
  /** Final-answer content remains outside the disclosure. */
  children?: ReactNode;
  className?: string;
};

function RunningDuration({ startedAt }: { startedAt: number }) {
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, []);
  const seconds = Math.max(0, Math.floor((now - startedAt) / 1000));
  const minutes = Math.floor(seconds / 60);
  return <span aria-hidden="true"> · {minutes > 0 ? `${minutes} min ${seconds % 60} s` : `${seconds} s`}</span>;
}

function RunningAction({ label, inProgress }: { label: string; inProgress: boolean }) {
  const [swap, setSwap] = useState<{ active: 0 | 1; labels: [string, string] }>({
    active: 0, labels: [label, ""],
  });
  if (swap.labels[swap.active] !== label) {
    const active = swap.active === 0 ? 1 : 0;
    const labels: [string, string] = [...swap.labels];
    labels[active] = label;
    setSwap({ active, labels });
  }
  return (
    <span aria-hidden="true" className="grid min-w-0 grid-cols-[minmax(0,1fr)] overflow-hidden">
      {swap.labels.map((value, index) => (
        <span key={index} className={cn(labelSwap, "block w-full min-w-0 truncate leading-normal",
          swap.active === index ? labelSwapIn : labelSwapOut)}>
          <ShimmerLabel active={inProgress && swap.active === index}>{value}</ShimmerLabel>
        </span>
      ))}
    </span>
  );
}

export function RunActivity({
  status,
  statusLabel,
  durationLabel,
  startedAt,
  actionLabel,
  actionInProgress = true,
  entries,
  open,
  onOpenChange,
  attention,
  children,
  className,
}: RunActivityProps) {
  const summary = (
    <span className="flex min-w-0 flex-col text-start tabular-nums">
      <span>{statusLabel}
      {status === "running" && startedAt != null && <RunningDuration startedAt={startedAt} />}
      {durationLabel != null && <> {durationLabel}</>}
      </span>
      {status === "running" && !open && actionLabel && (
        <RunningAction label={actionLabel} inProgress={actionInProgress} />
      )}
    </span>
  );

  return (
    <div
      data-slot="run-activity"
      data-status={status}
      className={cn("flex min-w-0 flex-col gap-3", className)}
    >
      {entries.length > 0 ? (
        <Collapsible open={open} onOpenChange={onOpenChange}>
          <CollapsibleTrigger
            aria-busy={status === "running"}
            className="group/trigger text-muted-foreground hover:text-foreground focus-visible:ring-ring/50 flex max-w-full items-center gap-1.5 rounded-md py-1 text-sm outline-none focus-visible:ring-[3px]"
          >
            <ChevronRightIcon
              aria-hidden="true"
              className="size-3.5 shrink-0 transition-transform duration-200 group-data-open/trigger:rotate-90 group-data-panel-open/trigger:rotate-90 motion-reduce:transition-none"
            />
            {summary}
          </CollapsibleTrigger>
          <CollapsibleContent className={cn(collapsePanel, "peer")}>
            <ol className="border-border ms-1.5 flex min-w-0 flex-col gap-3 border-s ps-3.5 pt-2 text-sm wrap-anywhere">
              {entries.map((entry) => (
                <li key={entry.id} data-activity-kind={entry.kind}>
                  {entry.content}
                </li>
              ))}
            </ol>
          </CollapsibleContent>
        </Collapsible>
      ) : (
        <p className="text-muted-foreground py-1 text-sm">{summary}</p>
      )}
      {/* Announce the settled duration without announcing streaming timer ticks. */}
      <span role="status" aria-atomic="true" className="sr-only">
        {statusLabel}
        {status === "running" && actionLabel && <>. {actionLabel}</>}
        {status !== "running" && durationLabel != null && <> {durationLabel}</>}
      </span>
      {attention}
      {children}
    </div>
  );
}
