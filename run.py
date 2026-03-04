"""
Clara AI — Main Orchestrator

Runs the full automation pipeline end-to-end:
  Pipeline A (Demo Call → v1):  transcribe demo → extract memo → generate agent spec v1
  Pipeline B (Onboarding → v2): transcribe onboarding → update memo → generate agent spec v2 → changelog

Usage:
    python run.py                     # Process all accounts in dataset/
    python run.py account_1           # Process a single account
    python run.py account_1 --skip-transcribe  # Skip STT (use existing transcripts)

Requirements:
    Environment variables:
        GROQ_API_KEY   — for Whisper STT via Groq
        KILO_API_KEY   — for MiniMax M2.5 LLM via Kilo Code
"""

import os
import sys
import time
import argparse
from datetime import datetime
from dotenv import load_dotenv

# ── Resolve project root ────────────────────────────────────────────────────
BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# Load .env from project root automatically
load_dotenv(os.path.join(BASE_DIR, ".env"))
sys.path.insert(0, BASE_DIR)

from scripts.transcribe import transcribe
from scripts.extract_memo import create_memo
from scripts.generate_agent_spec import create_agent_spec
from scripts.update_memo import create_memo_v2
from scripts.generate_agent_spec_v2 import create_agent_spec_v2
from scripts.generate_changelog import create_changelog


# ── Helpers ─────────────────────────────────────────────────────────────────

DATASET_DIR = os.path.join(BASE_DIR, "dataset")
OUTPUTS_DIR = os.path.join(BASE_DIR, "outputs")

# Supported audio extensions for auto-detection
DEMO_PATTERNS = ["demo.mp3", "demo.m4a", "demo.wav", "audio_compressed.mp3"]
ONBOARDING_PATTERNS = ["onboarding.m4a", "onboarding.mp3", "onboarding.wav"]


def find_file(directory: str, patterns: list) -> str | None:
    """Find the first matching file in the directory from the pattern list."""
    for pattern in patterns:
        path = os.path.join(directory, pattern)
        if os.path.exists(path):
            return path
    return None


def discover_accounts() -> list[str]:
    """Discover all account folders in dataset/."""
    if not os.path.exists(DATASET_DIR):
        print(f"Error: dataset/ directory not found at {DATASET_DIR}")
        sys.exit(1)
    accounts = sorted([
        d for d in os.listdir(DATASET_DIR)
        if os.path.isdir(os.path.join(DATASET_DIR, d))
    ])
    if not accounts:
        print("Error: No account folders found in dataset/")
        sys.exit(1)
    return accounts


def ensure_dirs(account_id: str):
    """Ensure output and changelog directories exist."""
    for sub in ["v1", "v2"]:
        os.makedirs(os.path.join(OUTPUTS_DIR, account_id, sub), exist_ok=True)
    os.makedirs(os.path.join(BASE_DIR, "changelog", account_id), exist_ok=True)


# ── Pipeline A: Demo Call → v1 ─────────────────────────────────────────────

def run_pipeline_a(account_id: str, skip_transcribe: bool = False):
    """
    Pipeline A: Demo call → Preliminary Agent (v1)
    Steps:
      1. Transcribe demo audio → transcript.txt
      2. Extract memo from transcript → memo.json
      3. Generate agent spec from memo → agent-spec.json
    """
    print(f"\n{'='*60}")
    print(f"PIPELINE A — Demo Call → v1 | {account_id}")
    print(f"{'='*60}")

    account_dataset = os.path.join(DATASET_DIR, account_id)
    v1_dir = os.path.join(OUTPUTS_DIR, account_id, "v1")
    transcript_path = os.path.join(v1_dir, "transcript.txt")
    memo_path = os.path.join(v1_dir, "memo.json")
    spec_path = os.path.join(v1_dir, "agent-spec.json")

    # Step 1: Transcribe demo
    if skip_transcribe and os.path.exists(transcript_path):
        print(f"\n[1/3] Skipping transcription (--skip-transcribe, transcript exists)")
    else:
        demo_audio = find_file(account_dataset, DEMO_PATTERNS)
        if not demo_audio:
            print(f"\n[1/3] WARNING: No demo audio found in {account_dataset}")
            if os.path.exists(transcript_path):
                print(f"       Using existing transcript: {transcript_path}")
            else:
                print(f"       ERROR: No transcript available. Skipping Pipeline A for {account_id}.")
                return False
        else:
            print(f"\n[1/3] Transcribing demo call...")
            transcribe(demo_audio, transcript_path)

    # Step 2: Extract memo
    print(f"\n[2/3] Extracting account memo...")
    create_memo(transcript_path, memo_path)

    # Step 3: Generate agent spec v1
    print(f"\n[3/3] Generating agent spec v1...")
    create_agent_spec(memo_path, spec_path)

    print(f"\n✓ Pipeline A complete for {account_id}")
    print(f"  Outputs: {v1_dir}/")
    return True


# ── Pipeline B: Onboarding → v2 ────────────────────────────────────────────

def run_pipeline_b(account_id: str, skip_transcribe: bool = False):
    """
    Pipeline B: Onboarding → Agent Modification (v2)
    Steps:
      1. Transcribe onboarding audio → transcript.txt
      2. Update memo (v1 + onboarding) → memo.json (v2)
      3. Generate agent spec v2 → agent-spec.json (v2)
      4. Generate changelog (v1 vs v2)
    """
    print(f"\n{'='*60}")
    print(f"PIPELINE B — Onboarding → v2 | {account_id}")
    print(f"{'='*60}")

    account_dataset = os.path.join(DATASET_DIR, account_id)
    v1_dir = os.path.join(OUTPUTS_DIR, account_id, "v1")
    v2_dir = os.path.join(OUTPUTS_DIR, account_id, "v2")

    v1_memo = os.path.join(v1_dir, "memo.json")
    transcript_path = os.path.join(v2_dir, "transcript.txt")
    memo_path = os.path.join(v2_dir, "memo.json")
    spec_path = os.path.join(v2_dir, "agent-spec.json")

    # Check v1 memo exists
    if not os.path.exists(v1_memo):
        print(f"\n  ERROR: v1 memo not found at {v1_memo}")
        print(f"  Run Pipeline A first for {account_id}.")
        return False

    # Step 1: Transcribe onboarding
    if skip_transcribe and os.path.exists(transcript_path):
        print(f"\n[1/4] Skipping transcription (--skip-transcribe, transcript exists)")
    else:
        onboarding_audio = find_file(account_dataset, ONBOARDING_PATTERNS)
        if not onboarding_audio:
            print(f"\n[1/4] WARNING: No onboarding audio found in {account_dataset}")
            if os.path.exists(transcript_path):
                print(f"       Using existing transcript: {transcript_path}")
            else:
                print(f"       ERROR: No onboarding data available. Skipping Pipeline B for {account_id}.")
                return False
        else:
            print(f"\n[1/4] Transcribing onboarding call...")
            transcribe(onboarding_audio, transcript_path)

    # Step 2: Update memo
    print(f"\n[2/4] Updating memo with onboarding data...")
    create_memo_v2(v1_memo, transcript_path, memo_path)

    # Step 3: Generate agent spec v2
    print(f"\n[3/4] Generating agent spec v2...")
    create_agent_spec_v2(memo_path, spec_path)

    # Step 4: Generate changelog
    print(f"\n[4/4] Generating changelog...")
    create_changelog(account_id)

    print(f"\n✓ Pipeline B complete for {account_id}")
    print(f"  Outputs: {v2_dir}/")
    print(f"  Changelog: changelog/{account_id}/")
    return True


# ── Batch runner ────────────────────────────────────────────────────────────

def run_all(accounts: list[str], skip_transcribe: bool = False):
    """Process all accounts end-to-end."""
    start = time.time()
    results = {"success": [], "failed": [], "skipped": []}

    print(f"\n{'#'*60}")
    print(f"  Clara AI — Batch Processing {len(accounts)} Account(s)")
    print(f"  Started: {datetime.now().isoformat()}")
    print(f"{'#'*60}")

    for i, account_id in enumerate(accounts, 1):
        print(f"\n\n{'*'*60}")
        print(f"  Account {i}/{len(accounts)}: {account_id}")
        print(f"{'*'*60}")

        ensure_dirs(account_id)

        try:
            a_ok = run_pipeline_a(account_id, skip_transcribe)
            if a_ok:
                b_ok = run_pipeline_b(account_id, skip_transcribe)
                if b_ok:
                    results["success"].append(account_id)
                else:
                    results["skipped"].append(account_id)
            else:
                results["skipped"].append(account_id)
        except Exception as e:
            print(f"\n  ✗ ERROR processing {account_id}: {e}")
            results["failed"].append(account_id)

    elapsed = time.time() - start

    # Summary
    print(f"\n\n{'#'*60}")
    print(f"  BATCH COMPLETE — {elapsed:.1f}s total")
    print(f"{'#'*60}")
    print(f"  ✓ Success:  {len(results['success'])} — {', '.join(results['success']) or 'none'}")
    print(f"  ⊘ Skipped:  {len(results['skipped'])} — {', '.join(results['skipped']) or 'none'}")
    print(f"  ✗ Failed:   {len(results['failed'])} — {', '.join(results['failed']) or 'none'}")

    return results


# ── CLI ─────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="Clara AI — Automation Pipeline Orchestrator",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python run.py                             # Process all accounts
  python run.py account_1                   # Process one account
  python run.py account_1 --skip-transcribe # Skip STT step
  python run.py --pipeline a account_1      # Only run Pipeline A
  python run.py --pipeline b account_1      # Only run Pipeline B
        """,
    )
    parser.add_argument("account", nargs="?", help="Specific account_id to process (default: all)")
    parser.add_argument("--skip-transcribe", action="store_true",
                        help="Skip audio transcription (use existing transcript files)")
    parser.add_argument("--pipeline", choices=["a", "b", "both"], default="both",
                        help="Which pipeline to run (default: both)")

    args = parser.parse_args()

    # Validate env vars
    missing = []
    if not args.skip_transcribe and not os.getenv("GROQ_API_KEY"):
        missing.append("GROQ_API_KEY")
    if not os.getenv("KILO_API_KEY"):
        missing.append("KILO_API_KEY")
    if missing:
        print(f"Error: Missing environment variable(s): {', '.join(missing)}")
        print("Set them in your .env file or export them before running.")
        print("  PowerShell:  $env:GROQ_API_KEY='...'; $env:KILO_API_KEY='...'")
        print("  Bash:        export GROQ_API_KEY=... KILO_API_KEY=...")
        sys.exit(1)

    # Determine accounts
    if args.account:
        accounts = [args.account]
        account_dir = os.path.join(DATASET_DIR, args.account)
        if not os.path.exists(account_dir):
            print(f"Error: Account directory not found: {account_dir}")
            sys.exit(1)
    else:
        accounts = discover_accounts()

    # Run
    if args.pipeline == "a":
        for acc in accounts:
            ensure_dirs(acc)
            run_pipeline_a(acc, args.skip_transcribe)
    elif args.pipeline == "b":
        for acc in accounts:
            ensure_dirs(acc)
            run_pipeline_b(acc, args.skip_transcribe)
    else:
        run_all(accounts, args.skip_transcribe)


if __name__ == "__main__":
    main()
