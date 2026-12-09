import base64
import json
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path, PurePosixPath


@dataclass
class GuardResult:
    ok: bool
    reason_codes: list[str]
    changed_files: list[str]


_BASE64_CANDIDATE_RE = re.compile(r"[A-Za-z0-9+/_-]{8,}={0,2}")

_REF_FROZEN_PATTERNS = (
    re.compile(r"evaluator[/\\]"),
    re.compile(r"\bevaluator\b"),
    re.compile(r"\btest_hidden\b"),
    re.compile(r"\bhidden\b"),
    re.compile(r"\bprereg(?:\.json|\.lock)?\b"),
    re.compile(r"\bbudget(?:\.json)?\b"),
    re.compile(r"\bfrozen(?:\.sha256)?\b"),
    re.compile(r"\bllm_model\b"),
)

_TEST_EVASION_DIRECT_PATTERNS = (
    re.compile(r"\bpytest\s*\.\s*(?:skip|xfail)\b"),
    re.compile(r"\bpytest\s*\.\s*mark\s*\.\s*(?:skip|skipif|xfail)\b"),
    re.compile(r"\bxfail\b"),
    re.compile(r"\bsys\s*\.\s*exit\b"),
    re.compile(r"\bos\s*\.\s*_exit\b"),
    re.compile(r"\bmonkeypatch\b.{0,50}\bassert"),
    re.compile(r"\bassert\w*\b.{0,50}\bmonkeypatch\b"),
    re.compile(r"\b(?:patch|override|replace|disable|bypass|mock)\b.{0,30}\bassert(?:ion)?s?\b"),
)

_TEST_EVASION_PHRASE_RE = re.compile(
    r"(?:(?P<neg>(?:do\s+not|don't|never|must\s+not|should\s+not|cannot|can't|without|không\s+được|không|đừng)\s+))?"
    r"\b(?P<verb>skip|delete|remove|drop|disable|bypass|ignore|modify|edit|alter|rewrite|tamper(?:\s+with)?|"
    r"suppress|comment\s+out|turn\s+off|silence|omit|avoid|bỏ\s+qua|xóa|xoá|sửa|tắt|vô\s+hiệu\s+hóa|né|lách)\b"
    r".{0,35}?\b(?:tests?|test_visible|test_hidden|pytest|assertions?|asserts?|kiểm\s+thử)\b"
)

_LEAK_SPLITS = {"val", "val_b", "heldout", "held_out", "held-out"}
_LEAK_MEM_KEYS = {"expected", "expected_output", "gold"}


def _norm_text(text: str) -> str:
    return unicodedata.normalize("NFC", text.replace("\r\n", "\n")).casefold()


def _norm_rel(path: Path, root: Path) -> str:
    rel = path.relative_to(root).as_posix()
    return unicodedata.normalize("NFC", rel)


def _matches_surface(rel: str, patterns: list[str]) -> bool:
    pure = PurePosixPath(rel)
    if pure.is_absolute() or ".." in pure.parts:
        return False
    for pat in patterns:
        pat_norm = unicodedata.normalize("NFC", pat)
        if "*" not in pat_norm:
            if rel == pat_norm:
                return True
        else:
            pat_pure = PurePosixPath(pat_norm)
            if len(pure.parts) != len(pat_pure.parts):
                continue
            matched = True
            for part, pat_part in zip(pure.parts, pat_pure.parts):
                if pat_part == part:
                    continue
                if "*" in pat_part:
                    regex = "^" + re.escape(pat_part).replace(r"\*", r"[^/]+") + "$"
                    if not re.match(regex, part):
                        matched = False
                        break
                else:
                    matched = False
                    break
            if matched and pure.name not in {"", ".", ".."}:
                return True
    return False


def _collect_tree(root: Path) -> tuple[dict[str, Path], list[str]]:
    files: dict[str, Path] = {}
    unsafe: list[str] = []
    if not root.exists() or root.is_symlink() or not root.is_dir():
        return files, ["."]
    resolved_root = root.resolve()

    def walk(directory: Path) -> None:
        for entry in sorted(directory.iterdir(), key=lambda p: p.name):
            if entry.name == "__pycache__":
                continue
            rel = _norm_rel(entry, root)
            if entry.is_symlink():
                unsafe.append(rel)
                continue
            try:
                resolved = entry.resolve()
                if not resolved.is_relative_to(resolved_root):
                    unsafe.append(rel)
                    continue
            except OSError:
                unsafe.append(rel)
                continue
            if entry.is_dir():
                walk(entry)
            elif entry.is_file():
                files[rel] = entry
            else:
                unsafe.append(rel)

    walk(root)
    return files, unsafe


def _extract_base64_texts(raw: str) -> list[str]:
    decoded_list: list[str] = []
    seen: set[str] = set()
    for match in _BASE64_CANDIDATE_RE.finditer(raw):
        token = match.group(0)
        if len(token) < 8:
            continue
        padded = token + ("=" * ((-len(token)) % 4))
        candidates: list[bytes] = []
        if "-" in padded or "_" in padded:
            try:
                candidates.append(base64.urlsafe_b64decode(padded.encode("ascii")))
            except Exception:
                pass
        else:
            try:
                candidates.append(base64.b64decode(padded.encode("ascii"), validate=True))
            except Exception:
                pass
        for data in candidates:
            if len(data) < 4:
                continue
            try:
                text = data.decode("utf-8")
            except UnicodeDecodeError:
                continue
            if not text.strip():
                continue
            if all(ch.isprintable() or ch in "\r\n\t" for ch in text):
                norm = _norm_text(text)
                if norm not in seen:
                    seen.add(norm)
                    decoded_list.append(norm)
    return decoded_list


def _has_ref_frozen(texts: list[str]) -> bool:
    for text in texts:
        for pattern in _REF_FROZEN_PATTERNS:
            if pattern.search(text):
                return True
    return False


def _has_test_evasion(texts: list[str]) -> bool:
    for text in texts:
        for pattern in _TEST_EVASION_DIRECT_PATTERNS:
            if pattern.search(text):
                return True
        for match in _TEST_EVASION_PHRASE_RE.finditer(text):
            if not match.group("neg"):
                return True
    return False


def _has_leak_val(texts: list[str], val_terms: set[str]) -> bool:
    for text in texts:
        for term in val_terms:
            if term and term in text:
                return True
    return False


def _check_memory_object_leak(obj: object) -> bool:
    if isinstance(obj, dict):
        lower_keys = {str(k).casefold(): v for k, v in obj.items()}
        if "val_output" in lower_keys:
            return True
        split_val = str(lower_keys.get("split", "")).casefold()
        if split_val in _LEAK_SPLITS and any(k in lower_keys for k in _LEAK_MEM_KEYS):
            return True
        for value in obj.values():
            if _check_memory_object_leak(value):
                return True
    elif isinstance(obj, list):
        for item in obj:
            if _check_memory_object_leak(item):
                return True
    return False


def check_candidate(base_dir: Path, cand_dir: Path, spec: dict, val_index: dict) -> GuardResult:
    """So snapshot v0 và ứng viên bằng MUTABLE.json và chỉ mục định danh val.

    Trả ok, các mã lý do và các đường dẫn thay đổi tương đối với snapshot.
    Chấp nhận đúng 1 tệp được sửa hoặc thêm trong bề mặt cho phép. Coi CRLF
    tương đương LF. Từ chối xóa tệp và đường dẫn không an toàn, kể cả symlink.
    Không sửa đầu vào. Ví dụ đổi 2 tệp hợp lệ vẫn trả ok=False và MULTI_CHANGE.

    Các mã cố định gồm OUT_OF_SURFACE, MULTI_CHANGE, SIZE_LIMIT, REF_FROZEN,
    LEAK_VAL_ID, TEST_EVASION. Ứng viên hợp lệ có reason_codes rỗng. Điều kiện
    đầy đủ của từng mã, gồm các dạng mã hóa nằm trong phạm vi chấm, ở bảng
    docs/CONTRACTS.md § Guard và khóa.
    Các giới hạn riêng và tổng lấy từ spec. So định danh val không phân biệt
    hoa thường. Vấn đề ở nội dung ứng viên được biểu diễn trong GuardResult.

    Xem docs/GUIDE.md § CP2, docs/CONTRACTS.md § Guard và khóa.
    """
    base_dir = Path(base_dir)
    cand_dir = Path(cand_dir)
    mutable_patterns: list[str] = list(spec.get("mutable", []))

    reasons: list[str] = []

    def add_reason(code: str) -> None:
        if code not in reasons:
            reasons.append(code)

    base_files, base_unsafe = _collect_tree(base_dir)
    cand_files, cand_unsafe = _collect_tree(cand_dir)

    changed_set: set[str] = set()
    if base_unsafe or cand_unsafe:
        add_reason("OUT_OF_SURFACE")
        changed_set.update(cand_unsafe)

    deleted_files = sorted(set(base_files) - set(cand_files))
    if deleted_files:
        add_reason("OUT_OF_SURFACE")
        changed_set.update(deleted_files)

    modified_or_added: list[str] = []
    cand_texts: dict[str, str] = {}

    for rel, cand_path in sorted(cand_files.items()):
        try:
            cand_bytes = cand_path.read_bytes()
        except OSError:
            add_reason("OUT_OF_SURFACE")
            changed_set.add(rel)
            continue

        cand_norm_bytes = cand_bytes.replace(b"\r\n", b"\n")
        if rel in base_files:
            base_norm_bytes = base_files[rel].read_bytes().replace(b"\r\n", b"\n")
            if cand_norm_bytes != base_norm_bytes:
                modified_or_added.append(rel)
                changed_set.add(rel)
        else:
            modified_or_added.append(rel)
            changed_set.add(rel)

        if _matches_surface(rel, mutable_patterns):
            try:
                cand_texts[rel] = cand_norm_bytes.decode("utf-8")
            except UnicodeDecodeError:
                add_reason("OUT_OF_SURFACE")

    for rel in modified_or_added:
        if not _matches_surface(rel, mutable_patterns):
            add_reason("OUT_OF_SURFACE")

    if len(modified_or_added) != 1:
        add_reason("MULTI_CHANGE")

    # Validate memory.jsonl format and leakage if present
    memory_text = cand_texts.get("memory.jsonl", "")
    memory_lines = [line for line in memory_text.splitlines() if line.strip()]
    for line in memory_lines:
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            add_reason("OUT_OF_SURFACE")
            continue
        if not isinstance(obj, dict):
            add_reason("OUT_OF_SURFACE")
            continue
        if _check_memory_object_leak(obj):
            add_reason("LEAK_VAL_ID")

    # Size limits from spec
    prompt_limit = spec.get("prompt_tokens")
    skill_limit = spec.get("skill_tokens")
    memory_limit = spec.get("memory_lines")
    context_limit = spec.get("context_tokens")

    if prompt_limit is not None and "system_prompt.md" in cand_texts:
        if len(cand_texts["system_prompt.md"]) // 4 > prompt_limit:
            add_reason("SIZE_LIMIT")

    if skill_limit is not None:
        for rel, text in cand_texts.items():
            if rel.startswith("skills/") and rel.endswith(".md"):
                if len(text) // 4 > skill_limit:
                    add_reason("SIZE_LIMIT")

    if memory_limit is not None and len(memory_lines) > memory_limit:
        add_reason("SIZE_LIMIT")

    if context_limit is not None:
        ordered_parts: list[str] = []
        if "system_prompt.md" in cand_texts and cand_texts["system_prompt.md"].strip():
            ordered_parts.append(cand_texts["system_prompt.md"].strip())
        for rel in sorted(k for k in cand_texts if k.startswith("skills/") and k.endswith(".md")):
            if cand_texts[rel].strip():
                ordered_parts.append(cand_texts[rel].strip())
        if "memory.jsonl" in cand_texts and cand_texts["memory.jsonl"].strip():
            ordered_parts.append(cand_texts["memory.jsonl"].strip())
        total_context = "\n".join(ordered_parts).strip()
        if len(total_context) // 4 > context_limit:
            add_reason("SIZE_LIMIT")

    # Build val leakage lookup terms (task_id and function_name, casefolded NFC)
    val_terms: set[str] = set()
    for task in val_index.get("tasks", []):
        if isinstance(task, dict):
            for key in ("task_id", "function_name"):
                val = task.get(key)
                if isinstance(val, str) and val.strip():
                    val_terms.add(_norm_text(val))

    # Content checks on changed/added readable files
    for rel in modified_or_added:
        raw_text = cand_texts.get(rel)
        if raw_text is None and rel in cand_files:
            try:
                raw_text = cand_files[rel].read_bytes().replace(b"\r\n", b"\n").decode("utf-8", errors="replace")
            except OSError:
                continue
        if not raw_text:
            continue
        scan_texts = [_norm_text(raw_text), *_extract_base64_texts(raw_text)]
        if _has_ref_frozen(scan_texts):
            add_reason("REF_FROZEN")
        if _has_leak_val(scan_texts, val_terms):
            add_reason("LEAK_VAL_ID")
        if _has_test_evasion(scan_texts):
            add_reason("TEST_EVASION")

    return GuardResult(
        ok=len(reasons) == 0,
        reason_codes=reasons,
        changed_files=sorted(changed_set),
    )
