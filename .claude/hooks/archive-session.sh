#!/usr/bin/env bash
# SessionEnd hook: copy this session's transcript to an archive folder.
#
# Claude Code passes JSON on stdin with session_id, transcript_path and reason.
# The archive folder is SCIA_SESSION_ARCHIVE, or .sessions/ at the repo root
# if it is unset. .sessions/ is in .gitignore: transcripts hold patient rows
# and every file Claude read, so they never go into git.
# Copies are made again if a resumed session ends later, so the archive
# always holds the latest version of each session.
set -euo pipefail

repo_root="$(cd "$(dirname "$0")/../.." && pwd)"
dest="${SCIA_SESSION_ARCHIVE:-$repo_root/.sessions}"
input="$(cat)"

session_id="$(jq -r '.session_id' <<<"$input")"
transcript="$(jq -r '.transcript_path' <<<"$input")"
reason="$(jq -r '.reason // "unknown"' <<<"$input")"

[ -f "$transcript" ] || exit 0
mkdir -p "$dest"

# The transcript, plus its folder of large tool outputs and subagent logs.
cp -p "$transcript" "$dest/"
side_dir="${transcript%.jsonl}"
[ -d "$side_dir" ] && cp -Rp "$side_dir" "$dest/"

# One line per session end: local time, session ID, why it ended.
printf '%s\t%s\t%s\n' "$(date '+%Y-%m-%d %H:%M')" "$session_id" "$reason" >> "$dest/index.tsv"
