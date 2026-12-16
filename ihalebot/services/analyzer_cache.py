"""Kategori modeli ve TF-IDF benzerlik indeksi için thread-safe önbellek (OOP).

`POST /sartname/analiz` gibi uç noktaların her istekte 37 MB'lık modeli diskten
okumasını ve tüm ihale veri tabanı üzerinde TF-IDF matrisini sıfırdan kurmasını önler.
"""
from __future__ import annotations

import threading
from pathlib import Path
from typing import Optional

from .. import config, db
from ..analysis.classifier import CategoryModel
from ..analysis.scoring import SimilarityIndex


class AnalyzerCache:
    """Model ve benzerlik indeksini dosya mtime / kayıt sayısına göre önbellekler."""

    def __init__(self):
        self._lock = threading.RLock()
        self._model: Optional[CategoryModel] = None
        self._model_mtime: float = -1.0
        self._model_path: Optional[Path] = None

        self._sim: Optional[SimilarityIndex] = None
        self._sim_by_id: dict[str, dict] = {}
        self._sim_sig: tuple[str, int, str] | None = None

    def get_model(self, model_path: Path | None = None) -> Optional[CategoryModel]:
        path = Path(model_path or (config.MODEL_DIR / "kategori_modeli.joblib"))
        if not path.exists():
            return None
        mtime = path.stat().st_mtime
        with self._lock:
            if self._model is not None and self._model_path == path and self._model_mtime == mtime:
                return self._model
            self._model = CategoryModel.load(path)
            self._model_path = path
            self._model_mtime = mtime
            return self._model

    def get_similarity(self) -> tuple[Optional[SimilarityIndex], dict[str, dict]]:
        db_key = str(Path(config.DB_PATH).resolve())
        with db.connect() as conn:
            row = conn.execute("SELECT COUNT(*) AS n, COALESCE(MAX(guncelleme_zamani), '') AS mx FROM ihaleler").fetchone()
            n, mx = int(row["n"]), str(row["mx"])
            sig = (db_key, n, mx)
            with self._lock:
                if self._sim is not None and self._sim_sig == sig:
                    return self._sim, self._sim_by_id
            if n == 0:
                return None, {}
            records = db.all_ihaleler(conn)

        sim = SimilarityIndex(records)
        by_id = {
            r["id"]: {
                "id": r["id"],
                "baslik": r["baslik"],
                "kurum": r["kurum"],
                "il": r["il"],
                "ihale_turu": r["ihale_turu"],
            }
            for r in records
        }
        with self._lock:
            self._sim = sim
            self._sim_by_id = by_id
            self._sim_sig = sig
        return sim, by_id

    def invalidate(self) -> None:
        with self._lock:
            self._model = None
            self._model_mtime = -1.0
            self._sim = None
            self._sim_by_id = {}
            self._sim_sig = None


analyzer_cache = AnalyzerCache()
