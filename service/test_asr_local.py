from __future__ import annotations

import argparse
from datetime import datetime

from main import ASRTranscribeInput, asr_transcribe_local


def main() -> None:
    parser = argparse.ArgumentParser(description="Run local ASR transcription with faster-whisper.")
    parser.add_argument("--audio-path", required=True, help="Local audio file path.")
    parser.add_argument("--request-id", default="req_asr_test_001", help="Request trace id.")
    parser.add_argument("--language", default="auto", help="Language code (default: auto).")
    args = parser.parse_args()

    payload = ASRTranscribeInput(
        requestID=args.request_id,
        currentTime=datetime.now().astimezone().isoformat(),
        audioPath=args.audio_path,
        language=args.language,
    )
    result = asr_transcribe_local(payload)
    print(result.model_dump_json(indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
