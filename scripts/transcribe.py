"""
Transcribe audio files using Groq's Whisper API (whisper-large-v3).
Handles both demo call and onboarding call recordings.

Usage:
    python scripts/transcribe.py <audio_path> <output_path>

Example:
    python scripts/transcribe.py dataset/account_1/demo.mp3 outputs/account_1/v1/transcript.txt
"""

import os
import sys
from groq import Groq


def transcribe(audio_path: str, output_path: str) -> str:
    """
    Transcribe an audio file using Groq Whisper and save the result.

    Args:
        audio_path: Path to the audio file (.mp3, .m4a, etc.)
        output_path: Path to save the transcript text file.

    Returns:
        The transcript text.
    """
    api_key = os.getenv("GROQ_API_KEY")
    if not api_key:
        print("Error: GROQ_API_KEY environment variable is not set.")
        print("Set it with: $env:GROQ_API_KEY='your_key' (PowerShell)")
        print("         or: export GROQ_API_KEY=your_key (bash)")
        sys.exit(1)

    if not os.path.exists(audio_path):
        print(f"Error: Audio file not found: {audio_path}")
        sys.exit(1)

    client = Groq(api_key=api_key)

    print(f"  Transcribing: {audio_path}")
    with open(audio_path, "rb") as f:
        result = client.audio.transcriptions.create(
            file=f,
            model="whisper-large-v3",
            prompt="Specify context or spelling",
            response_format="json",
            language="en",
            temperature=0.0,
        )

    transcript = result.text

    # Ensure output directory exists
    os.makedirs(os.path.dirname(output_path), exist_ok=True)

    with open(output_path, "w", encoding="utf-8") as f:
        f.write(transcript)

    print(f"  ✓ Transcript saved to: {output_path}")
    return transcript


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print("Usage: python scripts/transcribe.py <audio_path> <output_path>")
        sys.exit(1)
    transcribe(sys.argv[1], sys.argv[2])
