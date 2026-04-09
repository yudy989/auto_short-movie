"""
音声抽出モジュール
ffmpeg を使って動画から音声（WAV 16kHz mono）を抽出する。
"""

import subprocess
import logging
from pathlib import Path


class AudioExtractor:
    def __init__(self, config: dict, logger: logging.Logger):
        self.config = config
        self.logger = logger
        self.temp_dir = Path("temp")

    def extract(self, video_path: Path) -> Path:
        """動画から音声を抽出し、WAVファイルのパスを返す。

        既に抽出済みの場合はスキップして既存ファイルのパスを返す。
        """
        audio_path = self.temp_dir / f"{video_path.stem}_audio.wav"

        if audio_path.exists():
            self.logger.info(f"[AudioExtractor] スキップ（既存）: {audio_path.name}")
            return audio_path

        self.logger.info(f"[AudioExtractor] 音声抽出開始: {video_path.name}")

        cmd = [
            "ffmpeg", "-y",
            "-i", str(video_path),
            "-vn",               # 映像トラックを除く
            "-acodec", "pcm_s16le",  # 16bit PCM WAV
            "-ar", "16000",      # 16 kHz（Whisper 推奨）
            "-ac", "1",          # モノラル
            str(audio_path),
        ]

        result = subprocess.run(cmd, capture_output=True, text=True)

        if result.returncode != 0:
            msg = f"[AudioExtractor] 音声抽出失敗: {result.stderr[-1000:]}"
            self.logger.error(msg)
            raise RuntimeError(msg)

        self.logger.info(f"[AudioExtractor] 完了: {audio_path.name}")
        return audio_path
