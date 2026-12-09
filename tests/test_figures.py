"""図の型: 全部の型が描ける、型の既定値と figspec の上書き、比べる図の物差し、重なりの検査、来歴."""

import json

import h5py
import numpy as np
import pandas as pd
import pytest

from labkit.figures import REGISTRY, common, list_templates, render


def put(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")
    return path


def h5(path, arrays):
    path.parent.mkdir(parents=True, exist_ok=True)
    with h5py.File(path, "w") as f:
        for k, v in arrays.items():
            f.create_dataset(k, data=v)


def meta(path):
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture
def data(project):
    """runs/r1/ に、どの型でも使えるデータを置く."""
    d = project / "runs" / "r1"
    t = np.linspace(0, 1, 1000)
    h5(d / "s.h5", {"t": t, "x": np.sin(2 * np.pi * 5 * t), "sd": 0.1 + 0 * t})
    xg, yg = np.arange(4.0), np.arange(6.0)
    u = xg[:, None] * 10 + yg[None, :]
    h5(d / "field.h5", {"u": u, "uT": u.T, "xgrid": xg, "ygrid": yg})
    pd.DataFrame(
        {"method": ["a", "a", "b", "b"], "n": [10, 10, 100, 100], "rmse": [1.0, 1.2, 2.0, 2.1], "dev": ["c", "g"] * 2}
    ).to_parquet(d / "res.parquet")
    put(
        d / "metrics.jsonl",
        "".join(json.dumps({"key": "loss", "value": 1 / (i + 1), "step": i}) + "\n" for i in range(5)),
    )
    return project


SPECS = {
    "timeseries": '[data]\nfile = "s.h5"\nx = "t"\ny = ["x"]\n',
    "band": '[data]\nfile = "s.h5"\nx = "t"\ny = "x"\nerr = "sd"\n',
    "learning_curve": '[data]\nmetrics = ["loss"]\n',
    "psd": '[data]\nfile = "s.h5"\nsignal = "x"\nfs = 1000.0\nnperseg = 256\n',
    "spectrogram": '[data]\nfile = "s.h5"\nsignal = "x"\nfs = 1000.0\nnperseg = 64\n',
    "heatmap": '[data]\nfile = "field.h5"\nz = "u"\nx = "xgrid"\ny = "ygrid"\n',
    "histogram": '[data]\nfile = "s.h5"\nvalues = ["x"]\nbins = 20\n',
    "scatter": '[data]\nfile = "s.h5"\nx = "t"\ny = "x"\n',
    "errorbar": '[data]\nfile = "res.parquet"\nx = "method"\ny = "rmse"\nhue = "dev"\n',
    "bar": '[data]\nfile = "res.parquet"\nx = "method"\ny = "rmse"\nhue = "dev"\nerr = "sd"\n',
    "boxplot": '[data]\nfile = "res.parquet"\nx = "method"\ny = "rmse"\nhue = "dev"\n[options]\nlogy = true\npoints = true\n',
    "convergence": '[data]\nfile = "res.parquet"\nx = "n"\ny = "rmse"\nhue = "dev"\n[options]\nref_order = [1]\n',
}


def test_every_type_renders_and_records_provenance(data):
    assert set(SPECS) == set(REGISTRY)  # 型を足したらここに例を足す
    for name, body in SPECS.items():
        spec = put(data / "figspecs" / f"{name}.toml", f'template = "{name}"\n{body}')
        assert all(p.exists() for p in render(spec, run_id="r1")), name
    put(
        data / "figspecs" / "ebn.toml",
        'template = "errorbar"\n[data]\nfile = "res.parquet"\nx = "n"\ny = "rmse"\nxmode = "numeric"\n[options]\nlogx = true\n',
    )
    render(data / "figspecs" / "ebn.toml", run_id="r1")
    pan = put(
        data / "figspecs" / "pan.toml",
        'template = "panels"\nlayout = [1, 2]\nsize = "double"\n'
        '[[panel]]\ntemplate = "timeseries"\ndata = {file = "s.h5", x = "t", y = "x"}\nlabels = {title = "signal"}\n'
        '[[panel]]\ntemplate = "psd"\ndata = {file = "s.h5", signal = "x", fs = 1000.0}\n',
    )
    out = render(pan, run_id="r1")
    assert [p.name for p in out] == ["pan.pdf", "pan.png"] and out[0].parent == data / "runs" / "r1" / "figures"
    fm = meta(data / "runs" / "r1" / "figures" / "pan.figmeta.json")
    assert fm["template"] == "panels" and fm["run_id"] == "r1" and fm["spec_file"] == "figspecs/pan.toml"
    assert [d["path"] for d in fm["data"]] == ["runs/r1/s.h5"] and len(fm["data"][0]["sha256"]) == 64
    assert fm["labkit_source"]["mode"] in ("link", "release") and fm["labkit_version"]


def test_type_defaults_are_the_memory_and_figspec_overrides(data):
    """型の既定値（決めた見た目）が figspec に入り、その図だけの指定が上書きする。figmeta には入った後の形が残る."""
    spec = put(data / "figspecs" / "sc.toml", 'template = "scatter"\n' + SPECS["scatter"])
    render(spec, run_id="r1")
    got = meta(data / "runs" / "r1" / "figures" / "sc.figmeta.json")["spec"]["options"]
    assert got == REGISTRY["scatter"].defaults == {"marker_size": 4, "alpha": 0.7}
    put(spec, 'template = "scatter"\n' + SPECS["scatter"] + "[options]\nmarker_size = 12\ngrid = true\n")
    render(spec, run_id="r1")
    got = meta(data / "runs" / "r1" / "figures" / "sc.figmeta.json")["spec"]["options"]
    assert got == {"marker_size": 12, "alpha": 0.7, "grid": True}
    assert REGISTRY["scatter"].defaults["marker_size"] == 4  # 型の既定値そのものは変わらない


def test_data_from_project_root_csv_npz_and_out_dir(data):
    """--run が無ければプロジェクトのルートから読む。CSV・npz も読める。出力先は figures/ か --out."""
    pd.DataFrame({"t": [0.0, 1.0, 2.0], "v": [1.0, 3.0, 2.0]}).to_csv(
        data / "data" / "processed" / "a.csv", index=False
    )
    np.savez(data / "data" / "processed" / "b.npz", z=np.arange(6.0).reshape(2, 3))
    a = put(
        data / "figspecs" / "a.toml",
        'template = "timeseries"\n[data]\nfile = "data/processed/a.csv"\nx = "t"\ny = "v"\n',
    )
    b = put(data / "figspecs" / "b.toml", 'template = "heatmap"\n[data]\nfile = "data:processed/b.npz"\nz = "z"\n')
    assert render(a)[0] == data / "figures" / "a.pdf"
    assert render(b, out_dir=data / "out")[1] == data / "out" / "b.png"
    c = put(data / "figspecs" / "c.toml", 'template = "timeseries"\n[data]\nfile = "s.h5"\nx = "t"\ny = "x"\n')
    assert render(c, data_dir=data / "runs" / "r1")[0].parent == data / "figures"
    with pytest.raises(FileNotFoundError, match="s.h5"):
        render(c)


def test_mistakes_are_named(data):
    for text, pat in (
        (
            'template = "heatmap"\n[data]\nfile = "field.h5"\nz = "uT"\nx = "xgrid"\ny = "ygrid"\n',
            r"len\(x\), len\(y\)",
        ),
        ('template = "timeseries"\n[data]\nfile = "s.h5"\nx = "t"\ny = "xx"\n', r"typo\.toml: 'xx（ある名前"),
        ('template = "errorbar"\n[data]\nfile = "res.parquet"\nx = "methodd"\ny = "rmse"\n', r"'methodd' がありません"),
        ('template = "psd"\n[data]\nfile = "s.h5"\nfs = 1000.0\n', r"'signal' がありません"),
        ('template = "panels"\n[[panel]]\ntemplate = "panels"\n', r"入れ子"),
        ('template = "pie"\n', r"template は"),
        ('template = "heatmap"\n[data]\nfile = "field.h5"\n', r"\[data\] に \['z'\]"),
        ('template = "heatmap"\nstyle = "poster"\n[data]\nfile = "field.h5"\nz = "u"\n', r"style"),
        ('template = "heatmap"\ncolour = 1\n[data]\nfile = "field.h5"\nz = "u"\n', r"未知のキー"),
        ('template = "heatmap"\nclim = "shared"\n[data]\nfile = "field.h5"\nz = "u"\n', 'panels の "shared"'),
    ):
        spec = put(data / "figspecs" / "typo.toml", text)
        with pytest.raises(ValueError, match=pat):
            render(spec, run_id="r1")


def test_compared_panels_share_scale_and_overlaps_are_caught(project):
    """比べる図: 色の範囲と軸をそろえる。発表の大きさの文字。文字・凡例の重なりは保存の前に分かる."""
    d = project / "runs" / "r1"
    xg, yg = np.linspace(0, 1, 20), np.linspace(0, 2, 30)
    a = np.outer(xg, yg)
    h5(d / "f.h5", {"a": a, "b": 3 * a, "d": a - 1.5 * a, "x": xg, "y": yg})
    t = np.linspace(0, 1, 200)
    h5(d / "s.h5", {"t": t, "u": np.sin(6 * t), "v": np.cos(6 * t)})
    fs, figs = project / "figspecs", d / "figures"
    put(
        fs / "cmp.toml",
        'template = "panels"\nlayout = [1, 3]\nsize = [12.0, 3.5]\nstyle = "slide"\nshare = "both"\nclim = "shared"\n'
        '[[panel]]\ntemplate = "heatmap"\ndata = {file = "f.h5", z = "a", x = "x", y = "y"}\nlabels = {title = "A"}\n'
        '[[panel]]\ntemplate = "heatmap"\ndata = {file = "f.h5", z = "b", x = "x", y = "y"}\nlabels = {title = "B"}\n'
        '[[panel]]\ntemplate = "heatmap"\ndata = {file = "f.h5", z = "d", x = "x", y = "y", diverging = true}\nlabels = {title = "B-A"}\n',
    )
    render(fs / "cmp.toml", run_id="r1")
    cl = [p["options"].get("clim") for p in meta(figs / "cmp.figmeta.json")["spec"]["panel"]]
    assert cl[0] == cl[1] == [0.0, pytest.approx(6.0)]  # 2 枚の色の範囲は同じ（大きいほうに合わせる）
    assert cl[2] == [pytest.approx(-1.0), pytest.approx(1.0)]  # 差は 0 中心
    put(
        fs / "leg.toml",
        'template = "timeseries"\nstyle = "slide"\nsize = [8.0, 4.5]\n[data]\nfile = "s.h5"\nx = "t"\ny = ["u", "v"]\n'
        'legend = ["u", "v"]\n[options]\nlegend_loc = "outside"\n',
    )
    render(fs / "leg.toml", run_id="r1")
    assert meta(figs / "leg.figmeta.json")["layout_issues"] == []  # 凡例を外に出せば重ならない
    crowded = (
        'template = "panels"\nlayout = [1, 4]\nsize = [3.0, 1.2]\nstyle = "slide"\n'
        '[[panel]]\ntemplate = "timeseries"\ndata = {file = "s.h5", x = "t", y = "u"}\n'
        'labels = {title = "a long panel title", x = "time since the start [s]", y = "pressure amplitude [Pa]"}\n'
    ) + ('[[panel]]\ntemplate = "timeseries"\ndata = {file = "s.h5", x = "t", y = "v"}\n' * 3)
    put(fs / "crowd.toml", crowded)
    render(fs / "crowd.toml", run_id="r1")  # 既定は知らせるだけ（figmeta に残る）
    assert meta(figs / "crowd.figmeta.json")["layout_issues"]
    with open(project / "lab.toml", "a", encoding="utf-8", newline="\n") as f:
        f.write('[fig]\noverlap = "error"\n')
    with pytest.raises(ValueError, match="重なって|小さい"):
        render(fs / "crowd.toml", run_id="r1")


def test_reference_lines_direct_labels_and_notes(project, monkeypatch):
    """比べる相手（基準の線）、線の横の名前、範囲の帯、注記を、どの型でも同じ書式で入れる。日本語のラベルも."""
    t = np.linspace(0, 1, 50)
    h5(project / "runs" / "r1" / "s.h5", {"t": t, "u": 2 * t, "v": 4 * t})
    spec = put(
        project / "figspecs" / "ref.toml",
        'template = "timeseries"\nname = "ref"\nstyle = "slide"\nsize = "slide"\n'
        '[data]\nfile = "s.h5"\nx = "t"\ny = ["u", "v"]\nlegend = ["計算 A", "計算 B"]\n'
        '[labels]\nx = "時間 [s]"\ny = "速さ [m/s]"\n'
        '[options]\nlegend_loc = "direct"\nhlines = [{y = 3.0, label = "実測 3.0", series = 1}]\n'
        'vspan = {x = [0.2, 0.4], label = "文献の幅"}\nnotes = [{text = "ここで交わる", xy = [0.75, 3.0], at = [0.5, 3.6]}]\n',
    )
    seen, orig = {}, common.add_legend

    def spy(ax, spec, n):
        orig(ax, spec, n)
        seen["texts"] = [a.get_text() for a in ax.texts]
        seen["legend"] = ax.get_legend()

    monkeypatch.setattr("labkit.figures.templates.timeseries.add_legend", spy)
    render(spec, run_id="r1")
    assert {"実測 3.0", "文献の幅", "ここで交わる", "計算 A", "計算 B"} <= set(seen["texts"]) and seen["legend"] is None
    assert meta(project / "runs" / "r1" / "figures" / "ref.figmeta.json")["layout_issues"] == []


def test_list_shows_types_and_one_type_in_detail():
    text = list_templates()
    assert all(name in text for name in [*REGISTRY, "panels"])
    one = list_templates("heatmap")
    assert "見た目の決めごと" in one and "cmap_diverging" in one and "heatmap.py" in one
    assert "share" in list_templates("panels")
    with pytest.raises(ValueError, match="pie"):
        list_templates("pie")


WAVE = (
    'template = "heatmap"\nsize = "slide"\nstyle = "slide"\n'
    '[data]\nfile = "data/processed/wave.h5"\nz = "p"\nx = "x"\ny = "y"\ndiverging = true\n'
    '[labels]\nx = "x [mm]"\ny = "y [mm]"\ncolorbar = "音圧 [Pa]"\n'
)


@pytest.fixture
def wave(project):
    """進む波の場 p[フレーム, x, y]（NaN を 1 点含む）."""
    x, y, t = np.linspace(-20, 20, 24), np.linspace(0, 30, 16), np.arange(6) * 0.5
    p = np.sin(x[None, :, None] / 4 + t[:, None, None]) * np.cos(y[None, None, :] / 5)
    p[2, 3, 4] = np.nan
    h5(project / "data" / "processed" / "wave.h5", {"p": p, "x": x, "y": y, "t": t})
    return project, x, y, p


def test_animation_is_written_with_one_colour_scale_for_all_frames(wave, monkeypatch):
    """[animate]: 型が描いた図を枠にして、面だけをフレームごとに塗った mp4 と、最初のフレームの png ができる."""
    imageio_ffmpeg = pytest.importorskip("imageio_ffmpeg")
    project, _, _, p = wave
    spec = put(
        project / "figspecs" / "wave.toml",
        WAVE + '[animate]\nfps = 10\nwidth = 640\nt = "t"\nlabel = "t = {:.1f} ms"\n',
    )
    mp4, png = render(spec)
    m = meta(project / "figures" / "wave.figmeta.json")
    assert mp4 == project / "figures" / "wave.mp4" and mp4.stat().st_size > 0 and png.stat().st_size > 0
    assert m["animate"]["frames"] == 6 and m["animate"]["size_px"] == [640, 360] and m["animate"]["fps"] == 10
    assert m["animate"]["encoder"] == "libx264" and m["animate"]["renderer"]
    lim = float(np.nanmax(np.abs(p)))
    assert m["spec"]["options"]["clim"] == [-lim, lim]  # 色の範囲は全フレームで共通（figmeta に残る）
    assert imageio_ffmpeg.count_frames_and_secs(str(mp4))[0] == 6
    h5(project / "data" / "processed" / "empty.h5", {"p": np.zeros((0, 24, 16))})
    for text, pat in (
        (
            'template = "timeseries"\n[data]\nfile = "data/processed/wave.h5"\nx = "t"\ny = "t"\n[animate]\n',
            "動かせません",
        ),
        (WAVE + "[animate]\nspeed = 2\n", "speed"),
        (WAVE + '[animate]\nt = "x"\n', "フレームの数"),
        ('template = "heatmap"\n[data]\nfile = "data/processed/wave.h5"\nz = "x"\n[animate]\n', "3 次元"),
        ('template = "heatmap"\n[data]\nfile = "data/processed/empty.h5"\nz = "p"\n[animate]\n', "が空です"),
        (WAVE + '[animate]\nencoder = "gif"\n', "encoder"),
        (WAVE.replace('z = "p"', 'z = "pp"') + "[animate]\n", r"bad\.toml: 'pp（ある名前"),
        (WAVE + '[animate]\nt = "tt"\n', r"'tt（ある名前"),
        (WAVE + '[animate]\nt = "t"\nlabel = "t = {t:.1f} ms"\n', "入れられません"),
        (WAVE + '[animate]\nlabel = "t = %.1f ms"\n', r"値の入る \{\}"),
        (WAVE + "[animate]\naxis = 3\n", r"\[animate\] axis"),
        (WAVE + "[animate]\nfps = 0\n", r"\[animate\] fps"),
        (WAVE + "[animate]\nwidth = 100\n", r"\[animate\] width"),
        (WAVE.replace("[data]", "animate = true\n[data]"), r"\[animate\] は表"),
        (WAVE + "[options]\nlogy = true\n[animate]\nwidth = 640\n", "対数の軸"),
    ):
        with pytest.raises(ValueError, match=pat):
            render(put(project / "figspecs" / "bad.toml", text))
    figs = project / "figures"
    assert not list(figs.glob(".*"))  # 断っても、書きかけ（.<name>.tmp-…）は残らない

    # 再生中で動画を置き換えられなければ、そう伝えて、3 つとも前のまま
    import labkit._util as util

    before = {p.name: p.read_bytes() for p in figs.glob("wave*")}
    real = util.os.replace

    def locked(src, dst):
        if str(dst).endswith(".mp4"):
            raise PermissionError(13, "locked", str(dst))
        return real(src, dst)

    with monkeypatch.context() as m, pytest.raises(OSError, match=r"wave\.mp4 を置き換えられません"):
        m.setattr(util.os, "replace", locked)
        render(spec)
    assert {p.name: p.read_bytes() for p in figs.glob("wave*")} == before and not list(figs.glob(".*"))

    # 止め絵と動画を切り替えると、labkit が作った前の種類の出力は消える。手で置いた動画は消さない
    h5(project / "data" / "processed" / "frame0.h5", {"p": p[0], "x": wave[1], "y": wave[2]})
    put(spec, WAVE.replace("wave.h5", "frame0.h5"))
    render(spec)
    assert sorted(f.name for f in figs.glob("wave*")) == ["wave.figmeta.json", "wave.pdf", "wave.png"]
    (figs / "wave.mp4").write_bytes(b"made by hand")
    render(spec)
    assert (figs / "wave.mp4").read_bytes() == b"made by hand"
    (figs / "wave.mp4").unlink()
    put(spec, WAVE + "[animate]\nwidth = 640\n[options]\nclim = [1.0, -1.0]\n")  # diverging は |clim| の最大で描く
    render(spec)
    assert sorted(f.name for f in figs.glob("wave*")) == ["wave.figmeta.json", "wave.mp4", "wave.png"]


def test_animation_label_changes_per_frame_and_png_is_the_first_frame(wave, monkeypatch):
    """フレームごとの文字（時刻）は軸の右上に出て、フレームごとに変わる。png は動画に入る最初のフレームそのもの."""
    pytest.importorskip("imageio_ffmpeg")
    from matplotlib.image import imread

    from labkit.figures import video

    project, x, y, p = wave
    h5(project / "data" / "processed" / "still.h5", {"p": np.repeat(p[:1], 3, axis=0), "x": x, "y": y})
    seen, write = [], video.VideoWriter.write
    monkeypatch.setattr(video.VideoWriter, "write", lambda self, rgba: (seen.append(rgba.copy()), write(self, rgba))[1])
    spec = put(
        project / "figspecs" / "still.toml",
        WAVE.replace("wave.h5", "still.h5") + '[animate]\nwidth = 640\nlabel = "frame {}"\n',
    )
    _, png = render(spec)
    assert len(seen) == 3 and np.array_equal(np.round(imread(png) * 255).astype(np.uint8), seen[0])
    changed = (seen[0] != seen[2]).any(axis=2)  # 面は動かないので、違うのは文字だけ
    rows, cols = np.nonzero(changed)
    assert changed.any() and rows.max() < 0.2 * changed.shape[0] and cols.min() > 0.5 * changed.shape[1]
    # 文字の場所は字数でなく描いた幅で取る: "-0.5" と同じ字数の "1000" も欠けない
    last = []
    for t in ([-0.5, 1000.0], [1000.0, 1000.0]):
        seen.clear()
        h5(project / "data" / "processed" / "two.h5", {"p": np.repeat(p[:1], 2, axis=0), "x": x, "y": y, "t": t})
        render(put(project / "figspecs" / "two.toml", WAVE.replace("wave.h5", "two.h5") + '[animate]\nt = "t"\n'))
        last.append(seen[1])
    assert np.array_equal(*last)
    # 大きな下駄の上の小さな変化も、先に float32 にせず塗る（float32 にすると十数色に潰れる）
    seen.clear()
    h5(project / "data" / "processed" / "atm.h5", {"p": 101325 + 0.05 * p, "x": x, "y": y})
    render(
        put(
            project / "figspecs" / "atm.toml",
            WAVE.replace("wave.h5", "atm.h5").replace("true", "false") + "[animate]\nwidth = 640\n",
        )
    )
    h, w = seen[0].shape[:2]
    inside = seen[0][int(0.35 * h) : int(0.65 * h), int(0.3 * w) : int(0.55 * w)].reshape(-1, 4)
    assert len(np.unique(inside, axis=0)) > 20


def test_animation_label_defaults_and_mistakes():
    """label を省くと t の値そのまま（違う値は違う文字）。書式に入れられないときは figspec と label を名指しする."""
    from labkit.figures.animate import _labels

    assert _labels(None, np.array([1_000_000, 2_000_001]), "w") == ["1000000", "2000001"]  # 整数はそのまま
    assert _labels(None, np.array([0.1, 0.25]), "w") == ["0.1", "0.25"]
    assert len(set(_labels(None, 1000 + np.array([1e-4, 2e-4]), "w"))) == 2  # 6 桁で同じになるなら桁を増やす
    assert _labels(None, np.array([b"step 1", b"step 2"]), "w") == ["step 1", "step 2"]  # HDF5 の文字列は bytes
    assert _labels("{} 回目", np.array([b"a"]), "w") == ["a 回目"]
    assert _labels(None, np.array([0.1, np.nan, np.nan]), "w") == ["0.1", "nan", "nan"]  # NaN は 1 つの値と数える
    for fmt, pat in (
        ("t = %.1f", r"値の入る \{\}"),
        ("{t:.1f}", "入れられません"),
        ("{:d}", "入れられません"),
        ("{} {}", "入れ"),
        ("{0.value}", "入れられません"),
    ):
        with pytest.raises(ValueError, match=rf"w: \[animate\] label .*{pat}"):
            _labels(fmt, np.array([0.5]), "w")


def test_animation_label_is_in_the_layout_check(wave):
    """フレームごとの文字が題に重なると、止め絵と同じく図の体裁の検査が知らせる（overlap = "error" なら作らない）."""
    pytest.importorskip("imageio_ffmpeg")
    project = wave[0]
    text = WAVE.replace("[labels]\n", '[labels]\ntitle = "Sound pressure field of the plane wave at 40 kHz"\n')
    spec = put(project / "figspecs" / "t.toml", text + '[animate]\nwidth = 640\nt = "t"\nlabel = "t = {:.2f} ms"\n')
    render(spec)
    issues = meta(project / "figures" / "t.figmeta.json")["layout_issues"]
    assert any("文字が重なっている" in s and "ms" in s for s in issues), issues
    with open(project / "lab.toml", "a", encoding="utf-8", newline="\n") as f:
        f.write('[fig]\noverlap = "error"\n')
    (project / "figures" / "t.mp4").unlink()
    with pytest.raises(ValueError, match="重なっている"):
        render(spec)
    assert not (project / "figures" / "t.mp4").exists()


def test_animation_frames_are_the_pixels_matplotlib_would_draw(wave):
    """面を塗る側（numpy・GPU）は、matplotlib が同じフレームを描いたときと同じ画素を出す。GPU と numpy は完全に一致する."""
    import matplotlib.pyplot as plt
    from matplotlib.backends.backend_agg import FigureCanvasAgg

    from labkit.figures import animate, gpufield, style

    _, x, y, p = wave
    style.apply("slide")
    fig, ax = plt.subplots(figsize=(6.4, 3.6), dpi=100, layout="constrained")
    mesh = ax.pcolormesh(x, y, p[0].T, shading="auto", cmap="RdBu_r", vmin=-1, vmax=1, rasterized=True)
    fig.colorbar(mesh, ax=ax)
    ax.set_xlim(-15, 12)  # 軸の範囲が面より狭くても合う
    canvas = FigureCanvasAgg(fig)
    canvas.draw()
    fig.set_layout_engine("none")
    args = animate.chrome_from_figure(fig, mesh)
    n, vmin, vmax = len(args["lut_rgba"]), args["vmin"], args["vmax"]
    args.update(vmin=0.0, vmax=float(n))  # animate.write と同じ渡し方: 色の番号は colour_numbers が決める
    alpha = args["chrome_rgba"][..., 3]
    cpu = gpufield.NumpyCompositor(**args)
    gpu = gpufield.FieldCompositor(**args) if gpufield.available() else None
    for k in (0, 2, 5):
        field = animate.colour_numbers(p[k].T, vmin, vmax, n)
        mesh.set_array(p[k].T)
        canvas.draw()
        want, got = np.asarray(canvas.buffer_rgba()).astype(int), cpu.render(field)
        diff = np.abs(got.astype(int) - want).max(axis=2)
        assert diff[(alpha == 0) | (alpha == 255)].max() == 0  # 面だけの画素と、枠が隠す画素は完全に同じ
        assert diff.max() <= 2  # 半透明の枠どうしが面の上で重なる画素（軸の角など）だけ 1〜2 ずれてよい
        if gpu is not None:
            assert np.array_equal(gpu.render(field), got)
    plt.close(fig)


def test_animation_colour_numbers_follow_matplotlib_for_every_dtype(wave):
    """色の番号は matplotlib と同じ型・同じ段で決める: 大きな下駄の上の小さな変化（float64）も潰れない."""
    from matplotlib.colors import ListedColormap, Normalize

    from labkit.figures import animate

    p0 = wave[3][0]
    lut = np.zeros((256, 4))
    lut[:, 0], lut[:, 3] = np.arange(256) / 255, 1  # 赤 = 色の番号
    cmap = ListedColormap(lut)
    for a, lo, hi in (
        (101325 + 0.05 * p0, 101325 - 0.05, 101325 + 0.05),
        (p0.astype(np.float16), -1.0, 1.0),
        ((p0 * 1000).astype(np.int64), -800, 900),
        (p0.astype(np.float32), -0.8, 0.9),
        (np.float16([300, -300, 0.5]), 0.0, 1.0),  # 型の範囲を超えて inf になる有限の値も端の色
        (np.float32([9.97e36, -9.97e36, 0.5]), -1.0, 1.0),  # 隠していない埋め値（netCDF）
        (np.array([1e300, -1e300, 0.5]), -1.0, 1.0),
    ):
        numbers = animate.colour_numbers(a, lo, hi, 256)
        assert np.isfinite(numbers).all(), a  # 有限の値は bad（有限でない値の色）にしない
        got = np.clip(np.floor(numbers), 0, 255)
        want = np.round(cmap(Normalize(lo, hi)(a))[..., 0] * 255)
        assert np.array_equal(got, want), a.dtype
    assert len(np.unique(animate.colour_numbers(101325 + 0.05 * p0, 101325 - 0.05, 101325 + 0.05, 256))) > 100


def test_animation_refuses_what_it_cannot_draw_like_matplotlib():
    """matplotlib と同じ画素にできないもの（不等間隔の格子・対数の軸・under の色）は名指しで断る。float32 で丸めた座標は通す."""
    import matplotlib as mpl
    import matplotlib.pyplot as plt
    from matplotlib.backends.backend_agg import FigureCanvasAgg

    from labkit.figures import animate

    def chrome(x, cmap="viridis", yscale="linear"):
        fig, ax = plt.subplots(figsize=(19.2, 10.8), dpi=100)
        y = np.linspace(0, 30, 16)
        mesh = ax.pcolormesh(x, y, np.zeros((16, len(x))), shading="auto", cmap=cmap, vmin=0, vmax=1)
        ax.set_yscale(yscale)
        FigureCanvasAgg(fig).draw()
        try:
            return animate.chrome_from_figure(fig, mesh)
        finally:
            plt.close(fig)

    assert chrome((1000 + 0.1 * np.arange(24)).astype(np.float32))["width"] == 1920
    assert len(chrome(np.arange(24.0), cmap="tab10")["lut_rgba"]) == 10  # 256 色に引き直さない
    for kw, pat in (
        ({"x": np.geomspace(1, 100, 24)}, "等間隔ではありません"),
        ({"x": np.arange(24.0), "yscale": "log"}, "対数の軸"),
        ({"x": np.arange(24.0), "cmap": mpl.colormaps["viridis"].with_extremes(under="m")}, "under の色"),
    ):
        with pytest.raises(ValueError, match=pat):
            chrome(**kw)


def test_animation_colour_bins_match_matplotlib_on_the_edges():
    """色の区切りちょうどの値とその隣の float32 でも、塗る色は matplotlib と同じ番号になる。GPU と numpy も一致する."""
    from matplotlib.colors import ListedColormap, Normalize

    from labkit.figures import gpufield

    for n in (256, 10, 510):  # 256 色でないカラーマップ（tab10・twilight）も
        lut = np.zeros((n, 4), np.uint8)
        lut[:, 0], lut[:, 1], lut[:, 3] = np.arange(n) % 256, np.arange(n) // 256, 255  # 赤と緑 = 色の番号
        cmap = ListedColormap(lut / 255).with_extremes(bad=(0, 0, 1, 1))
        for vmin, vmax in ((-1.0, 1.0), (-0.8, 1.2), (-1 / 3, 2 / 3), (1000.1, 1000.9)):
            edges = (vmin + (vmax - vmin) * np.arange(n + 1) / n).astype(np.float32)
            below, above = np.nextafter(edges, np.float32(-np.inf)), np.nextafter(edges, np.float32(np.inf))
            v = np.concatenate([edges, below, above, np.float32([np.nan])])
            want = np.floor(cmap(Normalize(vmin, vmax)(np.ma.masked_invalid(v))) * 255 + 0.5).astype(np.uint8)
            args = dict(
                width=v.size,
                height=1,
                chrome_rgba=np.zeros((1, v.size, 4), np.uint8),
                background_rgb=(0, 0, 0),
                extent_px=(0, 0, v.size, 1),
                clip_px=(0, 0, v.size, 1),
                lut_rgba=lut,
                bad_rgba=(0, 0, 255, 255),
                vmin=vmin,
                vmax=vmax,
            )
            got = gpufield.NumpyCompositor(**args).render(v[None, :])[0]
            assert np.array_equal(got, want), (n, vmin, vmax)
            if gpufield.available():
                assert np.array_equal(gpufield.FieldCompositor(**args).render(v[None, :])[0], got), (n, vmin, vmax)
    with pytest.raises(ValueError, match="非正規数"):  # GPU は非正規数を 0 とみなしてよい: 境界が掛かる範囲は断る
        gpufield.FieldCompositor(**{**args, "vmin": -1e-39, "vmax": 1e-39})
    if gpufield.available():  # 場がテクスチャに入らなければ、知らせて numpy で描く（同じ画素）
        comp = gpufield.FieldCompositor(**args)
        comp._limit = 4
        with pytest.warns(RuntimeWarning, match="上限"):
            assert np.array_equal(comp.render(v[None, :])[0], got)
        assert comp.adapter == "numpy (CPU)"


def test_video_writer_does_not_hide_the_error_that_stopped_it(tmp_path):
    """with の中で止まったら（Ctrl+C など）、その例外のまま上がる。ffmpeg が失敗しただけなら、そう伝える."""
    pytest.importorskip("imageio_ffmpeg")
    from labkit.figures.video import VideoWriter

    frame = np.zeros((48, 64, 4), np.uint8)
    with pytest.raises(KeyboardInterrupt), VideoWriter(tmp_path / "a.mp4", 64, 48, 10) as vw:
        vw.write(frame)
        vw._proc.kill()  # Ctrl+C は ffmpeg も止める
        raise KeyboardInterrupt
    with pytest.raises(OSError, match="失敗しました"), VideoWriter(tmp_path / "b.mp4", 64, 48, 10) as vw:
        vw.write(frame)
        vw._proc.kill()


def test_locked_still_figure_is_named_and_leaves_no_temp_file(data, monkeypatch):
    """出力を開いているプログラムがあって置き換えられないときは、そう伝え、書きかけ（.<name>.tmp-…）を残さない."""
    import labkit._util as util

    spec = put(data / "figspecs" / "hm.toml", 'template = "heatmap"\n' + SPECS["heatmap"])
    out = render(spec, run_id="r1")[0].parent
    fm = (out / "hm.figmeta.json").read_bytes()
    real = util.os.replace

    def locked(src, dst):
        if str(dst).endswith(".png"):
            raise PermissionError(13, "locked", str(dst))
        return real(src, dst)

    monkeypatch.setattr(util.os, "replace", locked)
    with pytest.raises(OSError, match=r"hm\.png を置き換えられません"):
        render(spec, run_id="r1")
    assert not list(out.glob(".*")) and (out / "hm.figmeta.json").read_bytes() == fm
