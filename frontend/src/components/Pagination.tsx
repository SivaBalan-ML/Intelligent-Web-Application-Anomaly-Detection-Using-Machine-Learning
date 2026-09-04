export function Pagination({
  total,
  limit,
  offset,
  onOffsetChange,
}: {
  total: number;
  limit: number;
  offset: number;
  onOffsetChange: (next: number) => void;
}) {
  if (total === 0) return null;

  const start = offset + 1;
  const end = Math.min(offset + limit, total);
  const page = Math.floor(offset / limit) + 1;
  const pageCount = Math.max(1, Math.ceil(total / limit));

  return (
    <div className="pagination">
      <span className="pagination__range">
        {start}&ndash;{end} of {total}
      </span>
      <div className="pagination__controls">
        <span className="type-mono" style={{ fontSize: "0.75rem", color: "var(--ink-faint)" }}>
          {String(page).padStart(2, "0")} / {String(pageCount).padStart(2, "0")}
        </span>
        <button
          className="pagination__btn"
          disabled={offset === 0}
          onClick={() => onOffsetChange(Math.max(0, offset - limit))}
        >
          Prev
        </button>
        <button
          className="pagination__btn"
          disabled={end >= total}
          onClick={() => onOffsetChange(offset + limit)}
        >
          Next
        </button>
      </div>
    </div>
  );
}
