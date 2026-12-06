"""Video backend for Pooh: MiniMax-H3 Ref2VA, run with weights the operator already has. Usage: h3_ref2va.py JOB_FOLDER

Nothing is downloaded (the Hugging Face libraries are kept offline) and no weights or model code are part of Pooh. The model's
licence limits where it and its outputs may be used; read it first. Environment:
  POOH_H3_MODEL   folder with the Diffusers layout of MiniMax-H3 (required)
  POOH_H3_LORA    4-step Ref2VA adapter in Diffusers naming (optional; then 5 grid points are used)
  POOH_H3_STEPS   grid points (default 50, or 5 with the adapter)
Needs torch, peft, safetensors and a diffusers that has the MiniMax-H3 modular pipeline.
"""
import json
import os
import sys
from pathlib import Path

TARGETS = ['to_q', 'to_k', 'to_v', 'to_out.0', 'ff.net.0.proj', 'ff.net.2']


def prompt(job, clip):
    """The model's section format, from the facts of the job."""
    pictures = job['references']
    seconds, total = clip['keep_frames'] / job['fps'], clip['frames'] / job['fps']
    subject = ['<Video 1> is the motion and camera reference: an untextured white 3D blocking of the scene.']
    subject += [f'<Picture {i + 1}> is a still of the original footage. Use it only for the identity, hair and clothes of the people, the place, the materials and the light, '
                'not for pose, framing or timing.' for i in range(len(pictures))]
    keep = ['<Video 1>: keep the camera position and movement, framing, cuts, timing, the number of people, which side each is on, their route, gestures, and the direction each one faces and looks. '
            'Replace the plain surfaces with real people and real materials. Keep no grey surface, block joint, bar or border.']
    keep += [f'<Picture {i + 1}>: keep the look of the people and the place, the same in every shot.' for i in range(len(pictures))]
    cuts = []
    for i, shot in enumerate(clip['shots']):
        end = clip['shots'][i + 1]['start'] if i + 1 < len(clip['shots']) else seconds
        cuts.append(f"[Shot {i + 1}] {shot['start']:.2f}-{end:.2f} s. {shot['text']}".strip())
    rest = f'From {seconds:.2f} s to {total:.2f} s hold the last picture still; nothing new happens.' if total - seconds > .02 else ''
    style = job['look'] or 'Photorealistic live action with natural light, real skin and fabric.'
    parts = [('subject_definitions', '\n'.join(subject)),
             ('summary', f"[video editing / motion transfer] Turn the white blocking of <Video 1> into finished footage. {style}"),
             ('retention_analysis', '\n'.join(keep)),
             ('detailed_description', '\n'.join(x for x in [job['scene'], *cuts, rest, 'Connected anatomy, feet on the ground, steady proportions, nothing flickers. No added people, cuts, subtitles, logos or watermarks.'] if x)),
             ('overall_soundscape', 'Quiet ambience of the place. No speech.'), ('non_diegetic_music', 'None.')]
    return '\n\n'.join(f'{name}:\n{value}' for name, value in parts)


def progress(folder, value, stage):
    temp = folder / 'progress.tmp'
    temp.write_text(json.dumps({'value': value, 'stage': stage}))
    temp.replace(folder / 'progress.json')
    print(stage, flush=True)


def load_adapter(model, path):
    """Strict: a checkpoint with missing, extra or misnamed tensors is refused rather than half used."""
    import torch
    from peft import LoraConfig
    from safetensors.torch import load_file
    state = load_file(str(path), device='cpu')
    a = {k.removesuffix('.lora_A.default.weight') for k in state if k.endswith('.lora_A.default.weight')}
    b = {k.removesuffix('.lora_B.default.weight') for k in state if k.endswith('.lora_B.default.weight')}
    if not a or a != b or len(state) != 2 * len(a) or not all(k.endswith(tuple(TARGETS)) for k in a):
        raise ValueError('The adapter does not match the Ref2VA transformer')
    rank = state[next(iter(sorted(a))) + '.lora_A.default.weight'].shape[0]
    model.add_adapter(LoraConfig(r=rank, lora_alpha=8, init_lora_weights=False, target_modules=TARGETS, use_rslora=False))
    if {k for k, _ in model.named_parameters() if '.lora_A.' in k or '.lora_B.' in k} != set(state):
        raise ValueError('The adapter does not match the Ref2VA transformer')
    if model.load_state_dict(state, strict=False).unexpected_keys or not all(torch.isfinite(v).all() for v in state.values()):
        raise ValueError('The adapter could not be loaded')
    model.set_adapters('default', weights=1.0)
    model.requires_grad_(False)
    model.eval()


def main(folder):
    folder = Path(folder).resolve()
    job = json.loads((folder / 'job.json').read_text())
    if job.get('schema') != 'pooh.video-job.v1':
        raise ValueError('Unknown job format')
    model, lora = os.environ['POOH_H3_MODEL'], os.getenv('POOH_H3_LORA')
    steps = int(os.getenv('POOH_H3_STEPS') or (5 if lora else 50))
    os.environ.update(HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1')
    for clip in job['clips']:
        if not 120 <= clip['frames'] <= 360 or (clip['frames'] - 5) % 17:
            raise ValueError('MiniMax-H3 Ref2VA takes 120 to 360 frames, 17 n + 5; check the backend settings')
    for i, clip in enumerate(job['clips']):
        (folder / f'prompt-{i + 1:02d}.txt').write_text(prompt(job, clip))
    if os.getenv('POOH_H3_DRY_RUN') == '1':
        return
    import torch
    from diffusers import ComponentsManager, ModularPipeline
    from diffusers.modular_pipelines.minimax_h3 import MiniMaxH3ImageReference, MiniMaxH3VideoReference
    from diffusers.utils.export_utils import encode_video
    if not torch.cuda.is_available():
        raise RuntimeError('A CUDA device is required')
    progress(folder, .02, 'loading the model')
    manager = ComponentsManager()
    pipe = ModularPipeline.from_pretrained(model, workflow='ref2va', components_manager=manager, local_files_only=True)
    pipe.load_components(dtype=torch.bfloat16)  # the pipeline is already cut down to this workflow
    if lora:
        load_adapter(pipe.transformer_ref, lora)
    manager.enable_auto_cpu_offload(device='cuda', offload_strategy=lambda hooks, model_id, model, execution_device: hooks)
    if hasattr(pipe.vae, 'enable_tiling'):
        pipe.vae.enable_tiling()
    for i, clip in enumerate(job['clips']):
        if (folder / clip['output']).exists():
            continue
        progress(folder, .1 + .85 * i / len(job['clips']), f"clip {i + 1} of {len(job['clips'])}")
        refs = [MiniMaxH3VideoReference.from_file(str(folder / clip['guide']))] + [MiniMaxH3ImageReference.from_file(str(folder / r)) for r in job['references']]
        with torch.inference_mode():
            result = pipe(prompt=prompt(job, clip), references=refs, num_frames=clip['frames'], num_inference_steps=steps, width=job['width'], height=job['height'],
                          generator=torch.Generator().manual_seed(job['seed']), output=['videos', 'audio', 'sampling_rate'])
        part = folder / ('part-' + clip['output'])
        encode_video(result['videos'][0], fps=job['fps'], output_path=str(part), audio=result['audio'][0], audio_sample_rate=result['sampling_rate'])
        part.replace(folder / clip['output'])
    progress(folder, .97, 'done')


if __name__ == '__main__':
    main(sys.argv[1])
