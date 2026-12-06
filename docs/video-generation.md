# From the white film to a finished film

`app/film_generate.py` turns an exported white-model film into a finished one with a video model **you** run. Pooh ships no model,
downloads none and sends nothing to a service. Without `POOH_VIDEO_BACKENDS` the button does not exist.

1. Copy `integrations/video-backends/backends.example.json`, set the paths, and start the workbench with `POOH_VIDEO_BACKENDS=/path/to/backends.json`
   and agent execution enabled. The file is read by the server only; nothing in it can be set from the page.
2. In the director: 导出 → 生成成片.

## Contract

The command gets one more argument, the job folder, and must exit 0 after writing every `clips[].output` there.

- `job.json`: `fps`, `width`, `height`, `seed`, `scene` (what happens, from the agent's reading of the original video), `look` (what the person typed),
  `references` (JPEG stills of the original), `clips[]` with `guide` (white video of exactly `frames` frames), `output`, `frames`, `keep_frames` and `shots[]` (start, text).
- `progress.json` (optional): `{"value": 0..1, "stage": "…"}`.
- Output shorter than `keep_frames` is refused. Longer output is trimmed. Environment variables that look like keys are not passed on.

Two more settings: `"prompt": "six-part"` has the person's own Codex write each clip's English description (`clips[].prompt`: summary, detailed_description,
overall_soundscape; one turn per clip, one more when the program's check finds faults), and `"first_frame": true` lets the person choose a first picture (`clips[].first`,
first clip only: the original's first frame, or an upload).

Several shots share a clip while they fit in `max_frames`, so people look the same across the cuts; `min_frames`, `step` and `offset` say which lengths
the model takes, and guides are padded by holding their last picture. The result is trimmed, joined at the same cuts and given the original sound.

## MiniMax H3

`h3_ref2va.py` uses the white film as the motion reference and the stills as the look. Set `POOH_H3_MODEL` and, for the 4-step adapter, `POOH_H3_LORA`.
`POOH_H3_DRY_RUN=1` writes the prompts and stops. On a cluster use `slurm.sh` as the command:
`["/path/slurm.sh", "/path/h3_ref2va.py"]` with `POOH_VIDEO_PYTHON` and `POOH_SLURM_ARGS`.

Read the model's LICENSE first: as published in August 2026 it excludes the EU, the UK, South Korea and the USA for use of the model and of its outputs,
and asks people there to obtain a licence from MiniMax. Pooh asks each person to confirm before a run. The adapter has not been run by this project's tests;
they use a stand-in backend.
