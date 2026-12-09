"""2 次元のスカラー場を 1 フレームずつ塗る: 値 → カラーマップ → 動かない部分（chrome）の下に重ねる.

animate.py が使う。GPU（wgpu の自作シェーダー: FieldCompositor）と CPU（numpy: NumpyCompositor）があり、同じ整数の式で
同じ画素を出す（tests/test_figures.py が照合する）。wgpu が無い・GPU が見つからないときは numpy を使う。

座標は出力の画素（左上が原点）で、画素は中心 (x + 0.5, y + 0.5) で値を読む。matplotlib（Agg）がアンチエイリアス無しの
pcolormesh を描いたときと同じ画素になるように、次の決まりにしてある:
  * セルが持つ画素の中心 c は 下端 < c <= 上端（Agg はセルの端を floor(端 + 0.5) に寄せる）。clip_px は 下端 <= c < 上端
  * 色の番号 = trunc((v - vmin) / (vmax - vmin) * 256) を 0..255 に切る。丸めは matplotlib が float32 の配列にする計算と
    同じ（_Setup.index）。シェーダーには 256 個の境界の表を渡し、比べるだけにする（GPU の浮動小数の丸めに左右されない）
  * NaN と ±inf は bad_rgba
  * 重ね合わせは Agg と同じ 8 bit の整数の式（乗算済みでないアルファ）
"""

from __future__ import annotations

import time
import warnings

import numpy as np

__all__ = ["FieldCompositor", "NumpyCompositor", "available", "adapter_summary", "over"]

F = np.float32

WGSL = """
struct Params {
    grid: vec4<f32>,  // x, y of the first cell edge in pixels; cells per pixel in x, y
    clip: vec4<f32>,  // left, top, right, bottom
    bg: vec4<i32>,
    bad: vec4<i32>,
    dims: vec4<i32>,  // ncols, nrows, flags (1: x reversed, 2: y reversed, 4: bilinear)
};
@group(0) @binding(0) var<uniform> P: Params;
@group(0) @binding(1) var field_tex: texture_2d<f32>;
@group(0) @binding(2) var edge_tex: texture_2d<f32>;
@group(0) @binding(3) var lut_tex: texture_2d<u32>;
@group(0) @binding(4) var chrome_tex: texture_2d<u32>;

@vertex
fn vs_main(@builtin(vertex_index) i: u32) -> @builtin(position) vec4<f32> {
    return vec4<f32>(f32(i32(i & 1u) * 4 - 1), f32(i32(i >> 1u) * 4 - 1), 0.0, 1.0);  // one triangle over the target
}

fn fetch(k: vec2<i32>) -> f32 {  // k: cell index in pixel order (x to the right, y down)
    var c = clamp(k, vec2<i32>(0), P.dims.xy - 1);
    if ((P.dims.z & 1) != 0) { c.x = P.dims.x - 1 - c.x; }
    if ((P.dims.z & 2) != 0) { c.y = P.dims.y - 1 - c.y; }
    return textureLoad(field_tex, c, 0).r;  // r32float is not filterable: textureLoad only
}

fn finite(v: f32) -> bool {  // a bit test, which no fast-math shader compiler can drop
    return (bitcast<u32>(v) & 0x7f800000u) != 0x7f800000u;
}

fn colour_index(v: f32) -> i32 {  // the last k with edge[k] <= v: comparisons only, so every GPU agrees with numpy
    var lo = 0;
    var hi = 255;
    for (var i = 0; i < 8; i++) {
        let mid = (lo + hi + 1) / 2;
        if (textureLoad(edge_tex, vec2<i32>(mid, 0), 0).r <= v) { lo = mid; } else { hi = mid - 1; }
    }
    return lo;
}

fn over(p: vec3<i32>, c: vec4<i32>) -> vec3<i32> {  // Agg: straight-alpha c onto the opaque pixel p
    if (c.a == 255) { return c.rgb; }
    return ((256 * c.rgb - 255 * p) * c.a + 65280 * p) / (65280 + c.a);
}

@fragment
fn fs_main(@builtin(position) pos: vec4<f32>) -> @location(0) vec4<u32> {
    let p = pos.xy;
    let q = (p - P.grid.xy) * P.grid.zw;  // position in cells
    var under = P.bg.rgb;
    if (all(p >= P.clip.xy) && all(p < P.clip.zw) && all(q > vec2<f32>(0.0)) && all(q <= vec2<f32>(P.dims.xy))) {
        var v: f32;
        var ok: bool;
        if ((P.dims.z & 4) != 0) {  // bilinear between cell centres, by 4 loads
            let f = floor(q - 0.5);
            let w = (q - 0.5) - f;
            let k = vec2<i32>(f);
            let a = fetch(k);
            let b = fetch(k + vec2<i32>(1, 0));
            let c = fetch(k + vec2<i32>(0, 1));
            let d = fetch(k + vec2<i32>(1, 1));
            ok = finite(a) && finite(b) && finite(c) && finite(d);
            v = (a * (1.0 - w.x) + b * w.x) * (1.0 - w.y) + (c * (1.0 - w.x) + d * w.x) * w.y;
        } else {
            v = fetch(vec2<i32>(ceil(q)) - 1);
            ok = finite(v);
        }
        var c = P.bad;
        if (ok) { c = vec4<i32>(textureLoad(lut_tex, vec2<i32>(colour_index(v), 0), 0)); }
        under = over(under, c);
    }
    let chrome = vec4<i32>(textureLoad(chrome_tex, vec2<i32>(p), 0));
    return vec4<u32>(vec3<u32>(over(under, chrome)), 255u);
}
"""


class _Setup:
    """引数の検査と、シェーダーに渡す定数。GPU と numpy で共有する."""

    def __init__(
        self,
        width,
        height,
        *,
        chrome_rgba,
        background_rgb,
        extent_px,
        clip_px,
        lut_rgba,
        vmin,
        vmax,
        flip_y,
        interpolation="nearest",
        bad_rgba=(0, 0, 0, 0),
    ):
        self.W, self.H = int(width), int(height)
        self.chrome = np.ascontiguousarray(chrome_rgba, dtype=np.uint8)
        self.lut = np.ascontiguousarray(lut_rgba, dtype=np.uint8)
        self.extent, self.clip = np.array(extent_px, float), np.array(clip_px, float)
        if self.W < 1 or self.H < 1 or self.chrome.shape != (self.H, self.W, 4):
            raise ValueError(f"chrome_rgba の形は (height, width, 4) です（{self.chrome.shape}）")
        if self.lut.shape != (256, 4):
            raise ValueError("lut_rgba の形は (256, 4) です")
        if interpolation not in ("nearest", "bilinear"):
            raise ValueError("interpolation must be 'nearest' or 'bilinear'")
        if not (np.isfinite([vmin, vmax]).all() and vmin < vmax):
            raise ValueError(f"色の範囲は有限で vmin < vmax でなければなりません（vmin={vmin}, vmax={vmax}）")
        if (
            self.extent.shape != (4,)
            or self.clip.shape != (4,)
            or not np.isfinite([self.extent, self.clip]).all()
            or self.extent[0] == self.extent[2]
            or self.extent[1] == self.extent[3]
        ):
            raise ValueError("extent_px and clip_px must be 4 finite numbers, extent_px with a non-zero size")
        self.vmin, self.vmax, self.flip_y, self.bilinear = (
            float(vmin),
            float(vmax),
            bool(flip_y),
            interpolation == "bilinear",
        )
        self.bg = np.array(background_rgb, np.uint8).reshape(3)
        self.bad = np.array(bad_rgba, np.uint8).reshape(4)
        self.shape = None

    def index(self, v, ok=None):
        """float32 の値の色の番号 0..255。ok でない所（既定: 有限でない値）は 256。numpy 2 以降で matplotlib の Normalize と
        Colormap が float32 の配列にする計算と同じ（各段の中は float64、段の後は float32）."""
        with np.errstate(all="ignore"):
            t = (v.astype(np.float64) - self.vmin).astype(F)
            t = (t.astype(np.float64) / (self.vmax - self.vmin)).astype(F)
            t = np.fmin(np.fmax(t * F(256), 0), 255)  # NaN（bilinear の桁あふれだけ）は 0。シェーダーと同じ
            return np.where(np.isfinite(v) if ok is None else ok, t, 256).astype(np.intp)

    def edges(self):
        """(256,) float32。edges[k] = 色の番号が k 以上になる最小の値、edges[0] = -inf。有限の v の番号は edges[k] <= v となる
        最後の k。float32 の全部の値を大きさの順に並べた上で、二分法で探す."""

        def to_float(o):  # o: float32 の全部の値を大きさの順に並べたときの位置
            return np.where(o >= 0, o, -(2**31) - o).astype(np.int32).view(F)

        k = np.arange(1, 256)
        lo, hi = np.full(255, -0x7F7FFFFF, np.int64), np.full(255, 0x7F7FFFFF, np.int64)  # ∓ float32 の最大
        for _ in range(34):
            mid = (lo + hi) // 2
            reached = self.index(to_float(mid)) >= k
            lo, hi = np.where(reached, lo, mid), np.where(reached, mid, hi)
        return np.concatenate([[-np.inf], to_float(hi)]).astype(F)

    def uniforms(self, shape):
        """場の形（行 = y、列 = x）を固定し、80 バイトの uniform を返す."""
        if len(shape) != 2 or min(shape) < 1:
            raise ValueError(f"field must be 2-D and non-empty, got shape {tuple(shape)}")
        if self.shape not in (None, tuple(shape)):
            raise ValueError(f"場の形が途中で変わりました（{self.shape} → {tuple(shape)}）")
        self.shape = tuple(shape)
        (ny, nx), (left, top, right, bottom) = shape, self.extent
        u = np.zeros(20, F)
        u[0:4] = min(left, right), min(top, bottom), nx / abs(right - left), ny / abs(bottom - top)
        u[4:8] = self.clip
        flags = int(left > right) | int((top > bottom) != self.flip_y) << 1 | int(self.bilinear) << 2
        u[8:20].view(np.int32)[:11] = *self.bg, 255, *self.bad, nx, ny, flags
        return u


def over(p, c):
    """不透明な RGB p の上に RGBA c を重ねる。Agg の 8 bit の整数の式で、シェーダーと同じ値になる."""
    p, c = np.asarray(p, np.int64), np.asarray(c, np.int64)
    a = c[..., 3:]
    return np.where(a == 255, c[..., :3], ((256 * c[..., :3] - 255 * p) * a + 65280 * p) // (65280 + a)).astype(
        np.uint8
    )


def _axis(npx, lo, inv, n, clip0, clip1, rev, bilinear):
    """1 つの軸で、場が載る画素とそのセルの番号（シェーダーと同じ float32 の計算）."""
    p = np.arange(npx, dtype=F) + F(0.5)
    q = (p - lo) * inv
    sel = np.flatnonzero((p >= clip0) & (p < clip1) & (q > 0) & (q <= n))  # いつも 1 つの連続した範囲
    q, span = q[sel], slice(sel[0], sel[-1] + 1) if sel.size else slice(0, 0)

    def fix(k):
        k = np.clip(k, 0, n - 1)
        return n - 1 - k if rev else k

    if not bilinear:
        return span, fix(np.ceil(q).astype(np.intp) - 1), None, None
    f = np.floor(q - F(0.5))
    return span, fix(f.astype(np.intp)), fix(f.astype(np.intp) + 1), (q - F(0.5)) - f


class NumpyCompositor:
    """FieldCompositor と同じ引数・同じ式・同じ出力を CPU で（照合の基準、GPU が無いときの代わり）."""

    adapter = "numpy (CPU)"

    def __init__(self, width, height, **kwargs):
        s = self._s = kwargs.pop("_setup", None) or _Setup(width, height, **kwargs)
        self._static = np.full((s.H, s.W, 4), 255, np.uint8)  # 背景に chrome を重ねたもの: 場の外のフレーム
        for y in range(0, s.H, 128):  # 帯に分けて、整数の一時配列を小さく保つ
            self._static[y : y + 128, :, :3] = over(s.bg, s.chrome[y : y + 128])
        self._under = over(s.bg, np.concatenate([s.lut, s.bad[None]]))  # (257, 3) 番号ごとの色。256 = bad
        self._under32 = np.concatenate([self._under, np.full((257, 1), 255, np.uint8)], axis=1).view(np.uint32)[:, 0]
        self._geom = None

    def render(self, field, out=None):
        s = self._s
        field = np.asarray(field, dtype=F)
        if self._geom is None or field.shape != s.shape:
            u = s.uniforms(field.shape)  # 形が変わっていたら例外
            nx, ny, flags = (int(v) for v in u[8:20].view(np.int32)[8:11])
            gx = _axis(s.W, u[0], u[2], nx, u[4], u[6], flags & 1, s.bilinear)
            gy = _axis(s.H, u[1], u[3], ny, u[5], u[7], flags & 2, s.bilinear)
            iy, ix = np.nonzero(s.chrome[gy[0], gx[0], 3])  # 場が載る画素のうち、上に chrome がある所
            self._geom = gx, gy, iy, ix, s.chrome[gy[0], gx[0]][iy, ix]
        (xs, c0, c1, wx), (ys, r0, r1, wy), iy, ix, chrome = self._geom
        if out is None:
            out = self._static.copy()
        else:
            np.copyto(out, self._static)
        if not (c0.size and r0.size):
            return out
        region = out[ys, xs].view(np.uint32)[..., 0]  # view: R, G, B と A = 255 を一度に書く
        if s.bilinear:
            top, bottom, wy = field[r0], field[r1], wy[:, None]
            a, b, c, d = top[:, c0], top[:, c1], bottom[:, c0], bottom[:, c1]
            with np.errstate(all="ignore"):
                v = (a * (F(1) - wx) + b * wx) * (F(1) - wy) + (c * (F(1) - wx) + d * wx) * wy
            index = s.index(v, np.isfinite(a) & np.isfinite(b) & np.isfinite(c) & np.isfinite(d))
            region[...], under = self._under32[index], self._under[index[iy, ix]]
        else:  # セルに色を付けてから、画素に広げる
            index = s.index(field)
            region[...], under = self._under32[index][r0][:, c0], self._under[index[r0[iy], c0[ix]]]
        out[ys, xs][iy, ix, :3] = over(under, chrome)  # 上に chrome がある少数の画素
        return out


_GPU = None  # 試した後は (wgpu, アダプタの説明, device)。device を作れなければ (None, 理由, None)


def _gpu():
    global _GPU
    if _GPU is None:
        try:
            import wgpu

            adapter = wgpu.gpu.request_adapter_sync(power_preference="high-performance")
            _GPU = (wgpu, adapter.summary, adapter.request_device_sync())
        except Exception as exc:  # wgpu が無い、GPU が無い、ドライバの不具合
            _GPU = (None, f"no GPU device: {exc!r}", None)
    return _GPU


def available() -> bool:
    """wgpu が import でき、アダプタと device を作れるなら True（例外は出さない）."""
    return _gpu()[2] is not None


def adapter_summary() -> str:
    """例: 'NVIDIA GeForce RTX ... (DiscreteGPU) via Vulkan'。GPU が無ければ 'no GPU device: <理由>'."""
    return _gpu()[1]


class FieldCompositor:
    """FieldCompositor(width, height, *, chrome_rgba, background_rgb, extent_px, clip_px, lut_rgba, vmin, vmax,
    flip_y, interpolation="nearest", bad_rgba=(0, 0, 0, 0)).  render(field) -> (H, W, 4) uint8, opaque.

    chrome_rgba は (H, W, 4) uint8（乗算済みでないアルファ）で、場の上に重ねる。場の無い所は background_rgb（0..255）。
    extent_px = (left, top, right, bottom) はセルの外側の端。列 0 が left（left > right なら左右が逆）、行 0 が top
    （flip_y なら bottom）。clip_px は軸の矩形。lut_rgba は (256, 4) uint8、有限でない値は bad_rgba。
    interpolation は "nearest" か "bilinear"。

    GPU の資源は 1 回だけ作って使い回す。render() の途中で GPU が失敗したら（device を失った、メモリ不足）、
    RuntimeWarning を出して、そのフレームから後は NumpyCompositor で描く。
    属性: adapter（どこで描いているか）、last_timing（秒: 場の転送、描画と読み戻し）。
    """

    def __init__(self, width, height, **kwargs):
        s = self._s = _Setup(width, height, **kwargs)
        self._fallback, self.last_timing = None, (0.0, 0.0)
        wgpu, self.adapter, dev = _gpu()
        if dev is None:
            raise RuntimeError(f"{self.adapter}: check available(), or use NumpyCompositor")
        self._wgpu, self._dev, self._limit = wgpu, dev, dev.limits["max-texture-dimension-2d"]
        if max(s.W, s.H) > self._limit:
            raise ValueError(f"出力 {s.W}x{s.H} が GPU のテクスチャの上限 {self._limit} を超えています")
        tu, bu, frag = wgpu.TextureUsage, wgpu.BufferUsage, wgpu.ShaderStage.FRAGMENT
        self._static = [
            self._texture(256, 1, "r32float", s.edges()),
            self._texture(256, 1, "rgba8uint", s.lut),
            self._texture(s.W, s.H, "rgba8uint", s.chrome),
        ]
        self._target = dev.create_texture(
            size=(s.W, s.H, 1), format="rgba8uint", usage=tu.RENDER_ATTACHMENT | tu.COPY_SRC
        )
        self._target_view = self._target.create_view()
        self._stride = (
            -(-s.W * 4 // 256) * 256
        )  # copy_texture_to_buffer は bytes_per_row が 256 の倍数であることを求める
        self._readback = dev.create_buffer(size=self._stride * s.H, usage=bu.COPY_DST | bu.MAP_READ)
        self._ubuf = dev.create_buffer(size=80, usage=bu.UNIFORM | bu.COPY_DST)
        kinds = ("unfilterable-float", "unfilterable-float", "uint", "uint")  # field, edges, lut, chrome
        self._layout = dev.create_bind_group_layout(
            entries=[
                {"binding": 0, "visibility": frag, "buffer": {"type": "uniform"}},
                *(
                    {"binding": i + 1, "visibility": frag, "texture": {"sample_type": k, "view_dimension": "2d"}}
                    for i, k in enumerate(kinds)
                ),
            ]
        )
        module = dev.create_shader_module(code=WGSL)
        self._pipeline = dev.create_render_pipeline(
            layout=dev.create_pipeline_layout(bind_group_layouts=[self._layout]),
            vertex={"module": module, "entry_point": "vs_main"},
            fragment={"module": module, "entry_point": "fs_main", "targets": [{"format": "rgba8uint"}]},
            primitive={"topology": "triangle-list"},
        )
        self._field = self._bind = None

    def _texture(self, w, h, fmt, data=None):
        tu = self._wgpu.TextureUsage
        tex = self._dev.create_texture(size=(w, h, 1), format=fmt, usage=tu.TEXTURE_BINDING | tu.COPY_DST)
        if data is not None:
            self._write(tex, data, w, h)
        return tex

    def _write(self, tex, data, w, h):
        self._dev.queue.write_texture(
            {"texture": tex, "mip_level": 0, "origin": (0, 0, 0)},
            data,
            {"offset": 0, "bytes_per_row": data.nbytes // h, "rows_per_image": h},
            (w, h, 1),
        )

    def render(self, field, out=None):
        """field: (行, 列) float32（形は最初の呼び出しで決まる）→ (H, W, 4) uint8。out を渡すとその配列に書く."""
        if self._fallback is not None:
            return self._fallback.render(field, out)
        s, dev = self._s, self._dev
        field = np.ascontiguousarray(field, dtype=F)
        if out is not None and (out.shape != (s.H, s.W, 4) or out.dtype != np.uint8):
            raise ValueError(f"out must be a uint8 array of shape {(s.H, s.W, 4)}")
        t0 = time.perf_counter()
        if self._field is None or field.shape != s.shape:
            ny, nx = field.shape if field.ndim == 2 else (0, 0)
            if max(nx, ny) > self._limit:
                raise ValueError(f"場 {nx}x{ny} が GPU のテクスチャの上限 {self._limit} を超えています")
            dev.queue.write_buffer(self._ubuf, 0, s.uniforms(field.shape))  # raises if the shape changed
            self._field = self._texture(nx, ny, "r32float")
            self._bind = dev.create_bind_group(
                layout=self._layout,
                entries=[
                    {"binding": 0, "resource": {"buffer": self._ubuf, "offset": 0, "size": 80}},
                    *(
                        {"binding": i + 1, "resource": t.create_view()}
                        for i, t in enumerate([self._field, *self._static])
                    ),
                ],
            )
        try:
            self._write(self._field, field, field.shape[1], field.shape[0])
            t1 = time.perf_counter()
            enc = dev.create_command_encoder()
            rp = enc.begin_render_pass(
                color_attachments=[
                    {"view": self._target_view, "clear_value": (0, 0, 0, 0), "load_op": "clear", "store_op": "store"}
                ]
            )
            rp.set_pipeline(self._pipeline)
            rp.set_bind_group(0, self._bind)
            rp.draw(3)
            rp.end()
            enc.copy_texture_to_buffer(
                {"texture": self._target, "mip_level": 0, "origin": (0, 0, 0)},
                {"buffer": self._readback, "offset": 0, "bytes_per_row": self._stride, "rows_per_image": s.H},
                (s.W, s.H, 1),
            )
            dev.queue.submit([enc.finish()])
            self._readback.map_sync(self._wgpu.MapMode.READ)
            try:
                rows = np.frombuffer(self._readback.read_mapped(copy=False), np.uint8).reshape(s.H, self._stride)
                rows = rows[:, : s.W * 4].reshape(s.H, s.W, 4)  # 行の詰め物を落とす
                if out is None:
                    out = rows.copy()
                else:
                    np.copyto(out, rows)
            finally:
                self._readback.unmap()
        except Exception as exc:  # device を失った・メモリ不足など: 残りのフレームは CPU で描く
            global _GPU
            _GPU = None  # 次の FieldCompositor は device を作り直す
            warnings.warn(f"GPU の描画に失敗したので numpy で続けます（{exc!r}）", RuntimeWarning, stacklevel=2)
            self._fallback = NumpyCompositor(s.W, s.H, _setup=s)
            self.adapter = self._fallback.adapter
            return self._fallback.render(field, out)
        self.last_timing = (t1 - t0, time.perf_counter() - t1)
        return out
