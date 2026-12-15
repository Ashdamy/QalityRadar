/** Punta de flecha de los desplegables; `className` la gira al abrirlos. */
export function Flecha({ className = "" }: { className?: string }) {
  return (
    <svg
      width="16"
      height="16"
      viewBox="0 0 16 16"
      fill="none"
      strokeWidth="1.8"
      strokeLinecap="round"
      aria-hidden="true"
      className={`shrink-0 stroke-muted transition-transform motion-reduce:transition-none ${className}`}
    >
      <path d="M3.5 6l4.5 4.5L12.5 6" />
    </svg>
  );
}
