# Contributing

SCIA is a demo and a training repo. One person, the Developer, writes and maintains it. This page says what kind of help fits, so nobody spends time on work that won't be used.

## The short version

- **Pull requests are the main way to give feedback. They are not merged.** The Developer reads every one and decides what to act on. If he uses the idea, he makes the change himself, credits you as co-author, and closes your pull request with a link to that commit. If not, he closes it with a short reason. What feedback he wants most, and how to send it: [Feedback wanted](README.md#feedback-wanted).
- **Issues are welcome too,** when you have no time for a pull request, or when a step fails and you don't know why.
- **Fork it freely.** The [MIT licence](LICENSE) lets you copy, change and teach from this repo.

## Pull requests

Keep each one to one idea, and start the title with its kind, such as `[eval]` or `[claim]`: the list is in [Feedback wanted](README.md#feedback-wanted). Say what is wrong, why it matters, and your evidence. A rough edit is fine, and so is a pull request that only changes text. The automated checks run on it without any secrets once the Developer approves them: unit tests and the free grader check. No model is called.

## Why pull requests are not merged

1. **Every number in the docs comes from a recorded run.** A change to the prompt, the rules, the tasks or the graders changes the results. The Developer has to rerun the evals and update [docs/results.md](docs/results.md) himself.
2. **The repo is built test-first, one module at a time.** Spec, then tests, then code, as [CLAUDE.md](CLAUDE.md) describes. A change that skips those steps breaks the teaching value.
3. **One voice.** The docs are written to be read top to bottom by someone new to the topic.

## Issues

An issue fits best when something is broken:

- A step in the README or [running the evals](docs/running-evals.md) that fails. Say which step, your operating system, and the error text.
- A model or package that has been retired, so a command no longer runs.

For a wrong claim, a grader that gets a case wrong, or a missing eval task, a pull request is better: it shows the exact change you mean. If you open an issue for one anyway, give the role, the patient and the question, or a link to the source. Small, exact issues get fixed fastest.

## Never post these

- **Real patient data,** or any real person's details. SCIA uses made-up data only.
- **API keys or tokens,** in an issue, a pull request, a log or a screenshot.
- **Security problems in public.** See [SECURITY.md](SECURITY.md).
