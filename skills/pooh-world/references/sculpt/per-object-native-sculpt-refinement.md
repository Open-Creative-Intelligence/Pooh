# Optional local native sculpt refinement

Use this only when the user explicitly requests sculpting a named object or region. General director-stage refinement does not activate this workflow. It is not a universal claim that sculpting is the best construction method. Use normal modeling operations to establish an accurate structure before native sculpt refinement.

## Coverage and execution

- Inventory every semantic object and its parts/details: silhouette, volume, junctions, openings, rims, seams, folds, relief, contact areas, underside and back. Track each as observed, inferred or protected, with its current defect, operation and inspection view. Do not limit refinement to the face or the most visible region and claim the whole object is complete.
- Work from large forms to transitions and then small details at appropriate mesh resolution. Use native brushes selected for the actual defect, including additive/subtractive shaping and smoothing where supported by references. Avoid arbitrary surface noise or sculpted geometry for printed color alone.
- Apply strokes only to the requested objects and regions with an identified shape correction. Protect already-correct details and leave unrelated objects unchanged. Inspect the requested scope and report unresolved defects; a token stroke is not evidence of a completed correction.
- For hard surfaces, mask planes, straight edges, dimensions, openings and mating surfaces; restrict sculpting to evidence-supported transitions, curvature, relief or irregularities. Preserve sharp manufactured structure. If all surfaces must remain protected and no safe sculpt correction is justified, retain them and explain why sculpting is unnecessary; record an explicit skip for selected objects in a sculpt job.
- For animated assets, refine the coherent object once with rig/shape-key compatibility considered. Preserve topology where required, weights, attachments, motion, cameras and timing; inspect representative poses. Do not sculpt independently per frame.

## Organic forms: order of work

For organic bases (faces, animals, soft forms, folds). Hard-surface frames, panels and devices stay on control-mesh and
bevel methods; do not carry organic texture onto unrelated objects.

1. **Large form first, against a stated target.** Name the difference (silhouette, eye/nose/mouth positions, section
   widths) and keep the camera. Move connected control regions at low/medium resolution. Check front, side and back
   (side bulge, back-of-head thickness), not only the front; work from the view that shows the volume being changed.
2. **Resolution from the narrowest feature.** Subdivision gives movable vertices, not structure; a groove needs enough
   samples across its width. Test a stroke locally for kinks or beading. Keep Multires when the topology is sound and
   the form is established; remesh a saved copy only when topology must change (it affects holes, thin walls and
   attributes). They are alternatives, not a sequence. Raise a level only after the medium form passes silhouette and
   section checks; go back down to fix large forms and keep the higher-level detail.
3. **Volume before lines.** Build broad volume bands, then subtract from the neighbouring side to make a cross-section;
   the brush width follows the structure's width. Not every crease is an equal-width carved line.
4. **Each fold: path, section, protected zone.** A ridge and its neighbouring groove form one section. Follow the
   structure with a smooth path and continuous falloff; avoid kinks and peaks from overlapping strokes. End folds where
   the structure ends (an under-eye fold stops at the inner corner, it does not cross the nose bridge). Lay repeated
   strokes along the volume's flow on a surface whose relief already exists; noise is not detail.
5. **Add, subtract and smooth are separate, recorded steps.** Smooth locally to soften spikes or boundaries once a volume
   exists, not as a fixed final global pass; if identity features or openings regress, roll back or shrink the area.
6. **Soft region boundaries.** Visibility and orientation masks need continuous falloff, or the surface steps. Protecting
   back faces is not enough: check local boundaries, thin layers and separate islands.
7. **Check every stroke.** Look at the surface and the neighbouring silhouette after a stroke; if wrong, restore the state
   before it, lower the strength or change direction. Do not cover a mistake with more strokes.
8. **Symmetry, then deliberate asymmetry.** Mirror only forms that really are near-symmetric. Add asymmetry at the end,
   with a reference or as a stated design choice; once mirroring is off, stop generating mirrored script paths too.
9. **Specific features.** Eyes need convex volume and eyelids wrapping them, not a flat disc with a hole. Where the brush
   cannot reach (e.g. under-eye), extend the connected cheek mesh first, then sculpt; split strokes that cross gaps and
   check path coverage. While eye spacing, nose length/width or mouth opening are still wrong, fine detail does not help.
10. **Judge geometry, not shading.** Keep neutral-material renders next to any matcap/cavity view; display materials can
    exaggerate detail. Detail must exist in the mesh. Save base, large-form and refined states with same-camera renders.

## Evidence and acceptance

Execute brushes with `scripts/sculpt_strokes.py`, as described in [Running native sculpt brushes](native-sculpt-execution.md): initialize the undo/context
correctly, raycast the actual mesh, calibrate on a copy and roll back excessive displacement. Record object, region,
brush, radius, strength, stroke path, changed vertices and protected-region displacement. Check finite geometry and
local topology; a successful operator result is insufficient.

Reattach/reproject dependent fur, surface details and accessories as needed after shape changes, and inspect for floating or buried geometry. Preserve the original and save an editable candidate.

Compare fixed-camera before/after renders, multiple angles and close-ups against available originals. Check every listed detail for unresolved roughness, wrong shape, intersections and regression. Continue specific repairs for identified defects; stop for acceptance only when the scoped detail inventory passes visual review. If blocked, deliver an explicitly incomplete candidate with remaining locations and causes. Do not equate stroke count, a small numerical change, successful export or updated instructions with a visible quality improvement.
