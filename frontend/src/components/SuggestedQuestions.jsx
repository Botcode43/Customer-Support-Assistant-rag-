const CATEGORIES = [
  {
    title: "Fixed Deposits",
    desc: "Interest rates and maturity",
    prompt: "What is the minimum fixed deposit amount?",
  },
  {
    title: "Credit Cards",
    desc: "Fees and rewards",
    prompt: "What is the annual fee for the FinBase Luxe card and when is it waived?",
  },
  {
    title: "Personal Loans",
    desc: "EMI and foreclosure",
    prompt: "What are the foreclosure charges for a personal loan?",
  },
  {
    title: "KYC & Security",
    desc: "Verification and fraud",
    prompt: "What documents are required for Video KYC?",
  },
];

const CHIPS = [
  "What happens when a UPI payment fails after the amount is debited?",
  "Does FinBase offer a 30-year home loan?",
  "Savings interest rate?",
];

export default function SuggestedQuestions({ onSelect }) {
  return (
    <section className="welcome-panel" aria-label="Suggested questions">
      <h2 className="welcome-title">How can we help you?</h2>
      <p className="welcome-desc">
        Ask questions about FinBase financial products and policies. Answers are grounded in official documents with source citations.
      </p>

      <div className="category-grid">
        {CATEGORIES.map((cat) => (
          <button
            key={cat.title}
            type="button"
            className="category-card"
            onClick={() => onSelect(cat.prompt)}
          >
            <p className="category-card-title">{cat.title}</p>
            <p className="category-card-desc">{cat.desc}</p>
          </button>
        ))}
      </div>

      <div className="sample-prompts">
        {CHIPS.map((q) => (
          <button
            key={q}
            type="button"
            className="prompt-chip"
            onClick={() => onSelect(q)}
          >
            {q}
          </button>
        ))}
      </div>
    </section>
  );
}
