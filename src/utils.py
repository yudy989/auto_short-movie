"""
共通ユーティリティ
設定読み込み・ログ設定・ディレクトリ管理・時刻フォーマット
"""

import sys
import platform
import logging
import subprocess
from pathlib import Path
from datetime import datetime

try:
    import yaml
except ImportError:
    yaml = None


DIRECTORIES = [
    "input", "output", "temp", "transcripts",
    "segments", "subtitles", "logs", "config",
]


# ---------------------------------------------------------------------------
# 設定
# ---------------------------------------------------------------------------

def load_config(config_path: str = "config/config.yaml") -> dict:
    """設定ファイルを読み込む。存在しない場合はデフォルト値を返す。"""
    path = Path(config_path)
    if path.exists() and yaml is not None:
        with open(path, "r", encoding="utf-8") as f:
            loaded = yaml.safe_load(f) or {}
        defaults = _default_config()
        defaults.update(loaded)
        return defaults
    return _default_config()


def _default_config() -> dict:
    # Mac の場合はデフォルトを Mac 向けに調整
    is_mac = platform.system() == "Darwin"
    return {
        # Whisper
        # MacBook Pro 2017 (Intel CPU) では small を推奨
        "whisper_model": "small" if is_mac else "large-v3",

        # フィラーカット
        "silence_threshold_sec": 0.4,
        "silence_padding_sec": 0.05,
        "silence_noise_db": -30,

        # テロップ（発話）
        "caption_max_lines": 2,
        "caption_max_chars_per_line": 17,
        # Mac: ヒラギノ（標準搭載）/ Linux: Noto Sans CJK JP
        "caption_font": "Hiragino Kaku Gothic ProN" if is_mac else "Noto Sans CJK JP",
        "caption_fontsize": 72,
        "caption_outline_width": 4,
        "caption_position": "bottom_center",
        "caption_margin_sec": 0.05,

        # タイトルテロップ（Phase 2）
        "title_caption_display_sec": 4.0,
        "title_caption_align": "left",

        # ショート候補（Phase 2）
        "short_min_sec": 40,
        "short_max_sec": 80,
        "short_score_threshold": 3,

        # スコアリング（Phase 2）
        "score_strong_claim": 3,
        "score_problem_raising": 3,
        "score_surprising": 2,
        "score_concrete_data": 2,
        "score_emotion": 1,
        "score_self_contained": 1,
        "score_context_dependent": -1,

        # ズーム（Phase 3）
        "zoom_max_ratio": 1.15,
        "zoom_duration_sec": 0.5,
        "zoom_trigger_score": 2,
        "static_frame_max_sec": 10,

        # 縦動画出力
        "output_width": 1080,
        "output_height": 1920,
        "output_filename_pattern": "{date}_{title}_vertical.mp4",
    }


# ---------------------------------------------------------------------------
# ログ
# ---------------------------------------------------------------------------

def setup_logging(log_dir: str = "logs") -> logging.Logger:
    """ファイル + コンソールへのロガーを設定する。"""
    Path(log_dir).mkdir(parents=True, exist_ok=True)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_file = Path(log_dir) / f"process_{timestamp}.log"

    logger = logging.getLogger("auto_short")
    logger.setLevel(logging.DEBUG)

    fmt = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    fh = logging.FileHandler(log_file, encoding="utf-8")
    fh.setLevel(logging.DEBUG)
    fh.setFormatter(fmt)

    ch = logging.StreamHandler(sys.stdout)
    ch.setLevel(logging.INFO)
    ch.setFormatter(fmt)

    if not logger.handlers:
        logger.addHandler(fh)
        logger.addHandler(ch)

    return logger


# ---------------------------------------------------------------------------
# ディレクトリ
# ---------------------------------------------------------------------------

def ensure_directories():
    """必要なディレクトリをすべて作成する。"""
    for d in DIRECTORIES:
        Path(d).mkdir(parents=True, exist_ok=True)


# ---------------------------------------------------------------------------
# 時刻フォーマット
# ---------------------------------------------------------------------------

def format_ass_timestamp(seconds: float) -> str:
    """秒数を ASS タイムスタンプ形式 H:MM:SS.cc に変換する。"""
    seconds = max(0.0, seconds)
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = int(seconds % 60)
    cs = int(round((seconds % 1) * 100))
    if cs >= 100:
        cs = 99
    return f"{h:01d}:{m:02d}:{s:02d}.{cs:02d}"


def format_srt_timestamp(seconds: float) -> str:
    """秒数を SRT タイムスタンプ形式 HH:MM:SS,mmm に変換する。"""
    seconds = max(0.0, seconds)
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = int(seconds % 60)
    ms = int(round((seconds % 1) * 1000))
    if ms >= 1000:
        ms = 999
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


# ---------------------------------------------------------------------------
# フォント検出
# ---------------------------------------------------------------------------

def detect_japanese_font() -> str:
    """OS に応じて利用可能な日本語フォントを検出して返す。"""

    if platform.system() == "Darwin":
        return _detect_font_mac()
    else:
        return _detect_font_linux()


def _detect_font_mac() -> str:
    """Mac 向けフォント検出（ヒラギノ優先）。"""
    # Mac 標準搭載フォントを優先順に試す
    mac_candidates = [
        "Hiragino Kaku Gothic ProN",
        "HiraginoSans-W6",
        "Hiragino Kaku Gothic Pro",
        "HiraKakuProN-W6",
    ]

    font_dirs = [
        Path("/System/Library/Fonts"),
        Path("/Library/Fonts"),
        Path.home() / "Library/Fonts",
    ]

    for font_name in mac_candidates:
        # フォントファイルの存在チェック（ヒラギノは .ttc）
        for d in font_dirs:
            if not d.exists():
                continue
            for f in d.iterdir():
                if "hiragino" in f.name.lower() or "hiragi" in f.name.lower():
                    return font_name  # ヒラギノが存在すれば返す

    return mac_candidates[0]  # 見つからなくても試みる


def _detect_font_linux() -> str:
    """Linux 向けフォント検出（Noto Sans 優先）。"""
    candidates = [
        "Noto Sans CJK JP",
        "Noto Sans JP",
        "IPAGothic",
        "VL Gothic",
        "TakaoGothic",
    ]

    try:
        result = subprocess.run(
            ["fc-list", ":lang=ja"],
            capture_output=True, text=True, timeout=5
        )
        available = result.stdout.lower()
        for font in candidates:
            if font.lower().replace(" ", "") in available.replace(" ", ""):
                return font
    except Exception:
        pass

    return candidates[0]  # フォールバック
