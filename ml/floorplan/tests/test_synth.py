"""합성 도면 생성기·YOLO 데이터셋 변환 테스트.

실행 (저장소 루트에서):  python -m pytest ml/floorplan/tests -q
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pytest
from shapely.geometry import Polygon

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "synth"))
sys.path.insert(0, str(ROOT / "datasets"))

import build_yolo  # noqa: E402
import generate  # noqa: E402


@pytest.fixture(scope="module")
def dataset(tmp_path_factory):
    src = tmp_path_factory.mktemp("synth")
    out = tmp_path_factory.mktemp("yolo")
    n = generate.generate(src, layouts=30, styles=2)
    stats = build_yolo.build(src, out)
    return src, out, n, stats


def test_layout_and_style_are_reproducible():
    a, b = generate.make_layout(7), generate.make_layout(7)
    assert a == b
    assert generate.make_style(7001) == generate.make_style(7001)
    assert generate.make_layout(7) != generate.make_layout(8)


def test_objects_stay_inside_building_and_do_not_overlap():
    for seed in range(40):
        lay = generate.make_layout(seed)
        inner = Polygon(lay["outer"]).buffer(-lay["t"] + 1e-6, join_style="mitre")
        polys = [generate.obj_poly(o) for o in lay["objects"]]
        assert all(inner.contains(p) for p in polys), f"seed {seed}: 건물 밖으로 나간 물체"
        for i, p in enumerate(polys):
            for q in polys[i + 1:]:
                assert p.intersection(q).area < 1e-6, f"seed {seed}: 물체끼리 겹침"
        assert len({o["id"] for o in lay["objects"]}) == len(lay["objects"])


def test_same_layout_gets_different_styles(dataset):
    src, _, n, _ = dataset
    assert n == 60
    a = json.loads((src / "gt" / "L00003_S03000.gt.json").read_text(encoding="utf-8"))
    b = json.loads((src / "gt" / "L00003_S03001.gt.json").read_text(encoding="utf-8"))
    assert a["objects"] == b["objects"]
    assert a["meta"]["style"] != b["meta"]["style"]


def test_ground_truth_lands_inside_image(dataset):
    src, _, _, _ = dataset
    for gt_path in sorted((src / "gt").glob("*.gt.json")):
        gt = json.loads(gt_path.read_text(encoding="utf-8"))
        w, h = gt["meta"]["image_size"]
        img = build_yolo.imread(src / "images" / gt["meta"]["source_file"])
        assert img.shape[:2] == (h, w)
        for _, poly in build_yolo.object_polygons_px(gt):
            x0, y0, x1, y1 = poly.bounds
            assert x0 >= 0 and y0 >= 0 and x1 <= w and y1 <= h


def test_yolo_labels_are_valid(dataset):
    _, out, _, stats = dataset
    total = 0
    for split in ("train", "val", "test"):
        images = {p.stem for p in (out / "images" / split).glob("*.jpg")}
        labels = {p.stem for p in (out / "labels" / split).glob("*.txt")}
        assert images == labels
        for p in (out / "labels" / split).glob("*.txt"):
            for line in p.read_text(encoding="utf-8").splitlines():
                vals = line.split()
                assert len(vals) == 9 and int(vals[0]) in (0, 1, 2)
                pts = np.array(vals[1:], dtype=float)
                assert pts.min() >= 0 and pts.max() <= 1
                total += 1
    assert total == sum(stats[s][c] for s in stats for c in build_yolo.CLASSES)
    assert total > 300
    assert "names:" in (out / "data.yaml").read_text(encoding="utf-8")


def test_splits_do_not_share_layouts(dataset):
    _, out, _, _ = dataset
    plans = json.loads((out / "splits.json").read_text(encoding="utf-8"))["plans"]
    ids = {s: {name.split("_")[0] for name in names} for s, names in plans.items()}
    assert not (ids["train"] & ids["val"]) and not (ids["train"] & ids["test"]) and not (ids["val"] & ids["test"])
    assert len(ids["train"]) > len(ids["val"])


def test_tile_label_clips_object_at_border():
    rack = Polygon([(900, 100), (1300, 100), (1300, 150), (900, 150)])     # 타일 오른쪽으로 삐져나감
    rows = build_yolo.tile_labels([(0, rack)], 0, 0)
    assert len(rows) == 1
    xs = rows[0][1][:, 0]
    assert xs.min() == pytest.approx(900) and xs.max() == pytest.approx(1024)
    mostly_out = Polygon([(1000, 100), (1300, 100), (1300, 150), (1000, 150)])   # 8%만 보임
    assert build_yolo.tile_labels([(0, mostly_out)], 0, 0) == []


def test_high_resolution_plans_are_scaled_to_training_resolution(tmp_path):
    src, out = tmp_path / "s", tmp_path / "y"
    generate.generate(src, layouts=3, styles=1, px_per_m=40.0)
    stats = build_yolo.build(src, out)
    gt = json.loads(next((src / "gt").glob("*.gt.json")).read_text(encoding="utf-8"))
    assert gt["meta"]["scale"]["px_per_m"] > 33
    assert sum(v["tiles"] for v in stats.values()) >= 3


def test_v3_distractors_do_not_change_labels():
    """워터마크·캐노피·큰 정면도·배경 격자는 그림에만 더해진다. 정답(건물 외곽·물체)은 그대로다."""
    lay = generate.make_layout(3)
    seen = set()
    for seed in range(400):
        st = generate.make_style(seed)
        kinds = {k for k in ("watermark", "bg_grid") if st[k]} | ({"elevation"} if st["elevation"] else set()) \
            | ({"canopy"} if st["canopy"] else set())
        if not kinds - seen:
            continue
        seen |= kinds
        img, gt = generate.render(lay, st)
        plain, gt0 = generate.render(lay, {**st, "watermark": None, "bg_grid": None, "elevation": False, "canopy": None})
        assert gt["boundary"] == gt0["boundary"] and gt["objects"] == gt0["objects"]
        assert gt["meta"]["bbox_m"] == gt0["meta"]["bbox_m"]
        if "elevation" in kinds or "canopy" in kinds:           # 종이는 커지지만 건물은 같은 자리에 있다
            assert img.shape[0] >= plain.shape[0] and img.shape[1] >= plain.shape[1]
            assert gt["meta"]["m_to_px"] == gt0["meta"]["m_to_px"] or st["degrade"] in ("scan",)
        if len(seen) == 4:
            break
    assert seen == {"watermark", "bg_grid", "elevation", "canopy"}


@pytest.mark.parametrize("shape,corners", [("rect", {4}), ("L", {6}), ("U", {8}), ("T", {8}), ("Z", {8}),
                                           ("plus", {12}), ("notch", {6, 8})])
def test_building_shapes(shape, corners):
    """v4: 건물 모양을 네모·ㄱ자 말고도 ㄷ자·T자·계단형·십자형·모서리 파임으로 만든다."""
    for seed in range(4):
        lay = generate.make_layout(100 + seed, shape)
        outline = Polygon(lay["outer"])
        assert lay["shape"] == shape and outline.is_valid and len(lay["outer"]) in corners
        assert all(abs(a[0] - b[0]) < 1e-6 or abs(a[1] - b[1]) < 1e-6          # 모든 변이 가로 또는 세로
                   for a, b in zip(lay["outer"], lay["outer"][1:] + lay["outer"][:1]))
        inside = outline.buffer(-lay["t"] + 1e-6)
        assert all(inside.contains(generate.obj_poly(o)) for o in lay["objects"])
        assert any(o["type"] == "rack" for o in lay["objects"])
        _, gt = generate.render(lay, generate.make_style(seed))
        assert gt["meta"]["shape"] == shape and len(gt["boundary"]["polygon"]) == len(lay["outer"])


def test_shape_mix_when_not_specified():
    shapes = [generate.make_layout(s)["shape"] for s in range(300)]
    assert set(shapes) == set(generate.SHAPES)
    assert 0.45 < shapes.count("rect") / len(shapes) < 0.85          # 작은 건물은 네모라서 네모가 가장 많다


# ---------------------------------------------------------------- 실제 도면 → 학습 타일 (build_real.py)
def _real_plan(folder: Path, name: str, **extra):
    import cv2

    img = np.full((300, 400, 3), 255, np.uint8)
    cv2.rectangle(img, (50, 100), (250, 120), (0, 0, 0), 1)
    cv2.imwrite(str(folder / f"{name}.png"), img)
    meta = {"image": f"{name}.png", "px_per_m": 10.0, "has_racks": True,
            "racks": [[[50, 100], [250, 100], [250, 120], [50, 120]]], "ignore": [], "outline_polygon": None}
    meta.update(extra)
    (folder / f"{name}.json").write_text(json.dumps(meta), encoding="utf-8")


def test_real_transform_keeps_labels_on_the_drawing():
    import build_real

    img = np.zeros((300, 400, 3), np.uint8)
    img[100:120, 50:250] = 255                                   # 선반 자리만 흰색
    objs = [(0, np.array([[50, 100], [250, 100], [250, 120], [50, 120]], float))]
    for quarter in range(4):
        pic, polys = build_real.transform(img, objs, 2.0, quarter, invert=False)
        x0, y0, x1, y1 = [int(round(v)) for v in polys[0][1].bounds]
        assert pic[y0 + 3:y1 - 3, x0 + 3:x1 - 3].min() == 255    # 정답 상자 안은 전부 선반
        outside = pic.copy()
        outside[y0 - 3:y1 + 3, x0 - 3:x1 + 3] = 0                # 확대할 때 생기는 가장자리 번짐 3px 은 봐준다
        assert outside.max() == 0                                # 상자 밖에는 아무것도 없다


def test_real_build_scales_and_balances_sources(tmp_path):
    import build_real

    src, out, synth = tmp_path / "real_train", tmp_path / "yolo_mix", tmp_path / "yolo_v2"
    src.mkdir()
    synth.mkdir()
    for i in range(9):
        _real_plan(src, f"17_many_{i}")                          # 한 출처에 9장
    _real_plan(src, "01_single")                                 # 한 출처에 1장
    _real_plan(src, "02_outline_only", has_racks=False)          # 선반 정답 없음 → 쓰지 않는다
    stats = build_real.build(src, out, synth)
    assert stats["plans"] == 10
    many = len(list((out / "images" / "train").glob("real_17_*")))
    single = len(list((out / "images" / "train").glob("real_01_*")))
    assert single == 12 and many == 9 * 4                        # 출처당 변형 수 합이 36 이하
    assert not list((out / "images" / "train").glob("real_02_*"))
    row = (out / "labels" / "train" / "real_01_single_v01_0000_0000.txt").read_text().split()
    pts = np.array(row[1:], float).reshape(4, 2) * build_real.TILE
    sides = sorted(np.linalg.norm(pts - np.roll(pts, -1, axis=0), axis=1))
    assert abs(sides[0] - 40) < 1 and abs(sides[-1] - 400) < 1   # 10px/m → 20px/m 로 두 배
    yaml = (out / "data.yaml").read_text(encoding="utf-8")
    assert "yolo_v2/images/train" in yaml and "yolo_mix/images/train" in yaml and "val: yolo_v2/images/val" in yaml
