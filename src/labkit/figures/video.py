"""RGBA のフレームを ffmpeg に流して、PowerPoint やブラウザで再生できる H.264 / yuv420p の .mp4 にする.

圧縮は libx264（CPU）が既定。h264_nvenc（NVIDIA の GPU）は頼まれたときに、この機械で出力の大きさの試し書きが通れば使い、
だめなら libx264 に替える。ffmpeg は imageio-ffmpeg のもの（extra: labkit[gpu]）、無ければ PATH のもの。
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import time

import numpy as np

__all__ = ["ENCODER_ARGS", "VideoWriter", "find_ffmpeg", "nvenc_works"]

_QUIET = ["-hide_banner", "-loglevel", "error", "-nostdin"]
# 圧縮の設定。ビットレートではなく画質を一定にする（crf / cq）。図は圧縮しやすい
ENCODER_ARGS = {
    "libx264": ["-c:v", "libx264", "-preset", "medium", "-crf", "18"],
    "h264_nvenc": ["-c:v", "h264_nvenc", "-preset", "p5", "-tune", "hq", "-rc", "vbr", "-cq", "19", "-b:v", "0"],
}
# RGB → BT.709 の YUV（limited range）に変換し、そのことを動画に書く（印の無い HD の動画は BT.709 として再生されるが、
# swscale の既定は BT.601 なので、指定しないと再生したときに色がずれる）
_COLOR = [
    "-vf",
    "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p,"
    "setparams=colorspace=bt709:color_primaries=bt709:color_trc=bt709:range=tv",
]
_probe_cache: dict = {}


def find_ffmpeg() -> str:
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:  # 入っていない、または同梱の実行ファイルが無い
        exe = shutil.which("ffmpeg")
        if exe is None:
            raise FileNotFoundError(
                '動画を書く ffmpeg がありません。`uv add "labkit[gpu]"`（imageio-ffmpeg）で入れるか、ffmpeg を PATH に置く'
            ) from None
        return exe


def nvenc_works(width=256, height=256, fps=30, exe=None) -> bool:
    """この大きさの 2 フレームを h264_nvenc で試しに圧縮し、ffmpeg が成功したときだけ True."""
    exe = exe or find_ffmpeg()
    key = (exe, width, height)
    if key not in _probe_cache:
        cmd = [
            exe,
            *_QUIET,
            "-f",
            "lavfi",
            "-i",
            f"color=c=gray:s={width}x{height}:r={fps}",
            "-frames:v",
            "2",
            *_COLOR,
            *ENCODER_ARGS["h264_nvenc"],
            "-f",
            "null",
            "-",
        ]
        try:
            done = subprocess.run(cmd, capture_output=True, timeout=120)
            _probe_cache[key] = (done.returncode == 0, done.stderr.decode(errors="replace").strip())
        except (OSError, subprocess.TimeoutExpired) as exc:
            _probe_cache[key] = (False, repr(exc))
    return _probe_cache[key][0]


class VideoWriter:
    """write(rgba) で (height, width, 4) uint8 のフレームを渡し、close() でファイルを閉じる（with でも使える）.

    encoder: "libx264"（既定）か "h264_nvenc"（この機械で使えなければ、知らせて libx264 に替える）。
    yuv420p は偶数の大きさが要るので、奇数なら端の 1 行・1 列を繰り返して足す。
    属性: encoder（使ったもの）、frames、write_seconds（パイプで待った時間）、close_seconds。
    """

    def __init__(self, path, width, height, fps, *, encoder="libx264", extra_args=()):
        self.path, self.width, self.height, self.fps = str(path), int(width), int(height), fps
        self._pad = (self.height % 2, self.width % 2)
        w, h = self.width + self._pad[1], self.height + self._pad[0]
        self._exe = find_ffmpeg()
        if encoder not in ENCODER_ARGS:
            raise ValueError(f"encoder は {sorted(ENCODER_ARGS)} のどれかです（{encoder!r}）")
        if encoder == "h264_nvenc" and not nvenc_works(w, h, fps, self._exe):
            print("[animate] h264_nvenc がこの機械で使えないので libx264 で圧縮します", file=sys.stderr)
            encoder = "libx264"
        self.encoder = encoder
        self.frames, self.write_seconds, self.close_seconds = 0, 0.0, 0.0
        self._log = tempfile.TemporaryFile()  # パイプでなくファイル: ffmpeg が stderr で詰まらない
        cmd = [
            self._exe,
            "-y",
            *_QUIET,
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgba",
            "-s",
            f"{w}x{h}",
            "-framerate",
            str(fps),
            "-i",
            "-",
            "-an",
            *_COLOR,
            *ENCODER_ARGS[self.encoder],
            *extra_args,
            "-movflags",
            "+faststart",
            self.path,
        ]
        self._proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=self._log)

    def write(self, rgba) -> None:
        if self._proc is None:
            raise RuntimeError("VideoWriter は閉じています")
        frame = np.ascontiguousarray(rgba, dtype=np.uint8)
        if frame.shape != (self.height, self.width, 4):
            raise ValueError(f"frame must have shape {(self.height, self.width, 4)}, got {frame.shape}")
        if any(self._pad):
            frame = np.pad(frame, ((0, self._pad[0]), (0, self._pad[1]), (0, 0)), mode="edge")
        t0 = time.perf_counter()
        try:
            self._proc.stdin.write(memoryview(frame).cast("B"))
        except OSError as exc:  # BrokenPipeError / EINVAL: ffmpeg が終了している
            raise OSError(f"ffmpeg（{self.encoder}）が止まりました: {self._finish()[1]}") from exc
        self.write_seconds += time.perf_counter() - t0
        self.frames += 1

    def _finish(self):
        """パイプを閉じて ffmpeg の終了を待つ。返り値 = (終了コード, ffmpeg の出力)."""
        proc, self._proc = self._proc, None
        try:
            proc.stdin.close()
        except OSError:
            pass
        code = proc.wait()
        self._log.seek(0)
        text = self._log.read().decode(errors="replace").strip()
        self._log.close()
        return code, text

    def close(self) -> None:
        if self._proc is None:
            return
        t0 = time.perf_counter()
        code, text = self._finish()
        self.close_seconds = time.perf_counter() - t0  # ffmpeg が残りを圧縮し、moov を先頭に書き直す
        if code != 0:
            raise OSError(f"ffmpeg（{self.encoder}）が失敗しました（終了コード {code}）: {text}")

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
