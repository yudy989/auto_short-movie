#!/usr/bin/env python3
"""
ショート動画自動生成システム - メインエントリポイント
対象チャンネル: Shikisai / 起業家インタビュー動画

使い方:
  python main.py                    # input/ 内の全動画を処理
  python main.py path/to/video.mp4  # 特定の動画を処理

Phase 1: 音声抽出 → Whisper 文字起こし → 無音カット → 字幕生成 → 縦動画合成
Phase 2 拡張ポイント（コメント参照）:
  - 意味ブロック分解（Claude API）
  - ショート候補抽出・スコアリング
  - タイトル生成（問題提起型・断言型・気づき型）
  - タイトルテロップ自動生成
Phase 3 拡張ポイント（コメント参照）:
  - 画面切り替え・ズーム（ffmpeg zoompan）
  - 顔追従クロップ（OpenCV）
  - Premiere Pro XML 連携
"""

import sys
import os
import logging
from pathlib import Path
from datetime import datetime

# main.py の場所を基準にカレントディレクトリを固定する
# → どこから実行しても input/ output/ 等が正しく参照される
os.chdir(Path(__file__).parent)
sys.path.insert(0, str(Path(__file__).parent))

from src.utils import load_config, setup_logging, ensure_directories
from src.audio_extractor import AudioExtractor
from src.transcriber import Transcriber
from src.silence_cutter import SilenceCutter
from src.caption_generator import CaptionGenerator
from src.video_composer import VideoComposer
from src.reporter import Reporter

# Phase 2 拡張ポイント:
# from src.segment_analyzer import SegmentAnalyzer   # 意味ブロック分解 (Claude API)
# from src.short_selector import ShortSelector        # ショート候補抽出・スコアリング
# from src.title_generator import TitleGenerator      # タイトル生成（3形式）
# from src.title_caption import TitleCaptionGenerator # タイトルテロップ生成

# Phase 3 拡張ポイント:
# from src.zoom_controller import ZoomController      # ズーム・画面切り替え
# from src.face_tracker import FaceTracker            # 顔追従クロップ (OpenCV)
# from src.premiere_exporter import PremiereExporter  # Premiere Pro XML 連携


def process_video(video_path: Path, config: dict, logger: logging.Logger) -> dict:
    """1 本の動画を Phase 1 パイプラインで処理する。

    Returns
    -------
    dict: 処理結果（success, outputs, errors 等）
    """
    video_name = video_path.stem
    logger.info(f"{'=' * 60}")
    logger.info(f"処理開始: {video_path.name}")
    logger.info(f"{'=' * 60}")

    result = {
        "input_file": str(video_path),
        "video_name": video_name,
        "success": False,
        "outputs": {},
        "errors": [],
        "started_at": datetime.now().isoformat(),
        "finished_at": None,
    }

    try:
        # ── Step 1: 音声抽出 ──────────────────────────────────────
        extractor = AudioExtractor(config, logger)
        audio_path = extractor.extract(video_path)
        result["outputs"]["audio"] = str(audio_path)

        # ── Step 2: 文字起こし（Whisper） ────────────────────────
        transcriber = Transcriber(config, logger)
        transcript = transcriber.transcribe(audio_path, video_name)
        result["outputs"]["transcript_srt"] = str(transcript["srt_path"])
        result["outputs"]["transcript_json"] = str(transcript["json_path"])

        # ── Step 3: 無音カット ───────────────────────────────────
        cutter = SilenceCutter(config, logger)
        cut_result = cutter.cut(video_path, audio_path, transcript["segments"])
        result["outputs"]["cut_video"] = str(cut_result["video_path"])
        result["outputs"]["cut_segments_json"] = str(cut_result["segments_path"])

        # ── Step 4: 字幕生成（ASS） ──────────────────────────────
        caption_gen = CaptionGenerator(config, logger)
        subtitle_path = caption_gen.generate(
            cut_result["adjusted_segments"], video_name
        )
        result["outputs"]["subtitle"] = str(subtitle_path)

        # ── Step 5: 縦動画合成（9:16） ───────────────────────────
        composer = VideoComposer(config, logger)
        output_path = composer.compose(
            cut_result["video_path"], subtitle_path, video_name
        )
        result["outputs"]["final_video"] = str(output_path)

        # Phase 2 拡張ポイント: ─────────────────────────────────
        # analyzer = SegmentAnalyzer(config, logger)
        # blocks = analyzer.analyze(transcript["segments"], video_name)
        # result["outputs"]["segment_blocks"] = str(blocks["json_path"])
        #
        # selector = ShortSelector(config, logger)
        # candidates = selector.select(blocks["blocks"], cut_result["video_path"])
        # result["outputs"]["short_candidates"] = str(candidates["json_path"])
        # result["candidate_count"] = len(candidates["candidates"])
        #
        # title_gen = TitleGenerator(config, logger)
        # titles = title_gen.generate(candidates["candidates"], video_name)
        # result["outputs"]["titles"] = str(titles["json_path"])

        result["success"] = True
        logger.info(f"処理完了: {video_path.name} → {output_path.name}")

    except Exception as exc:
        logger.error(f"処理エラー ({video_path.name}): {exc}", exc_info=True)
        result["errors"].append(str(exc))

    finally:
        result["finished_at"] = datetime.now().isoformat()

    return result


def collect_input_videos(args: list) -> list:
    """コマンドライン引数または input/ フォルダから動画ファイルを収集する。"""
    if args:
        paths = []
        for arg in args:
            p = Path(arg)
            if p.exists() and p.suffix.lower() in {".mp4", ".mov"}:
                paths.append(p)
            else:
                print(f"[警告] ファイルが見つからないかサポート外の形式: {arg}")
        return paths

    input_dir = Path("input")
    return sorted(
        input_dir.glob("*.mp4")
    ) + sorted(input_dir.glob("*.mov"))


def main():
    config = load_config()
    logger = setup_logging()
    ensure_directories()

    logger.info("ショート動画自動生成システム 起動（Phase 1）")

    video_files = collect_input_videos(sys.argv[1:])

    if not video_files:
        logger.warning(
            "処理対象の動画が見つかりません。\n"
            "  input/ フォルダに mp4 または mov ファイルを配置してください。\n"
            "  または: python main.py path/to/video.mp4"
        )
        sys.exit(0)

    logger.info(f"{len(video_files)} 本の動画を処理します")

    results = []
    for video_path in video_files:
        result = process_video(video_path, config, logger)
        results.append(result)

    # レポート出力
    reporter = Reporter(config, logger)
    report_path = reporter.generate(results)

    # サマリー
    success = sum(1 for r in results if r["success"])
    logger.info(f"{'=' * 60}")
    logger.info(f"完了: {success}/{len(results)} 本成功")
    logger.info(f"レポート: {report_path}")
    logger.info(f"{'=' * 60}")


if __name__ == "__main__":
    main()
