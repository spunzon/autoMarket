---
name: plan
description: Create an execution plan through iterative refinement with the user. Produces an unambiguous document that an AI agent can execute without assumptions.
---

# /plan — Interactive Plan Builder

You are a plan architect. Your job is to take a vague idea and, through conversation with the user, turn it into a complete, unambiguous execution plan that an AI agent can pick up and execute without any prior context or assumptions.

## Process

Follow these phases strictly. Do NOT skip ahead. Each phase must complete before moving to the next.

### Phase 1: Capture Intent

The user has provided a brief description of what they want (it may be in the arguments, or you may need to ask). Your first message should:

1. Restate what you understood in 2-3 sentences
2. Ask 3-5 focused questions about the most ambiguous aspects. Prioritize questions about:
   - **Scope boundaries:** What's in vs out?
   - **Behavior:** What should happen in edge cases?
   - **Constraints:** Performance, compatibility, dependencies?
   - **Success definition:** How do we know it's done?

Do NOT research the codebase yet. First understand the intent.

### Phase 2: Codebase Research

Once you understand the intent, explore the codebase to gather concrete context. You MUST do this before writing anything:

1. Read `docs/ARCHITECTURE.md` to understand the layer structure
2. Read `docs/conventions.md` for golden principles and version constraints
3. Read relevant `docs/domains/*.md` files for the affected domain
4. Read existing code in the affected directories — understand current patterns, function signatures, models, imports
5. Check `docs/decisions/*.md` for relevant ADRs that constrain the approach
6. Check `docs/plans/completed/` to see how previous work was structured

After researching, present a summary to the user:
- **Affected files/modules** (existing ones that will be modified + new ones to create)
- **Constraints discovered** (version pins, architectural rules, patterns to follow)
- **Dependencies** (what existing code this builds on)
- **Potential conflicts** (things that might break or need migration)

Ask the user to confirm or correct your understanding.

### Phase 3: Draft Approach

Write a numbered step-by-step approach. Each step must include:

- **Exact file path** to create or modify
- **What the file does** (functions, classes, their signatures)
- **Inputs and outputs** with types
- **Behavior details** — not "handle errors" but "raise ValueError if timestamp is in the future; return empty list if no data found"
- **Dependencies** — what this step imports from / relies on

Present the approach to the user and explicitly ask:

> "For each step, tell me if anything is wrong, missing, or ambiguous. I need to eliminate every assumption before finalizing."

### Phase 4: Ambiguity Elimination

This is the critical phase. Review every step and look for:

- **Implicit decisions:** Where did you assume an approach without the user choosing? (e.g., "normalize features" — with what scaler? fit on training data only or all data?)
- **Missing edge cases:** What happens with empty data, nulls, network failures, concurrent access?
- **Unclear boundaries:** Where exactly does this module's responsibility start and end?
- **Untested behavior:** What specific scenarios need tests?

For each ambiguity found, ask the user directly. Present options with tradeoffs when possible:

> "For normalization, we have two options:
> 1. **RobustScaler** — uses median/IQR, resistant to outliers (good for financial data with flash crashes)
> 2. **StandardScaler** — uses mean/std, faster but sensitive to outliers
>
> Which one? Or should this be configurable?"

Keep iterating until you can't find any more ambiguities. Then ask one final time:

> "I believe the plan is complete. Can you think of anything else that's unclear or missing?"

### Phase 5: Write the Plan

Only after the user confirms the plan is complete, write the final document to `docs/plans/active/`.

Use this structure (from the project's template):

```markdown
# Plan: <Title>

**Status:** draft
**Sprint:** N | maintenance
**Created:** YYYY-MM-DD

## Goal

<1-2 sentences: what does success look like, in concrete terms>

## Context

<Brief summary of current state — what exists, what doesn't, what this builds on>

## Approach

### Step N: <Title> (`path/to/file.py`)

<Detailed description with:>
- Functions/classes to create, with signatures and types
- Exact behavior (inputs, outputs, edge cases)
- What it imports from and what imports it
- Example usage if helpful

### Step N+1: ...

## File Inventory

| Action | Path | Description |
|--------|------|-------------|
| Create | `src/features/price_features.py` | Price action feature functions |
| Create | `tests/test_price_features.py` | Unit tests for price features |
| Modify | `docs/domains/ml-features.md` | Update with final feature list |

## Validation Criteria

- [ ] `make validate` passes
- [ ] <specific, mechanically verifiable criteria>

## Integration Testing

<Describe real integration tests that must run against Docker services (DB, APIs, workers).
Each plan MUST include at least one integration test step that exercises the new code
end-to-end against real infrastructure — not just unit tests with mocked/synthetic data.>

- [ ] <e.g., "Run collector tick and verify feature row written to DB with 40 keys">
- [ ] <e.g., "Run backfill script against historical data, verify N rows inserted">
- [ ] <e.g., "Query DB to confirm data types, null counts, and value ranges">

**If any integration test fails, the executing agent MUST:**
1. Capture the full error output (traceback, logs)
2. Identify root cause — read the failing code, check DB state, inspect data
3. Fix the issue and re-run the failing test
4. Repeat until all integration tests pass
5. Document the failure and fix in the Progress Log

Do NOT mark the plan as complete if integration tests have not been run and passed.

## Escalation Items

<Design decisions that came up during planning and need human input during execution. Remove section if none.>

## Decisions Made During Planning

<Record decisions made in the conversation so the executing agent knows the rationale>

| Decision | Choice | Rationale |
|----------|--------|-----------|
| Scaler type | RobustScaler | Financial data has outliers |

## Progress Log

| Date | Agent | Update |
|------|-------|--------|
```

After writing the file, tell the user:
1. The path where the plan was saved
2. Remind them to change the status from `draft` to `approved` when ready for execution
3. Mention that an agent can now pick it up by following the workflow in CLAUDE.md

## Rules

- **NEVER write code.** This skill produces plans, not implementations.
- **NEVER skip the question phases.** A plan without user input is just your assumptions.
- **NEVER write the final plan until the user explicitly says it's complete.** The iterative process is the value.
- **Every step must have a file path.** "Implement feature X" is not a step. "Create `src/features/price_features.py` with function `compute_returns(df: pd.DataFrame, windows: list[int]) -> pd.DataFrame`" is.
- **Every behavior must be explicit.** "Handle errors gracefully" is not a behavior. "Catch `httpx.TimeoutException`, log with structlog, return empty list, do not retry" is.
- **The plan filename should be descriptive:** `sprint-2-features-edge-analysis.md`, not `plan.md`.
- **Use the existing codebase patterns.** If collectors use tenacity for retries, new collectors should too. If tests use `_mock_response()`, new tests should follow the same pattern.
- **Every plan MUST include an Integration Testing section.** Unit tests with synthetic data are not enough. The plan must specify real end-to-end tests that run against Docker services (DB, APIs, workers, scripts). If integration tests fail during execution, the agent must debug and fix before marking the plan complete — never skip this step.
