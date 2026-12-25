# Contributing

Agent History Doctor is a small project for validating AI agent message
histories. Contributions should address a concrete problem, rather than
adding arbitrary changes for contribution counts.

## Local setup

Use Python 3.10 or newer. From the project directory, create and activate a
virtual environment, and install the project with development tools:

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
python -m pytest -q
python -m ruff check .
```

On Windows PowerShell use `.venv\Scripts\Activate.ps1` to activate.
Without the development extras, the tests still use the standard library:

```bash
python -m unittest discover -s tests -v
```

## Working on a change

1. Read the README and design notes to understand the supported format.
2. Discuss substantial changes before implementing them and check whether
   another contributor is already working on the same issue.
3. Write a minimal synthetic example reproducing the problem.
4. Add a regression test with a specific expected finding or passing outcome.
5. Keep the public API and machine-readable output backwards compatible, or
   clearly explain changes to the report schema.
6. Run tests and linting; document any environment or test limitations.
7. In a proposed PR, explain the problem, the change, test results and any
   AI assistance used. You must understand and review the code yourself.

## Possible contributions

These are candidate improvements, not artificially created open issues.

- A fixture for a real, documented history edge case, with a corresponding
  regression test.
- A provider-format adapter with a short written contract and independent
  examples of both valid and invalid histories.
- A framework integration example demonstrating exactly how a history becomes
  invalid and how the validator identifies it, without requiring live APIs.
- Clear CLI diagnostics or documentation improvements where an actual
  usability problem is demonstrated.

## Privacy and security

Use synthetic examples. Do not copy employer/client code, transcripts,
tokens, credentials, customer data or private datasets into issues, fixtures,
reports or commits. The validator is not a secret scanner. Never assume
that a passing result means a capture is safe to share.

Changes should not introduce network requests, unnecessary dependencies or
automatic tool execution. Keep the first release focused on its stated scope.
