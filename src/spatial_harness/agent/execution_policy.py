"""Shared script preflight. This is workflow validation, not a security sandbox."""
import ast

GUIDANCE = '''Execution contract: write_script validates code before execution. Never call
bpy.ops.render in a task script. run_blender / execute_modeling_step generate previews
already; for a fresh view without a geometry edit use render_scene_preview, and for
calibrated comparison use compare_reference. On a tool failure fix that exact error
before declaring completion. Reading files or rerendering is not modeling progress.
Batch related evidence reads, inspect only relevant object names and reference images.
Aim for a first bounded geometry edit within 8 model requests. Repeated no-op calls
will stop the task; do not manufacture edits to reset progress. Report missing evidence.
'''


def validate_script(code,filename='<script>'):
    try:
        tree=ast.parse(code,filename=filename)
    except SyntaxError as exc:
        raise ValueError(f'Python syntax error at line {exc.lineno}: {exc.msg}') from None
    for node in ast.walk(tree):
        if not isinstance(node,ast.Call):continue
        target=node.func;parts=[]
        while isinstance(target,ast.Attribute):
            parts.insert(0,target.attr);target=target.value
        if isinstance(target,ast.Name):parts.insert(0,target.id)
        if parts[:3]==['bpy','ops','render']:
            raise ValueError(f'Line {node.lineno}: direct bpy.ops.render is unsupported. Remove the render call. Editing tools render automatically; call render_scene_preview for a view-only request, or compare_reference for a calibrated view.')
    return tree
