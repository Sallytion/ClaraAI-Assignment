"""
Generate a changelog comparing v1 and v2 artifacts (memo + agent spec).
Produces both JSON and Markdown changelog files.

Uses pure-Python recursive diff for structure comparison,
then MiniMax M2.5 (free) via Kilo Code to annotate reasons.

Pipeline B, Step 4: v1 artifacts + v2 artifacts -> changelog

Usage:
    python scripts/generate_changelog.py <account_id>

Example:
    python scripts/generate_changelog.py account_1
"""

import os
import sys
import json
import re
from datetime import datetime
from openai import OpenAI


# ── Config ──────────────────────────────────────────────────────────────────

MAX_VAL_LEN = 120  # truncate displayed values in change records

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def get_llm_client() -> OpenAI:
    """Initialize the Kilo/MiniMax client."""
    api_key = os.getenv("KILO_API_KEY")
    if not api_key:
        print("Error: KILO_API_KEY environment variable is not set.")
        sys.exit(1)
    return OpenAI(base_url="https://api.kilo.ai/api/gateway", api_key=api_key)


def read_json(filename: str) -> dict:
    with open(filename, "r", encoding="utf-8") as f:
        return json.load(f)


def load_file_safe(filename: str) -> dict:
    if not os.path.exists(filename):
        print(f"  [WARNING] '{filename}' not found — skipping.")
        return {}
    return read_json(filename)


# ── Pure-Python recursive diff ─────────────────────────────────────────────

def _repr(val) -> str:
    s = json.dumps(val, ensure_ascii=False) if not isinstance(val, str) else val
    return s[:MAX_VAL_LEN] + "…" if len(s) > MAX_VAL_LEN else s


def _diff(v1, v2, path: str, changes: list):
    """Recursively diff two values and append records to `changes`."""
    if isinstance(v1, dict) and isinstance(v2, dict):
        for k in sorted(set(v1) | set(v2)):
            child = f"{path}.{k}" if path else k
            if k not in v1:
                changes.append({"field": child, "type": "added",
                                "old_value": None, "new_value": _repr(v2[k])})
            elif k not in v2:
                changes.append({"field": child, "type": "removed",
                                "old_value": _repr(v1[k]), "new_value": None})
            else:
                _diff(v1[k], v2[k], child, changes)
        return

    if isinstance(v1, list) and isinstance(v2, list):
        if v1 != v2:
            changes.append({"field": path, "type": "modified",
                            "old_value": _repr(v1), "new_value": _repr(v2)})
        return

    if v1 != v2:
        changes.append({"field": path, "type": "modified",
                        "old_value": _repr(v1), "new_value": _repr(v2)})


def python_diff(v1: dict, v2: dict):
    changes: list = []
    _diff(v1, v2, "", changes)
    top_v1, top_v2 = set(v1), set(v2)
    added = sorted(top_v2 - top_v1)
    removed = sorted(top_v1 - top_v2)
    changed_top = {c["field"].split(".")[0] for c in changes}
    unchanged = sorted((top_v1 & top_v2) - changed_top)
    return changes, added, removed, unchanged


# ── LLM annotation ─────────────────────────────────────────────────────────

def _annotate_with_llm(client: OpenAI, changes: list, doc_type: str):
    """Ask the LLM to annotate each change with a reason and provide a summary."""
    if not changes:
        return changes, f"No changes detected in {doc_type}."

    change_lines = "\n".join(
        f"{i}. [{c['type'].upper()}] {c['field']}: {c['old_value']!r} → {c['new_value']!r}"
        for i, c in enumerate(changes)
    )

    prompt = f"""Below are field-level changes between two versions of a {doc_type} JSON.
v1 = before onboarding. v2 = after onboarding call.

CHANGES:
{change_lines}

Return ONLY this JSON (no markdown):
{{
  "summary": "<one paragraph — what changed overall and why>",
  "reasons": ["<reason for change 0>", "<reason for change 1>", ...]
}}

Rules:
- "reasons" must have exactly {len(changes)} entries, one per change in order.
- Each reason: under 15 words. Infer context from the field name and values.
- ONLY valid JSON, nothing else."""

    response = client.chat.completions.create(
        model="minimax/minimax-m2.5:free",
        messages=[{"role": "user", "content": prompt}],
        temperature=0.2,
        max_tokens=1500,
    )

    raw = response.choices[0].message.content.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", raw, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s*```$", "", cleaned.strip())

    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError:
        m = re.search(r"\{.*?\}", cleaned, re.DOTALL)
        parsed = json.loads(m.group()) if m else {}

    summary = parsed.get("summary", f"Changes detected in {doc_type}.")
    reasons = parsed.get("reasons", [])

    annotated = [{**c, "reason": reasons[i] if i < len(reasons) else ""}
                 for i, c in enumerate(changes)]
    return annotated, summary


# ── Compare ────────────────────────────────────────────────────────────────

def compare(client: OpenAI, v1: dict, v2: dict, doc_type: str) -> dict:
    print(f"  Running Python diff for {doc_type}...")
    changes, added, removed, unchanged = python_diff(v1, v2)
    print(f"  {len(changes)} change(s) found. Asking LLM to annotate...")
    annotated, summary = _annotate_with_llm(client, changes, doc_type)
    return {
        "document": doc_type,
        "compared_at": datetime.utcnow().isoformat() + "Z",
        "summary": summary,
        "total_changes": len(annotated),
        "changes": annotated,
        "fields_added": added,
        "fields_removed": removed,
        "fields_unchanged": unchanged,
    }


# ── Markdown writer ────────────────────────────────────────────────────────

def write_markdown(changelog: dict, md_file: str):
    """Write the changelog as a formatted Markdown file."""
    lines = []
    generated = changelog.get("generated_at", datetime.utcnow().isoformat() + "Z")
    account_id = changelog.get("account_id", "unknown")
    lines.append(f"# Changelog — {account_id}")
    lines.append("")
    lines.append(f"> Generated: {generated}")
    lines.append(f"> {changelog.get('description', '')}")
    lines.append("")

    type_icon = {"added": "➕", "modified": "✏️", "removed": "🗑️"}
    type_label = {"added": "Added", "modified": "Modified", "removed": "Removed"}

    for section_key, section_title in [
        ("memo_changelog", "📋 Account Memo (v1 → v2)"),
        ("api_spec_changelog", "⚙️ Agent Spec (v1 → v2)"),
    ]:
        cl = changelog.get(section_key, {})
        lines.append("---")
        lines.append("")
        lines.append(f"## {section_title}")
        lines.append("")

        if "error" in cl:
            lines.append(f"> ⚠️ {cl['error']}")
            lines.append("")
            continue

        lines.append(f"**Summary:** {cl.get('summary', 'N/A')}")
        lines.append("")
        lines.append(f"**Total changes:** {cl.get('total_changes', 0)}")
        lines.append("")

        for change_type in ("added", "modified", "removed"):
            group = [c for c in cl.get("changes", []) if c.get("type") == change_type]
            if not group:
                continue
            icon = type_icon[change_type]
            label = type_label[change_type]
            lines.append(f"### {icon} {label} ({len(group)})")
            lines.append("")
            lines.append("| Field | Old Value | New Value | Reason |")
            lines.append("|-------|-----------|-----------|--------|")
            for c in group:
                field = f"`{c['field']}`"
                old = str(c.get("old_value") or "—").replace("|", "\\|")
                new = str(c.get("new_value") or "—").replace("|", "\\|")
                reason = str(c.get("reason", "")).replace("|", "\\|")
                lines.append(f"| {field} | {old} | {new} | {reason} |")
            lines.append("")

        unchanged = cl.get("fields_unchanged", [])
        if unchanged:
            lines.append("### ✅ Unchanged Fields")
            lines.append("")
            lines.append(", ".join(f"`{f}`" for f in unchanged))
            lines.append("")

    os.makedirs(os.path.dirname(md_file), exist_ok=True)
    with open(md_file, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))


# ── Main ───────────────────────────────────────────────────────────────────

def create_changelog(account_id: str) -> dict:
    """
    Generate changelog for a specific account by comparing v1 and v2 outputs.

    Args:
        account_id: The account folder name (e.g., "account_1").

    Returns:
        The changelog dict.
    """
    v1_dir = os.path.join(BASE_DIR, "outputs", account_id, "v1")
    v2_dir = os.path.join(BASE_DIR, "outputs", account_id, "v2")
    changelog_dir = os.path.join(BASE_DIR, "changelog", account_id)

    memo_v1_file = os.path.join(v1_dir, "memo.json")
    memo_v2_file = os.path.join(v2_dir, "memo.json")
    spec_v1_file = os.path.join(v1_dir, "agent-spec.json")
    spec_v2_file = os.path.join(v2_dir, "agent-spec.json")
    output_json = os.path.join(changelog_dir, "changelog.json")
    output_md = os.path.join(changelog_dir, "changes.md")

    print(f"Loading v1/v2 files for {account_id}...")
    memo_v1 = load_file_safe(memo_v1_file)
    memo_v2 = load_file_safe(memo_v2_file)
    spec_v1 = load_file_safe(spec_v1_file)
    spec_v2 = load_file_safe(spec_v2_file)

    client = get_llm_client()

    changelog = {
        "account_id": account_id,
        "generated_at": datetime.utcnow().isoformat() + "Z",
        "description": f"Changelog comparing v1 (demo call) with v2 (after onboarding) for {account_id}",
        "memo_changelog": {},
        "api_spec_changelog": {},
    }

    if memo_v1 and memo_v2:
        print(f"\nComparing memo v1 vs v2 for {account_id}...")
        changelog["memo_changelog"] = compare(client, memo_v1, memo_v2, "Account Memo")
        print("  ✓ Memo changelog generated.")
    else:
        changelog["memo_changelog"] = {"error": "One or both memo files missing."}

    if spec_v1 and spec_v2:
        print(f"\nComparing agent spec v1 vs v2 for {account_id}...")
        changelog["api_spec_changelog"] = compare(client, spec_v1, spec_v2, "Agent Spec")
        print("  ✓ Agent spec changelog generated.")
    else:
        changelog["api_spec_changelog"] = {"error": "One or both agent spec files missing."}

    # Save JSON
    os.makedirs(changelog_dir, exist_ok=True)
    with open(output_json, "w", encoding="utf-8") as f:
        json.dump(changelog, f, indent=2, ensure_ascii=False)
    print(f"\n✓ Changelog JSON saved to: {output_json}")

    # Save Markdown
    write_markdown(changelog, output_md)
    print(f"✓ Changelog Markdown saved to: {output_md}")

    # Terminal summary
    print("\n" + "=" * 60)
    print(f"CHANGELOG SUMMARY — {account_id}")
    print("=" * 60)

    for label, cl in [("[MEMO]", changelog["memo_changelog"]),
                      ("[SPEC]", changelog["api_spec_changelog"])]:
        if "summary" in cl:
            print(f"\n{label} {cl['summary']}")
            print(f"  Total changes: {cl.get('total_changes', 0)}")
            for c in cl.get("changes", []):
                marker = {"added": "+", "removed": "-", "modified": "~"}.get(c["type"], "?")
                print(f"  [{marker}] {c['field']}: {c.get('reason', '')}")

    return changelog


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: python scripts/generate_changelog.py <account_id>")
        print("Example: python scripts/generate_changelog.py account_1")
        sys.exit(1)
    create_changelog(sys.argv[1])
