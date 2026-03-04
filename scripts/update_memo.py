"""
Update an existing Account Memo (v1) with onboarding call data to produce v2.
Uses MiniMax M2.5 (free) via Kilo Code as the LLM.

Pipeline B, Step 2: memo.json (v1) + onboarding transcript -> memo.json (v2)

Usage:
    python scripts/update_memo.py <v1_memo_path> <onboarding_transcript_path> <v2_output_path>

Example:
    python scripts/update_memo.py outputs/account_1/v1/memo.json outputs/account_1/v2/transcript.txt outputs/account_1/v2/memo.json
"""

import os
import sys
import json
import re
from openai import OpenAI


def get_llm_client() -> OpenAI:
    """Initialize the Kilo/MiniMax client."""
    api_key = os.getenv("KILO_API_KEY")
    if not api_key:
        print("Error: KILO_API_KEY environment variable is not set.")
        sys.exit(1)
    return OpenAI(base_url="https://api.kilo.ai/api/gateway", api_key=api_key)


def read_file_text(filename: str) -> str:
    with open(filename, "r", encoding="utf-8") as f:
        return f.read()


def read_json(filename: str) -> dict:
    with open(filename, "r", encoding="utf-8") as f:
        return json.load(f)


def update_memo_from_onboarding(client: OpenAI, existing_memo: dict, onboarding_transcript: str) -> str:
    """
    Use MiniMax M2.5 via Kilo to merge onboarding transcript info into the existing memo.
    Returns a raw JSON string from the LLM.
    """

    prompt = f"""You are an AI assistant that updates an existing Account Memo JSON based on new information from a customer onboarding call transcript.

EXISTING MEMO (already accurate — preserve everything unless onboarding transcript contradicts or adds to it):
{json.dumps(existing_memo, indent=2)}

NEW ONBOARDING TRANSCRIPT (this is a real onboarding call with the customer — extract any new or corrected details):
{onboarding_transcript}

TASK:
Carefully merge the new information from the onboarding transcript into the existing memo. Rules:
1. Keep all existing fields. Only update a field if the onboarding transcript provides a clearer or contradicting value.
2. Add any NEW fields or details mentioned in the onboarding that are not in the existing memo.
3. Pay close attention to:
   - Business hours updates or corrections
   - Pricing information (service fees, hourly rates)
   - After-hours emergency routing changes
   - Call forwarding setup details
   - Notification preferences (email, SMS)
   - Special customer handling rules
4. Update "questions_or_unknowns" to remove anything that has now been answered, and add anything still unclear.
5. Update "notes" to reflect the onboarding session details.
6. Do NOT hallucinate. Only include what is grounded in the two inputs above.

Return ONLY valid JSON — no markdown, no explanation, no extra text. The output must be a single valid JSON object."""

    response = client.chat.completions.create(
        model="minimax/minimax-m2.5:free",
        messages=[{"role": "user", "content": prompt}],
        temperature=0.2,
        max_tokens=16000,
    )

    return response.choices[0].message.content


def parse_json_response(response_text: str) -> dict:
    """Parse JSON from LLM response, handling markdown fences if present."""
    cleaned = re.sub(r"^```(?:json)?\s*", "", response_text.strip(), flags=re.IGNORECASE)
    cleaned = re.sub(r"\s*```$", "", cleaned.strip())

    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        json_match = re.search(r"\{.*\}", cleaned, re.DOTALL)
        if json_match:
            return json.loads(json_match.group())
        raise ValueError(f"Could not parse JSON from LLM response:\n{response_text[:500]}")


def create_memo_v2(v1_memo_path: str, onboarding_transcript_path: str, v2_output_path: str) -> dict:
    """
    Main function: merge onboarding info into v1 memo to produce v2.

    Args:
        v1_memo_path: Path to the existing v1 memo.json.
        onboarding_transcript_path: Path to the onboarding call transcript.
        v2_output_path: Path to save the updated v2 memo.json.

    Returns:
        The updated v2 memo data dict.
    """
    print(f"  Reading v1 memo from: {v1_memo_path}")
    existing_memo = read_json(v1_memo_path)

    print(f"  Reading onboarding transcript from: {onboarding_transcript_path}")
    onboarding_transcript = read_file_text(onboarding_transcript_path)

    client = get_llm_client()

    print("  Merging onboarding info into memo via MiniMax M2.5...")
    raw_response = update_memo_from_onboarding(client, existing_memo, onboarding_transcript)

    print("  Parsing LLM response...")
    updated_memo = parse_json_response(raw_response)

    # Ensure all original required fields still exist (safety net)
    required_fields = [
        "account_id", "company_name", "business_hours", "office_address",
        "services_supported", "emergency_definition", "emergency_routing_rules",
        "non_emergency_routing_rules", "call_transfer_rules", "integration_constraints",
        "after_hours_flow_summary", "office_hours_flow_summary",
        "questions_or_unknowns", "notes",
    ]
    for field in required_fields:
        if field not in updated_memo:
            updated_memo[field] = existing_memo.get(field, None)

    # Save
    os.makedirs(os.path.dirname(v2_output_path), exist_ok=True)
    with open(v2_output_path, "w", encoding="utf-8") as f:
        json.dump(updated_memo, f, indent=2, ensure_ascii=False)

    print(f"  ✓ Updated memo v2 saved to: {v2_output_path}")
    return updated_memo


if __name__ == "__main__":
    if len(sys.argv) != 4:
        print("Usage: python scripts/update_memo.py <v1_memo_path> <onboarding_transcript_path> <v2_output_path>")
        sys.exit(1)
    create_memo_v2(sys.argv[1], sys.argv[2], sys.argv[3])
