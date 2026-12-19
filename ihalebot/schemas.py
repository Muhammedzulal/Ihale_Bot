"""FastAPI ve servis katmanı için Pydantic veri şemaları."""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field


class RegisterRequest(BaseModel):
    ad: str = Field(..., min_length=2, max_length=120, description="Şirket ünvanı")
    eposta: str = Field(..., min_length=5, max_length=120, description="Giriş e-postası")
    sifre: str = Field(..., min_length=6, max_length=128, description="Şifre (en az 6 karakter)")
    vergi_no: Optional[str] = Field(None, max_length=20)
    iller: list[str] = Field(default_factory=list)
    turler: list[str] = Field(default_factory=list)
    kategoriler: list[str] = Field(default_factory=list)
    anahtar_kelimeler: list[str] = Field(default_factory=list)
    belgeler: list[str] = Field(default_factory=list)
    max_is_deneyim_orani: int = Field(50, ge=0, le=100)
    yerli_istekli: bool = True
    numune_verebilir: bool = True
    mali_yeterlik_var: bool = True
    max_risk: int = Field(80, ge=0, le=100)
    telegram_chat_id: Optional[str] = None
    bildirim_eposta: Optional[str] = None


class LoginRequest(BaseModel):
    eposta: str = Field(..., min_length=5, max_length=120)
    sifre: str = Field(..., min_length=1, max_length=128)


class ProfileUpdateRequest(BaseModel):
    ad: Optional[str] = Field(None, min_length=2, max_length=120)
    vergi_no: Optional[str] = Field(None, max_length=20)
    iller: Optional[list[str]] = None
    turler: Optional[list[str]] = None
    kategoriler: Optional[list[str]] = None
    anahtar_kelimeler: Optional[list[str]] = None
    belgeler: Optional[list[str]] = None
    max_is_deneyim_orani: Optional[int] = Field(None, ge=0, le=100)
    yerli_istekli: Optional[bool] = None
    numune_verebilir: Optional[bool] = None
    mali_yeterlik_var: Optional[bool] = None
    max_risk: Optional[int] = Field(None, ge=0, le=100)
    telegram_chat_id: Optional[str] = None
    bildirim_eposta: Optional[str] = None


class TrackingRequest(BaseModel):
    ihale_id: str = Field(..., min_length=1)
    durum: Literal[
        "inceleniyor", "hazirlaniyor", "teklif_verildi",
        "katilinmayacak", "kazanildi", "kaybedildi",
    ] = "inceleniyor"
    notlar: str = Field("", max_length=2000)


class RuleCreateRequest(BaseModel):
    ad: str = Field(..., min_length=2, max_length=120)
    anahtar_kelimeler: list[str] = Field(default_factory=list)
    iller: list[str] = Field(default_factory=list)
    turler: list[str] = Field(default_factory=list)
    kategoriler: list[str] = Field(default_factory=list)
    max_risk: int = Field(100, ge=0, le=100)
    min_uygunluk: int = Field(50, ge=0, le=100)
    kanallar: list[Literal["telegram", "email"]] = Field(default_factory=lambda: ["telegram"])
    aktif: bool = True


class RuleUpdateRequest(BaseModel):
    ad: Optional[str] = Field(None, min_length=2, max_length=120)
    anahtar_kelimeler: Optional[list[str]] = None
    iller: Optional[list[str]] = None
    turler: Optional[list[str]] = None
    kategoriler: Optional[list[str]] = None
    max_risk: Optional[int] = Field(None, ge=0, le=100)
    min_uygunluk: Optional[int] = Field(None, ge=0, le=100)
    kanallar: Optional[list[Literal["telegram", "email"]]] = None
    aktif: Optional[bool] = None


class AnomalyFeedbackRequest(BaseModel):
    etiket: Literal["gercek_anomali", "normal"]
    aciklama: str = Field("", max_length=500)


class TextAnalyzeRequest(BaseModel):
    metin: str = Field(..., min_length=20, max_length=500_000, description="Analiz edilecek şartname veya ilan metni")
    baslik: str = Field("Yapıştırılan Metin", max_length=240)


class UrlAnalyzeRequest(BaseModel):
    url: str = Field(..., min_length=10, max_length=1000, description="PDF, DOCX, HTML veya TXT dosya bağlantısı")
    ocr: bool = True

