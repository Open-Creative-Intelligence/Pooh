# Shared desktop and web tasks

The desktop adapter uses the existing workbench HTTP API. It does not run a second
agent, copy a published project, or directly write into `runs`.

Use `python -m spatial_harness.project_client --url http://127.0.0.1:8765 projects`
to identify a project; use `status PROJECT_ID` to read its current version, saved
feedback and tasks. On a forwarded desktop port use `--url http://127.0.0.1:18765`.

To execute an existing saved annotation through the exact web generation path:

```
python -m spatial_harness.project_client submit PROJECT_ID FEEDBACK_ID --engine codex --backend codex --model MODEL_ID
```

Pass the intended model ID explicitly when comparing runs. Omitting it uses the
server default, not the current desktop conversation model. For a task waiting
for input, use `answer PROJECT_ID JOB_ID TEXT`. Query status again to see changes.
A running web task is inspected, not resubmitted. Submission is not retried
automatically after a timeout: first check task history to avoid duplication.

The existing server enforces project busy checks, feedback version and scene
hash checks, isolated candidate branches, and acceptance conflict checks. Results
remain candidates for web review; the adapter never auto-accepts. Web polling
shows the same task. Refresh the project if a completed task was submitted while
the page was idle. This does not synchronize conversation histories or transfer
this desktop agent into the web process.

Codex execution snapshots the skill and input hashes in its existing run record.
Actual selected model and execution failures remain in the task logs. Shared
execution avoids tool/environment differences; it is not a guarantee of identical
geometry or reconstruction quality. Video tools require FFMPEG_BIN and FFPROBE_BIN
in the persistent web service environment.
