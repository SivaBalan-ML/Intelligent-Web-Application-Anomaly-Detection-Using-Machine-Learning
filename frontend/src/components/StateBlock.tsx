export function LoadingBlock({ label = "Reading from the database" }: { label?: string }) {
  return (
    <div className="state-block" role="status">
      <div className="scan-line" />
      {label}
    </div>
  );
}

export function ErrorBlock({ message }: { message: string }) {
  return (
    <div className="state-block state-block--error" role="alert">
      {message}
    </div>
  );
}

export function EmptyBlock({ message }: { message: string }) {
  return <div className="state-block">{message}</div>;
}
