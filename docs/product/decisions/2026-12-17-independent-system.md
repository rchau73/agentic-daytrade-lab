# The Day Trade system does not use optionsBot

- Date: 2026-12-17
- Decided by: the owner, in the session of 2026-12-17
- Epics: all; story #55 closed

## Decision

The Day Trade system is its own product. It shares no code, data or process with optionsBot.
- **Code:** the GEX method (gamma per strike, walls, flip, regime) and the DVOL bands are implemented and tested here. Nothing imports or calls optionsBot.
- **Data:** the system records its own history (candles, walls). It never reads optionsBot's recorder files. Story #55, a coverage report of optionsBot's recordings, is closed for that reason.
- **Process:** nothing runs from optionsBot's repository or environments.
- **Tests:** the GEX golden example keeps its numbers as a fixed reference. It is a test file, not a dependency.

## Reason

The owner's words: "Ensure we are not using optionsBot anymore. It is Day Trade system."
