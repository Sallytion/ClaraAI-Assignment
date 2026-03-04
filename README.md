# Clara AI — Zero-Cost Automation Pipeline

> **Demo Call → Retell Agent Draft → Onboarding Updates → Agent Revision**

An end-to-end automation pipeline that processes demo call recordings and onboarding calls to generate, update, and version Retell AI agent configurations — all at **zero cost**.

---

## Architecture & Data Flow

```
┌─────────────────────────────────────────────────────────────────┐
│                        PIPELINE A (v1)                          │
│  Demo Audio ──► Groq Whisper ──► Transcript ──► MiniMax LLM    │
│                                     │              │            │
│                                     ▼              ▼            │
│                              transcript.txt    memo.json        │
│                                                    │            │
│                                                    ▼            │
│                                            agent-spec.json (v1) │
└─────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────────┐
│                        PIPELINE B (v2)                          │
│  Onboarding Audio ──► Groq Whisper ──► Transcript               │
│                                           │                     │
│                    memo.json (v1) ────────┼──► MiniMax LLM      │
│                                           │        │            │
│                                           ▼        ▼            │
│                                    transcript.txt  memo.json v2 │
│                                                    │            │
│                                                    ▼            │
│                                         agent-spec.json (v2)   │
│                                                    │            │
│                                                    ▼            │
│                                    changelog.json + changes.md  │
└─────────────────────────────────────────────────────────────────┘
```

### Tools Used

| Component | Tool | Cost |
|-----------|------|------|
| **STT (Speech-to-Text)** | Groq Whisper (`whisper-large-v3`) | Free tier |
| **LLM (Extraction & Generation)** | MiniMax M2.5 via Kilo Code | Free |
| **Storage** | Local JSON files in Git repo | Free |
| **Orchestration** | Python CLI (`run.py`) | Free |

---

## Project Structure

```
claraAI/
├── run.py                          # Main orchestrator — runs everything
├── requirements.txt                # Python dependencies
├── .env                            # API keys (not committed)
├── .env.example                    # Template for .env
├── .gitignore
├── README.md
│
├── dataset/                        # Input: audio files per account
│   ├── account_1/
│   │   ├── demo.mp3                # Demo call recording
│   │   └── onboarding.m4a          # Onboarding call recording
│   ├── account_2/
│   │   ├── demo.mp3
│   │   └── onboarding.m4a
│   └── ...
│
├── outputs/                        # Output: generated artifacts per account
│   ├── account_1/
│   │   ├── v1/                     # From demo call (Pipeline A)
│   │   │   ├── transcript.txt
│   │   │   ├── memo.json
│   │   │   └── agent-spec.json
│   │   └── v2/                     # After onboarding (Pipeline B)
│   │       ├── transcript.txt
│   │       ├── memo.json
│   │       └── agent-spec.json
│   └── ...
│
├── changelog/                      # Versioned diffs per account
│   ├── account_1/
│   │   ├── changelog.json
│   │   └── changes.md
│   └── ...
│
├── scripts/                        # Modular pipeline scripts
│   ├── transcribe.py               # Groq Whisper STT
│   ├── extract_memo.py             # Transcript → Account Memo (v1)
│   ├── generate_agent_spec.py      # Memo → Agent Spec (v1)
│   ├── update_memo.py              # v1 Memo + Onboarding → v2 Memo
│   ├── generate_agent_spec_v2.py   # v2 Memo → Agent Spec (v2)
│   └── generate_changelog.py       # v1 vs v2 → Changelog
│
└── workflows/                      # n8n workflow exports (if applicable)
```

---

## How to Run Locally

### 1. Prerequisites

- Python 3.10+
- A free [Groq](https://console.groq.com/) account (for Whisper API key)
- A free [Kilo Code](https://kilo.ai/) account (for MiniMax M2.5 access)

### 2. Clone & Setup

```bash
git clone <your-repo-url>
cd claraAI

# Create virtual environment
python -m venv venv

# Activate (Windows PowerShell)
.\venv\Scripts\Activate.ps1

# Activate (macOS/Linux)
source venv/bin/activate

# Install dependencies
pip install -r requirements.txt
```

### 3. Configure API Keys

```bash
# Copy the example and fill in your keys
cp .env.example .env
```

Edit `.env`:
```
GROQ_API_KEY=your_groq_api_key
KILO_API_KEY=your_kilo_api_key
```

Load them in your terminal:
```powershell
# PowerShell
Get-Content .env | ForEach-Object { if ($_ -match '^\s*([^#][^=]+)=(.*)$') { [System.Environment]::SetEnvironmentVariable($Matches[1].Trim(), $Matches[2].Trim(), 'Process') } }
```
```bash
# Bash
export $(cat .env | xargs)
```

### 4. Add Dataset Files

Place your audio files in the `dataset/` folder:

```
dataset/
├── account_1/
│   ├── demo.mp3          # or demo.m4a, demo.wav
│   └── onboarding.m4a    # or onboarding.mp3
├── account_2/
│   ├── demo.mp3
│   └── onboarding.m4a
└── ...
```

Each account folder should contain:
- **demo.mp3** — the demo/sales call recording
- **onboarding.m4a** — the onboarding call recording

### 5. Run the Pipeline

```bash
# Process ALL accounts in dataset/
python run.py

# Process a single account
python run.py account_1

# Skip transcription (if you already have transcript files)
python run.py --skip-transcribe

# Run only Pipeline A (demo → v1)
python run.py --pipeline a

# Run only Pipeline B (onboarding → v2)
python run.py --pipeline b account_1
```

---

## Where Outputs Are Stored

| Output | Location |
|--------|----------|
| v1 transcript | `outputs/<account>/v1/transcript.txt` |
| v1 account memo | `outputs/<account>/v1/memo.json` |
| v1 agent spec | `outputs/<account>/v1/agent-spec.json` |
| v2 transcript | `outputs/<account>/v2/transcript.txt` |
| v2 account memo | `outputs/<account>/v2/memo.json` |
| v2 agent spec | `outputs/<account>/v2/agent-spec.json` |
| Changelog (JSON) | `changelog/<account>/changelog.json` |
| Changelog (Markdown) | `changelog/<account>/changes.md` |

---

## Running Individual Scripts

Each script can also be run standalone:

```bash
# Transcribe any audio file
python scripts/transcribe.py dataset/account_1/demo.mp3 outputs/account_1/v1/transcript.txt

# Extract memo from transcript
python scripts/extract_memo.py outputs/account_1/v1/transcript.txt outputs/account_1/v1/memo.json

# Generate agent spec v1
python scripts/generate_agent_spec.py outputs/account_1/v1/memo.json outputs/account_1/v1/agent-spec.json

# Update memo with onboarding data
python scripts/update_memo.py outputs/account_1/v1/memo.json outputs/account_1/v2/transcript.txt outputs/account_1/v2/memo.json

# Generate agent spec v2
python scripts/generate_agent_spec_v2.py outputs/account_1/v2/memo.json outputs/account_1/v2/agent-spec.json

# Generate changelog
python scripts/generate_changelog.py account_1
```

---

## Retell Setup

### If Retell free tier allows API access:
1. Create a [Retell](https://www.retellai.com/) account
2. Get your API key from the dashboard
3. Use the generated `agent-spec.json` files to create agents via the Retell API

### If Retell requires paid access:
The generated `agent-spec.json` files are fully compatible Retell Agent Draft Specs. To manually import:

1. Log into the Retell dashboard
2. Create a new agent
3. Copy the `system_prompt` from `agent-spec.json` into the agent's prompt field
4. Set the voice style, model settings, and routing rules as specified in the spec
5. Configure call transfer rules according to the `call_transfer_protocol` section

---

## Known Limitations

1. **Groq rate limits**: Free tier has request limits; large batches may need delays between accounts
2. **LLM extraction quality**: MiniMax M2.5 (free) may occasionally miss details or format JSON imperfectly — the scripts include robust parsing with fallbacks
3. **No real Retell API integration**: Agent specs are generated as JSON artifacts; actual Retell agent creation requires a paid plan or manual import
4. **Audio format support**: Groq Whisper supports mp3, m4a, wav — other formats may need conversion
5. **Single-threaded**: Accounts are processed sequentially to respect API rate limits

## What I Would Improve with Production Access

1. **Retell API integration**: Direct agent creation/update via Retell API
2. **n8n orchestration**: Replace Python CLI with n8n workflow for visual automation and webhook triggers
3. **Supabase storage**: Move from local JSON files to Supabase for persistent, queryable storage
4. **Asana/task tracker integration**: Auto-create tasks when new accounts are processed
5. **Streaming transcription**: Use Groq's streaming API for real-time transcription
6. **Better LLM**: Upgrade from MiniMax free to GPT-4 or Claude for higher extraction accuracy
7. **Web dashboard**: Add a simple UI to view accounts, diffs, and agent specs
8. **Webhook triggers**: Auto-process new recordings when uploaded
9. **Retry logic with exponential backoff**: For API failures
10. **Parallel processing**: Process multiple accounts concurrently with rate limiting
