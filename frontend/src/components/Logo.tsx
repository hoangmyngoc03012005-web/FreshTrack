export default function Logo({ light = true }: { light?: boolean }) {
  return (
    <div className="flex items-center gap-3">
      <span className="flex size-10 items-center justify-center rounded-lg bg-teal-500">
        <svg viewBox="0 0 24 24" className="size-6 text-white" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
          <circle cx="5" cy="18" r="2.2" />
          <circle cx="19" cy="6" r="2.2" />
          <path d="M7 18h7a3 3 0 0 0 0-6h-4a3 3 0 0 1 0-6h7" strokeLinecap="round" />
        </svg>
      </span>
      <span className={`text-xl font-semibold tracking-tight ${light ? "text-white" : "text-navy-900"}`}>
        FreshTrack
      </span>
    </div>
  );
}
