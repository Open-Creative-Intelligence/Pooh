"""Reproducible comparison of upstream runtimes on independent scene copies."""
import argparse
import asyncio
import hashlib
import json
from pathlib import Path
import shutil
import time

from spatial_harness.core import Workspace


def fingerprint(root):
    result = {}
    for p in sorted(root.rglob('*')):
        if p.is_file():
            with p.open('rb') as stream:
                result[str(p.relative_to(root))] = hashlib.file_digest(stream,'sha256').hexdigest()
    return result


def stage(source, destination, prompt, provider='openai'):
    source, destination = Path(source).resolve(), Path(destination).resolve()
    if destination.exists() or destination.is_relative_to(source) or source.is_relative_to(destination):
        raise ValueError('Use a new comparison directory outside the source project')
    if not (source/'evidence').is_dir(): raise ValueError('Source must contain evidence/')
    destination.mkdir(parents=True)
    manifest = {'source':str(source),'provider':provider,'prompt':prompt,
                'prompt_sha256':hashlib.sha256(prompt.encode()).hexdigest(), 'inputs':{},'results':{}}
    for engine in ('opencode','codex-sdk'):
        branch = Workspace(destination/engine)
        for folder in ('evidence','work'):
            if (source/folder).exists():
                # Reject linked inputs rather than following paths outside the project.
                if any(p.is_symlink() for p in (source/folder).rglob('*')):
                    raise ValueError('Comparison inputs must be regular files, not symbolic links')
                shutil.copytree(source/folder,branch.root/folder,dirs_exist_ok=True)
        manifest['inputs'][engine] = {folder:fingerprint(branch.root/folder) for folder in ('evidence','work')}
    assert manifest['inputs']['opencode'] == manifest['inputs']['codex-sdk']
    (destination/'comparison.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2))
    return manifest


async def run_comparison(destination, timeout=600):
    from spatial_harness.tools import dispatch_tool
    from spatial_harness.agent.legacy_backends import execute_backend
    from spatial_harness.models.providers import resolve_model
    destination = Path(destination).resolve()
    path = destination/'comparison.json'; manifest = json.loads(path.read_text())
    if manifest['results']: raise ValueError('Comparison already started; create a new pair for another trial')
    manifest['model'] = resolve_model(manifest['provider'])[1]
    for engine in ('opencode','codex-sdk'):
        ws = Workspace(destination/engine)
        current = {folder:fingerprint(ws.root/folder) for folder in ('evidence','work')}
        if current != manifest['inputs'][engine]: raise ValueError('Comparison input changed since staging')
        start = time.monotonic()
        result = await dispatch_tool(ws,max_jobs=1,timeout=timeout,
                    allowed_backends={manifest['provider']},engine=engine,executor=execute_backend)(manifest['provider'],manifest['prompt'])
        manifest['results'][engine] = {**result,'elapsed_seconds':round(time.monotonic()-start,2)}
        path.write_text(json.dumps(manifest,ensure_ascii=False,indent=2))
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source',required=True); parser.add_argument('--output',required=True)
    parser.add_argument('--prompt-file',required=True); parser.add_argument('--run',action='store_true')
    parser.add_argument('--timeout',type=int,default=600)
    args = parser.parse_args()
    stage(args.source,args.output,Path(args.prompt_file).read_text())
    if args.run: asyncio.run(run_comparison(args.output,args.timeout))
    print(str(Path(args.output).resolve()/'comparison.json'))


if __name__ == '__main__': main()
