export function Wordmark({ className = "" }: { className?: string }) {
  return (
    <span
      className={`bg-linear-to-r from-[#4F46E5] to-[#9333EA] bg-clip-text font-extrabold tracking-tight text-transparent ${className}`}
    >
      LoadPilot
    </span>
  );
}
