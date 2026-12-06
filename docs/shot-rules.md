# Shot rules of the director agent

The agent's shot grammar is in `agent/director_runtime.py` (RULES, "Shot grammar"); the measurable part is `app/web/previs-rules-core.js`.

A play is never without shots when the project has a tracked original video: an empty shot library is filled with the original's
own shots (`previs-stage-core.js` sourceShots: a cut is a camera jump over 0.5 m or 14° and over three times the motion around it;
under 0.3 s is noise; at most 24), named Source shot n (or Source camera for one), with the original's cuts on the timeline
(`previs-library.js` seed). It is saved like any edit and refilled if every camera is deleted. Projects made from pictures stay empty.

| Measured | Hard (sent back once) | Soft (only told to the review) |
| --- | --- | --- |
| Axis between the two leads | a cut that changes sides by more than about 12° off the line | |
| Two neighbouring shots of one person | under 30° and under 1.45 times in size | |
| Length, camera speed, turning speed | under 0.9 s; over 4 m/s; over 70°/s (not for follow shots or points of view) | |
| Point of view against the reading of the original video | the person looked at is not in the picture | they are at the edge |
| Headroom of the two leads at any moment of a shot the agent framed (head under 0.45 of the picture) | the top of the head is in the top 2 % or outside | |
| Opening, sizes, wide lens on a face, owner of a point of view | | all |

A point of view closer to a face than three quarters of the picture height is given a wider lens by the program (never under 18 mm), without another turn,
unless the request names a lens or a close-up. The framing of the original camera is never judged.

Explicit directions to cross the axis, jump-cut, cut quickly or whip-pan switch off the corresponding rule. Shots the draft did not touch are not judged.
Thresholds are working values, not measured optima.
