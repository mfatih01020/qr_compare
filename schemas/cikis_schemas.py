# -*- coding: utf-8 -*-
"""
Çıkış & Karekod İşlemleri İçin İstek Doğrulama Şemaları.
"""
from schemas.base import BaseSchema, Field

class KarekodCikisSchema(BaseSchema):
    karekod = Field(str, required=True, max_length=500)
    alici_tc = Field(str, required=False, max_length=11)
    alici_ad_soyad = Field(str, required=False, max_length=150)
    belge_no = Field(str, required=False, max_length=50)
    fatura_no = Field(str, required=False, max_length=50)

class TopluKarekodCikisSchema(BaseSchema):
    karekodlar = Field(list, required=True)
    alici_tc = Field(str, required=False, max_length=11)
    alici_ad_soyad = Field(str, required=False, max_length=150)
    cikis_turu = Field(str, required=False, default="SATIS")
