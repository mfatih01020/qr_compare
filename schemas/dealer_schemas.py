# -*- coding: utf-8 -*-
"""
Bayi Yönetimi & Lisans İşlemleri İçin İstek Doğrulama Şemaları.
"""
from typing import Any, Dict
from schemas.base import BaseSchema, Field

class DealerCreateSchema(BaseSchema):
    bayi_adi = Field(str, required=True, min_length=2, max_length=150)
    bkst_kullanici = Field(str, required=True, min_length=3, max_length=50)
    bkst_sifre = Field(str, required=True, min_length=1, max_length=100)
    gln_no = Field(str, required=False, max_length=30)
    il = Field(str, required=False, max_length=50)
    ilce = Field(str, required=False, max_length=50)
    telefon = Field(str, required=False, max_length=20)
    durum = Field(str, required=False, default="AKTIF")
    lisans_suresi_gun = Field(int, required=False)
    lisans_bitis_tarihi = Field(str, required=False)

class DealerApproveSchema(BaseSchema):
    bildirim_id = Field((int, str), required=True)
    bayi_kodu = Field(str, required=True)
    lisans_bitis = Field(str, required=False)
    lisans_bitis_tarihi = Field(str, required=False)

    @classmethod
    def validate(cls, data: Any) -> Dict[str, Any]:
        res = super().validate(data)
        val = res.get('lisans_bitis_tarihi') or res.get('lisans_bitis')
        if val:
            v_str = str(val).strip()
            res['lisans_bitis_tarihi'] = v_str
            res['lisans_bitis'] = v_str
        return res
