"""Kiểm tra thứ tự khung và vị trí tương đối của hai vùng ảnh."""

from collections import defaultdict

from .planning import RankedFrame, Region, Relation, SpatialEvidence


def pair_score(target, clue):
    # Cùng dùng thứ hạng vì điểm toàn ảnh và điểm vùng có thang đo khác nhau.
    return 1 / (60 + target.rank) + 1 / (60 + clue.rank)


def temporal_matches(targets: list[RankedFrame], evidence: list[RankedFrame], direction: str, max_gap: int):
    grouped = defaultdict(list)
    for hit in evidence:
        grouped[hit.frame.hour].append(hit)
    sign = 1 if direction == "after" else -1
    matches = []
    for target in targets:
        eligible = [
            hit for hit in grouped[target.frame.hour]
            if 0 < sign * (target.frame.number - hit.frame.number) <= max_gap
        ]
        if eligible:
            best = min(eligible, key=lambda hit: (hit.rank, abs(target.frame.number - hit.frame.number)))
            matches.append((target, best))
    return sorted(matches, key=lambda pair: (-pair_score(*pair), pair[0].rank))


def intersection_over_union(a, b):
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    width = max(0.0, min(ax + aw, bx + bw) - max(ax, bx))
    height = max(0.0, min(ay + ah, by + bh) - max(ay, by))
    intersection = width * height
    union = aw * ah + bw * bh - intersection
    return intersection / union if union > 0 else 0.0


def spatial_match(subjects: list[Region], objects: list[Region], relation: Relation):
    matches = []
    for subject in subjects:
        ax, ay, aw, ah = subject.bbox
        for object_region in objects:
            bx, by, bw, bh = object_region.bbox
            overlap = intersection_over_union(subject.bbox, object_region.bbox)
            if subject.vector_id == object_region.vector_id or overlap >= 0.85:
                continue
            dx = (bx + bw / 2) - (ax + aw / 2)
            dy = (by + bh / 2) - (ay + ah / 2)
            satisfied = {
                "left_of": dx > 0.02, "right_of": dx < -0.02,
                "above": dy > 0.02, "below": dy < -0.02,
                "overlaps": overlap >= 0.10,
            }
            if satisfied[relation]:
                matches.append(SpatialEvidence(subject=subject, object=object_region))
    return max(matches, key=lambda pair: min(pair.subject.score, pair.object.score), default=None)
