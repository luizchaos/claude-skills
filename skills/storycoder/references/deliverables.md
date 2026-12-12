# Deliverables

Beyond the analysis, plan and summary, only when the user asks. In the team's language (English if unsure; a chat reply follows the language of the chat it answers), in `<docs>`, status at the top ("draft, not posted" / "waiting for approval" / posted at …). Claim audit first (SKILL.md step 12), then `python3 $S text <file>`.

## Acceptance table (in `<ISSUE>-dev-plan.md`, read by `ac`)

```markdown
## Acceptance

| AC | What | Service | Level | Evidence | Missing |
|---|---|---|---|---|---|
| AC1 | Items are read through the new library | items-service | real | real-tests §2.3 | |
| AC2 | Same responses with the flag off | items-service | unit | 212/212 both modes | real run |
| AC3 | Old settings documents still load | items-service | none | | fixture |
| AC4 | Documentation sub-task | – | n/a | label no-doc | |
```

Levels: `none` `read` `unit` `real` `ci` `merged` `n/a` (n/a needs a reason in Evidence). A level above `none` needs evidence that someone else can open: a section, a SHA, a pipeline. Keep AC ids stable; AC dropped by a decision become `n/a` with who and when.

## Analysis and plan

Analysis: context table, TL;DR, current state with `repo/path:line` and SHA, siblings compared, facts per environment, decision table, risks, open questions with default, revision history at the top. A correction keeps the old statement with "wrong, corrected in §N". Plan: SKILL.md step 5, plus "Deviations" and "Implementation status (date)" as the work goes.

## PR description (`<ISSUE>-pr-description-<repo>.md`)

Header outside the body: repo, branch, base SHA, status, link when it exists, history of the texts. Body between `<!-- PR-BODY-START -->` and `<!-- PR-BODY-END -->`; that text and nothing else is posted.

- **What** (files and behaviour, counts from `diff`), **Why**, **Why now** if main is broken without it, **How tested** (table per mode, short), **Notes for reviewers**, dependency and merge order. Links to the sibling PR and the ticket.
- No internal hosts, tenant ids, kubeconfig paths, harness scripts, local `.md` references. Nothing the user took out.
- Anything not tested is said, unless the user removes it; then the fact stays in the summary.

## Status table for the ticket

```
| Service | Language | Needs code change? | PR / Status | Tested? |
|---|---|---|---|---|
| items-service | Node.js | Yes (4 files) | #192 - In Review | Yes |
| support-lib | Go | No | N/A (no change needed) | N/A |

_Updated on 2026-11-19 14:16 (local time zone)_
```

Use the tracker's markup (Jira wiki markup uses `||` headers). All services, also those without change. Status words are the user's: keep what they chose until they change it. **Complete table every time**, old versions kept below in the file. The user may edit the pinned one by hand: ask for it before overwriting.

## Other ticket comments, chat, questions

- Short; three paragraphs at most in chat; plain text; no log lines, no internal numbering.
- Say in which editor mode to paste (Jira: **Text tab**). Mentions only with usernames seen in an export.
- Questions to people: one file, numbered, each with why it matters and our default; a table tracks asked / answered (date, literal words). Send first to who decides; ask before mentioning someone else. Check that the question is still open before drafting.
- Answering "why" from a reviewer or lead: the direct answer in the first sentence, our mistake included, one supporting fact.
- Do not promise follow-ups or take tasks for the team that the user did not accept.

## Wiki page

Stands alone for someone who never saw the chat: what changes, per service, with before / after code, data and API impact, options, rollout, tests, open questions. References checked by script against the SHA. Names only as owners, reviewers and addressees of questions. No local `.md` references, no mention of scripts or of chat unless the user wants it. Published → link and page id in the file, and every later change listed for the user to apply there.

## Story texts

Description for a new or cloned story: goal, scope in / out, technical notes, testable AC, functional test cases, dependencies. Check first that the story does not already exist.

## Estimate

Per work item: code, tests, real run, PR and rollout. Say which items wait for someone. Compare with the sprint end and say early what does not fit and what is **never** cut (security tests, flag-off behaviour).
