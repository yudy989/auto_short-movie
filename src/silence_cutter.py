"""
無音カットモジュール
ffmpeg silencedetect フィルタで無音区間を検出し、指定閾値以上の無音をカットする。
前後に padding_sec の余白を残す。

Phase 3 拡張ポイント:
  - 言い直し区間の検出（Whisper の no_speech_prob を活用）
  - スコアに応じたカット閾値の動的調整
"""

import json
import re
import subprocess
import logging
from pathlib import Path
from datetime import datetime


class SilenceCutter:
    def __init__(self, config: dict, logger: logging.Logger):
        self.config = config
        self.logger = logger
        self.temp_dir = Path("temp")
        self.segments_dir = Path("segments")

        self.threshold_sec = config.get("silence_threshold_sec", 0.4)
        self.padding_sec = config.get("silence_padding_sec", 0.05)
        self.noise_db = config.get("silence_noise_db", -30)

    # ------------------------------------------------------------------
    # Public
    # ------------------------------------------------------------------

    def cut(self, video_path: Path, audio_path: Path, transcript_segments: list) -> dict:
        """無音区間をカットした動画と、調整済み字幕セグメントを返す。

        Returns
        -------
        dict:
            video_path: Path        カット済み動画
            segments_path: Path     セグメント情報 JSON
            kept_segments: list     保持区間リスト [(start, end), ...]
            adjusted_segments: list 新タイムコード付き字幕セグメント
        """
        cut_video_path = self.temp_dir / f"{video_path.stem}_cut.mp4"
        segments_path = self.segments_dir / f"{video_path.stem}_cut_segments.json"

        if cut_video_path.exists() and segments_path.exists():
            self.logger.info(f"[SilenceCutter] スキップ（既存）: {cut_video_path.name}")
            with open(segments_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            return {
                "video_path": cut_video_path,
                "segments_path": segments_path,
                "kept_segments": [(s["start"], s["end"]) for s in data["kept_segments"]],
                "adjusted_segments": data["adjusted_segments"],
            }

        # 無音検出
        self.logger.info(f"[SilenceCutter] 無音検出中: {audio_path.name}")
        silence_regions = self._detect_silence(audio_path)
        self.logger.info(
            f"[SilenceCutter] 検出された無音区間: {len(silence_regions)} 箇所"
        )

        duration = self._get_duration(video_path)
        kept_segments = self._calc_kept_segments(silence_regions, duration)
        self.logger.info(f"[SilenceCutter] 保持セグメント数: {len(kept_segments)}")

        # 動画カット
        self._apply_cuts(video_path, kept_segments, cut_video_path)

        # 字幕タイムコード調整
        adjusted_segments = self._adjust_timecodes(transcript_segments, kept_segments)

        # セグメント情報 JSON 保存
        total_silence = sum(e - s for s, e in silence_regions)
        data = {
            "video_name": video_path.stem,
            "timestamp": datetime.now().isoformat(),
            "original_duration_sec": round(duration, 3),
            "silence_removed_sec": round(total_silence, 3),
            "silence_regions": [{"start": s, "end": e} for s, e in silence_regions],
            "kept_segments": [{"start": s, "end": e} for s, e in kept_segments],
            "adjusted_segments": adjusted_segments,
        }
        with open(segments_path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

        self.logger.info(f"[SilenceCutter] カット完了: {cut_video_path.name}")
        return {
            "video_path": cut_video_path,
            "segments_path": segments_path,
            "kept_segments": kept_segments,
            "adjusted_segments": adjusted_segments,
        }

    # ------------------------------------------------------------------
    # 無音検出
    # ------------------------------------------------------------------

    def _detect_silence(self, audio_path: Path) -> list:
        """ffmpeg silencedetect で無音区間 [(start, end), ...] を返す。"""
        cmd = [
            "ffmpeg", "-y",
            "-i", str(audio_path),
            "-af", (
                f"silencedetect=noise={self.noise_db}dB"
                f":d={self.threshold_sec}"
            ),
            "-f", "null", "-",
        ]
        result = subprocess.run(cmd, capture_output=True, text=True)
        stderr = result.stderr

        regions = []
        silence_start = None

        for line in stderr.split("\n"):
            m = re.search(r"silence_start: ([\d.]+)", line)
            if m:
                silence_start = float(m.group(1))
                continue
            m = re.search(r"silence_end: ([\d.]+)", line)
            if m and silence_start is not None:
                silence_end = float(m.group(1))
                regions.append((silence_start, silence_end))
                silence_start = None

        return regions

    # ------------------------------------------------------------------
    # 区間計算
    # ------------------------------------------------------------------

    def _get_duration(self, video_path: Path) -> float:
        """ffprobe で動画の総時間（秒）を取得する。"""
        cmd = [
            "ffprobe", "-v", "quiet",
            "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1",
            str(video_path),
        ]
        result = subprocess.run(cmd, capture_output=True, text=True)
        return float(result.stdout.strip())

    def _calc_kept_segments(self, silence_regions: list, duration: float) -> list:
        """無音区間の前後に padding を付けた保持区間リストを計算する。"""
        if not silence_regions:
            return [(0.0, duration)]

        kept = []
        prev_end = 0.0

        for sil_start, sil_end in silence_regions:
            # カット区間（padding を除いた部分）
            cut_start = sil_start + self.padding_sec
            cut_end = sil_end - self.padding_sec

            # padding が重なる場合はスキップ
            if cut_end - cut_start < 0.05:
                continue

            seg_end = sil_start + self.padding_sec
            if seg_end > prev_end + 0.05:
                kept.append((prev_end, seg_end))

            prev_end = sil_end - self.padding_sec

        # 最後のセグメント
        if duration - prev_end > 0.05:
            kept.append((prev_end, duration))

        return kept

    # ------------------------------------------------------------------
    # 動画カット（ffmpeg）
    # ------------------------------------------------------------------

    def _apply_cuts(self, video_path: Path, kept_segments: list, output_path: Path):
        """保持セグメントを結合してカット済み動画を生成する。"""
        if not kept_segments:
            raise ValueError("保持するセグメントがありません。")

        n = len(kept_segments)
        self.logger.info(f"[SilenceCutter] ffmpeg カット適用中（{n} セグメント）")

        # セグメント数に応じて手法を切り替え
        if n <= 40:
            self._cut_filter_complex(video_path, kept_segments, output_path)
        else:
            self._cut_concat_demuxer(video_path, kept_segments, output_path)

    def _cut_filter_complex(
        self, video_path: Path, kept_segments: list, output_path: Path
    ):
        """filter_complex の trim/concat でカットする（～40 セグメント向け）。"""
        v_parts, a_parts = [], []
        for i, (start, end) in enumerate(kept_segments):
            v_parts.append(
                f"[0:v]trim=start={start:.4f}:end={end:.4f},setpts=PTS-STARTPTS[v{i}]"
            )
            a_parts.append(
                f"[0:a]atrim=start={start:.4f}:end={end:.4f},asetpts=PTS-STARTPTS[a{i}]"
            )

        n = len(kept_segments)
        v_labels = "".join(f"[v{i}]" for i in range(n))
        a_labels = "".join(f"[a{i}]" for i in range(n))

        filter_complex = (
            ";".join(v_parts) + ";"
            + ";".join(a_parts) + ";"
            + f"{v_labels}concat=n={n}:v=1:a=0[outv];"
            + f"{a_labels}concat=n={n}:v=0:a=1[outa]"
        )

        cmd = [
            "ffmpeg", "-y",
            "-i", str(video_path),
            "-filter_complex", filter_complex,
            "-map", "[outv]",
            "-map", "[outa]",
            "-c:v", "libx264", "-preset", "fast",
            "-c:a", "aac",
            str(output_path),
        ]

        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.returncode != 0:
            msg = f"[SilenceCutter] カット失敗: {result.stderr[-2000:]}"
            self.logger.error(msg)
            raise RuntimeError(msg)

    def _cut_concat_demuxer(
        self, video_path: Path, kept_segments: list, output_path: Path
    ):
        """concat demuxer でカットする（セグメント数が多い場合）。"""
        seg_paths = []

        for i, (start, end) in enumerate(kept_segments):
            seg_path = self.temp_dir / f"{video_path.stem}_seg_{i:04d}.mp4"
            seg_paths.append(seg_path)

            cmd = [
                "ffmpeg", "-y",
                "-i", str(video_path),
                "-ss", f"{start:.4f}",
                "-to", f"{end:.4f}",
                "-c:v", "libx264", "-preset", "fast",
                "-c:a", "aac",
                str(seg_path),
            ]
            result = subprocess.run(cmd, capture_output=True, text=True)
            if result.returncode != 0:
                self.logger.warning(
                    f"[SilenceCutter] セグメント {i} 切り出し失敗: "
                    f"{result.stderr[-300:]}"
                )

        list_path = self.temp_dir / f"{video_path.stem}_concat_list.txt"
        with open(list_path, "w") as f:
            for p in seg_paths:
                f.write(f"file '{p.resolve()}'\n")

        cmd = [
            "ffmpeg", "-y",
            "-f", "concat", "-safe", "0",
            "-i", str(list_path),
            "-c", "copy",
            str(output_path),
        ]
        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.returncode != 0:
            msg = f"[SilenceCutter] concat 失敗: {result.stderr[-2000:]}"
            self.logger.error(msg)
            raise RuntimeError(msg)

        # 中間ファイル削除
        for p in seg_paths:
            p.unlink(missing_ok=True)
        list_path.unlink(missing_ok=True)

    # ------------------------------------------------------------------
    # タイムコード調整
    # ------------------------------------------------------------------

    def _adjust_timecodes(
        self, segments: list, kept_segments: list
    ) -> list:
        """字幕セグメントのタイムコードをカット後の時刻に変換する。"""
        adjusted = []
        for seg in segments:
            new_start = self._map_time(seg["start"], kept_segments)
            new_end = self._map_time(seg["end"], kept_segments)

            if new_end <= new_start:
                continue

            adjusted.append({**seg, "start": new_start, "end": new_end})

        return adjusted

    def _map_time(self, original: float, kept_segments: list) -> float:
        """元の時刻をカット後の時刻にマッピングする。

        無音区間内の時刻は最も近い保持セグメントの境界にスナップする。
        """
        accumulated = 0.0
        for seg_start, seg_end in kept_segments:
            if original <= seg_start:
                # 無音区間 → 直前の蓄積時間にスナップ
                return accumulated
            if original <= seg_end:
                return accumulated + (original - seg_start)
            accumulated += seg_end - seg_start
        return accumulated
