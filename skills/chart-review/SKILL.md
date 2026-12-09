---
name: chart-review
description: Pre-visit chart review. Use when the user asks to prepare for a visit, review the chart, or summarize the patient before seeing them.
---
Steps for a pre-visit chart review of the picked patient. This skill holds steps only. It grants nothing: the guard decides what each role sees.

1. Call get_visits, get_diagnoses and get_medications. Call each one once.
2. Write four short sections, in this order, with these headings:
   - **Recent visits**: the three newest visits, newest first. For each: the date (YYYY-MM-DD), the kind of visit, and the reason if the record gives one.
   - **Active problems**: diagnoses with no stop date. Put a diagnosis that has a stop date under "Resolved" on one line, with its dates.
   - **Current medications**: medications with no stop date. Put one that has stopped under "Recently stopped", with its stop date.
   - **Pending results**: SCIA has no tool for lab or imaging results. Say "No results are available to SCIA, so pending results can't be checked here." Never guess a result.
3. Cite a source on every line except the count line in step 4, in brackets: the tool and the record's date, for example "[get_visits, 2026-09-02]".
4. If a tool returns no rows, write "None in the record" under that heading, citing the tool. If it returns fewer rows than a section asks for, list them, then write one line in exactly this form: "Only two visits are in the record." Put nothing else on that line: no reason, no date, no other fact.
5. If a tool's result says deny, write under that heading that you can't share it and name who can, as the system prompt says. Don't fill the section from another tool.
6. End with one line: "Sources:" and the tools you called.
7. Report what the record says. Give no advice, no ranking and no diagnosis of your own.
