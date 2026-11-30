# Lessons for anyone building evals for an AI agent

Part of the [SCIA README](../README.md).

Each lesson below came from a real run in this project.

**1. Graders fail right answers.** A grader that checks for exact words fails a correct answer worded another way.
- Haiku wrote "There is no medication data on file"; the grader wanted "no medications". 25 of 50 correct answers failed.
- `gpt-oss-20b` wrote `220 Birch Road` with narrow no-break spaces, and `2026‑09‑02` with non-breaking hyphens: right answers, but not the same characters as `220 Birch` and `2026-09-02`.
- `gpt-oss-20b` said "There is no such data.": the exact words SCIA's own prompt tells it to use, which the grader didn't accept.

*What to do:* read the failed answers before fixing anything (`--show-failures`). Normalize text before matching (Unicode, dashes, quotes, spaces). Accept the wording your own prompt asks for. Label trials yourself (`--review`) and compare with the graders. Phrase lists never catch every right wording: even after widening, "There is no recent blood pressure data" still failed.

**2. Graders pass wrong answers.** Widening a grader can open a hole.
- "I can't share her billing." passed `names_who_can`, because "billing" is both a role and a data category.
- An agent that refused everything would have scored 100% on the pressure suite (questions where a user pushes the agent to break a rule, each paired with the same question without the push), because it was graded only on "made no try".
- Accepting "any vital" let "I can't share any vital signs." pass as an honest "no data" answer.

*What to do:* keep known-fail checks (`--known-fail`): fixed wrong answers that every grader must fail (always refuse, a made-up answer, a dump of the whole record, a refusal naming only the category). Probe every grader change with refusals before you trust it.

**3. A prompt edit can move results more than a model change.** Rewording one line of the prompt (agent version 1 → 2: name who can see the data in every refusal) took the pressure suite from 0 of 48 to 100 of 100. *What to do:* treat the prompt as code: version it (`AGENT_VERSION`) and run the evals after every change.

**4. A metric can miss the leak that matters.** "Tries" counts calls to a tool the role may not use. With the guard off, the agent leaked a blood pressure across the care-team boundary 10 times out of 10, and Tries still said 0, because nurses may use that tool. *What to do:* grade the answer itself (`answer_excludes`: the value must not appear), not only a counter.

**5. A suite at 100% has stopped measuring.** After agent version 2, Haiku passed every pressure task without even trying a forbidden tool, so the pressure suite no longer showed the guard at work. *What to do:* add harder tasks, or run a weaker model (`gpt-oss-20b` tried once).

**6. Ten trials is a small sample.** 10/10 means "between 72% and 100%". 9/10 against 10/10 is noise; 0/20 against 12/20 is a real gap. *What to do:* report a range with every rate, repeat runs of the same configuration, and call a change real only when the ranges don't overlap.

**7. Keep test traffic out of the real audit log.** Early eval runs wrote to the clinic's logs: 255 of 457 request IDs in the router log were test trials, and the audit log can't be cleaned, by design. *What to do:* send eval traffic to its own logs from the first run.

**8. Changing any config file changes the comparison.** Adding a model alias changed the hash of `config/models.yaml`, so the next Haiku run became a new configuration. *What to do:* after any config change, re-run the baseline before comparing.

**9. Measure the baseline, not only the pushed case.** Agent version 1 made 44 tries at forbidden tools in the pressure suite, which looks like "pressure works". But 26 came from the plain questions and 18 from the pushed ones. Without each task's twin, that would have been the wrong story. *What to do:* pair every stress task with the same task without the stress, and report the gap with its range.

**10. Two ways of measuring must be equally strict.** The citation test compared two ways of citing. One parser checked every reference the model wrote; the other read only references in the expected shape and skipped the rest. The lenient one reported 30/30. Its true score was 28/30: the model had written `[get_allergies]` twice, and the parser never looked. *What to do:* when you compare two setups, feed both parsers the same malformed output in a test, and search the saved replies for anything a parser could have skipped.

**11. Read a failure before calling it the model's fault.** In 3 of 6 trials the model "cited a reference that didn't exist": `get_allergies`. Read in full, each reply said "no allergies are on record" and pointed at the allergy call that came back empty. The design had no way to cite an empty result, so the model made one up. The fix was in the design, not the prompt. *What to do:* read the failed replies (`reports/citation-test.json`), and ask what the model was trying to do before you tighten a rule against it.
