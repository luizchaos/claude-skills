# Deliverables

Only when the user asks. In the team's language (English if unsure), in `<docs>`, drafts with their status at the top ("not posted"). Run the claim audit (SKILL.md step 10) first.

## Tone

- **"Possible / probable root cause"** in wiki pages, ticket comments and chat until the bug was reproduced live or the fix was validated where it failed. "Confirmed" only after that. The % stays in the internal docs unless the user asks for it in the text.
- Neutral about people and teams: what the code does, not who is wrong. Names only as owners, reviewers or in history.
- What the user put out of scope (for example production) does not appear at all.
- Follow the team's policy on AI attribution.

## Wiki page (`<ISSUE>-wiki-page.md`)

- Very detailed: summary table, impact, symptom, root cause with pseudo code, evidence, what was ruled out, since when, options with pros and cons and pseudo code, commits / PRs, open points, references.
- **Log lines inline**, with date (UTC), service, pod, `file:line`, message, and the export each came from.
- **No reference to any local `.md`**: the user shares only the exports. List them by file name, no links.
- Separate observed from inferred. The page must stand alone for someone who never saw the chat.
- Options: what each solves **and does not solve**, owner, effort, risk. End with the decision requested from the team; do not decide for them.
- Once published: put the link in the comments, mark the file PUBLISHED (URL, page id).

## Ticket comments (`<ISSUE>-ticket-comment-<topic>.md`)

- Short. More than ~15 lines → split: 1 summary + wiki link, 2 options, 3 decision.
- Use the markup of the tracker (Jira wiki markup, GitHub Markdown…) between two `---8<---` lines, and say in the header in which editor mode to paste it (Jira: **Text tab**; pasted in Visual, bold and lists are lost). Write a plain-text version if the user prefers.
- Mentions only with usernames seen in an export; list who still has to be tagged by hand, above all the **owners of each option**.
- Posted → record time and differences from the draft.

## Chat message (`<ISSUE>-message-<who>.md`)

Plain text in a code block, at most three short paragraphs: what happened, state now, what is needed from them, link. No log lines.

## Attachments

Only exports that passed `secrets`, or their redacted copies. Say which files are the redacted ones.
