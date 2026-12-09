import json
import re
import shutil
from pathlib import Path

# Cho sẵn trong harness/proposals.py: schema Proposal, bộ đọc JSON nghiêm ngặt và
# hàm ghi diff cùng metadata. Nên đọc trước khi viết hai hàm bên dưới.
from harness.contracts import atomic_text
from harness.proposals import Proposal, parse_proposal, write_candidate_record

_SKILL_TARGET_RE = re.compile(r"^skills/[\w-]+\.md$")
_EVENT_KEYS = ("suite", "passed", "attempt", "failed_tags")


def build_reflection_prompt(clusters: list[dict], config_dir: Path, max_cards: int = 3) -> list[dict]:
    """Nhận các cụm dev và snapshot v0, trả messages chứa role và content.

    Message cuối có content là chuỗi JSON với 3 khóa split ("dev"), cards và
    config. Card lấy từ các cụm đầu danh sách theo đúng thứ tự nhận vào, tối
    đa min(3, max_cards) và không âm. Mỗi card có key, count (len task_ids) và
    events tóm tắt từ dev (chỉ giữ suite, passed, attempt, failed_tags).
    config ánh xạ đường dẫn tương đối (system_prompt.md, skills/*.md,
    memory.jsonl) sang nội dung của snapshot. Không gửi nội dung test hoặc
    metadata riêng của evaluator. Từ chối cụm ngoài dev
    bằng ValueError. Ví dụ 5 cụm dev với max_cards=9 cho tối đa 3 card.

    Xem docs/GUIDE.md § CP3, docs/CONTRACTS.md § Proposer.
    """
    if type(max_cards) is not int or max_cards < 0:
        raise ValueError("max_cards phải là số nguyên không âm")
    if not isinstance(clusters, list):
        raise ValueError("clusters phải là danh sách")

    for cluster in clusters:
        if not isinstance(cluster, dict) or cluster.get("split") != "dev":
            raise ValueError("Proposer chỉ nhận các cụm thuộc tập dev")
        for item in cluster.get("evidence", []):
            if not isinstance(item, dict) or item.get("split", "dev") != "dev":
                raise ValueError("Evidence trong cụm phải thuộc tập dev")

    limit = min(3, max_cards)
    cards: list[dict] = []
    for cluster in clusters[:limit]:
        events_summary: list[dict] = []
        for item in cluster.get("evidence", []):
            raw_event = item.get("event")
            if isinstance(raw_event, dict):
                summary = {k: raw_event[k] for k in _EVENT_KEYS if k in raw_event}
                if summary:
                    events_summary.append(summary)
        task_ids = cluster.get("task_ids", [])
        cards.append({
            "key": cluster.get("key", ""),
            "count": len(task_ids) if isinstance(task_ids, list) else 0,
            "events": events_summary,
        })

    config_dir = Path(config_dir)
    config: dict[str, str] = {}
    prompt_path = config_dir / "system_prompt.md"
    if prompt_path.is_file():
        config["system_prompt.md"] = prompt_path.read_text(encoding="utf-8")
    skills_dir = config_dir / "skills"
    if skills_dir.is_dir():
        for skill in sorted(skills_dir.glob("*.md"), key=lambda p: p.name):
            if skill.is_file() and not skill.is_symlink():
                config[f"skills/{skill.name}"] = skill.read_text(encoding="utf-8")
    memory_path = config_dir / "memory.jsonl"
    if memory_path.is_file():
        config["memory.jsonl"] = memory_path.read_text(encoding="utf-8")

    payload = json.dumps({"split": "dev", "cards": cards, "config": config}, ensure_ascii=False, sort_keys=True)
    return [
        {
            "role": "system",
            "content": (
                "Propose exactly one configuration change as a single JSON object with keys "
                "change_type, target_file, content, target_cluster, hypothesis, "
                "predicted_delta_pp, predicted_token_change_pct. "
                "Use only the provided dev failure cards and current v0 configuration."
            ),
        },
        {
            "role": "user",
            "content": payload,
        },
    ]


def make_candidate(proposal: Proposal, base_dir: Path, out_dir: Path) -> Path:
    """Áp Proposal lên bản sao snapshot base_dir và trả đường dẫn out_dir.

    Tạo đúng 1 thay đổi cấu hình, rồi gọi write_candidate_record(out_dir,
    proposal, before, after) với nội dung trước và sau của target_file để ghi
    diff cạnh out_dir và results/candidate.json. edit_prompt và add_skill thay
    hoặc tạo cả tệp, add_memory nối vào cuối memory.jsonl. Không sửa
    state.json: checksum memory do bước release tính lại, sửa ở đây sẽ thành
    tệp đổi thứ hai và bị guard từ chối. Giữ nguyên các tệp khác. Từ chối ghi đè thư mục
    ứng viên, skill trùng và thay đổi rỗng bằng ValueError. Lỗi đọc hoặc ghi
    có thể gây OSError. Ví dụ nối 3 dòng memory chỉ đổi 1 tệp và sinh 1 diff.

    Xem docs/GUIDE.md § CP3, docs/CONTRACTS.md § Proposer.
    """
    base_dir = Path(base_dir)
    out_dir = Path(out_dir)
    if out_dir.exists():
        raise ValueError(f"Thư mục ứng viên đã tồn tại: {out_dir}")
    if not isinstance(proposal, Proposal):
        raise ValueError("Proposal không hợp lệ")

    kind = proposal.change_type
    target = proposal.target_file
    content = proposal.content
    if not isinstance(content, str) or not content.strip():
        raise ValueError("Nội dung đề xuất rỗng")

    if kind == "edit_prompt":
        if target != "system_prompt.md":
            raise ValueError("edit_prompt chỉ được sửa system_prompt.md")
        before = (base_dir / target).read_text(encoding="utf-8")
        after = content.replace("\r\n", "\n")
        if before.replace("\r\n", "\n") == after:
            raise ValueError("Thay đổi rỗng trên system_prompt.md")
    elif kind == "add_skill":
        if not _SKILL_TARGET_RE.fullmatch(target):
            raise ValueError("Đường dẫn skill không hợp lệ")
        if (base_dir / target).exists():
            raise ValueError(f"Skill đã tồn tại: {target}")
        before = ""
        after = content.replace("\r\n", "\n")
    elif kind == "add_memory":
        if target != "memory.jsonl":
            raise ValueError("add_memory chỉ được sửa memory.jsonl")
        lines = [line.strip() for line in content.replace("\r\n", "\n").splitlines() if line.strip()]
        if not lines or len(lines) > 5:
            raise ValueError("add_memory cần từ 1 đến 5 dòng JSON")
        for line in lines:
            obj = json.loads(line)
            if not isinstance(obj, dict):
                raise ValueError("Mỗi dòng memory phải là JSON object")
        mem_path = base_dir / target
        before = mem_path.read_text(encoding="utf-8") if mem_path.is_file() else ""
        prefix = before.replace("\r\n", "\n")
        if prefix and not prefix.endswith("\n"):
            prefix += "\n"
        after = prefix + "\n".join(lines) + "\n"
        if before.replace("\r\n", "\n") == after:
            raise ValueError("Thay đổi rỗng trên memory.jsonl")
    else:
        raise ValueError(f"Loại thay đổi không hỗ trợ: {kind}")

    shutil.copytree(base_dir, out_dir)
    atomic_text(out_dir / target, after)
    write_candidate_record(out_dir, proposal, before, after)
    return out_dir
