"""
Extract a structured Account Memo JSON from a demo call transcript.
Uses MiniMax M2.5 (free) via Kilo Code as the LLM.

Pipeline A, Step 2: transcript.txt -> memo.json

Usage:
    python scripts/extract_memo.py <transcript_path> <output_path>

Example:
    python scripts/extract_memo.py outputs/account_1/v1/transcript.txt outputs/account_1/v1/memo.json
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


def read_transcript(filename: str) -> str:
    """Read a transcript text file."""
    with open(filename, "r", encoding="utf-8") as f:
        return f.read()


def extract_account_memo(client: OpenAI, transcript: str) -> str:
    """Use MiniMax M2.5 to extract structured account info from transcript."""

    extraction_prompt = f"""Analyze this business call transcript and extract information to create a comprehensive Account Memo JSON.

TRANSCRIPT:
{transcript}

Extract and structure the following information. For missing information, note it under "questions_or_unknowns":

1. account_id: Create a slug-like ID from company name (e.g., "benz_electric")
2. company_name: Full legal company name
3. business_hours: A JSON object with keys: "days" (string), "start_time" (string), "end_time" (string), "timezone" (string) — do NOT return this as a plain string
4. office_address: Physical office location if mentioned
5. services_supported: List all services the company offers
6. emergency_definition: What constitutes an emergency for this company (list of triggers)
7. emergency_routing_rules: Who to contact in emergencies, in order, with fallbacks
8. non_emergency_routing_rules: How non-emergency calls are handled
9. call_transfer_rules: Include timeouts, retries, handling failures
10. integration_constraints: System limitations or constraints (e.g., "never create sprinkler jobs in ServiceTrade")
11. after_hours_flow_summary: What happens with calls after business hours
12. office_hours_flow_summary: What happens with calls during business hours
13. questions_or_unknowns: Any critical missing information (list)
14. notes: Short summary of key details
15. team_structure: Company team size and roles
16. crm_system: What CRM/software they use

Return ONLY valid JSON, no other text. No markdown fences."""

    response = client.chat.completions.create(
        model="minimax/minimax-m2.5:free",
        messages=[{"role": "user", "content": extraction_prompt}],
        temperature=0.3,
        max_tokens=4000,
    )

    return response.choices[0].message.content


def parse_json_response(response_text: str) -> dict:
    """Parse JSON from the response, handling potential formatting issues."""
    # Strip markdown code fences if present
    cleaned = re.sub(r"^```(?:json)?\s*", "", response_text.strip(), flags=re.IGNORECASE)
    cleaned = re.sub(r"\s*```$", "", cleaned.strip())

    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        json_match = re.search(r"\{.*\}", cleaned, re.DOTALL)
        if json_match:
            return json.loads(json_match.group())
        raise ValueError(f"Could not extract valid JSON from response:\n{response_text[:500]}")


def create_memo(transcript_path: str, output_path: str) -> dict:
    """
    Main function: read transcript, extract memo, save to JSON.

    Args:
        transcript_path: Path to the demo call transcript file.
        output_path: Path to save the memo JSON.

    Returns:
        The memo data dict.
    """
    print(f"  Reading transcript from: {transcript_path}")
    transcript = read_transcript(transcript_path)

    client = get_llm_client()

    print("  Extracting account information via MiniMax M2.5...")
    memo_json_text = extract_account_memo(client, transcript)

    print("  Parsing response...")
    memo_data = parse_json_response(memo_json_text)

    # Ensure all required fields exist
    required_fields = [
        "account_id", "company_name", "business_hours", "office_address",
        "services_supported", "emergency_definition", "emergency_routing_rules",
        "non_emergency_routing_rules", "call_transfer_rules", "integration_constraints",
        "after_hours_flow_summary", "office_hours_flow_summary",
        "questions_or_unknowns", "notes",
    ]
    for field in required_fields:
        if field not in memo_data:
            memo_data[field] = None

    # Save
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(memo_data, f, indent=2, ensure_ascii=False)

    print(f"  ✓ Memo saved to: {output_path}")
    return memo_data


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print("Usage: python scripts/extract_memo.py <transcript_path> <output_path>")
        sys.exit(1)
    create_memo(sys.argv[1], sys.argv[2])
