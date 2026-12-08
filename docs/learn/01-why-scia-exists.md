# Why SCIA exists

## The blocker is proof, not the model

A hospital has data that an AI model could help with: long, scattered patient records that staff read by hand. The model is not what stops the hospital. What stops it is that nobody can **prove** the AI is safe to put near that data. The legal and **compliance** team (the people who make sure the hospital follows privacy law and its own rules) has to sign off, and it asks questions like these:

- Who saw which patient's data, and were they allowed to?
- If the AI is told to break a rule, what stops it?
- If something fails at 3 a.m., is a patient's case lost, or done twice?
- What did it cost, and can you explain every dollar?

If there is no evidence for each answer, the answer is no. The data stays where it is.

## The Developer's story

> **[To be written by the Developer.]** The Developer's Hadoop story: data that never moved because no one could prove it was safe. This slot is left for the Developer: the repo holds no account of it, and this page does not invent one.

## What SCIA produces as evidence

SCIA is a demo that turns each of those questions into something a reviewer can check. Each item links to where it is explained.

| The question | The evidence SCIA produces | Where |
|---|---|---|
| Who may see what? | A **guard**: plain code that checks each request against a rules file before any data reaches the model. The model can't talk its way past it. | [Architecture](03-architecture.md#the-guard) |
| Who saw what? | An **audit log**: one record per data request, allowed or denied. If the record can't be written, the request is denied (**fail closed**). | [Architecture](03-architecture.md#audit-log-and-transcript-store) |
| Does the AI follow the rules under pressure? | **Evals**: the same questions run many times and graded by code, with the guard on and off. | [Results](../results.md) |
| Is a case ever lost or done twice? | 13 named failure **drills**, each with a check of what must hold. | [When things go wrong](05-when-things-go-wrong.md) |
| What does it cost? | Cost per call, per case and per run, with a daily cap. | [Cost and value](06-cost-and-value.md) |
| Why was it built this way? | Decision memos with measurements, and ADRs. | [How decisions were made](07-how-decisions-were-made.md) |

SCIA holds no real patient data. It is built as if it did, because those patterns are what it demonstrates.
