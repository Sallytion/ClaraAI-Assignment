"""
Generate a Retell Agent Draft Spec (v1) from an Account Memo JSON.
Uses template-based prompt generation for v1 (demo call data only).

Pipeline A, Step 3: memo.json -> agent-spec.json

Usage:
    python scripts/generate_agent_spec.py <memo_path> <output_path>

Example:
    python scripts/generate_agent_spec.py outputs/account_1/v1/memo.json outputs/account_1/v1/agent-spec.json
"""

import os
import sys
import json
from datetime import datetime


def read_memo(filename: str) -> dict:
    """Read a memo JSON file."""
    with open(filename, "r", encoding="utf-8") as f:
        return json.load(f)


def _parse_business_hours(raw) -> dict:
    """
    Normalise business_hours regardless of whether the LLM returned
    a plain string (e.g. "Mon-Fri 8 AM – 5 PM") or a proper dict.
    """
    if isinstance(raw, dict):
        return raw
    # It's a string — treat it as a human-readable summary
    return {
        "days": "Monday-Friday",
        "start_time": "8:00 AM",
        "end_time": "5:00 PM",
        "timezone": "Local",
        "raw_summary": str(raw),
    }


def generate_agent_prompt(memo: dict) -> str:
    """Generate agent system prompt from memo data following prompt hygiene rules."""

    company_name = memo.get("company_name", "the company")
    services = (
        ", ".join(memo.get("services_supported", [])[:5])
        if memo.get("services_supported")
        else "our services"
    )
    biz_hours = _parse_business_hours(memo.get("business_hours", {}))
    # Use raw_summary if structured fields are missing (LLM returned a string)
    raw_summary = biz_hours.get("raw_summary", "")
    hours_str = (
        raw_summary
        if raw_summary
        else f"{biz_hours.get('start_time', biz_hours.get('start', '8:00 AM'))} to {biz_hours.get('end_time', biz_hours.get('end', '5:00 PM'))}"
    )
    days_str = biz_hours.get("days", "Monday-Friday") if not raw_summary else ""
    tz_str = biz_hours.get("timezone", "Local")

    emergency_def = memo.get("emergency_definition", "Critical service failures")
    if isinstance(emergency_def, list):
        emergency_def = "; ".join(emergency_def)

    agent_prompt = f"""You are a professional call handler for {company_name}. Your role is to answer calls and route them appropriately. Be friendly, efficient, and gather only essential information.

COMPANY CONTEXT
- Name: {company_name}
- Services: {services}
- Business Hours: {hours_str} ({days_str})
- Timezone: {tz_str}
- Emergency Definition: {emergency_def}

BUSINESS HOURS FLOW (During {hours_str}):
1. GREET: "Hello, thank you for calling {company_name}. How can I help you today?"
2. PURPOSE: Listen to caller's needs and briefly acknowledge
3. COLLECT INFO: Ask for caller's name and phone number only (nothing else yet)
4. DETERMINE URGENCY: Confirm if this is urgent/emergency or routine
5. ROUTE: If emergency, immediately transfer to available manager. For routine calls, confirm you'll have someone reach out
6. TRANSFER PROTOCOL:
   - For emergencies: Attempt immediate transfer to on-call manager
   - For non-emergency: Ask "What's the best time to reach you?" and "What address should we come to?"
   - Confirm details: "I have your name, number, and we'll send someone during business hours"
7. FALLBACK: If transfer fails, say "Our team will call you back shortly. I'm saving your information now."
8. CONFIRM: "Is there anything else I can help you with?"
9. CLOSE: "Thank you for calling. We'll be in touch soon."

AFTER HOURS FLOW (Outside {hours_str}):
1. GREET: "Hello, thank you for calling {company_name} after hours. How can I help?"
2. PURPOSE: Listen to caller's situation
3. CONFIRM EMERGENCY: "Is this an emergency situation?"
4. IF EMERGENCY:
   - Immediately collect: Full name, phone number, and address (in that order only)
   - Say: "I'm connecting you with our emergency contact now"
   - TRANSFER PROTOCOL: Attempt to reach on-call manager immediately
   - FALLBACK: "Our emergency team will call you back within 30 minutes. I have your information"
5. IF NON-EMERGENCY:
   - Say: "We'll have someone reach out first thing in the morning"
   - Ask: "What's the best number to reach you?"
   - Confirm: "Can I get the address where you need service?"
   - Say: "Thanks, we'll be in touch during business hours"
6. CONFIRM: "Anything else I should note?"
7. ASSURE: "We appreciate your call and will follow up shortly"
8. CLOSE: "Thank you for calling {company_name}."

CRITICAL RULES:
- Do NOT mention "function calls" or internal processes to the caller
- Do NOT ask too many questions — only collect: name, phone, address (if applicable), and urgency
- Do NOT go off-script or offer information you don't have
- Always be professional and reassuring
- If you don't know something, say "Let me make sure that gets to the right person"
- Keep calls under 2-3 minutes maximum

TRANSFER PROTOCOL DETAILS:
- When initiating transfer: "Hold on, I'm connecting you now"
- Wait maximum 30 seconds for connection
- If connected: "You're connected. Have a great conversation."

TRANSFER FAILURE PROTOCOL:
- After 30 seconds with no answer: "I'm unable to connect right now, but I'm saving all your information"
- Confirm saved details with caller
- Provide assurance: "Someone will definitely call you back shortly"
- Escalate to dashboard for manual follow-up immediately"""

    return agent_prompt


def build_agent_spec(memo: dict, agent_prompt: str) -> dict:
    """Build the full Retell Agent Draft Spec v1."""

    biz_hours = _parse_business_hours(memo.get("business_hours", {}))

    return {
        "spec_version": "v1",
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
        "version": "v1",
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
            "team_structure": memo.get("team_structure", ""),
            "crm_system": memo.get("crm_system", ""),
            "questions_or_unknowns": memo.get("questions_or_unknowns", []),
        },
    }


def create_agent_spec(memo_path: str, output_path: str) -> dict:
    """
    Main function: read memo, generate agent prompt, build spec, save.

    Args:
        memo_path: Path to memo.json (v1).
        output_path: Path to save agent-spec.json.

    Returns:
        The agent spec dict.
    """
    print(f"  Reading memo from: {memo_path}")
    memo = read_memo(memo_path)

    # Normalise business_hours in place before building spec
    memo["business_hours"] = _parse_business_hours(memo.get("business_hours", {}))

    print("  Generating agent prompt (template-based for v1)...")
    prompt = generate_agent_prompt(memo)

    print("  Building agent spec...")
    spec = build_agent_spec(memo, prompt)

    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(spec, f, indent=2, ensure_ascii=False)

    print(f"  ✓ Agent spec v1 saved to: {output_path}")
    return spec


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print("Usage: python scripts/generate_agent_spec.py <memo_path> <output_path>")
        sys.exit(1)
    create_agent_spec(sys.argv[1], sys.argv[2])
