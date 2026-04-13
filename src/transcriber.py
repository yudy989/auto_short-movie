"""
音声認識（文字起こし）モジュール
faster-whisper（CTranslate2バックエンド）を使用して日本語音声を文字起こしする。
PyTorch 不要・Intel Mac / Python 3.13 対応。

openai-whisper との互換性:
  config の whisper_model には同じモデル名（small / medium / large-v3）が使える。

Phase 2 拡張ポイント:
  - 話者区別（diarization）: pyannote.audio 等を併用
  - 固有名詞辞書による後補正
"""

import json
import logging
from pathlib import Path
from datetime import datetime

from src.utils import format_srt_timestamp


class Transcriber:
    def __init__(self, config: dict, logger: logging.Logger):
        self.config = config
        self.logger = logger
        self.transcripts_dir = Path("transcripts")
        self.model_name = config.get("whisper_model", "small")

    def transcribe(self, audio_path: Path, video_name: str) -> dict:
        """音声ファイルを文字起こしし、結果を返す。

        Returns
        -------
        dict:
            srt_path: Path
            json_path: Path
            segments: list[dict]  各要素は id/start/end/text を持つ
        """
        srt_path = self.transcripts_dir / f"{video_name}.srt"
        json_path = self.transcripts_dir / f"{video_name}.json"

        # 既に文字起こし済みならスキップ
        if srt_path.exists() and json_path.exists():
            self.logger.info(f"[Transcriber] スキップ（既存）: {json_path.name}")
            with open(json_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            return {
                "srt_path": srt_path,
                "json_path": json_path,
                "segments": data["segments"],
            }

        self.logger.info(
            f"[Transcriber] 文字起こし開始（faster-whisper {self.model_name}）: {audio_path.name}"
        )

        try:
            from faster_whisper import WhisperModel
        except ImportError as e:
            raise ImportError(
                "faster-whisper がインストールされていません。\n"
                "  pip install faster-whisper\n"
                "を実行してください。"
            ) from e

        self.logger.info(f"[Transcriber] モデルロード中: {self.model_name}")
        # Intel Mac / CPU 環境向け: device="cpu", compute_type="int8"
        model = WhisperModel(
            self.model_name,
            device="cpu",
            compute_type="int8",  # CPU では int8 が最速
        )

        self.logger.info("[Transcriber] 文字起こし処理中（数分かかる場合があります）...")
        raw_segments, info = model.transcribe(
            str(audio_path),
            language="ja",
            beam_size=5,
        )

        # faster-whisper はジェネレータなのでリストに変換
        segments = []
        for i, seg in enumerate(raw_segments):
            segments.append({
                "id": i,
                "start": float(seg.start),
                "end": float(seg.end),
                "text": seg.text.strip(),
            })

        self.logger.info(f"[Transcriber] 完了: {len(segments)} セグメント")

        # SRT 保存
        self._save_srt(segments, srt_path)

        # JSON 保存
        full_text = "".join(s["text"] for s in segments)
        json_data = {
            "video_name": video_name,
            "timestamp": datetime.now().isoformat(),
            "model": self.model_name,
            "language": info.language,
            "language_probability": round(info.language_probability, 3),
            "full_text": full_text,
            "segments": segments,
        }
        with open(json_path, "w", encoding="utf-8") as f:
            json.dump(json_data, f, ensure_ascii=False, indent=2)

        self.logger.info(f"[Transcriber] SRT 保存: {srt_path.name}")
        self.logger.info(f"[Transcriber] JSON 保存: {json_path.name}")

        return {
            "srt_path": srt_path,
            "json_path": json_path,
            "segments": segments,
        }

    def _save_srt(self, segments: list, srt_path: Path):
        """セグメントリストを SRT 形式で保存する。"""
        lines = []
        for i, seg in enumerate(segments, 1):
            start_ts = format_srt_timestamp(seg["start"])
            end_ts = format_srt_timestamp(seg["end"])
            text = seg["text"]
            lines.append(f"{i}\n{start_ts} --> {end_ts}\n{text}\n")

        with open(srt_path, "w", encoding="utf-8") as f:
            f.write("\n".join(lines))
