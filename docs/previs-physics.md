# Physics common sense for stand-in walks

The director's stand-ins walk by fixed rules a person's body keeps, so that a walk through water, over sand or ice, up stairs or
off an edge looks possible in the white model before a video model paints it. This is not a simulation: no fluid, cloth or rigid
bodies are solved. The rules are in `app/web/previs-stage-core.js` (`surfaceOf`, `profile`, `physics`, `fixPhysics`), the view and
the box over it in `app/web/previs-actors.js`, tests in `tests/previs-physics.test.cjs`.

## What a floor is made of

Each mesh of the set is `hard`, `water`, `sand` or `ice`. The name of its material decides first, then the names of the object and
its parents (English words and Chinese, with look-alikes left out: 沙发, 冰箱, 水泥, water bottle). The user can set a thing by hand
in the 物理检查 box after selecting it; that is stored in the play as `surfaces: [{node, kind}]` (optional field, older plays have none).
A name that says nothing counts as hard ground: nothing is guessed from colour.

Water is never stood on. Its faces are kept apart, and the depth is the water level over the floor below. Water with no floor
modelled under it counts as too deep.

## Where the feet are

Feet are only ever on a face with head room above it (no other face between a step and head height), so slabs modelled inside a
roof or the floor under a table are never stood on. While walking, the feet stay on the highest such floor within a step of where they were (up 0.4 m, down 0.6 m, scaled by body height
over 1.7 m), sampled every 0.04 s. So a layer lying on a floor (sand on a roof, a tread, a low box) is walked on, not through.
Below a step the floor has dropped away: the feet fall as ½gt² and land, and the knees bend for 0.35 s. Above a step is a climb.
A key puts the feet on the highest standable face within a step of it; a key inside something (a slab under a roof) goes on top of it.

The look changes with the surface: water lifts the knees and spreads the arms more the deeper it is, sand lets the feet sink 3 cm,
ice shortens the lift and spreads the arms, and in the air the legs stop stepping.

## Checked

| Found | Limit | Fixed by 按物理放慢 |
| --- | --- | --- |
| Wading | by depth / body height: 3 m/s dry, 2.2 at the ankle, 1.2 at the knee, 0.7 at the thigh, 0.45 at the chest | yes |
| Too deep | water over 0.75 of the body height | no: swim or go round |
| Sand / ice | 2 m/s / 1 m/s | yes |
| Stairs | floor rising faster than 0.7 m/s or falling faster than 1.1 m/s, over two or more steps within 0.8 s | yes |
| Climb | a rise over a step (0.4 m: a chair seat in the way counts) up to 1.2 m, or a wall with no floor under it | no: climb or go round |
| Walking into something | something over 1.2 m but under head height, with floor under it (a beam, a shelf) | no: go round or duck |
| Drop | a fall over 0.6 m is noted; over 2 m is a fault (a person would be hurt) | no |
| No floor | walking where the model has none | no |

A speed zone shorter than 0.25 s is ignored. The fix gives a slow zone inside a longer walk its own walking keys at its ends,
stretches only that part, and moves the rest of that actor's play later (it can break timing with cameras or other actors;
it can be undone). Limits are working values, not measured optima. Lengths need the person's size calibrated (标定); before that
the box says the scale is estimated.

## The director agent and the film

- The agent's context has `ground`: the water (with `depth_m`, null when bottomless), sand and ice floors as boxes. Its rules
  (`agent/director_runtime.py`, "Ground") state the limits above; `tests/test_director.py` keeps the numbers equal to the code.
- After it answers, hard faults of the people its draft changed go back to it once (`previs-director-core.js` physicsFaults),
  like the shot rules. What the request asks for is left alone: 跳/摔/fall/jump for drops, 游/swim for deep water, 爬/climb for
  rises, 滑/slide for ice. Faults still there after the repair are listed on the draft; 按物理放慢 can fix the speeds.
- Each shot's description (`previs-export-core.js` describe; shots.txt of an export and the shots sent to video generation)
  gets an underfoot line, such as "跑 脚下：1.0–1.8 s 在约 0.15 m 深的水里". The film prompt writer (`agent/film_prompt.py`) is told
  to show it: water to that depth with splashes, prints in sand, careful steps on ice, a landing with bent knees.

Not yet: crowds and props are not checked; there are no swim, climb or duck animations, only the warnings.
