"""Structured queries and evidence checks for the Castle5000 image collection."""

import re
from collections import defaultdict
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

SIGLIP = "mlfoundations/open_clip/ViT-B-16-SigLIP2-512/webli"
OWLV2 = "transformers/owlv2/google/owlv2-base-patch16-ensemble"
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
Hour = Annotated[int, Field(ge=8, le=20)]
Relation = Literal["left_of", "right_of", "above", "below", "overlaps"]

FRAME_NAME = re.compile(r"(0[89]|1\d|20)_(\d+)\.jpe?g", re.IGNORECASE)
HOUR_SUFFIX = re.compile(r"\s+(?:lúc|vào lúc|at)\s+([0-9]{1,2})\s*(?:h|giờ)\s*$", re.IGNORECASE)
TIME_WORDS = {"sau khi": "after", "trước khi": "before", "after": "after", "before": "before"}
SPACE_WORDS = {
    "nằm bên trái": "left_of", "nằm bên phải": "right_of", "nằm phía trên": "above",
    "nằm phía dưới": "below", "bên trái": "left_of", "bên phải": "right_of", "phía trên": "above",
    "phía dưới": "below", "chồng lên": "overlaps", "left of": "left_of",
    "right of": "right_of", "above": "above", "below": "below", "overlaps": "overlaps",
}
OBJECT_LABELS = {
    "ấm trà": "teapot", "ấm đun nước": "kettle", "người": "person",
    "tủ lạnh": "refrigerator", "bàn": "table", "ghế": "chair",
    "ghế sofa": "sofa", "đèn": "lamp", "lò vi sóng": "microwave",
    "cốc": "cup", "chai": "bottle", "đĩa": "plate", "bát": "bowl",
    "dứa": "pineapple", "bồn rửa": "sink", "thùng rác": "garbage bin",
}


class Temporal(BaseModel):
    direction: Literal["before", "after"]
    clue: Text


class Spatial(BaseModel):
    subject: Text
    relation: Relation
    object: Text


class SearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: Text | None = None
    hour: Hour | None = None
    temporal: Temporal | None = None
    spatial: Spatial | None = None
    max_gap: int = Field(default=40, ge=1, le=3600)
    limit: int = Field(default=24, ge=1, le=60)
    parse_text: bool = True


class QueryPlan(BaseModel):
    target: Text | None = None
    hour: Hour | None = None
    temporal: Temporal | None = None
    spatial: Spatial | None = None

    def routes(self) -> list[str]:
        routes = []
        if self.target or self.temporal:
            routes.append("semantic")
        if self.hour is not None:
            routes.append("hour")
        if self.temporal:
            routes.append("temporal")
        if self.spatial:
            routes.append("spatial")
        return routes


def split_clause(text: str, words: dict[str, str]):
    tokens = "|".join(re.escape(word) for word in words)
    match = re.fullmatch(rf"(.+?)\s+({tokens})\s+(.+)", text, re.IGNORECASE)
    if match:
        first, term, last = match.groups()
        return first.strip(), words[term.lower()], last.strip()
    return None


def object_label(text: str) -> str:
    label = " ".join(text.lower().split())
    label = re.sub(r"^(?:(?:một|cái|chiếc|a|an|the)\s+)+", "", label)
    if not label:
        raise ValueError("Hãy nhập tên vật thể.")
    if label in OBJECT_LABELS:
        return OBJECT_LABELS[label]
    if not label.isascii():
        raise ValueError(f"Hãy nhập tên tiếng Anh cho vật thể “{text}”, hoặc chọn nhãn đã hỗ trợ.")
    return label


def normalize_spatial(spatial: Spatial) -> Spatial:
    return Spatial(
        subject=object_label(spatial.subject),
        relation=spatial.relation,
        object=object_label(spatial.object),
    )


def plan_query(request: SearchRequest) -> QueryPlan:
    target, hour = request.text, request.hour
    temporal, spatial = request.temporal, request.spatial
    if spatial:
        spatial = normalize_spatial(spatial)
    if target and request.parse_text:
        target = target.rstrip(" .?!")
        target = re.sub(r"^(?:tìm ảnh|find (?:an? )?(?:image|photo) of)\s+", "", target, flags=re.IGNORECASE)
        hour_match = HOUR_SUFFIX.search(target)
        if hour_match:
            parsed_hour = int(hour_match[1])
            if not 8 <= parsed_hour <= 20:
                raise ValueError("Castle5000 có các nhóm giờ từ 08 đến 20.")
            if hour is not None and parsed_hour != hour:
                raise ValueError("Nhóm giờ trong câu và biểu mẫu khác nhau.")
            hour = parsed_hour
            target = target[:hour_match.start()].strip()
        if clause := split_clause(target, TIME_WORDS):
            target, direction, clue = clause
            if split_clause(clue, TIME_WORDS):
                raise ValueError("Mỗi truy vấn hỗ trợ một manh mối trước hoặc sau. Hãy tách câu thành hai vế.")
            parsed = Temporal(direction=direction, clue=clue)
            if temporal is not None and temporal != parsed:
                raise ValueError("Manh mối thời gian trong câu và biểu mẫu khác nhau.")
            temporal = parsed
        if clause := split_clause(target, SPACE_WORDS):
            subject, relation, object_name = clause
            parsed = normalize_spatial(Spatial(subject=subject, relation=relation, object=object_name))
            if spatial is not None and spatial != parsed:
                raise ValueError("Quan hệ không gian trong câu và biểu mẫu khác nhau.")
            spatial = parsed
            target = None
    if not (target or hour is not None or spatial is not None):
        raise ValueError("Nhập mô tả ảnh, nhóm giờ hoặc quan hệ không gian.")
    if temporal and not (target or spatial):
        raise ValueError("Truy vấn thời gian cần mô tả hoặc quan hệ cho ảnh đích.")
    return QueryPlan(target=target or None, hour=hour, temporal=temporal, spatial=spatial)


class Frame(BaseModel):
    media_id: int
    filename: str
    hour: Hour
    number: int

    @classmethod
    def from_path(cls, media_id: int, path: str):
        filename = PurePosixPath(path.replace("\\", "/")).name
        match = FRAME_NAME.fullmatch(filename)
        if match:
            return cls(media_id=media_id, filename=filename, hour=int(match[1]), number=int(match[2]))
        return None


@dataclass(frozen=True)
class RankedFrame:
    frame: Frame
    rank: int
    score: float | None = None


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
    return sorted(matches, key=lambda pair: (-(1 / (60 + pair[0].rank) + 1 / (60 + pair[1].rank)), pair[0].rank))


class Region(BaseModel):
    vector_id: int
    score: float
    bbox: tuple[float, float, float, float]


class SpatialEvidence(BaseModel):
    subject: Region
    object: Region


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
            dx, dy = (bx + bw / 2) - (ax + aw / 2), (by + bh / 2) - (ay + ah / 2)
            satisfied = {
                "left_of": dx > 0.02, "right_of": dx < -0.02,
                "above": dy > 0.02, "below": dy < -0.02,
                "overlaps": overlap >= 0.10,
            }
            if satisfied[relation]:
                matches.append(SpatialEvidence(subject=subject, object=object_region))
    return max(matches, key=lambda pair: min(pair.subject.score, pair.object.score), default=None)
