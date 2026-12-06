# Examples

Approved edits to an existing director-stage scene can be saved as references for later repairs. Each folder holds the request, a note, the sculpt script
that did it, the strokes (brush, radius, strength, change per object) and before/after images.

## How to use them

Before sculpting, look for the example closest to the current request (same kind of part: hand, face, fold, cushion).
If there is one:

1. Open its `example.md` and `sculpt.py`.
2. Start from its brush order, number of passes and strengths.
3. Scale radii by object size: the example lists radius as a fraction of the object's size; multiply by the current
   object's size instead of copying the absolute value.
4. Adapt the stroke positions to the current painted triangles and photo boxes; never copy coordinates.

Say in the report which example you started from and what you changed. With no close example, follow
[organic forms](../references/sculpt/per-object-native-sculpt-refinement.md#organic-forms-order-of-work).

Examples are added only after the user approves a result (`python scripts/save_example.py <job folder> <name> "<note>"`
in the repository).

## Index

`scripts/save_example.py` appends one row per approved example below.

| Example | Part | Note |
| --- | --- | --- |
