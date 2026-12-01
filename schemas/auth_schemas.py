from typing import Any, Dict
from schemas.base import BaseSchema, ValidationError

class LoginRequestSchema(BaseSchema):
    @classmethod
    def validate(cls, data: Any) -> Dict[str, Any]:
        super().validate(data)
        username = str(data.get('username') or '').strip()
        password = str(data.get('password') or '').strip()
        if not username or not password:
            raise ValidationError("Kullanıcı adı ve şifre zorunludur.", {
                'username': 'Zorunlu' if not username else '',
                'password': 'Zorunlu' if not password else ''
            })
        if len(username) > 120 or len(password) > 256:
            raise ValidationError("Kullanıcı adı veya şifre izin verilen uzunluk sınırını aşıyor.")
        return {
            'username': username,
            'password': password,
            'address_id': str(data.get('address_id') or '').strip(),
            'cihaz_id': str(data.get('cihaz_id') or '').strip(),
            'cihaz_adi': str(data.get('cihaz_adi') or '').strip(),
            'totp_code': str(data.get('totp_code') or '').strip()
        }

class Admin2FAVerifySchema(BaseSchema):
    @classmethod
    def validate(cls, data: Any) -> Dict[str, Any]:
        super().validate(data)
        code = str(data.get('code') or data.get('totp_code') or '').strip()
        if not code or len(code) < 6:
            raise ValidationError("6 haneli 2FA doğrulama kodu zorunludur.")
        return {'code': code}

class Admin2FASetupSchema(BaseSchema):
    @classmethod
    def validate(cls, data: Any) -> Dict[str, Any]:
        super().validate(data)
        code = str(data.get('code') or '').strip()
        secret = str(data.get('secret') or '').strip()
        if not code or not secret:
            raise ValidationError("Kurulum için gizli anahtar (secret) ve onay kodu gereklidir.")
        return {'code': code, 'secret': secret}
