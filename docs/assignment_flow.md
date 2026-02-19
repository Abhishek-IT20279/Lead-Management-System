```mermaid
flowchart TD
    A[New Lead for State X] --> B{Any LOs licensed for State X?}
    B -- Yes --> C{Any ACTIVE LOs?}
    B -- No --> D[Assign to Default Fallback LO]
    C -- Yes --> E[Phase 1: Equalization Round-Robin<br/>among ACTIVE LOs under limit]
    C -- No --> F[Phase 1: Equalization Round-Robin<br/>among INACTIVE LOs - same logic]
    E -- All at limit --> G[Phase 2: Deterministic Weighted<br/>among ACTIVE LOs]
    F -- All at limit --> H[Phase 2: Deterministic Weighted<br/>among INACTIVE LOs]
    E --> I[Assign Lead]
    F --> I
    G --> I
    H --> I
    D --> I
```

## How to render this diagram

1. **GitHub**: Paste this file content directly into any `.md` file in your repo. GitHub renders Mermaid natively.
2. **Mermaid Live Editor**: Go to [https://mermaid.live](https://mermaid.live) and paste the code block above (without the triple backticks).
3. **VS Code**: Install the "Markdown Preview Mermaid Support" extension and preview this file.
