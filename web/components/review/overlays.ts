import type { HighlightBox } from "@/lib/types";

export type OverlayVariant = "removed" | "inserted" | "evidence" | "focus" | "security";

export interface Overlay extends HighlightBox {
  key: string;
  variant: OverlayVariant;
  /** Active overlays are drawn strongly and pulse; inactive ones are faint context. */
  active: boolean;
  findingId?: string;
  title?: string;
}

export interface FocusRequest {
  page: number;
  y: number;
  nonce: number;
}

export interface PaneController {
  /** Scroll so the given fraction (0..1) of the document is at the top, without animation. */
  scrollToRatio: (ratio: number) => void;
}

export function firstBox(boxes: HighlightBox[]): HighlightBox | undefined {
  return [...boxes].sort((a, b) => a.page - b.page || a.y0 - b.y0)[0];
}
