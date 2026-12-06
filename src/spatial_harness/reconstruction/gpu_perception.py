"""Optional GPU enhancement on import: run the perception models when this machine can, skip otherwise.

  single photo         VGGT-Omega depth/camera + SAM 3 masks            -> one-view bundle
  several photos       VGGT-Omega cameras/points + SAM 3 tracks         -> multi-view bundle
  video                VGGT-Omega (every frame, 100 at a time) + SAM 3  -> video bundle

Nothing here imports torch: the models run as subprocesses in the environments named in the
config, one run at a time. Without a CUDA GPU, a config or the weights, import works exactly as
before (the coding agent models from the photos alone). Any failure also falls back to that.

Config: runtime/gpu-perception.json (or POOH_GPU_CONFIG):
{
  "python": "/opt/gpu-venv/bin/python",          # torch + sam3 (+ vggt_omega) installed
  "checkpoints": {"sam3": "...", "vggt_omega": "..."},
  "vggt_research_use": true,                     # you confirm the VGGT-Omega noncommercial licence applies
  "geometry_model": "vggt_omega",                # default depth/camera model; "da3" for Depth Anything 3
  # checkpoints.da3: a DA3 model folder (config.json + model.safetensors); DA3-SMALL/BASE are Apache-2.0,
  # LARGE/GIANT are CC BY-NC and also need "da3_research_use": true. "geometry_paths": {"da3": [code/src, ...]}
  "prompts": ["floor", "wall", "table", ...],    # SAM 3 concept prompts (max 8)
  "video_fps": null,                             # optional cap; default = as dense as video_frames real frames allow
  "video_frames": 600,                           # optional; frames per clip in all (frame_timeline.MAX_TOTAL_FRAMES), run 100 at a time
  "sam3d_body": {"python": "...", "code": "...", "checkpoint": ".../model.ckpt", "mhr": ".../mhr_model.pt",
                 "dinov3": "..."}                # dinov3: local checkout at a reviewed commit (else GitHub main via torch.hub)
                                                 # optional; torso facing for person tracks (SAM License, gated weights)
}
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

from spatial_harness.paths import PROJECT_ROOT

CONFIG_PATH = PROJECT_ROOT / 'runtime' / 'gpu-perception.json'
from spatial_harness.reconstruction.segment_targets import DEFAULT as DEFAULT_PROMPTS, human_picture_numbers, supplement
SRC = Path(__file__).resolve().parents[2]


def expand_paths(value):
    """Let a hand-written config use ~ and $VARIABLES in its paths."""
    if isinstance(value, dict):
        return {k: expand_paths(v) for k, v in value.items()}
    if isinstance(value, list):
        return [expand_paths(v) for v in value]
    if isinstance(value, str) and (value.startswith('~') or '$' in value):
        return os.path.expanduser(os.path.expandvars(value))
    return value


def load_config(path=None):
    """A hand-written config wins; otherwise whatever the in-app setup (gpu_setup) has installed."""
    path = Path(path or os.getenv('POOH_GPU_CONFIG') or CONFIG_PATH)
    if path.is_file():
        data = json.loads(path.read_text())
        return expand_paths(data) if isinstance(data, dict) else None
    from spatial_harness.reconstruction.gpu_setup import Layout
    return Layout().config()


def _cuda_ok(python, timeout=90):
    code = 'import sys,torch;sys.exit(0 if torch.cuda.is_available() else 3)'
    try:
        return subprocess.run([python, '-c', code], capture_output=True, timeout=timeout).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def detect(config, cuda_ok=_cuda_ok, gpus=None):
    """What this machine can run. Never raises; the reason is shown to the user.

    state: ready (some 3D prior runs) | setup (NVIDIA GPU present, models not installed yet) | unavailable."""
    none = {'image': False, 'multiview': False, 'video': False, 'normals': False}
    if not config:
        if gpus is None:
            from spatial_harness.reconstruction.gpu_setup import hardware
            gpus = hardware()
        if gpus:
            return {'state': 'setup', 'reason': '这台电脑有 NVIDIA 显卡，可以开启 3D 先验', 'capabilities': none, 'hardware': gpus}
        return {'state': 'unavailable', 'reason': '这台电脑不运行 3D 先验模型', 'capabilities': none, 'hardware': []}
    python = config.get('python') or ''
    if not python or not Path(python).is_file():
        return {'state': 'unavailable', 'reason': 'GPU 环境的 Python 不存在', 'capabilities': none}
    if not cuda_ok(python):
        return {'state': 'unavailable', 'reason': '没有检测到可用的 CUDA GPU，直接按素材建模', 'capabilities': none}
    ck = config.get('checkpoints') or {}
    have = {name: bool(ck.get(name)) and Path(ck[name]).is_file() for name in ('sam3', 'vggt_omega')}
    from spatial_harness.reconstruction import geometry_models
    models = geometry_models.describe(config)
    geometry = geometry_models.default(config, models)
    # One photo, several photos and video all run through a geometry model (depth, cameras, points) and SAM 3. No normals.
    caps = {'image': have['sam3'] and bool(geometry), 'multiview': have['sam3'] and bool(geometry),
            'video': have['sam3'] and bool(geometry) and bool(shutil.which('ffmpeg')) and bool(shutil.which('ffprobe')), 'normals': False,
            'body': have['sam3'] and bool(geometry) and body_ready(config)}
    extra = {'geometry_models': models, 'default_geometry': geometry}
    if not any(caps.values()):
        return {'state': 'setup', 'reason': '有 GPU，但还缺模型权重', 'capabilities': caps, **extra}
    missing = []
    if have['vggt_omega'] and not config.get('vggt_research_use'): missing.append('VGGT-Ω 研究许可确认')
    elif not have['vggt_omega'] and geometry == 'vggt_omega': missing.append('VGGT-Ω 权重')
    if not have['sam3']: missing.append('SAM 3 权重')
    return {'state': 'ready', 'reason': '已启用 GPU 增强' + (f'（缺 {"、".join(missing)}）' if missing else ''), 'capabilities': caps, **extra}


def body_ready(config):
    """SAM 3D Body can run: its environment, code and weights are all configured and present."""
    body = (config or {}).get('sam3d_body') or {}
    return all(body.get(k) and Path(body[k]).exists() for k in ('python', 'code', 'checkpoint', 'mhr'))


class GpuPerception:
    """Detects once in the background, then runs one project at a time."""

    def __init__(self, config=None, cuda_ok=_cuda_ok, runner=None, gpus=None):
        self.fixed_config = config
        self.config = config if config is not None else load_config()
        self.cuda_ok = cuda_ok
        self.gpus = gpus
        self.run_command = runner or self._run_command
        self.lock = threading.Lock()
        self.gpu = threading.Lock()  # one GPU job at a time
        self.status = {'state': 'checking', 'reason': '正在检测 GPU…', 'capabilities': {}}
        self.runs = {}  # project id -> run status
        self.current = None
        threading.Thread(target=self._detect, name='gpu-detect', daemon=True).start()

    def _detect(self):
        result = detect(self.config, self.cuda_ok, self.gpus)
        if 'hardware' not in result:
            from spatial_harness.reconstruction.gpu_setup import hardware
            result['hardware'] = self.gpus if self.gpus is not None else hardware()
        result['custom_config'] = bool(self.config) and not self.config.get('managed')
        with self.lock:
            self.status = result

    def reload(self):
        """Re-read the config after the in-app setup installed something."""
        if self.fixed_config is None:
            self.config = load_config()
        self._detect()

    def snapshot(self):
        with self.lock:
            return dict(self.status)

    def run_status(self, pid):
        with self.lock:
            return dict(self.runs.get(pid) or {'state': 'none'})

    def _set(self, pid, **values):
        with self.lock:
            self.runs.setdefault(pid, {}).update(values)

    def kind_for(self, project):
        if project.get('videos'):
            return 'video'
        return 'multiview' if len(project.get('references', [])) > 1 else 'image'

    # The geometry worker also runs SAM 3. Older import requests may include the retired MoGe step.
    STEPS = ('vggt', 'sam', 'body')
    REQUEST_STEPS = (*STEPS, 'moge')
    REQUIRED = {'image': 'vggt', 'multiview': 'vggt', 'video': 'vggt'}

    def start(self, pid, project, root, on_bundle, steps=None, planner=None, geometry=None, *, resume=False, sampling=None):
        """Begin a run if possible. Returns the run status; 'skipped' means import as usual.
        geometry: 'vggt_omega' or 'da3'; None uses the configured default (VGGT-Ω unless set otherwise)."""
        info = self.snapshot()
        if geometry is not None:
            usable = [m['id'] for m in info.get('geometry_models', []) if m.get('available')]
            if info.get('state') not in ('checking',) and geometry not in usable:
                raise ValueError('这台服务器不能运行所选的几何模型')
        kind = self.kind_for(project)
        steps = None if steps is None else frozenset(steps).intersection(self.STEPS)
        if steps is not None and self.REQUIRED[kind] not in steps:
            status = {'state': 'skipped', 'kind': kind, 'quiet': True, 'steps': sorted(steps),
                      'message': '已选择不运行 GPU 分析' if not steps else
                      {'image': '图片需要 VGGT-Ω，已跳过 GPU 分析', 'multiview': '多张图片需要 VGGT-Ω，已跳过 GPU 分析',
                       'video': '视频需要 VGGT-Ω，已跳过 GPU 分析'}[kind]}
            with self.lock:
                self.runs[pid] = status
            return dict(status)
        if info['state'] == 'checking':
            for _ in range(200):  # detection takes seconds; wait briefly rather than skip a capable GPU
                time.sleep(.1)
                info = self.snapshot()
                if info['state'] != 'checking':
                    break
        if info['state'] != 'ready' or not info['capabilities'].get(kind):
            # No GPU at all is the normal case on a laptop: skip silently. A GPU missing one model is worth a note.
            status = {'state': 'skipped', 'kind': kind, 'quiet': info['state'] != 'ready',
                      'message': info.get('reason') or '这台电脑不运行 GPU 模型'}
            if info['state'] == 'ready':
                status['message'] = {'image': '缺少 VGGT-Ω 或 SAM 3，单张图片直接建模',
                                     'multiview': '缺少 VGGT-Ω，多张图片直接建模',
                                     'video': '缺少 VGGT-Ω 或 FFmpeg，视频直接按关键帧建模'}[kind]
            with self.lock:
                self.runs[pid] = status
            return dict(status)
        with self.lock:
            current = self.runs.get(pid)
            if current and current.get('state') in ('queued', 'running'):
                return dict(current)
            self.runs[pid] = {'state': 'queued', 'kind': kind, 'message': '等待 GPU…', 'started_at': time.time(),
                              **({'steps': sorted(steps)} if steps is not None else {})}
        threading.Thread(target=self._run, args=(pid, project, Path(root), kind, on_bundle, steps, planner, geometry, resume, sampling),
                         name=f'gpu-{pid[:8]}', daemon=True).start()
        return self.run_status(pid)

    def _wants(self, step):
        return getattr(self, 'steps', None) is None or step in self.steps

    def _run(self, pid, project, root, kind, on_bundle, steps=None, planner=None, geometry=None, resume=False, sampling=None):
        try:
            with self.gpu:
                self.current = pid
                self.steps = steps
                self.sampling = sampling
                from spatial_harness.reconstruction import geometry_models
                self.geometry = geometry or self.snapshot().get('default_geometry') or geometry_models.default(self.config) or 'vggt_omega'
                self._set(pid, state='running', message='GPU 增强中…')
                previous = self.pending_archive(root) if resume and kind == 'video' else None
                if resume and previous is None:
                    raise ValueError('没有可恢复的视频证据')
                from uuid import uuid4
                run = root / 'work' / 'perception' / (time.strftime('%Y%m%d-%H%M%S')+'-'+uuid4().hex[:8])
                run.mkdir(parents=True)
                if kind == 'video':
                    (run/'video-request.json').write_text(json.dumps({
                        'video_id':project['videos'][0].get('id'), 'geometry':self.geometry, 'sampling':sampling or 'all',
                        'steps':sorted(steps) if steps is not None else None}))
                self.run_prompts = None
                if previous:
                    self._set(pid, message='正在校验之前保存的视频证据…')
                    bundle = self._resume_video(root, project, previous, run)
                    if bundle.parent == run:
                        shutil.copyfile(previous.parent/'frame-selection.json',run/'frame-selection.json')
                else:
                    if self._wants('sam'):
                        self._choose_targets(pid, project, root, kind, run, planner)
                    bundle = {'image': self._image, 'multiview': self._views, 'video': self._video}[kind](root, project, run)
                self._set(pid, message='导入深度和分割…')
                on_bundle(bundle.read_bytes())
                self._set(pid, state='done', message=self.done_message(kind))
        except Exception as exc:  # the import goes on without GPU evidence
            self._set(pid, state='failed', message='GPU 增强失败，改为直接按素材建模：' + str(exc)[:300])

    def done_message(self, kind):
        sam = bool((self.config.get('checkpoints') or {}).get('sam3')) and self._wants('sam')
        tail = getattr(self, 'body_note', None) or ''
        from spatial_harness.reconstruction.geometry_models import LABELS
        name = LABELS.get(getattr(self, 'geometry', None) or 'vggt_omega', 'VGGT-Ω')
        return {'image': f'已加入 {name} 深度和相机' + ('、SAM 3 分割' if sam else ''),
                'multiview': f'已加入 {name} 相机与点云、SAM 3 分割' + tail,
                'video': f'已加入 {name} 相机与点云（{getattr(self, "video_note", "")}）、SAM 3 跟踪' + tail}[kind]

    # ---- pipelines -------------------------------------------------------------------------
    @staticmethod
    def pending_archive(root):
        """A worker can finish geometry and segmentation before the site is restarted."""
        from zipfile import is_zipfile
        folder = Path(root) / 'work/perception'
        for archive in sorted(folder.glob('*/bundle.zip'), reverse=True):
            if (archive.parent / 'frame-selection.json').is_file() and archive.is_file() and is_zipfile(archive):
                return archive
        return None

    @classmethod
    def interrupted_video(cls, root):
        archive = cls.pending_archive(root)
        if not archive:
            return None
        settings = archive.parent/'video-request.json'
        if settings.exists():
            options = json.loads(settings.read_text())
        else:
            # Older imports have no request record. A partial body directory proves that step was selected.
            from zipfile import ZipFile
            with ZipFile(archive) as z:
                manifest = json.loads(z.read('manifest.json'))
            options = {'geometry':(manifest.get('geometry_model') or {}).get('id'),
                       'steps':['vggt','sam'] + (['body'] if (archive.parent/'bundle/body').is_dir() else [])}
        return {'state':'interrupted','recoverable':True,'options':options,
                'message':'可从已保存的空间证据继续视频分析'}

    def _resume_video(self, root, project, archive, run):
        """Resume the exact clip's validated checkpoint. Never rerun target selection."""
        from spatial_harness.core import Workspace
        from spatial_harness.reconstruction.bundle import import_bundle
        from spatial_harness.reconstruction.frame_timeline import sha256
        import tempfile
        with tempfile.TemporaryDirectory(dir=run) as scratch:
            temp = Workspace(scratch)
            manifest = import_bundle(temp, archive.read_bytes())
            if manifest.get('source_video_sha256') != sha256(root / project['videos'][0]['path']):
                raise ValueError('保存的空间证据属于另一条视频')
            if (manifest.get('geometry_model') or {}).get('id') != self.geometry:
                raise ValueError('所选几何模型与保存的证据不同')
            out = run / 'bundle'
            temp.path('evidence/reconstruction').rename(out)
        self.video_note = f"复用已保存的 {len(manifest['frames'])} 个采样帧"
        self.body_note = None
        if manifest.get('body_observations'):
            self.body_note = '、SAM 3D Body 躯干朝向'
            return archive
        if self._wants('body') and body_ready(self.config):
            self._body(out)
            if (run/'body-failed.txt').is_file():
                raise ValueError('恢复人体朝向分析失败，已保留原来的几何和分割')
            if self.body_note:
                return out.with_suffix('.zip')
        return archive

    def _choose_targets(self, pid, project, root, kind, run, planner):
        """Ask the signed-in agent what SAM 3 should find, from the user's photos or a few frames of the video."""
        from spatial_harness.reconstruction.frame_timeline import spread
        refs = project.get('references', [])
        photos = [r for r in refs if not r.get('source_video') and 'reconstruction_frame' not in r and not r.get('calibration')]
        if kind == 'video':
            video = project['videos'][0]
            frames = [r for r in refs if r.get('source_video') and r['source_video'].get('id') == video.get('id')]
            chosen = spread(sorted(frames, key=lambda r: r['source_video'].get('time_seconds', 0)), 8)
        else:
            chosen = spread(photos, 8)
        views = [{'path': root / r['path'], **{key: value for key, value in (r.get('source_video') or {}).items()
                                               if key in ('source_frame_index', 'time_seconds')}}
                 for r in chosen if (root / r['path']).is_file()]
        selection_error = None
        if kind == 'video' and planner and video.get('path') and (root / video['path']).is_file():
            from spatial_harness.reconstruction.planning_views import from_video
            try:
                views = from_video(root / video['path'], run / 'planning-pictures')
            except (OSError, ValueError, subprocess.SubprocessError) as exc:
                selection_error = str(exc)[:300]
        images = [view['path'] for view in views]
        record = {'pictures': [], 'summary': '', 'targets': [], 'reasoning': '', 'left_out': [], 'visible_layout': [],
                  'caption_status': 'unavailable', 'planning_status': 'unavailable'}
        if selection_error:
            record['video_selection_error'] = selection_error
        if planner and images:
            self._set(pid, message='正在描述画面并选择 SAM 3 分割目标…')
            try:
                record.update(planner(images, kind) or {})
            except Exception as exc:
                record.update(planning_status='failed', planning_error=str(exc) or type(exc).__name__)
        if record.get('prompts'):
            self.run_prompts = supplement(record['prompts'], record.get('visible_layout'), record)
        elif planner:
            self.run_prompts = list(DEFAULT_PROMPTS)
        record['images'] = [str(path.relative_to(root)) for path in images]
        record['picture_sources'] = [dict(view, number=i, path=path) for i, (view, path)
                                     in enumerate(zip(views, record['images']), 1)]
        record['used'] = self._prompts()
        planned = {row['prompt']: row for row in record['targets']}
        for prompt in planned.keys() - set(record['used']):
            record['left_out'].append(f'{prompt}: displaced by person within the eight-prompt budget')
        for prompt in record['used']:
            if prompt in planned:
                continue
            pictures = []
            if prompt in (record.get('prompts') or []):
                reason = 'Selected by planner'
            elif prompt == 'person' and record.get('prompts'):
                pictures = human_picture_numbers(record)
                reason = f'Person described in pictures {pictures}' if pictures else 'Person described in the summary'
            elif prompt in record['visible_layout']:
                reason = 'Selected from visible_layout'
            else:
                reason = 'Fallback prompt'
            planned[prompt] = {'prompt': prompt, 'why': record.get('why', {}).get(prompt) or reason,
                               'pictures': pictures, 'held_by': None}
        record['targets'] = [planned[prompt] for prompt in record['used']]
        (run / 'segmentation-choice.json').write_text(json.dumps(record, ensure_ascii=False, indent=2))

    def _prompts(self):
        if getattr(self, 'run_prompts', None):
            return list(self.run_prompts)[:8]
        prompts = [p for p in (self.config.get('prompts') or DEFAULT_PROMPTS) if isinstance(p, str) and p.strip()]
        return supplement(prompts or DEFAULT_PROMPTS)

    def _module(self, python, module, *args, step):
        self._set_step(step)
        self.run_command([python, '-m', module, *[str(a) for a in args]])

    def _set_step(self, step):
        if self.current:
            self._set(self.current, message=step)

    def _image(self, root, project, run):
        # One photo goes the same way as several: VGGT-Ω depth and camera, SAM 3 masks.
        return self._views(root, project, run)

    def _views(self, root, project, run):
        views = run / 'views'
        views.mkdir()
        for i, ref in enumerate(project['references'][:32]):
            src = root / ref['path']
            shutil.copy2(src, views / f'{i:03d}{src.suffix.lower()}')
        return self._vggt(views, run, step='VGGT-Ω：恢复多视角相机和点云，SAM 3 跟踪物体…')

    def _video(self, root, project, run):
        """Dense sampling on real decoded frames (exact PTS, no re-timed or interpolated images).

        Dense: every original frame when the clip has up to video_frames of them (default frame_timeline.MAX_TOTAL_FRAMES, 600),
        else as densely as that many allow while spanning it end to end. The worker runs them in overlapping batches of
        MAX_FRAMES (100) and joins the batches. video_fps caps the rate."""
        from spatial_harness.reconstruction import frame_timeline
        video = root / project['videos'][0]['path']
        self._set_step('读取视频的原始帧时间戳…')
        pts = frame_timeline.probe(video)
        capped = self.config.get('video_fps')
        native = 1 / min(b - a for a, b in zip(pts, pts[1:]))
        chosen = frame_timeline.sampling_fps(getattr(self, 'sampling', None), native)   # the user's choice in the import window
        target = min(float(capped), chosen) if capped else chosen
        most = int(self.config.get('video_frames') or frame_timeline.MAX_TOTAL_FRAMES)
        if not 2 <= most <= frame_timeline.MAX_TOTAL_FRAMES:
            raise ValueError(f'video_frames must be 2–{frame_timeline.MAX_TOTAL_FRAMES}')
        fps = frame_timeline.dense_fps(pts, target, maximum=most)
        plan = frame_timeline.make_plan(video, target_fps=fps, pts=pts)
        selection = run / 'frame-selection.json'
        selection.write_text(json.dumps(plan, indent=2))
        count = len(plan['frames'])
        rate = f'{fps:.2f}'.rstrip('0').rstrip('.')
        if fps >= native - 1e-9:
            note = f'全部 {count} 帧'
        elif capped and fps >= target - 1e-9:
            note = f'{count} 帧，{rate} fps'
        else:
            note = f'{count} 帧，约 {rate} fps，覆盖全片'
        self.video_note = note
        # Photos the user uploaded beside the video (not frames taken from it) join the reconstruction as extra views.
        photos = [root / r['path'] for r in project.get('references', [])
                  if not r.get('source_video') and 'reconstruction_frame' not in r and not r.get('calibration') and (root / r['path']).is_file()][:8]
        if photos:
            note += f'，另加 {len(photos)} 张照片'
            self.video_note = note
        return self._vggt(video, run, step=f'VGGT-Ω：按原始帧重建 {note}，SAM 3 跟踪物体…',
                          extra=['--frame-selection', selection, *(['--extra-images', *photos] if photos else [])])

    def _vggt(self, source, run, step, extra=()):
        ck = self.config['checkpoints']
        out = run / 'bundle'
        frames = [] if extra else ['--frames', 16]
        backend = getattr(self, 'geometry', None) or 'vggt_omega'
        from spatial_harness.reconstruction.geometry_models import LABELS, licence
        geometry = ['--geometry', backend, '--geometry-checkpoint', ck[backend]]
        if self.config.get('geometry_paths', {}).get(backend):
            geometry += ['--geometry-path', *self.config['geometry_paths'][backend]]
        # Only reached when describe() marked the model usable: commercial, or its research use confirmed in the config.
        research = [] if licence(backend, ck[backend])['commercial'] else ['--research-use']
        choice_path = run / 'segmentation-choice.json'
        choice = ['--segmentation-choice', choice_path] if choice_path.is_file() else []
        self._module(self.config['python'], 'spatial_harness.reconstruction.worker', source, out, *geometry, *choice,
                     '--sam-checkpoint', ck['sam3'], '--prompts', *self._prompts(), *frames, *extra, *research,
                     step=step.replace('VGGT-Ω', LABELS[backend]))
        self._body(out)
        return out.with_suffix('.zip')

    def _body(self, out):
        """Optional SAM 3D Body pass on the person tracks; the bundle stays usable when it fails."""
        body = self.config.get('sam3d_body') or {}
        self.body_note = None
        if not body_ready(self.config) or not self._wants('body'):
            return
        manifest = json.loads((out / 'manifest.json').read_text())
        from spatial_harness.reconstruction.body_pass import person_tracks
        if not person_tracks(manifest):
            return
        try:
            self._module(body['python'], 'spatial_harness.reconstruction.body_pass', out, '--code', body['code'],
                         '--checkpoint', body['checkpoint'], '--mhr', body['mhr'], '--zip',
                         *(['--dinov3', body['dinov3']] if body.get('dinov3') else []),
                         step='SAM 3D Body：估计人物躯干朝向…')
            self.body_note = '、SAM 3D Body 躯干朝向'
        except Exception as exc:
            self.body_note = None
            shutil.rmtree(out / 'body', ignore_errors=True)
            (out.parent / 'body-failed.txt').write_text(str(exc)[:2000])

    @staticmethod
    def _run_command(cmd):
        env = dict(os.environ)
        env['PYTHONPATH'] = os.pathsep.join(filter(None, [str(SRC), env.get('PYTHONPATH')]))
        result = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=3600)
        if result.returncode != 0:
            tail = (result.stderr or result.stdout).strip().splitlines()[-3:]
            raise RuntimeError(' / '.join(tail) or f'{Path(cmd[2] if len(cmd) > 2 else cmd[0]).name} 退出码 {result.returncode}')
