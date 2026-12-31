# Validate transcripts

A page on your own computer. You listen to a call, follow its transcript, and approve or reject it.

```
just validate-ui
```

The first time, it opens Google's sign-in. Use your work account. Then it opens http://localhost:8766.

1. Calls that still need a decision come first, with those our checks noticed at the top.
2. Play the call. The current line is marked. Click any line to hear it.
3. Press the flag on a line that is wrong. Its time goes into the note, so you only add what is wrong.
4. **Approve** or **Reject**. Rejecting needs a note.

Decisions go into the table `validations`, with your account and the time. Rejected transcripts also go into `rejected`. You can
change a decision later: the newest one counts. If a transcript is replaced, it needs a new decision. The page then shows the
earlier notes, and can copy them.

Only transcripts with times are shown. Recordings are copied to a temporary folder and deleted when you stop the page with
Ctrl+C. Nothing is sent to Gemini, and only your own computer can open the page.

Without `just`, run `uv run python -m app` in this folder.

## Access you need

- **BigQuery Job User** on the project
- **BigQuery Data Editor** on the dataset `audio_transcription_bq`
- **Storage Object Viewer** on the bucket with the recordings
