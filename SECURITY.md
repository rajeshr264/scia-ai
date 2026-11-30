# Security

## What SCIA is

SCIA is a demo. It runs on your own machine, with made-up patient data. It is not built to face the internet, and it must never hold real patient data. The login is a pick list of made-up staff, on purpose: see [ADR-004](docs/adr/004-identity.md).

So some things that would be faults in a real product are known limits here. [SCIA at a glance](docs/at-a-glance.md) lists, layer by layer, what is built, what is left out on purpose, and what is still a gap.

## What counts as a security report

- A way to make the **guard** return data its rules say a role may not see.
- A way to read data that skips the **audit log**.
- A real secret or a real person's data found in this repo or its history.
- A fault in the code that would put at risk the machine of someone who runs the demo as the README says.

## How to report

Use GitHub's private reporting: the **Security** tab of this repo, then **Report a vulnerability**. Please do not open a public issue for these.

The Developer maintains this repo alone and in his own time. Expect a reply within about two weeks.

## Versions

Only the latest commit on `main` is looked after. Older tags are snapshots and get no fixes.
