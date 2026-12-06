"""Convert browser recordings to an actual H.264 MP4, never rename WebM."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

MAX_RECORDING_BYTES = 256 * 1024 * 1024


def converter():
    executable = os.getenv('FFMPEG_BIN') or shutil.which('ffmpeg')
    if executable:
        return executable
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except (ImportError, RuntimeError) as exc:
        raise ValueError('服务器缺少视频转换程序') from exc


def encode_mp4(raw: bytes, *, directory: Path | None = None, ffmpeg: str | None = None) -> Path:
    if not raw or len(raw) > MAX_RECORDING_BYTES:
        raise ValueError('录像为空或超过 256 MB，请缩短导出片段')
    if raw[:4] == b'\x1aE\xdf\xa3':
        extension = 'webm'
    elif len(raw) >= 12 and raw[4:8] == b'ftyp':
        extension = 'mp4'
    else:
        raise ValueError('不是有效的浏览器录像文件')
    executable = ffmpeg or converter()
    if directory is not None:
        directory.mkdir(parents=True, exist_ok=True)
    folder = Path(tempfile.mkdtemp(prefix='spatial-mp4-', dir=directory))
    source, result = folder / ('input.' + extension), folder / 'result.mp4'
    try:
        source.write_bytes(raw)
        subprocess.run([
            executable, '-hide_banner', '-loglevel', 'error', '-nostdin', '-y',
            '-protocol_whitelist', 'file,pipe', '-i', str(source),
            '-map', '0:v:0', '-an', '-t', '600', '-vf', 'pad=ceil(iw/2)*2:ceil(ih/2)*2',
            '-c:v', 'libx264', '-threads', '2', '-preset', 'fast', '-crf', '20',
            '-pix_fmt', 'yuv420p', '-movflags', '+faststart', str(result),
        ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=180)
        if not result.is_file() or result.stat().st_size < 32:
            raise ValueError('转换未生成有效 MP4 文件')
        if result.stat().st_size > MAX_RECORDING_BYTES:
            raise ValueError('MP4 超过大小上限，请缩短导出片段')
        source.unlink()
        return result
    except subprocess.TimeoutExpired as exc:
        shutil.rmtree(folder, ignore_errors=True)
        raise ValueError('MP4 转换超时，请缩短片段后重试') from exc
    except subprocess.CalledProcessError as exc:
        shutil.rmtree(folder, ignore_errors=True)
        raise ValueError('MP4 转换失败，请保留原始录像后重试') from exc
    except Exception:
        shutil.rmtree(folder, ignore_errors=True)
        raise
