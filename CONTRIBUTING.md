# Contributing

SCIA is a demo and a training repo. One person, the Developer, writes and maintains it. This page says what kind of help fits, so nobody spends time on work that won't be used.

## The short version

- **Issues are welcome.** Tell the Developer what is broken, unclear or out of date.
- **Pull requests are the main way to give feedback. They are not merged.** The Developer reads every one and decides what to act on. If he uses the idea, he makes the change himself, credits you as co-author, and closes your pull request with a link to that commit. If not, he closes it with a short reason. What feedback he wants most, and how to send it: [Feedback wanted](README.md#feedback-wanted).
- **Fork it freely.** The [MIT licence](LICENSE) lets you copy, change and teach from this repo.

## Why pull requests are not merged

1. **Every number in the docs comes from a recorded run.** A change to the prompt, the rules, the tasks or the graders changes the results. The Developer has to rerun the evals and update [docs/results.md](docs/results.md) himself.
2. **The repo is built test-first, one module at a time.** Spec, then tests, then code, as [CLAUDE.md](CLAUDE.md) describes. A change that skips those steps breaks the teaching value.
3. **One voice.** The docs are written to be read top to bottom by someone new to the topic.

## What makes a good issue

- A step in the README or [running the evals](docs/running-evals.md) that fails. Say which step, your operating system, and the error text.
- A claim in the docs that is wrong, or was right and has gone out of date. A link to the source helps.
- A case the guard or a grader gets wrong. Give the role, the patient and the question.
- A model or package that has been retired, so a command no longer runs.

Small, exact issues get fixed fastest.

## Never post these

- **Real patient data,** or any real person's details. SCIA uses made-up data only.
- **API keys or tokens,** in an issue, a pull request, a log or a screenshot.
- **Security problems in public.** See [SECURITY.md](SECURITY.md).

## Pull requests

Keep each one to one idea, and start the title with its kind, such as `[eval]` or `[claim]`: the list is in [Feedback wanted](README.md#feedback-wanted). Say what is wrong, why it matters, and your evidence. The automated checks run on it without any secrets once the Developer approves them: unit tests and the free grader check. No model is called.
