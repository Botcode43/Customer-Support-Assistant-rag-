# Decisions (use these in the video)

| Decision | Reason | Trade-off |
|---|---|---|
| PyMuPDF | Fast, gives layout positions, detects tables | Table detection needs checking |
| Structure-aware chunking | Keeps a rule and its conditions together, gives exact citations | Parser depends on this document format |
| One chunk per FAQ | Precise match and citation | Many small, similar chunks |
| Merge ID-only duplicates | Stops copies filling the top results | Exact code lookup needs metadata or keyword search |
| Token limit 230 | Model cuts input at 256 tokens | More chunks |
| all-MiniLM-L6-v2 | Small, free, runs on CPU | Weaker than larger models |
| ChromaDB | Simple, local, stores metadata | Not for large scale |
