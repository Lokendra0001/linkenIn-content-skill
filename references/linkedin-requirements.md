# LinkedIn Requirements

LinkedIn platform limits used by the pipeline, each with its source and confirmation status.
Limits that are not documented are not guessed: steps record them as outstanding.

## Post text (caption)

| Limit | Value | Source | Status |
|---|---|---|---|
| Post text length | 3000 characters | LinkedIn UGC Post API documentation (legacy): text of a post, max 3000 characters | Documented for the legacy API; unconfirmed for the current Posts API `commentary` field. Step 10 confirms before export. |
| Text before "see more" | unknown | not documented by LinkedIn | Not enforced; hooks are written to work early in the caption. |

Configured in `config/content-preferences.yaml` → `writing.caption` and enforced by Step 07.

Sources:
- [UGC Post API (legacy), Microsoft Learn](https://learn.microsoft.com/en-us/linkedin/compliance/integrations/shares/ugc-post-api)
- [Posts API, Microsoft Learn](https://learn.microsoft.com/en-us/linkedin/marketing/community-management/shares/posts-api)

## Not yet confirmed

Document (PDF) size and page limits, image and video sizes, aspect ratios and durations, document
titles and alt-text support through the publishing integration. Steps 08 and 11 confirm them from
official documentation before they are enforced.
