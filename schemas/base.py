# Schemas Package
from functools import wraps
from typing import Any, Dict, List, Optional, Type, Tuple, Union
from flask import request, jsonify
from core.exceptions import ValidationError

class Field:
    """Şema alan tanımı ve kural denetleyicisi."""
    def __init__(
        self,
        type_: Any = None,
        required: bool = False,
        default: Any = None,
        min_length: Optional[int] = None,
        max_length: Optional[int] = None
    ):
        self.type_ = type_
        self.required = required
        self.default = default
        self.min_length = min_length
        self.max_length = max_length

    def validate(self, field_name: str, value: Any) -> Any:
        if value is None or (isinstance(value, str) and value.strip() == ""):
            if self.required:
                raise ValidationError(f"'{field_name}' alanı zorunludur.", errors={field_name: "Zorunlu alan"})
            if self.default is not None:
                return self.default() if callable(self.default) else self.default
            return value

        # Tip kontrolü (type_ tek tip veya tuple olabilir)
        if self.type_ is not None:
            if not isinstance(value, self.type_):
                expected = getattr(self.type_, '__name__', str(self.type_))
                actual = type(value).__name__
                raise ValidationError(
                    f"'{field_name}' alanı {expected} tipinde olmalıdır, {actual} verildi.",
                    errors={field_name: f"Beklenen tip: {expected}"}
                )

        # Uzunluk kontrolleri (string, list, dict vs.)
        if hasattr(value, '__len__'):
            val_len = len(value)
            if self.min_length is not None and val_len < self.min_length:
                raise ValidationError(
                    f"'{field_name}' alanı en az {self.min_length} karakter/öğe olmalıdır.",
                    errors={field_name: f"Minimum uzunluk: {self.min_length}"}
                )
            if self.max_length is not None and val_len > self.max_length:
                raise ValidationError(
                    f"'{field_name}' alanı en fazla {self.max_length} karakter/öğe olmalıdır.",
                    errors={field_name: f"Maksimum uzunluk: {self.max_length}"}
                )

        return value

class BaseSchema:
    @classmethod
    def get_fields(cls) -> Dict[str, Field]:
        fields = {}
        for base in reversed(cls.__mro__):
            for attr_name, attr_val in getattr(base, '__dict__', {}).items():
                if isinstance(attr_val, Field):
                    fields[attr_name] = attr_val
        return fields

    @classmethod
    def validate(cls, data: Any) -> Dict[str, Any]:
        if not isinstance(data, dict):
            raise ValidationError("İstek gövdesi geçerli bir JSON nesnesi olmalıdır.")

        result = dict(data)
        schema_fields = cls.get_fields()
        errors = {}

        for field_name, field in schema_fields.items():
            val = data.get(field_name)
            try:
                validated_val = field.validate(field_name, val)
                if validated_val is not None or field_name in data or field.default is not None:
                    result[field_name] = validated_val
            except ValidationError as ve:
                errors.update(ve.errors or {field_name: ve.message})

        if errors:
            raise ValidationError(
                f"Şema doğrulama başarısız: {', '.join(errors.keys())}",
                errors=errors
            )

        return result

def validate_schema(schema_cls: Type[BaseSchema]):
    """
    Flask route dekoratörü: Gelen JSON isteğini şemaya göre doğrular.
    Hatalı veya eksik veri durumunda standart 400 Bad Request döner.
    """
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            if request.method in ('POST', 'PUT', 'PATCH'):
                body = request.get_json(silent=True)
                if body is None:
                    # Content-Type application/json değilse veya boşsa
                    if request.content_length and request.content_length > 0:
                        return jsonify({
                            'success': False,
                            'error': 'Geçersiz veya bozuk JSON verisi gönderildi.',
                            'code': 400
                        }), 400
                    body = {}
                try:
                    cleaned_data = schema_cls.validate(body)
                    request.validated_data = cleaned_data
                except ValidationError as ve:
                    return jsonify({
                        'success': False,
                        'error': ve.message,
                        'details': ve.errors,
                        'code': 400
                    }), 400
                except Exception as e:
                    return jsonify({
                        'success': False,
                        'error': f'Doğrulama hatası: {str(e)}',
                        'code': 400
                    }), 400
            return fn(*args, **kwargs)
        return wrapper
    return decorator
