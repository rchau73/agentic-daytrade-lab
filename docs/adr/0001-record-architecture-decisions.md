# 0001. Record architecture decisions as ADRs

- Status: Accepted
- Date: 2026-12-16

## Context

This repository is built partly by AI agents and read by people who were not there when it was designed: reviewers, contributors and hiring managers.
Code shows *what* was built; it rarely shows *why*, or which alternatives were weighed and rejected.

## Decision

Every decision that is expensive to reverse (a framework, a provider, a data store, a protocol, a security boundary) gets an ADR in `docs/adr/`, in MADR form, numbered in order, listed in `docs/adr/README.md`.
An ADR is written in the same pull request as the change it explains.
The agents read the ADRs as context (they are part of the RAG corpus, later), so a decision constrains the agents as well as the people.

## Consequences

- A reader can learn the system's shape from about ten short files.
- Changing a recorded decision costs one more file: the new ADR supersedes the old one, and the trail remains.
