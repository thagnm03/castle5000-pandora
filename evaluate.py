"""Compare WISE and companion retrieval on the same annotated Castle queries."""

import argparse
import json
from math import log2
from pathlib import Path
from statistics import mean

import httpx
from pydantic import BaseModel, Field, TypeAdapter

from castle_search.matching import intersection_over_union
from castle_search.planning import SIGLIP, SearchRequest
from castle_search.retrieval import Catalog, SearchResult
from castle_search.wise_client import WiseClient

Box = tuple[float, float, float, float]


class Pair(BaseModel):
    subject: Box
    object: Box


class Case(BaseModel):
    id: str
    baseline_text: str
    advanced: SearchRequest
    targets: set[str] = Field(min_length=1)
    temporal_evidence: dict[str, set[str]] = Field(default_factory=dict)
    spatial_evidence: dict[str, list[Pair]] = Field(default_factory=dict)


def image_metrics(ranking: list[str], targets: set[str], cutoff: int) -> dict[str, float]:
    found = set()
    ranks = []
    for rank, name in enumerate(ranking[:cutoff], 1):
        if name in targets and name not in found:
            found.add(name)
            ranks.append(rank)
    ideal = min(len(targets), cutoff)
    dcg = sum(1 / log2(rank + 1) for rank in ranks)
    ideal_dcg = sum(1 / log2(rank + 1) for rank in range(1, ideal + 1))
    return {
        "hit": float(bool(ranks)),
        "precision": len(found) / cutoff,
        "recall": len(found) / len(targets),
        "average_precision": sum(i / rank for i, rank in enumerate(ranks, 1)) / ideal,
        "reciprocal_rank": 1 / ranks[0] if ranks else 0.0,
        "ndcg": dcg / ideal_dcg,
    }


def evidence_hits(case: Case, response: SearchResult) -> dict[str, float]:
    hits = {}
    if case.temporal_evidence:
        hits["temporal"] = float(any(
            row.image.filename in case.targets
            and row.temporal_evidence is not None
            and row.temporal_evidence.filename in case.temporal_evidence.get(row.image.filename, set())
            for row in response.results
        ))
    if case.spatial_evidence:
        hits["spatial"] = float(any(
            row.image.filename in case.targets and row.spatial_evidence is not None
            and intersection_over_union(row.spatial_evidence.subject.bbox, expected.subject) >= .5
            and intersection_over_union(row.spatial_evidence.object.bbox, expected.object) >= .5
            for row in response.results
            for expected in case.spatial_evidence.get(row.image.filename, [])
        ))
    return hits


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cases", type=Path)
    parser.add_argument("--wise-url", default="http://127.0.0.1:9670/castle5000/")
    parser.add_argument("--advanced-url", default="http://127.0.0.1:9672/")
    parser.add_argument("--db", type=Path, default=Path("runtime/projects/castle5000/metadata/internal.db"))
    parser.add_argument("--k", type=int, default=24, choices=range(1, 61), metavar="1–60")
    parser.add_argument("--output", type=Path, help="Ghi kết quả ra tệp JSON UTF-8.")
    args = parser.parse_args()

    cases = TypeAdapter(list[Case]).validate_json(args.cases.read_bytes())
    if not cases or len({case.id for case in cases}) != len(cases):
        parser.error("The case list must be nonempty with unique IDs.")
    catalog = Catalog.load(args.db)
    available = {frame.filename for frame in catalog.frames.values()}
    for case in cases:
        if missing := case.targets - available:
            parser.error(f"Case {case.id} contains target images absent from WISE: {sorted(missing)}")

    wise = WiseClient(args.wise_url)
    samples = []
    try:
        with httpx.Client(base_url=args.advanced_url, timeout=180, trust_env=False) as advanced:
            for case in cases:
                raw_hits = wise.search(case.baseline_text, SIGLIP, args.k)
                baseline = [catalog.frames[hit.media_id].filename for hit in raw_hits if hit.media_id in catalog.frames]
                request = case.advanced.model_copy(update={"limit": args.k})
                response = advanced.post("api/search", json=request.model_dump(exclude_none=True))
                response.raise_for_status()
                ranked = SearchResult.model_validate_json(response.content)
                samples.append({
                    "id": case.id, "wise": image_metrics(baseline, case.targets, args.k),
                    "advanced": image_metrics([hit.image.filename for hit in ranked.results], case.targets, args.k),
                    "evidence": evidence_hits(case, ranked),
                })
    finally:
        wise.close()

    overall = {}
    for system in ("wise", "advanced"):
        overall[system] = {key: mean(sample[system][key] for sample in samples) for key in samples[0][system]}
    overall["advanced_evidence"] = {}
    for modality in ("temporal", "spatial"):
        scores = [sample["evidence"][modality] for sample in samples if modality in sample["evidence"]]
        if scores:
            overall["advanced_evidence"][modality] = {"cases": len(scores), "hit": mean(scores)}
    report = {"k": args.k, "cases": len(samples), "metrics": overall, "samples": samples}
    result = json.dumps(report, indent=2)
    if args.output:
        args.output.write_text(result + "\n", encoding="utf-8")
    else:
        print(result)


if __name__ == "__main__":
    main()
