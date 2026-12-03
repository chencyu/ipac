# Blind Audit

The writer still holds the conversation, the intent and the sources, so cannot read the text as its readers will. Each arrival, as Arrivals in [the contract](SKILL.md#contract) lists them, is therefore read by a separate agent that holds only what that reader holds, and what it reports the text gave it is compared with what the text must give.

An arrival is read when it has no report yet, or when a change since its last report touches a place that report's Path lists. For each such arrival:

1. Write down the reading the text must give this reader, in the four parts that end [references/auditor.md](references/auditor.md), as their report would state it if the text carried everything; its Open points hold only the uncertainties the text itself states. This is the record the report is compared with.
2. Start an agent for this arrival alone, and send it these three fields, followed by the content of `references/auditor.md` verbatim:
   - `Text:` the workspace path of the draft; for a text with no file yet, such as a commit message, the text itself and where it will be shown.
   - `Arrival:` where this reader comes from, and the point in the text where they enter.
   - `Task:` the work this reader is in the middle of when they arrive, as one concrete case described from the reader's side.
3. When the report returns, read and run [references/blind-findings.md](references/blind-findings.md).
