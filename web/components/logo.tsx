import Link from "next/link";

export function Logo({ href = "/" }: { href?: string }) {
  return (
    <Link href={href} className="flex items-center gap-2 font-semibold tracking-tight text-zinc-900">
      <span className="relative inline-flex size-6 items-center justify-center rounded bg-zinc-900 text-[11px] font-bold text-white">
        R
        <span className="absolute inset-x-1 top-1/2 h-[2px] -translate-y-1/2 rotate-[-12deg] bg-brand-500" />
      </span>
      Redline
    </Link>
  );
}
