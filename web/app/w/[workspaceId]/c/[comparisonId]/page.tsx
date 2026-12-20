import { Suspense } from "react";
import { PageLoading } from "@/components/ui";
import { ReviewView } from "./review-view";

export default function ComparisonPage() {
  return (
    <Suspense fallback={<PageLoading label="Loading comparison…" />}>
      <ReviewView />
    </Suspense>
  );
}
