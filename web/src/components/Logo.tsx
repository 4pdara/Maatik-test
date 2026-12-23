import { MID, SMALL } from "./logo-paths";

/** Maatik's logo (docs/logo/make_icons.py). Always beside the name, so it is not read out. */
export function Logo({ size, className }: { size: number; className?: string }) {
  const small = size < 40;
  return (
    <svg viewBox="0 0 1024 1024" width={size} height={size} aria-hidden="true" className={`flex-none ${className ?? ""}`}>
      <rect width="1024" height="1024" rx={small ? 128 : 180} fill="var(--accent)" />
      <g dangerouslySetInnerHTML={{ __html: small ? SMALL : MID }} />
    </svg>
  );
}

/** The logo and the name, above the title of a screen for someone who is not signed in. */
export function Brand() {
  return (
    <span className="mb-1 flex items-center gap-3">
      <Logo size={52} />
      <span className="font-text text-[26px] font-bold leading-8">מעתיק</span>
    </span>
  );
}
