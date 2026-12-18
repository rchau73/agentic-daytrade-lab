/** A part of the page another story builds: it holds its place in the layout. */
export function Placeholder({
  title,
  story,
  className = "",
}: {
  title: string;
  story: string;
  className?: string;
}) {
  return (
    <section
      className={`rounded-[var(--radius-card)] border border-dashed border-line bg-surface/60 p-3 ${className}`}
    >
      <h2 className="text-[13px] font-semibold">{title}</h2>
      <p className="text-muted">Comes with {story}.</p>
    </section>
  );
}
