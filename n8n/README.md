# Publishing to LinkedIn with n8n (optional, separate flow)

The skill stops at the Google Sheet. It never posts to LinkedIn and never picks a publishing time. If you want the
finished posts published automatically, this folder holds a ready-made **n8n** workflow that does it. You can skip
it and post by hand from the Sheet, or use any other scheduler.

## What the workflow does

`linkedin-publisher.workflow.json` ("LinkedIn Publisher"):

1. Runs every day at 08:00 (India time by default).
2. Reads the **Content** tab of the Google Sheet and picks the next row that has a post and is not uploaded yet.
3. Publishes it to LinkedIn by its **Type**: a text post, an image (infographic), a PDF carousel or a video.
4. Writes **Uploaded = Yes** and the **Published Date** back to that row.

Those two columns are the only ones the workflow writes. The skill fills everything else and, on its next run,
records the row as published (it turns light green).

## Setup

1. In n8n, import `linkedin-publisher.workflow.json`.
2. Attach your credentials to its nodes: a Google Sheets credential that can edit the spreadsheet, and a LinkedIn
   OAuth2 credential for the account that posts.
3. Point the Google Sheets nodes at your spreadsheet and its **Content** tab.
4. Run it once by hand to check, then activate it.

Change the time in the "Every day at 08:00" node if you want another slot.

## Troubleshooting

| Problem | Fix |
|---|---|
| Stops with "Type not supported yet" | The row's Type has no publishing path in the workflow; check the Type cell |
| Stops with "Video not processed" | LinkedIn did not finish processing the video in time; run the workflow again |
| Nothing is published | No row is waiting: every post is already uploaded, or the skill has not exported new ones |

## Maintenance

`update_pick_node.py` patches the "Pick next post" node of a live workflow through the n8n API (it reads
`N8N_API_KEY` and the optional `N8N_BASE_URL` from the skill's `.env`). It shows the change first and saves only
with `--apply`.
