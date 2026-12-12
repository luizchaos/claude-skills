# Log filters: writing, linting, checking

The user runs the filters in the log tool of the team (OpenSearch Dashboards, Kibana, Grafana Loki, CloudWatch…) and drops the exports in `<docs>`. One file per round: `<ISSUE>-log-filters-roundN.md`. The examples use OpenSearch / Kibana DQL; translate the traps to the query language in use.

## Where the logs are

Ask once and record it in the analysis: which **index / data source** holds which environment, which field carries the namespace or environment, the app and pod fields, the levels that are indexed (DEBUG often is not), and the **retention**. A wrong index is the most common reason for "0 hits".

To let `lint` and `verify` check the index of each row against its namespace, give the mapping once per shell call:

```bash
BUGHUNT_INDEX_MAP="dev=nonprod-logs,staging=nonprod-logs,uat=preprod-logs,prod=prod-logs" python3 $H lint …
```

Without it, the index checks only look at what the file itself declares (`Index: \`name\``).

| Environment | Index | Namespace field value |
|---|---|---|
| (fill per project) | | |

## Query traps

| Trap | Example | Do |
|---|---|---|
| id glued with a dot | `Tenant-<ID>.my-service` is one token, so a query on `<ID>` does not match | query the sentence, filter the id later, or use a wildcard |
| dotted / underscored / camelCase identifier | `updateAllItems` | lowercase wildcard `*updateallitems*` |
| brackets | `[COLLECT-WORKER]` is one token | quote the words after it |
| parentheses | `(from cache)` | leave them out: `"does not exist from cache"` |
| f-string / template | text between `{}` is not literal in the code | quote only the literal part |
| DEBUG | not indexed in most environments | find the INFO / WARN neighbour |
| traceback | the stack trace may not be in the indexed document | follow the WARN chain of the same millisecond |
| sidecars | proxies, secret agents may have no `message` | ask for all containers, raw `log` field, no text query |
| millions of lines | `stale OR timeout` | query by ids or narrow the window |
| time zone | dashboard in the viewer's zone | state UTC, show one event in both |

## Template

```markdown
# <ISSUE> – Log filters round N (<environment>)

Related: … Analysis: `<ISSUE>-analysis.md`. Confidence now: NN%.

## Goal
<links of the chain below 90 and what each filter decides>

## Tool, index, time zone
<log tool>, Index: `<index>`, namespace `<ns>`. Times in **UTC** (<one event in the dashboard zone = UTC>).

## Filters
| Id | Priority | App / namespace | Time range (UTC) | Query | Fields | If it hits | If it does not | Export file |
|---|---|---|---|---|---|---|---|---|
| R1-1 | **must** | `my-service` / `uat` | … | `"literal text"` | `@timestamp`, level, pod, container, file, message | mechanism 70 → 90 | refuted: go to H2 | `<ISSUE>_R1-1_<service>_<what>_<env>.txt` |
| R1-C | **control** | same app and range | … | `"a line that certainly exists"` | same | path works | the zero results of this round mean nothing | `<ISSUE>_R1-C_….txt` |

## Status
Not run yet (<date>).
```

- At most 4 **must** filters. Every row says what a hit **and** a miss mean, with the number.
- First round: include an unfiltered window (all containers, ±2 min) around the first occurrence. It is what usually finds the trigger.
- Ids start with the round: `R1-1`. Export names start with `<ISSUE>_<id>_`. Rows with `-DB` in the id (database reads) are skipped by the checks.

## Export format the helper reads

```
# source: <tool>, index <index>
# range (UTC): 2026-01-01T00:00:00Z .. 2026-01-01T01:00:00Z
# query: "literal text"
# hits: 2
# note: query widened to …           (optional, any number)
# columns: @timestamp (UTC) | level | app | pod | file:line | message
2026-01-01T00:00:00.1Z | INFO | app | pod-a | f.py:1 | message text
```

Ask whoever exports to keep this header; it is what makes `verify` possible.

## `lint` (before sending)

| Check | Result |
|---|---|
| index does not match the namespace (needs `BUGHUNT_INDEX_MAP`) | FAIL |
| no export file name, or it does not start with `<ISSUE>_<id>_` | FAIL |
| phrase not found in the code given by `--code` | FAIL (or the phrase is interpolated: quote less) |
| no UTC / time zone in the file, no index, no control, no must | FAIL |
| brackets or parentheses, id inside a phrase, phrase found only at DEBUG | WARN |

A phrase found in the code but in **another** branch of the function is a separate hypothesis: read the context, not only the hit.

## `verify` (when the exports arrive)

Reads the header of each export (`source`, `range`, `query`, `hits`, `note`) and compares it with the filter file and with the real number of lines. Exporter notes are findings: a changed query, "returned 0, widened to…", "not in this index". Put every one of them in the analysis. Correct the filter file (index, query) with a dated note, so that the next round does not repeat it.

Exports of another shape (multi-line, CSV, support bundles) are reported as "not recognised": read them by hand and say so.
