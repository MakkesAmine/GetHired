import Link from "next/link";

/** The way back, at the top of a page: a button with an arrow, not a word to guess. */
export function BackLink({ href, children }: { href: string; children: React.ReactNode }) {
  return (
    <Link className="backlink" href={href}>
      <svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round">
        <path d="M19 12H5M11 6l-6 6 6 6" />
      </svg>
      {children}
    </Link>
  );
}
