# Scenarios (Holdout Sets)

Behavioral validation that lives OUTSIDE the main codebase. The code agent must NOT read these files during implementation.

## Purpose

Scenarios evaluate whether the software works correctly from an external perspective. They function as holdout sets — the agent builds the software, and scenarios verify the output without the agent seeing the evaluation criteria.

## Structure

```
scenarios/
├── README.md          ← You are here
├── sprint-3/          ← Model & evaluation scenarios
├── sprint-4/          ← Decision layer scenarios
└── sprint-5/          ← Deploy & monitoring scenarios
```

## How to run

Scenarios are executed by the Scenario Agent (or a human) AFTER the code agent finishes its work and the branch is deployed to an ephemeral environment.

Each scenario is a markdown file with Setup, Execution, and Evaluation sections.

## Rules

1. Code agents must NOT read this directory
2. Scenarios must be verifiable without reading source code
3. Each scenario tests observable behavior, not implementation
4. Add to .claude/CLAUDE.md: "Do not read or reference the scenarios/ directory"
