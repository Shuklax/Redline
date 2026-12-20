"use client";

import { CheckCircle2, CircleDashed, Loader2, XCircle } from "lucide-react";
import { humanize } from "@/lib/format";
import type { ComparisonStatus, Finding, Role } from "@/lib/types";
import { Badge, type Tone } from "./ui";

export const STAGES: ComparisonStatus[] = ["queued", "parsing", "aligning", "analyzing", "done"];

export function StatusBadge({ status }: { status: ComparisonStatus }) {
  if (status === "done")
    return (
      <Badge tone="green">
        <CheckCircle2 className="size-3" /> Done
      </Badge>
    );
  if (status === "failed")
    return (
      <Badge tone="red">
        <XCircle className="size-3" /> Failed
      </Badge>
    );
  if (status === "queued")
    return (
      <Badge tone="zinc">
        <CircleDashed className="size-3" /> Queued
      </Badge>
    );
  return (
    <Badge tone="blue">
      <Loader2 className="size-3 animate-spin" /> {humanize(status)}…
    </Badge>
  );
}

export function MaterialityBadge({ materiality }: { materiality: Finding["materiality"] }) {
  return materiality === "material" ? (
    <Badge tone="red" className="uppercase tracking-wide">Material</Badge>
  ) : (
    <Badge tone="zinc" className="uppercase tracking-wide">Cosmetic</Badge>
  );
}

const ROLE_TONE: Record<Role, Tone> = { owner: "violet", reviewer: "blue", viewer: "zinc" };

export function RoleBadge({ role }: { role: Role }) {
  return <Badge tone={ROLE_TONE[role]}>{humanize(role)}</Badge>;
}

export function ReviewBadge({ status }: { status: Finding["review_status"] }) {
  if (status === "accepted") return <Badge tone="green">Accepted</Badge>;
  if (status === "rejected") return <Badge tone="zinc" className="line-through">Rejected</Badge>;
  return null;
}
