"""
縦動画合成モジュール
カット済み動画を 9:16（1080×1920）にクロップし、字幕を焼き込んで出力する。

クロップ方針:
  - 横長動画: 中央を基準に左右クロップ
  - 縦長・正方形動画: 中央を基準に上下クロップ

Phase 3 拡張ポイント:
  - 顔検出（OpenCV）による顔位置ベースのクロップ
  - zoompan フィルタによる強調ズーム
  - Premiere Pro XML エクスポート
"""

import subprocess
import logging
from pathlib import Path
from datetime import datetime


class VideoComposer:
    def __init__(self, config: dict, logger: logging.Logger):
        self.config = config
        self.logger = logger
        self.output_dir = Path("output")

        self.out_w = config.get("output_width", 1080)
        self.out_h = config.get("output_height", 1920)

    def compose(self, video_path: Path, subtitle_path: Path, video_name: str) -> Path:
        """縦動画を合成して出力パスを返す。

        字幕は ASS ハードサブとして焼き込む。
        既に出力済みの場合はスキップする。
        """
        date_str = datetime.now().strftime("%Y%m%d")
        output_path = self.output_dir / f"{date_str}_{video_name}_vertical.mp4"

        if output_path.exists():
            self.logger.info(f"[VideoComposer] スキップ（既存）: {output_path.name}")
            return output_path

        self.logger.info(f"[VideoComposer] 縦動画合成開始: {video_path.name}")

        w, h = self._get_dimensions(video_path)
        self.logger.info(f"[VideoComposer] 入力解像度: {w}x{h}")

        crop_filter = self._crop_filter(w, h)
        subtitle_abs = str(subtitle_path.resolve()).replace("\\", "/").replace(":", "\\:")

        vf = (
            f"{crop_filter},"
            f"scale={self.out_w}:{self.out_h},"
            f"ass='{subtitle_abs}'"
        )

        cmd = [
            "ffmpeg", "-y",
            "-i", str(video_path),
            "-vf", vf,
            "-c:v", "libx264",
            "-crf", "18",
            "-preset", "fast",
            "-c:a", "aac",
            "-b:a", "192k",
            "-movflags", "+faststart",
            str(output_path),
        ]

        self.logger.info("[VideoComposer] ffmpeg 実行中...")
        result = subprocess.run(cmd, capture_output=True, text=True)

        if result.returncode != 0:
            msg = f"[VideoComposer] 合成失敗: {result.stderr[-3000:]}"
            self.logger.error(msg)
            raise RuntimeError(msg)

        self.logger.info(f"[VideoComposer] 完了: {output_path.name}")
        return output_path

    # ------------------------------------------------------------------
    # 内部処理
    # ------------------------------------------------------------------

    def _get_dimensions(self, video_path: Path) -> tuple:
        """ffprobe で動画の幅・高さを取得する。"""
        cmd = [
            "ffprobe", "-v", "quiet",
            "-select_streams", "v:0",
            "-show_entries", "stream=width,height",
            "-of", "csv=p=0",
            str(video_path),
        ]
        result = subprocess.run(cmd, capture_output=True, text=True)
        parts = result.stdout.strip().split(",")
        return int(parts[0]), int(parts[1])

    def _crop_filter(self, width: int, height: int) -> str:
        """9:16 クロップの ffmpeg filter 文字列を返す。

        Phase 3: 顔位置ベースに変更する場合はここを差し替える。
        """
        target_ratio = 9 / 16
        current_ratio = width / height

        if current_ratio > target_ratio:
            # 横長 → 左右クロップ（中央）
            crop_h = height
            crop_w = int(height * target_ratio)
            x = (width - crop_w) // 2
            y = 0
        else:
            # 縦長・正方形 → 上下クロップ（中央）
            crop_w = width
            crop_h = int(width / target_ratio)
            x = 0
            y = (height - crop_h) // 2

        return f"crop={crop_w}:{crop_h}:{x}:{y}"
