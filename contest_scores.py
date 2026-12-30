"""Tính điểm từng nhóm từ các dòng task, group, team, score của DRES."""

import argparse
import csv
from collections import defaultdict
from pathlib import Path
from statistics import mean


def summarize(rows):
    by_team = defaultdict(dict)
    tasks = {}
    for row in rows:
        team, task, group = (row[key].strip() for key in ("team", "task", "group"))
        if not team or not task or group not in ("KIS", "QA"):
            raise ValueError("Dòng điểm thiếu tên nhóm, mã câu hoặc loại câu.")
        if task in by_team[team] or tasks.setdefault(task, group) != group:
            raise ValueError(f"Dữ liệu trùng hoặc sai loại câu ở {team}, {task}.")
        by_team[team][task] = float(row["score"])
    if set(tasks.values()) != {"KIS", "QA"}:
        raise ValueError("Bảng thi cần có cả hai loại câu KIS và QA.")

    ranking = []
    for team, scores in by_team.items():
        if scores.keys() != tasks.keys():
            raise ValueError(f"{team} thiếu điểm cho một số câu.")
        record = {"team": team, "overall": mean(scores.values())}
        for group in ("KIS", "QA"):
            values = [score for task, score in scores.items() if tasks[task] == group]
            record[group] = mean(values)
            record[group + "_positive"] = sum(score > 0 for score in values)
            record[group + "_count"] = len(values)
        ranking.append(record)
    return sorted(ranking, key=lambda row: -row["overall"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path)
    args = parser.parse_args()
    with args.csv.open(encoding="utf-8-sig", newline="") as source:
        ranking = summarize(csv.DictReader(source))
    print("Hạng  Nhóm                 KIS        QA       TB     KIS>0   QA>0")
    for i, row in enumerate(ranking, 1):
        if i == 1 or row["overall"] != ranking[i - 2]["overall"]:
            rank = i
        print(f"{rank:>4}  {row['team']:<17} {row['KIS']:8.2f}  {row['QA']:8.2f} {row['overall']:8.2f}"
              f"   {row['KIS_positive']:>2}/{row['KIS_count']}   {row['QA_positive']}/{row['QA_count']}")


if __name__ == "__main__":
    main()
