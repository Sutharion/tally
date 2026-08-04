# Tally

**A local rule engine for transaction classification.** Pair it with an AI assistant to eliminate the manual work.

Works with Claude Code, Codex, Copilot, Cursor, or any command-line AI agent.

## Install

**Linux / macOS**
```bash
curl -fsSL https://tallyai.money/install.sh | bash
```

**PowerShell**
```powershell
irm https://tallyai.money/install.ps1 | iex
```

## Quick Start

```bash
tally init ./my-budget      # Create budget folder
cd my-budget
tally workflow              # See next steps
```

Tell your AI assistant: *"Use tally to categorize my transactions"*

## Documentation

Full documentation is available at **[tallyai.money](https://tallyai.money)**:

- [Quick Start](https://tallyai.money/quickstart.html) - Get running in 5 minutes
- [Guide](https://tallyai.money/guide.html) - Using Tally with AI assistants
- [Reference](https://tallyai.money/reference.html) - merchants.rules and views.rules syntax
- [Formats](https://tallyai.money/formats.html) - settings.yaml and CSV format strings

## Commands

| Command | Description |
|---------|-------------|
| `tally init` | Create a new budget folder |
| `tally workflow` | Show context-aware next steps |
| `tally up` | Generate HTML spending report |
| `tally discover` | Find uncategorized transactions |
| `tally explain` | Explain merchant classifications |
| `tally inspect` | Analyze CSV structure |
| `tally reference` | Show full syntax reference |

## Keep Financial Data Out of Git

This repository ignores conventional import/export directories at any depth
and common root-level export files, while preserving synthetic data under
`tests/fixtures/`. CI also rejects tracked Tally HTML reports, JSON comparison
sidecars, and external CSS/JavaScript/data sidecars even when they are
force-added, renamed, or written to a custom directory.

If the check finds an artifact, keep it outside the repository and remove it
from the index without deleting the local file:

```bash
git rm --cached -- <path>
```

This is a backstop, not a general-purpose secret scanner. Content detection
cannot recognize a report after its Tally-specific signatures are deliberately
removed or transformed, and deleting a tracked file does not erase it from Git
history. If private data was already pushed, stop and coordinate history
cleanup before continuing.

## License

MIT
