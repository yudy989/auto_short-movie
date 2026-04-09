"""
レポート出力モジュール
全動画の処理結果をまとめた JSON レポートを logs/ に保存する。

記録内容:
  - 処理成功 / 失敗
  - 入力・出力ファイル名
  - 抽出候補数（Phase 2 以降）
  - エラー内容
"""

import json
import logging
from pathlib import Path
from datetime import datetime


class Reporter:
    def __init__(self, config: dict, logger: logging.Logger):
        self.config = config
        self.logger = logger
        self.logs_dir = Path("logs")

    def generate(self, results: list) -> Path:
        """処理レポートを JSON で保存し、ファイルパスを返す。"""
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        report_path = self.logs_dir / f"report_{timestamp}.json"

        success = sum(1 for r in results if r["success"])
        failure = len(results) - success

        report = {
            "generated_at": datetime.now().isoformat(),
            "summary": {
                "total": len(results),
                "success": success,
                "failure": failure,
            },
            "results": results,
        }

        with open(report_path, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)

        self.logger.info(f"[Reporter] レポート保存: {report_path.name}")
        return report_path
