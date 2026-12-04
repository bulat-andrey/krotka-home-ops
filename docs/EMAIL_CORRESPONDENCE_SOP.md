# SOP: Incremental email reconciliation for WM Krótka 12

## Purpose

Keep request cards and the one-click status report aligned with Outlook without rereading the whole mailbox every time. This procedure imports only new or changed correspondence, records when each mailbox area was checked, and applies status changes only when the email supports them.

This SOP covers reading, linking, and updating records. It does not authorize sending email.

## Two different timestamps

Do not treat these as the same field:

- **Last checked**: the latest successful Outlook sync time for a mailbox folder. Store in UTC; display in Europe/Warsaw.
- **Last correspondence**: the timestamp of the newest email linked to a request. Keep the original sent and received timestamps where available.

The report should show a compact sync line, for example: `Outlook checked through 2026-12-04 14:30 CET · 3 new emails · 2 requests updated · 1 email needs review`. A request card may separately show its latest correspondence date.

## Cursor and deduplication rules

Maintain one sync cursor per mailbox and folder, at minimum for the configured Krótka 12 project folder and **Sent Items**. If Inbox is used as a source, give it its own cursor. Drafts are a separate source and are not treated as sent correspondence.

For each cursor, retain:

- mailbox and folder identity;
- last successful check time;
- folder high-water timestamp and the last processed message ID at that timestamp;
- last attempt time, result, and any error;
- count of new, linked, duplicate, and review-needed messages.

Use the folder's arrival/creation timestamp to page through items. Store both Outlook `sentDateTime` and `receivedDateTime`; scheduled delivery can make these differ. For Sent Items, use the actual Sent Items record and preserve both values rather than silently assuming the compose time was the delivery time.

On each run:

1. Start slightly before the previous high-water mark (a 48-hour overlap is a practical default) so delayed indexing and late-arriving messages are caught.
2. Page until the source reports there are no more results. Process in chronological order.
3. Identify an email by Outlook provider plus Graph message ID, and also retain `internetMessageId` and `conversationId`. Before inserting, check both the Graph ID and Internet Message-ID to avoid duplicates across overlapping runs or folders.
4. Save the email and its attachment names before moving the cursor.
5. Advance the cursor only after every page has been processed successfully. If a page fails, leave the prior successful cursor in place and retry on the next run.
6. Keep a sync-run record so the report can state the checked-through time and summarize the delta.

## Linking messages to requests

Use this confidence order:

1. Exact request code in the subject or body.
2. Exact reply relationship (`inReplyTo` / Internet Message-ID) or a known conversation plus matching request context.
3. Clear subject and content match confirmed by a person.

Do not link a general building or finance email to a specific request solely because it arrived near the same time. Keep ambiguous items in the general correspondence archive and mark them for review. A message that concerns several requests should remain in the archive unless the app supports explicit many-to-many links.

Record real attachment names and omit inline signature images. Preserve the Outlook link and original sender, recipients, subject, and timestamps.

## Applying the new-email delta to a request

Treat email as a new event appended to the request history, not as a replacement for the prior record.

- **Our sent request or follow-up:** link the message, update the last-sent time, and set the request to waiting for a response. Do not mark the request complete.
- **Administrator or contractor reply:** link the message, update the last-response time, summarize only confirmed facts, and set the next action and its check date when the message supports them.
- **Promised document, visit, or repair:** record who promised it, what was promised, and the promised date. Leave the work open until the document or result is received and reviewed.
- **Evidence that work was performed:** record the claim and request the protocol or other evidence if missing. Mark complete only after the outcome is confirmed against the request.
- **Draft:** keep as draft; it must not affect sent dates or make the request appear to have been submitted.
- **Unclear or conflicting message:** do not guess. Preserve the prior status, flag the item for review, and include the uncertainty in the report.

Do not change priority, scope, contractor identity, or completion dates unless the new message explicitly supports the change. Keep the previous summary available in the event history so each change can be traced.

## Per-run review checklist

- [ ] Inbox and Sent Items each have a separate checked-through timestamp.
- [ ] Pagination completed; the cursor advanced only after a successful run.
- [ ] New messages are deduplicated and have sender, recipients, subject, dates, Outlook link, and attachment names.
- [ ] Every new message is linked to the right request or explicitly left for review.
- [ ] Outbound email, incoming reply, and draft are distinguished.
- [ ] Request status and next action changed only from evidence in the new email.
- [ ] DFD/ECD dates are still future-relevant; overdue checks are surfaced.
- [ ] Status report shows the sync watermark and the delta since the previous run.
- [ ] No email was sent as part of reconciliation.

## App behavior

The Outlook sync button and scheduled sync use one cursor per folder. Each run reads from 48 hours before the last folder high-water mark, follows every Graph page, deduplicates messages, and advances the watermark only after that folder finishes successfully. The Mail tab shows the last successful check and the most recent delta for each folder.

Use the same review checklist after synchronization. The cursor proves which folder was checked; it does not prove that an ambiguous email was linked correctly or that a work item is complete.



### Deployment note

As of 4 December 2026, the app server has no Outlook OAuth connection configured. Access through the Codex Outlook connector is separate and does not activate the app's sync button or scheduler. The manual audit checkpoint and its exact scope are recorded in [EMAIL_RECONCILIATION_LOG.md](EMAIL_RECONCILIATION_LOG.md). Until server OAuth is configured and the mailbox is connected in the app, use that log as the manual watermark; an empty app cursor does not mean that no audit was performed.
