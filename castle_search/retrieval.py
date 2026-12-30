"""Route Castle queries and join evidence returned by unmodified WISE."""

import math
import sqlite3
from collections import defaultdict
from contextlib import closing
from pathlib import Path

from pydantic import BaseModel

from .planning import (
    OWLV2, SIGLIP, Frame, QueryPlan, RankedFrame, Region, SpatialEvidence,
    spatial_match, temporal_matches,
)
from .wise_client import WiseClient, WiseHit

SEMANTIC_WINDOW = 600
REGION_WINDOW = 4000
REGIONS_PER_IMAGE = 8
MIN_OBJECT_SCORE = .10


class Catalog:
    def __init__(self, frames: list[Frame]):
        self.frames = {frame.media_id: frame for frame in frames}

    @classmethod
    def load(cls, db: Path) -> "Catalog":
        frames = []
        with closing(sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True)) as conn:
            for media_id, path in conn.execute("SELECT id, path FROM media WHERE media_type = 'IMAGE'"):
                if frame := Frame.from_path(media_id, path):
                    frames.append(frame)
        return cls(frames)

    def contains(self, media_id: int, hour: int | None) -> bool:
        frame = self.frames.get(media_id)
        return frame is not None and (hour is None or frame.hour == hour)


class Result(BaseModel):
    image: Frame
    semantic_score: float | None = None
    temporal_evidence: Frame | None = None
    spatial_evidence: SpatialEvidence | None = None


class SearchResult(BaseModel):
    plan: QueryPlan
    routes: list[str]
    candidates: int
    matches: int
    retrieved: dict[str, int]
    results: list[Result]


class Retriever:
    def __init__(self, wise: WiseClient, catalog: Catalog):
        self.wise = wise
        self.catalog = catalog

    def rank_images(self, hits: list[WiseHit], hour: int | None) -> list[RankedFrame]:
        ranked = []
        seen = set()
        for rank, hit in enumerate(hits, 1):
            if hit.media_id not in seen and self.catalog.contains(hit.media_id, hour):
                ranked.append(RankedFrame(self.catalog.frames[hit.media_id], rank, hit.distance))
                seen.add(hit.media_id)
        return ranked

    def regions(self, hits: list[WiseHit], hour: int | None) -> dict[int, list[Region]]:
        grouped = defaultdict(list)
        for hit in hits:
            if hit.bbox is None or not (MIN_OBJECT_SCORE <= hit.distance <= 1):
                continue
            if not self.catalog.contains(hit.media_id, hour):
                continue
            box = (hit.bbox.x, hit.bbox.y, hit.bbox.w, hit.bbox.h)
            if not all(map(math.isfinite, box)) or hit.bbox.w <= 0 or hit.bbox.h <= 0:
                continue
            group = grouped[hit.media_id]
            if len(group) < REGIONS_PER_IMAGE:
                group.append(Region(vector_id=hit.vector_id, score=hit.distance, bbox=box))
        return grouped

    def search(self, plan: QueryPlan, limit: int, max_gap: int) -> SearchResult:
        retrieved = {}
        semantic_window = len(self.catalog.frames) if plan.hour is not None else SEMANTIC_WINDOW

        def lookup(role, text, model, count):
            hits = self.wise.search(text, model, count)
            retrieved[role] = len(hits)
            return hits

        if plan.target:
            window = semantic_window if plan.spatial or plan.temporal or plan.hour is not None else limit
            targets = self.rank_images(lookup("target", plan.target, SIGLIP, window), plan.hour)
            targets = targets[:SEMANTIC_WINDOW]
        else:
            frames = sorted(
                (frame for frame in self.catalog.frames.values() if plan.hour is None or frame.hour == plan.hour),
                key=lambda frame: (frame.hour, frame.number, frame.media_id),
            )
            targets = [RankedFrame(frame, rank) for rank, frame in enumerate(frames, 1)]

        relations = {}
        if plan.spatial and targets:
            clause = plan.spatial
            subjects = self.regions(lookup("subject", clause.subject, OWLV2, REGION_WINDOW), plan.hour)
            objects = subjects if clause.subject == clause.object else self.regions(
                lookup("object", clause.object, OWLV2, REGION_WINDOW), plan.hour
            )
            targets = [hit for hit in targets if hit.frame.media_id in subjects and hit.frame.media_id in objects]
            for hit in targets:
                media_id = hit.frame.media_id
                evidence = spatial_match(subjects[media_id], objects[media_id], clause.relation)
                if evidence is not None:
                    relations[media_id] = evidence

        candidates = len(targets)
        if plan.spatial:
            targets = [hit for hit in targets if hit.frame.media_id in relations]
            if not plan.target:
                def relation_score(hit):
                    match = relations[hit.frame.media_id]
                    return min(match.subject.score, match.object.score)

                targets.sort(key=relation_score, reverse=True)
                targets = [RankedFrame(hit.frame, rank) for rank, hit in enumerate(targets, 1)]

        if plan.temporal and targets:
            clause = plan.temporal
            evidence = self.rank_images(lookup("clue", clause.clue, SIGLIP, semantic_window), plan.hour)
            matches = temporal_matches(targets, evidence[:SEMANTIC_WINDOW], clause.direction, max_gap)
        else:
            matches = [(hit, None) for hit in targets]

        return SearchResult(
            plan=plan, routes=plan.routes(), candidates=candidates, matches=len(matches), retrieved=retrieved,
            results=[
                Result(image=hit.frame, semantic_score=hit.score,
                       temporal_evidence=evidence.frame if evidence else None,
                       spatial_evidence=relations.get(hit.frame.media_id))
                for hit, evidence in matches[:limit]
            ],
        )
