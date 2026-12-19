/** The Performance page's place in the menu (#154); the page itself is #155. */
export function PerformancePage() {
  return (
    <main
      className="rounded-[var(--radius-card)] border border-line bg-surface px-3 py-8 text-center"
      aria-labelledby="performance-title"
      data-testid="performance-page"
    >
      <h1 id="performance-title" className="text-[15px] font-semibold">
        Performance
      </h1>
      <p className="text-muted">Coming in #155: the bot&apos;s results by day and week, against B and the limits.</p>
    </main>
  );
}
