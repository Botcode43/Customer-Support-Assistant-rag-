export default function LoadingIndicator() {
  return (
    <div className="message-row assistant" aria-live="polite">
      <div className="loading-row">
        <span className="dots" aria-hidden="true">
          <span />
          <span />
          <span />
        </span>
        Searching FinBase policies...
      </div>
    </div>
  );
}
