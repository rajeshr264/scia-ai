# ADR-011: Which PII masking job comes first, and with which tool?

- **Status:** Draft. On the backlog; not needed for the first build.
- **Date drafted:** 2026-11-20

## Question

Later, which job should a PII masking tool do first in SCIA, and which tool?

## Why it matters

Teams that put AI on patient data usually need PII masking too. The guard shows access control: who may see which field. It does not show masking, which is the neighboring problem.

## Why not now

- SCIA's data sits in known columns. The guard removes a column by name, with certainty. A PII tool guesses where sensitive data is, so it misses some.
- SCIA has no free text. Synthea's CSV output has no visit notes.
- Masking the chat itself breaks the product: a nurse needs the name and the medication.

## Jobs a PII tool could do

| Job | What the tool does | What you gain | What it costs |
|---|---|---|---|
| A. Hide identifiers from the model vendor | Swaps names and IDs for tokens before the model call, and swaps them back in the answer. | The vendor never sees real identifiers. Closest to what data privacy vendors sell. | The swap must be exact both ways. A missed name leaks; a wrong swap corrupts the answer. |
| B. Check the answer | Scans each reply for patterns such as a social security number before the user sees it. | A second layer behind the guard. Catches data the user typed into the question. | False alarms block good answers. |
| C. Clean logs and eval results | Masks patient data in saved transcripts and traces. | Fewer places that hold patient data. | Masked transcripts are harder to debug. |

**Notes, 2026-11-26.**

- **Job B is not the answer check.** Job B scans a reply for patterns, such as the shape of a social security number. The answer check in [ADR-014](014-step-map.md) matches sources: an answer must cite rows the guard allowed. One guesses; the other compares.
- **Job C has a named scope.** The places that hold record content outside `scia.db` are listed in [ADR-007](007-audit-log.md): the two transcript stores, guard-off eval transcripts, grader notes in `evals.db`, and the two console commands.
- **Notes would force this decision.** The write path starts with readings only, partly for this reason ([ADR-015](015-writes.md)).

## Tool candidates

- **Presidio.** Open source, from Microsoft. Finds and replaces PII in text. Runs on your own machine.
- **A commercial data privacy product.** Shows the demo working with a tool a clinic might buy.
- **A cloud service** from AWS or Google. Sends text to the cloud to be scanned.

## A second eval target

A PII tool has a catch rate and a false-alarm rate. Measuring both uses the same math as checking a judge model.

## What the Developer has said so far

- "Yes, add it to the backlog."
- Believes legal and regulatory compliance will block AI rollout in most enterprises, so masking is worth showing.
- Has not said which job comes first.

## Recommendation

Job A first, because it is what commercial data privacy tools focus on. Adding free-text visit notes would force this decision earlier, because the guard cannot strip a name out of a sentence.

## Decision

_The Developer writes this._

## What follows from it

_Fill in after the decision._

## Sources

- Thoughtworks Technology Radar, Presidio: https://www.thoughtworks.com/en-cn/radar/languages-and-frameworks/presidio
- AWS, "Building a HIPAA-ready generative AI architecture for healthcare": https://aws.amazon.com/blogs/industries/building-a-hipaa-ready-generative-ai-architecture-for-healthcare-on-aws/
