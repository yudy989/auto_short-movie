# auto_short-movie

長尺インタビュー動画から縦型ショート動画を自動生成するシステム。  
対象チャンネル: **Shikisai / 起業家インタビュー動画**

---

## 機能（Phase 1）

| ステップ | 内容 |
|----------|------|
| 音声抽出 | ffmpeg で WAV (16kHz mono) を抽出 |
| 文字起こし | Whisper large-v3 で日本語を SRT + JSON に変換 |
| 無音カット | 0.4 秒以上の無音を検出・カット（前後 0.05 秒の余白を保持） |
| 字幕生成 | 白文字 + 黒縁取り 4px の ASS 字幕（意味単位改行） |
| 縦動画出力 | 9:16 (1080×1920) クロップ + 字幕焼き込み |

---

## ディレクトリ構成

```
auto_short-movie/
  input/          ← 元動画を配置（mp4 / mov）
  output/         ← 最終縦動画
  temp/           ← 中間ファイル（音声・カット済み動画）
  transcripts/    ← 文字起こし（SRT / JSON）
  segments/       ← 無音カット情報 JSON
  subtitles/      ← ASS 字幕ファイル
  logs/           ← 処理ログ・レポート JSON
  config/
    config.yaml   ← 設定ファイル
  src/
    utils.py
    audio_extractor.py
    transcriber.py
    silence_cutter.py
    caption_generator.py
    video_composer.py
    reporter.py
  main.py
  requirements.txt
```

---

## セットアップ

### Mac（MacBook Pro 2017 など Intel Mac）

#### 1. Homebrew をインストール（未インストールの場合）

```bash
/bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
```

#### 2. ffmpeg をインストール

```bash
brew install ffmpeg
```

#### 3. Python パッケージをインストール

```bash
pip install openai-whisper torch PyYAML
```

> ヒラギノフォントは Mac 標準搭載のため、追加インストール不要です。

#### 4. 動作確認

```bash
ffmpeg -version        # ffmpeg が使えるか確認
python -c "import whisper; print('OK')"
```

---

### Linux（Ubuntu / Debian）

#### 1. システム依存パッケージ

```bash
sudo apt-get install ffmpeg fonts-noto-cjk
```

#### 2. Python パッケージ

```bash
pip install -r requirements.txt
```

#### 3. フォント確認

```bash
fc-list :lang=ja | grep -i noto
```

`Noto Sans CJK JP` が表示されれば OK。

---

### Whisper モデルのダウンロードについて

初回実行時に自動でダウンロードされます（ネット接続が必要）。

| モデル | サイズ | 処理速度（CPU目安） | 推奨環境 |
|--------|--------|--------------------|----|
| **small**（デフォルト） | 461MB | 30〜60分/1時間動画 | **MacBook Pro 2017** |
| medium | 1.5GB | 2〜3時間/1時間動画 | Intel Mac / Linux CPU |
| large-v3 | 3GB | 5〜10時間/1時間動画 | GPU 推奨 / M1〜M3 Mac |

---

## 実行方法

### input/ フォルダ内の全動画を処理

```bash
python main.py
```

### 特定の動画を指定

```bash
python main.py path/to/interview.mp4
python main.py input/video1.mp4 input/video2.mov
```

### 出力先

| 出力物 | 場所 |
|--------|------|
| 縦動画 | `output/YYYYMMDD_{動画名}_vertical.mp4` |
| 文字起こし SRT | `transcripts/{動画名}.srt` |
| 文字起こし JSON | `transcripts/{動画名}.json` |
| 無音カット情報 | `segments/{動画名}_cut_segments.json` |
| 字幕ファイル | `subtitles/{動画名}.ass` |
| 処理ログ | `logs/process_YYYYMMDD_HHMMSS.log` |
| 処理レポート | `logs/report_YYYYMMDD_HHMMSS.json` |

---

## 設定変更

`config/config.yaml` を編集してください。主な設定値:

```yaml
whisper_model: "large-v3"     # large-v3 / medium / small
silence_threshold_sec: 0.4    # 無音カット閾値（秒）
caption_max_chars_per_line: 17 # 字幕の1行最大文字数
caption_font: "Noto Sans CJK JP"
```

---

## 再実行時の挙動

各ステップは成果物が残っていれば **自動スキップ** します。

- Whisper の文字起こし済み（`transcripts/*.json`）→ スキップ
- 無音カット済み（`temp/*_cut.mp4`）→ スキップ
- 字幕生成済み（`subtitles/*.ass`）→ スキップ

最初から再実行したい場合は対象ファイルを削除してください。

---

## ロードマップ

### Phase 2（半自動化）

- [ ] 意味ブロック分解（Claude API）
- [ ] ショート候補抽出・スコアリング（40〜80 秒の完結区間）
- [ ] タイトル生成（問題提起型・断言型・気づき型の 3 形式）
- [ ] タイトルテロップ自動生成（黄背景キャッチコピー＋黒背景ゲスト名）
- [ ] 候補一覧 JSON 出力

### Phase 3（高度化）

- [ ] 画面切り替え・ズーム自動適用（ffmpeg zoompan フィルタ）
- [ ] 顔追従クロップ（OpenCV）
- [ ] Premiere Pro / XML 連携

---

## テロップスタイル仕様

| 項目 | 値 |
|------|----|
| フォント | Noto Sans CJK JP Bold |
| 文字色 | 白 #FFFFFF |
| 縁取り | 黒 #000000 / 4px |
| 背景 | なし（透過） |
| 配置 | 画面下部・中央揃え |
| 最大行数 | 2行 |
| 1行最大文字数 | 17文字（configで変更可） |
| 改行基準 | 句読点 > 助詞/助動詞 > 文字数（意味単位優先） |

---

## トラブルシューティング

**ffmpeg が見つからない**  
→ `sudo apt-get install ffmpeg` でインストール

**フォントが適用されない**  
→ `fc-list :lang=ja` でフォント名を確認し `config.yaml` の `caption_font` を合わせる

**Whisper が遅い**  
→ GPU + CUDA 対応 PyTorch をインストールするか、`whisper_model: "medium"` に変更する

**文字起こしが不正確**  
→ `transcripts/{動画名}.json` を直接編集して再実行（文字起こしステップはスキップされる）
