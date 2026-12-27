export default function Header({ isOnline, onReset, hasMessages }) {
  return (
    <header className="header">
      <div className="header-brand">
        <div className="brand-mark" aria-hidden="true">FB</div>
        <div>
          <h1 className="header-title">FinBase Support</h1>
          <p className="header-subtitle">
            <span className={`status-dot ${isOnline ? "" : "offline"}`} />
            {isOnline ? "Online" : "Offline"} · AI-powered financial assistance
          </p>
        </div>
      </div>
      {hasMessages && (
        <button type="button" className="btn-reset" onClick={onReset}>
          New chat
        </button>
      )}
    </header>
  );
}
