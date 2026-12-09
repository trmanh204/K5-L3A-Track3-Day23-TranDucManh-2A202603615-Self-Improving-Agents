import json
from dataclasses import dataclass
from pathlib import Path


class SplitError(ValueError):
    pass


@dataclass
class Cluster:
    key: str
    task_ids: list[str]
    evidence: list[dict]
    hypothesis: str = ""
    split: str = "dev"


def load_dev_trace(path: str) -> list[dict]:
    """Đọc tệp UTF-8 JSONL tại path, trả danh sách object theo thứ tự tệp.

    Bỏ dòng trắng, tệp rỗng cho danh sách rỗng. Một dòng thiếu split hoặc
    có split khác dev làm hỏng cả lượt đọc và gây SplitError. Tệp thiếu gây
    OSError, JSON lỗi gây ValueError. Ví dụ 2 dòng dev và 1 dòng trắng cho 2 row.

    Xem docs/GUIDE.md § CP1, docs/CONTRACTS.md § Tác vụ và trace.
    """
    text = Path(path).read_text(encoding="utf-8")
    rows: list[dict] = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        row = json.loads(line)
        if not isinstance(row, dict):
            raise ValueError("Mỗi dòng trace phải là một JSON object")
        if row.get("split") != "dev":
            raise SplitError(f"Chỉ chấp nhận split 'dev', nhận được {row.get('split')!r}")
        rows.append(row)
    return rows


def cluster_failures(rows: list[dict], min_size: int = 3) -> list[Cluster]:
    """Nhận trace dev và kích thước cụm tối thiểu, trả các Cluster tất định.

    Cụm dùng khóa family:tag đầu tiên, chỉ gồm tác vụ trượt, tính task_id
    duy nhất. Evidence lưu tối thiểu 2 event test_result thật dưới dạng
    {task_id, split, event}. hypothesis ban đầu rỗng. Loại cụm nhỏ hoặc
    thiếu evidence. Từ chối split khác dev bằng SplitError và min_size < 1
    bằng ValueError. Ví dụ 3 tác vụ cùng họ và tag đủ evidence tạo 1 cụm
    với min_size=3, còn 2 tác vụ tạo 0 cụm.

    Xem docs/GUIDE.md § CP1, docs/CONTRACTS.md § Hàm học viên.
    """
    if type(min_size) is not int or min_size < 1:
        raise ValueError("min_size phải là số nguyên >= 1")

    grouped_tasks: dict[str, set[str]] = {}
    grouped_events: dict[str, list[dict]] = {}
    seen_events: dict[str, set[tuple[str, str]]] = {}

    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("Mỗi dòng trace phải là dict")
        if row.get("split") != "dev":
            raise SplitError(f"Chỉ chấp nhận split 'dev', nhận được {row.get('split')!r}")
        if row.get("passed") is not False:
            continue

        family = row.get("family")
        tags = row.get("failed_tags")
        task_id = row.get("task_id")
        if (not isinstance(family, str) or not family
                or not isinstance(tags, list) or not tags
                or not isinstance(tags[0], str) or not tags[0]
                or not isinstance(task_id, str) or not task_id):
            continue

        key = f"{family}:{tags[0]}"
        grouped_tasks.setdefault(key, set()).add(task_id)
        bucket = grouped_events.setdefault(key, [])
        seen = seen_events.setdefault(key, set())

        events = row.get("events")
        if isinstance(events, list):
            for event in events:
                if isinstance(event, dict) and event.get("type") == "test_result" and "suite" in event:
                    sig = (task_id, json.dumps(event, sort_keys=True, ensure_ascii=False))
                    if sig not in seen:
                        seen.add(sig)
                        bucket.append({"task_id": task_id, "split": "dev", "event": dict(event)})

    clusters: list[Cluster] = []
    for key, task_set in grouped_tasks.items():
        if len(task_set) < min_size:
            continue
        evidence = sorted(
            grouped_events.get(key, []),
            key=lambda item: (item["task_id"], str(item["event"].get("suite", "")), int(item["event"].get("attempt", 0))),
        )
        if len(evidence) < 2:
            continue
        clusters.append(Cluster(
            key=key,
            task_ids=sorted(task_set),
            evidence=evidence,
            hypothesis="",
            split="dev",
        ))

    clusters.sort(key=lambda item: (-len(item.task_ids), item.key))
    return clusters
