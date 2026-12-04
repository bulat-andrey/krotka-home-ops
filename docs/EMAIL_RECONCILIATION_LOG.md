# Email reconciliation log — WM Krótka 12

## 2026-12-04 · full reconciliation

**Completed:** 2026-12-04 20:16 CET
**No email was sent during this audit.**

### Sources and watermarks

| Source | Checked scope | Latest item seen | Result |
|---|---|---|---|
| Outlook project folder `_WM_Krotka12` | Complete folder listing; 28 messages | 2026-12-04 13:09:39 CET | All 28 compared with app correspondence |
| Outlook Sent Items | Search `from:bulatov.andrey@outlook.com received>=2026-11-25`; 35 results, no further page | 2026-12-04 14:07:02 CET | 20 request-related sent messages imported; drafts excluded |

For the next incremental check, start 48 hours before each source watermark and deduplicate by Outlook message ID and Internet Message-ID. The Sent Items search above is scoped to the user's messages since 25 November; it is not a full historical scan of the Sent Items folder.

### App reconciliation

- 48 Outlook correspondence records are now stored: 28 from the project folder and 20 sent messages.
- 38 records are linked to requests. The remaining 10 are general administration, finance, or multi-topic correspondence and stay in the archive without a guessed request link.
- Two previously unlinked project-folder messages were linked to KRT-2026-0016 (CentralGaz's 2025 PDF) and KRT-2026-0018 (Strażpol's response about garage lockers).
- Replaced generic attachment placeholders with actual file names, excluding inline signature images.
- Corrected administrator-to-contractor emails to outgoing direction.
- KRT-2026-0020 has no recorded reply from BZP Obiekt; its reply date was cleared.
- KRT-2026-0023 has no sent message in Sent Items; it is marked as a draft with no sent date.
- The current gate inspection, intercom, boiler sensor, garage-heating, fire-signage, and lockers summaries reflect the latest confirmed correspondence.

### App sync availability

The server-side Outlook OAuth integration is currently not configured and no mailbox is connected inside the app. The Codex Outlook connector used for this audit is a separate connection. The app cursor and automatic sync will become active after server OAuth is configured and Outlook is connected from the app.
