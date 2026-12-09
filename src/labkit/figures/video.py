"""RGBA のフレームを ffmpeg に流して、PowerPoint やブラウザで再生できる H.264 / yuv420p の .mp4 にする.

圧縮は libx264（CPU）が既定。h264_nvenc（NVIDIA の GPU）は頼まれたときに、この機械で出力の大きさの試し書きが通れば使い、
だめなら libx264 に替える。ffmpeg は imageio-ffmpeg のもの（extra: labkit[gpu]）、無ければ PATH のもの。
"""

from __future__ import annotations

import functools
import shutil
import subprocess
import sys
import tempfile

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


@functools.cache
def _nvenc_error(exe: str, width: int, height: int, fps) -> str:
    """この大きさの 2 フレームを h264_nvenc で試しに圧縮する。通れば ""、だめなら理由（ffmpeg の最初の行）."""
    cmd = [exe, *_QUIET, "-f", "lavfi", "-i", f"color=c=gray:s={width}x{height}:r={fps}", "-frames:v", "2"]
    cmd += [*_COLOR, *ENCODER_ARGS["h264_nvenc"], "-f", "null", "-"]
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return repr(exc)
    if r.returncode == 0:
        return ""
    lines = r.stderr.decode(errors="replace").strip().splitlines()
    return lines[0] if lines else f"終了コード {r.returncode}"  # 最後の行は「何も書けなかった」だけ


def nvenc_works(exe: str, width: int, height: int, fps) -> bool:
    """この大きさの 2 フレームを h264_nvenc で試しに圧縮し、ffmpeg が成功したときだけ True（同じ引数では 1 回だけ試す）."""
    return not _nvenc_error(exe, width, height, fps)


class VideoWriter:
    """write(rgba) で (height, width, 4) uint8 のフレームを渡し、close() でファイルを閉じる（with でも使える）.

    width と height は偶数（yuv420p）。encoder: "libx264"（既定）か "h264_nvenc"（この機械で使えなければ、知らせて
    libx264 に替える）。属性 encoder は実際に使ったもの。
    """

    def __init__(self, path, width, height, fps, *, encoder="libx264"):
        self.width, self.height = int(width), int(height)
        exe = find_ffmpeg()
        if encoder == "h264_nvenc" and (why := _nvenc_error(exe, self.width, self.height, fps)):
            print(f"[animate] h264_nvenc が使えないので libx264 で圧縮します（{why}）", file=sys.stderr)
            encoder = "libx264"
        self.encoder = encoder
        self._log = tempfile.TemporaryFile()  # パイプでなくファイル: ffmpeg が stderr で詰まらない
        cmd = [exe, "-y", *_QUIET, "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{self.width}x{self.height}"]
        cmd += ["-framerate", str(fps), "-i", "-", "-an", *_COLOR, *ENCODER_ARGS[encoder]]
        cmd += ["-movflags", "+faststart", str(path)]
        self._proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=self._log)

    def write(self, rgba) -> None:
        frame = np.ascontiguousarray(rgba, dtype=np.uint8)
        if frame.shape != (self.height, self.width, 4):
            raise ValueError(f"frame must have shape {(self.height, self.width, 4)}, got {frame.shape}")
        try:
            self._proc.stdin.write(memoryview(frame).cast("B"))
        except OSError as exc:  # BrokenPipeError / EINVAL: ffmpeg が終了している
            raise OSError(f"ffmpeg（{self.encoder}）が止まりました: {self._finish()[1]}") from exc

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
        code, text = self._finish()  # ffmpeg が残りを圧縮し、moov を先頭に書き直すのを待つ
        if code != 0:
            raise OSError(f"ffmpeg（{self.encoder}）が失敗しました（終了コード {code}）: {text}")

    def __enter__(self):
        return self

    def __exit__(self, exc_type, *_):
        if exc_type is None:
            self.close()
        elif self._proc is not None:  # 途中で止まった: ffmpeg を待つだけにして、元の例外（Ctrl+C を含む）を隠さない
            self._finish()
