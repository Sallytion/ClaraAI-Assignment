"""
Generate a Retell Agent Draft Spec (v2) from an updated Account Memo.
Uses MiniMax M2.5 (free) via Kilo Code to generate a context-aware system prompt.

Pipeline B, Step 3: memo.json (v2) -> agent-spec.json (v2)

Usage:
    python scripts/generate_agent_spec_v2.py <memo_v2_path> <output_path>

Example:
    python scripts/generate_agent_spec_v2.py outputs/account_1/v2/memo.json outputs/account_1/v2/agent-spec.json
"""

import os
import sys
import json
from datetime import datetime
from openai import OpenAI


def get_llm_client() -> OpenAI:
    """Initialize the Kilo/MiniMax client."""
    api_key = os.getenv("KILO_API_KEY")
    if not api_key:
        print("Error: KILO_API_KEY environment variable is not set.")
        sys.exit(1)
    return OpenAI(base_url="https://api.kilo.ai/api/gateway", api_key=api_key)


def read_memo(filename: str) -> dict:
    with open(filename, "r", encoding="utf-8") as f:
        return json.load(f)


def generate_agent_prompt_via_llm(client: OpenAI, memo: dict) -> str:
    """
    Use MiniMax M2.5 via Kilo to generate a rich, context-aware agent system prompt
    from the v2 memo — incorporating all onboarding-specific details.
    """

    prompt = f"""You are an expert AI call agent designer. Given the following Account Memo JSON for a business, generate a comprehensive, production-ready system prompt for a voice AI agent named Clara.

ACCOUNT MEMO:
{json.dumps(memo, indent=2)}

REQUIREMENTS FOR THE SYSTEM PROMPT:
1. Clara is a professional AI call handler for this specific company.
2. The prompt must include:
   - A clear COMPANY CONTEXT section with name, services, hours, timezone, and emergency definition.
   - A step-by-step BUSINESS HOURS FLOW section (greet, purpose, collect name+number, route/transfer, fallback, confirm, close).
   - A step-by-step AFTER HOURS FLOW section — with special handling for any known emergency customers.
   - PRICING INFO: Only mention pricing if the caller explicitly asks.
   - CALL TRANSFER rules: Clara offers to transfer only if the caller insists on talking to a person.
   - NOTIFICATION detail: after every call, notifications should be sent as configured.
   - CRITICAL RULES section (never mention function calls, keep calls short, only collect essential info).
   - TRANSFER PROTOCOL and TRANSFER FAILURE PROTOCOL sections.
3. Be specific to this company — use actual names, fees, and details from the memo.
4. Keep it professional, clear, and structured. Use numbered steps and ALL-CAPS section headers.
5. Do NOT wrap the output in markdown. Return only the raw text of the system prompt."""

    response = client.chat.completions.create(
        model="minimax/minimax-m2.5:free",
        messages=[{"role": "user", "content": prompt}],
        temperature=0.25,
        max_tokens=3000,
    )

    return response.choices[0].message.content.strip()


def _parse_business_hours(raw) -> dict:
    """
    Normalise business_hours regardless of whether the LLM returned
    a plain string or a proper dict.
    """
    if isinstance(raw, dict):
        return raw
    return {
        "days": "Monday-Friday",
        "start_time": "8:00 AM",
        "end_time": "5:00 PM",
        "timezone": "Local",
        "raw_summary": str(raw),
    }


def build_agent_spec_v2(memo: dict, agent_prompt: str) -> dict:
    """Build the full Retell Agent Draft Spec v2."""

    biz_hours = _parse_business_hours(memo.get("business_hours", {}))

    return {
        "spec_version": "v2",
        "generated_at": datetime.now().isoformat(),
        "account_id": memo.get("account_id", "unknown"),
        "company_name": memo.get("company_name", "Unknown Company"),
        "agent_config": {
            "agent_name": "Clara",
            "voice_style": "professional, warm, efficient",
            "system_prompt": agent_prompt,
            "model_settings": {
                "temperature": 0.3,
                "max_tokens": 1000,
                "model": "minimax/minimax-m2.5:free",
            },
            "key_variables": {
                "timezone": biz_hours.get("timezone", ""),
                "business_hours": biz_hours,
                "office_address": memo.get("office_address", ""),
                "emergency_routing": memo.get("emergency_routing_rules", {}),
            },
            "tool_invocation_placeholders": [
                "transfer_call(phone_number)",
                "save_call_record(caller_name, phone, address, urgency, notes)",
                "send_notification(email, sms, call_summary)",
                "create_task(account_id, description, priority)",
            ],
            "call_transfer_protocol": memo.get("call_transfer_rules", {}),
            "fallback_protocol": {
                "max_transfer_wait": "30 seconds",
                "on_failure": "Save caller info, assure callback, escalate to dashboard",
            },
        },
        "version": "v2",
        "pricing": memo.get("pricing", {}),
        "notification_config": memo.get("notification_config", {}),
        "after_hours_emergency_contacts": memo.get("after_hours_emergency_contacts", []),
        "call_forwarding_setup": memo.get("call_forwarding_setup", {}),
        "routing_rules": {
            "business_hours": biz_hours,
            "emergency_definition": memo.get("emergency_definition", ""),
            "emergency_routing": memo.get("emergency_routing_rules", {}),
            "non_emergency_routing": memo.get("non_emergency_routing_rules", ""),
            "call_transfer_rules": memo.get("call_transfer_rules", {}),
        },
        "services": memo.get("services_supported", []),
        "constraints": memo.get("integration_constraints", []),
        "call_flows": {
            "business_hours_summary": memo.get("office_hours_flow_summary", ""),
            "after_hours_summary": memo.get("after_hours_flow_summary", ""),
        },
        "metadata": {
            "office_address": memo.get("office_address", ""),
            "timezone": biz_hours.get("timezone", ""),
            "notes": memo.get("notes", ""),
            "team_structure": memo.get("team_structure", {}),
            "crm_system": memo.get("crm_system", ""),
            "questions_or_unknowns": memo.get("questions_or_unknowns", []),
        },
    }


def create_agent_spec_v2(memo_path: str, output_path: str) -> dict:
    """
    Main function: read v2 memo, generate LLM-based prompt, build spec, save.

    Args:
        memo_path: Path to the v2 memo.json.
        output_path: Path to save agent-spec.json (v2).

    Returns:
        The agent spec v2 dict.
    """
    print(f"  Reading v2 memo from: {memo_path}")
    memo = read_memo(memo_path)

    # Normalise business_hours in place so the LLM prompt gets clean data
    memo["business_hours"] = _parse_business_hours(memo.get("business_hours", {}))

    client = get_llm_client()

    print("  Generating agent prompt via MiniMax M2.5 (LLM-based for v2)...")
    agent_prompt = generate_agent_prompt_via_llm(client, memo)

    print("  Building agent spec v2...")
    spec = build_agent_spec_v2(memo, agent_prompt)

    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(spec, f, indent=2, ensure_ascii=False)

    print(f"  ✓ Agent spec v2 saved to: {output_path}")
    return spec


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print("Usage: python scripts/generate_agent_spec_v2.py <memo_v2_path> <output_path>")
        sys.exit(1)
    create_agent_spec_v2(sys.argv[1], sys.argv[2])
