"""Tools for evidence-guided scene initialization, editing and validation."""
GUIDANCE = '''Grounded reconstruction workflow: call prepare_grounded_initialization after reading the task.
Use supplied pointcloud/calibration when verified; missing VGGT/SAM/depth providers must be disclosed.
After the initial blockout, before each focused refinement call begin_grounded_edit with exact editable
names (including future parts), evidence-linked requirements and tolerances. Existing objects outside
this scope and scene render/world settings are protected. Use projected_bbox only with a calibrated
or explicitly reference-aligned named camera; guessed target values must be labeled as estimates.
Hard requirements must pass. Soft requirements permit incremental improvement but residuals may not
increase. A failed candidate is rolled back. At most 8 attempts and 2 rejected candidates per contract;
do not re-open the same failed scope merely to evade its budget. Prefer fewer measurable edits.
Call validate_grounded_scene before completion. Pass means declared constraints only, never full
photographic fidelity. Unknown measurements or missing reference evidence must be reported.'''

class GroundedTools:
    def __init__(self,session):self.session=session

    async def prepare_grounded_initialization(self) -> dict:
        """Summarize available pointcloud bounds and calibrated source cameras for initial layout. Returns explicit missing learned providers. Does not invent VGGT predictions, scale, gravity or automatically generate meshes."""
        return await self.session('grounded_initialization')

    async def begin_grounded_edit(self, editable_objects: list[str], requirements: list[dict], require_improvement: bool = True) -> dict:
        """Begin bounded measured edits. requirements: kind exists/bounds/projected_bbox/support/depth_order, object exact name, evidence description, tolerance positive (default .05), hard bool (default true). bounds target=[xmin,ymin,zmin,xmax,ymax,zmax] Blender world. projected_bbox target normalized top-left XYXY plus named reference camera. support needs other object; depth_order needs other and camera (object should be nearer). Soft requirements allow gradual improvement. Scope includes new parts. Maximum 8 attempts/2 rejections; all other objects and global render/world settings protected. Not a photorealism score."""
        return await self.session('grounded_begin',editable_objects=editable_objects,requirements=requirements,require_improvement=require_improvement)

    async def validate_grounded_scene(self) -> dict:
        """Measure current declared requirements and bind results to exact scene/contract signatures. Unknown evidence is not passing. Does not modify scene or certify visual fidelity."""
        return await self.session('grounded_validate')
