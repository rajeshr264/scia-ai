# A day in the hospital

Two stories, one for each use case. All people and patients are made up.

## The night before surgery: triage

Tomorrow's elective surgery list has 40 cases. Some of those patients are sick enough, or on enough medicines, that a **hospitalist** (a doctor who looks after patients while they are in hospital) should **co-manage** them with the surgeon. Reading 40 pre-op notes by hand takes time no one has at night. This is Stanford's surgical co-management (**SCM**) triage, which SCIA copies.

| When | Who or what | What happens |
|---|---|---|
| Evening | Scheduler | The next day's cases are set. |
| Night | SCIA, nightly batch | One workflow per case starts. |
| Night | SCIA, rule screen (code) | Cases that the rules already settle (for example, a planned ICU stay) end as Negative, with no model call. In the 200 synthetic cases, 36 ended this way ([B3 report](../devlog/b3-runs/b3-fake-2/report.md)). |
| Night | SCIA, model | Reads the pre-op note and medicines, answers Affirmative, Maybe or Negative, with quotes. A second call puts that in a fixed form; if it can't, the answer is Maybe. |
| Night | SCIA, guard | Checks the output quotes nothing the role may not see. |
| Night | SCIA | Writes the result and puts the case in the assigned hospitalist's inbox. |
| Morning | Hospitalist (a person) | **Decides.** Confirms or overrides each case, with a reason for an override. |
| If no answer | SCIA timers | A reminder, then the lead hospitalist is asked, then at surgery time the case is recorded `not_reviewed`. |
| Surgery | Surgeon, anesthesia | See the confirmed list. |

**Where AI helps:** reading every note overnight and pointing to the lines that matter. **Where humans decide:** every result is the hospitalist's call. The AI never changes care on its own.

## Preparing for a visit: chart review

A physician has a patient at 9:00 and two minutes to prepare. In the chat they pick the patient and ask "Prepare a pre-visit chart review for her."

1. The agent loads the chart-review **skill** (written steps the agent follows; it grants no access).
2. It calls three tools: visits, diagnoses and medications. The guard checks each one: is this physician on the patient's care team, and may physicians see that data?
3. It writes four sections: recent visits, active problems, current medications, and pending results. The synthetic record has no results, so it says it can't check them instead of guessing.
4. Every line cites its source, such as "[get_visits, 2026-09-02]".

If front desk staff ask the same question, they get the visits only. The other sections say "I can't share this" and name who can. If the physician is not on the patient's care team, nothing comes back.

**How it is checked.** Six eval tasks, graded by code. One grader fails any fact line with no citation, a citation to the wrong tool, or a date not in that patient's record. On the fake model, 6 of 6 passed ([report](../devlog/chart-review-runs/fake-f1.md)). With the real model, 5 of 6 passed: in one answer the model added a line counting the visits without a citation ([M5 paid runs](../devlog/2026-12-08-m5-paid-runs.md)).

**Where AI helps:** pulling the record together in seconds, with sources to check. **Where humans decide:** everything clinical. The skill gives no advice, ranking or diagnosis.
