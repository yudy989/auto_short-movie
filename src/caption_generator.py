"""
字幕生成モジュール
Whisper セグメントから ASS 形式の字幕ファイルを生成する。

テロップ仕様（Shikisai スタイル）:
  - フォント: Noto Sans CJK JP Bold
  - 文字色: 白 (#FFFFFF)
  - 縁取り: 黒 (#000000) 4px
  - 配置: 画面下部・中央揃え
  - 最大 2 行・17 文字/行
  - 改行: 意味単位優先（句読点 > 助詞・助動詞 > 文字数）

Phase 2 拡張ポイント:
  - タイトルテロップ（黄背景キャッチコピー＋黒背景ゲスト名）の追加
  - fugashi / janome を使ったより正確な文節分割
"""

import logging
from pathlib import Path

from src.utils import format_ass_timestamp, detect_japanese_font


# ---------------------------------------------------------------------------
# 日本語改行ロジック
# ---------------------------------------------------------------------------

# 分割優先度 1: 文末記号
_SENTENCE_ENDS = set("。！？…")

# 分割優先度 2: 読点
_CLAUSE_ENDS = set("、")

# 分割優先度 3: 助動詞・接続パターン（長い順に並べる）
_WORD_ENDINGS = [
    "ません", "ました", "ますが", "ますね", "ますよ", "ますか",
    "ます", "でした", "ですが", "ですね", "ですよ", "ですか",
    "です", "けれど", "ながら", "ので", "から", "けど",
    "だが", "だね", "だよ", "だと", "だし",
]

# 分割優先度 4: 格助詞
_PARTICLES = set("はがをにでもとやのへ")


def _find_best_split(text: str, max_chars: int) -> int:
    """意味単位で最適な分割位置（0-indexed, 分割後の最初の文字位置）を返す。

    返す位置は「line1 = text[:pos], line2 = text[pos:]」に対応する。
    分割できない場合は -1 を返す。
    """
    n = len(text)
    # 検索範囲: 全体の 1/3 ～ max_chars の範囲
    lo = max(1, n // 3)
    hi = min(n - 1, max_chars)

    if lo >= hi:
        return -1

    # 1. 文末記号の後
    for i in range(hi, lo - 1, -1):
        if text[i - 1] in _SENTENCE_ENDS:
            return i

    # 2. 読点の後
    for i in range(hi, lo - 1, -1):
        if text[i - 1] in _CLAUSE_ENDS:
            return i

    # 3. 助動詞・接続パターンの後（中央に最も近い位置）
    center = n // 2
    best_pos, best_dist = -1, 10 ** 9
    for ending in _WORD_ENDINGS:
        end_len = len(ending)
        idx = 0
        while True:
            pos = text.find(ending, idx)
            if pos == -1:
                break
            split_pos = pos + end_len
            if lo <= split_pos <= hi:
                dist = abs(split_pos - center)
                if dist < best_dist:
                    best_dist = dist
                    best_pos = split_pos
            idx = pos + 1
    if best_pos != -1:
        return best_pos

    # 4. 格助詞の後
    for i in range(hi, lo - 1, -1):
        if text[i - 1] in _PARTICLES:
            return i

    # 5. フォールバック: 文字数で分割
    return min(max_chars, n // 2 + 1)


def wrap_japanese(text: str, max_chars: int, max_lines: int) -> list:
    """日本語テキストを意味単位で最大 max_lines 行に分割してリストで返す。

    各要素は 1 行分の文字列。
    """
    text = text.strip()
    if not text:
        return []

    if len(text) <= max_chars:
        return [text]

    if max_lines == 1:
        return [text[:max_chars]]

    # 2行に分割
    pos = _find_best_split(text, max_chars)
    if pos <= 0:
        return [text[:max_chars], text[max_chars: max_chars * 2]]

    line1 = text[:pos].strip()
    line2 = text[pos:].strip()

    result = []
    if line1:
        result.append(line1[:max_chars])
    if line2:
        result.append(line2[:max_chars])

    return result[:max_lines]


# ---------------------------------------------------------------------------
# CaptionGenerator
# ---------------------------------------------------------------------------

class CaptionGenerator:
    def __init__(self, config: dict, logger: logging.Logger):
        self.config = config
        self.logger = logger
        self.subtitles_dir = Path("subtitles")

        self.max_lines = config.get("caption_max_lines", 2)
        self.max_chars = config.get("caption_max_chars_per_line", 17)
        self.fontsize = config.get("caption_fontsize", 72)
        self.outline_width = config.get("caption_outline_width", 4)
        self.margin_sec = config.get("caption_margin_sec", 0.05)

        # フォント名（システム検出 or config 指定）
        cfg_font = config.get("caption_font", "")
        self.font_name = cfg_font if cfg_font else detect_japanese_font()

    def generate(self, segments: list, video_name: str) -> Path:
        """字幕ファイル（ASS）を生成してパスを返す。"""
        subtitle_path = self.subtitles_dir / f"{video_name}.ass"

        if subtitle_path.exists():
            self.logger.info(f"[CaptionGenerator] スキップ（既存）: {subtitle_path.name}")
            return subtitle_path

        self.logger.info(
            f"[CaptionGenerator] 字幕生成中: {len(segments)} セグメント"
            f" / フォント: {self.font_name}"
        )

        content = self._build_ass(segments)

        with open(subtitle_path, "w", encoding="utf-8") as f:
            f.write(content)

        self.logger.info(f"[CaptionGenerator] 保存: {subtitle_path.name}")
        return subtitle_path

    # ------------------------------------------------------------------
    # ASS 生成
    # ------------------------------------------------------------------

    def _build_ass(self, segments: list) -> str:
        """ASS 形式の字幕テキストを組み立てる。"""
        # ASS カラー: &HAABBGGRR
        white = "&H00FFFFFF"
        black = "&H00000000"
        transparent = "&H00000000"

        header = (
            "[Script Info]\n"
            "Title: Auto-generated subtitles (Shikisai)\n"
            "ScriptType: v4.00+\n"
            "PlayResX: 1080\n"
            "PlayResY: 1920\n"
            "ScaledBorderAndShadow: yes\n"
            "\n"
            "[V4+ Styles]\n"
            "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, "
            "OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, "
            "ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
            "Alignment, MarginL, MarginR, MarginV, Encoding\n"
            f"Style: Default,{self.font_name},{self.fontsize},"
            f"{white},&H000000FF,{black},{transparent},"
            f"-1,0,0,0,100,100,0,0,1,{self.outline_width},0,"
            f"2,40,40,80,1\n"  # Alignment 2 = BottomCenter
            "\n"
            # Phase 2: タイトルテロップ用スタイルをここに追加
            # Style: TitleTop,...  (黄背景 #FFFF00 / 黒文字)
            # Style: TitleBottom,...  (黒背景 #000000 / 白文字)
            "\n"
            "[Events]\n"
            "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
        )

        event_lines = []
        for seg in segments:
            text = seg["text"].strip()
            if not text:
                continue

            start = max(0.0, seg["start"] - self.margin_sec)
            end = seg["end"] + self.margin_sec
            start_ts = format_ass_timestamp(start)
            end_ts = format_ass_timestamp(end)

            lines = wrap_japanese(text, self.max_chars, self.max_lines)
            ass_text = r"\N".join(lines)

            event_lines.append(
                f"Dialogue: 0,{start_ts},{end_ts},Default,,0,0,0,,{ass_text}"
            )

        return header + "\n".join(event_lines) + "\n"
