import time
# ==============================================================================
# QR COMPARE & AKILLI STOK SISTEMI - BAKANLIK SERVISI (BKST SERVICE)
# Bakanlık (BKST) oturum, stok sorgulama ve recetesiz satis islemleri
# ==============================================================================

import re
import logging
import requests
from typing import Dict, Any, Optional, Tuple, List

from core.config import AppConfig
from core.exceptions import BKSTNetworkError, BKSTApiError, AuthenticationError

logger = logging.getLogger("qr_compare.bkst")

def validate_bkst_login_response(response_text: str, status_code: int = 200) -> Tuple[bool, str, Dict[str, Any]]:
    """
    Bakanlık (BKST) GetUserInf servis yanıtını doğrular.
    HTML veya geçersiz yanıtlar kesinlikle reddedilir; gevşek metin içi "0" araması kaldırılmıştır.
    Dönüş: (is_success: bool, error_message: str, data: dict)
    """
    if status_code != 200:
        return False, f"Bakanlık servisi HTTP {status_code} hatası döndürdü.", {}

    if not response_text or not response_text.strip():
        return False, "Bakanlık servisinden boş yanıt alındı.", {}

    import json
    clean_txt = response_text.strip()
    lower_txt = clean_txt.lower()
    if "<!doctype" in lower_txt or "<html" in lower_txt or "<head" in lower_txt or "<body" in lower_txt:
        return False, "Bakanlık servisi HTML hata sayfası döndürdü.", {}

    if clean_txt == "0":
        return True, "Giriş başarılı.", {"Result": 0}

    try:
        data = json.loads(clean_txt)
        if isinstance(data, dict):
            res_val = data.get("Result")
            if res_val is not None:
                if str(res_val).strip() in ("0", "True", "true") or res_val is True or res_val == 0:
                    return True, "Giriş başarılı.", data
                else:
                    msg = data.get("Message") or data.get("ErrorMessage") or "Bakanlık kullanıcı adı veya şifreniz hatalı."
                    return False, str(msg), data

            is_success = data.get("IsSuccess")
            if is_success is not None:
                if bool(is_success):
                    return True, "Giriş başarılı.", data
                return False, str(data.get("Message") or "Bakanlık kullanıcı adı veya şifreniz hatalı."), data

            success_flag = data.get("Success")
            if success_flag is not None:
                if bool(success_flag):
                    return True, "Giriş başarılı.", data
                return False, str(data.get("Message") or "Bakanlık kullanıcı adı veya şifreniz hatalı."), data

            if data.get("NameSurname") or data.get("UserName") or data.get("UserId") or data.get("CompanyAddressId"):
                return True, "Giriş başarılı.", data
        elif isinstance(data, (int, bool)) and (data == 0 or data is True):
            return True, "Giriş başarılı.", {"Result": data}
    except Exception as _e_ign:
        logger.debug('Operation notice: %s', _e_ign if '_e_ign' in locals() else 'suppressed')

    return False, "Bakanlık kullanıcı adı veya şifreniz hatalı / Bakanlıkta kaydınız bulunamadı.", {}


def _parse_bkst_error_message(resp_json: Any, default_msg: str = "") -> str:
    """BKST hata yanıtlarından (Data listesi, string, int, bool veya dict) açıklayıcı mesaj üretir."""
    if not isinstance(resp_json, dict):
        return default_msg
    errors = []
    d_val = resp_json.get("Data")
    if isinstance(d_val, list):
        for item_err in d_val:
            if isinstance(item_err, dict):
                msg = str(item_err.get("Message") or "").strip()
                m_data = str(item_err.get("MessageData") or "").strip()
                if msg and m_data:
                    errors.append(f"{msg}: {m_data}")
                elif msg:
                    errors.append(msg)
                elif m_data:
                    errors.append(m_data)
            elif isinstance(item_err, (str, int, float, bool)):
                s_item = str(item_err).strip()
                if s_item:
                    errors.append(s_item)
            elif item_err is not None:
                s_item = str(item_err).strip()
                if s_item:
                    errors.append(s_item)
    elif isinstance(d_val, (str, int, float, bool)):
        s_val = str(d_val).strip()
        if s_val:
            errors.append(s_val)
    elif isinstance(d_val, dict):
        msg = str(d_val.get("Message") or "").strip()
        m_data = str(d_val.get("MessageData") or "").strip()
        if msg and m_data:
            errors.append(f"{msg}: {m_data}")
        elif msg:
            errors.append(msg)
        elif m_data:
            errors.append(m_data)

    errors = [str(e).strip() for e in errors if str(e).strip()]
    if errors:
        return "; ".join(errors)
    return str(resp_json.get("Message") or default_msg)


_parse_gtin_response = _parse_bkst_error_message
_parse_karekod_response = _parse_bkst_error_message


class BKSTService:
    _instance: Optional['BKSTService'] = None
    BASE_URL: str = "https://bkst.tarbil.gov.tr"

    def __init__(self):
        self._config = AppConfig.get_instance()
        self.ssl_verify = self._config.ssl_verify

    @classmethod
    def get_instance(cls) -> 'BKSTService':
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def create_session(self) -> requests.Session:
        """Bakanlik ile iletisim icin standart cookie ve SSL ayarlari olan oturum olusturur."""
        session = requests.Session()
        session.verify = self.ssl_verify
        session.headers.update({
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "Accept": "application/json, text/javascript, */*; q=0.01",
            "X-Requested-With": "XMLHttpRequest"
        })
        return session

    def extract_verification_token(self, html_content: str) -> str:
        """HTML icindeki __RequestVerificationToken degerini yakalar."""
        match = re.search(r'name="__RequestVerificationToken"\s+type="hidden"\s+value="([^"]+)"', html_content)
        return match.group(1) if match else ""

    def login(self, username: str, plain_password: str) -> Tuple[bool, str, Dict[str, Any]]:
        """Bakanlik sistemine giris yapar ve GLN bilgilerini ceker."""
        session = self.create_session()
        try:
            # 1. Ana sayfadan token al
            r_home = session.get(f"{self.BASE_URL}/", timeout=(6, 12))
            token = self.extract_verification_token(r_home.text)

            # 2. Giris istegi gonder
            payload = {
                "UserName": username,
                "Password": plain_password,
                "__RequestVerificationToken": token
            }
            res = session.post(f"{self.BASE_URL}/UserOperation/GetUserInf", data=payload, timeout=(8, 20))
            is_valid, msg, resp_data = validate_bkst_login_response(res.text, res.status_code)
            if not is_valid:
                return False, msg, {}

            # GLN bilgisini al
            r_gln = session.post(f"{self.BASE_URL}/Partial/GetGLN", data={"FirmType": "0", "__RequestVerificationToken": token}, timeout=(6, 15))
            gln_data = r_gln.json() if r_gln.status_code == 200 and r_gln.text.strip() else {}
            if not gln_data and resp_data:
                gln_data = resp_data
            return True, "Bakanlik girisi basarili.", gln_data

        except requests.exceptions.SSLError as e:
            logger.error(f"BKST SSL Dogrulama hatasi: {e}")
            raise BKSTNetworkError("Bakanlik SSL sertifika dogrulamasi basarisiz oldu.") from e
        except requests.exceptions.RequestException as e:
            logger.error(f"BKST baglanti hatasi: {e}")
            raise BKSTNetworkError(f"Bakanlik sunucusuna erisilemiyor: {str(e)}") from e

    def fetch_stock_items(self, session: requests.Session, gln_guid: str) -> List[Dict[str, Any]]:
        """Bayinin Bakanlik uzerindeki guncel stok listesini ceker."""
        try:
            res = session.post(f"{self.BASE_URL}/Main/GetStockList", data={"CompanyAddressId": gln_guid}, timeout=(8, 25))
            if res.status_code == 200:
                js = res.json()
                return js.get("gridData", []) or js.get("data", []) or []
            return []
        except Exception as e:
            logger.error(f"Stock list fetch error: {e}")
            return []

    def accept_received_notification(
        self,
        header_id: str,
        waybill_number: str = "",
        products: Optional[List[Dict[str, Any]]] = None,
        sender_gln: Optional[str] = None,
        username: Optional[str] = None
    ) -> Tuple[bool, str, int]:
        """
        Bakanlık (BKST) MakeCheckInNotification servisini kullanarak gelen mal alımını resmi olarak onaylar ve stoğa kabul eder.
        Dönüş: (is_success: bool, message: str, added_count: int)
        """
        import json
        from datetime import datetime

        session, gln_guid, token, err = get_bkst_authenticated_session()
        if err or not session or not gln_guid:
            return False, f"Bakanlık oturumu açılamadı: {err or 'Geçersiz oturum'}", 0

        # CheckinNotification sayfasından en güncel __RequestVerificationToken değerini al
        try:
            r_page = session.get(f"{self.BASE_URL}/Main/CheckinNotification", verify=self.ssl_verify, timeout=(5, 10))
            if r_page.status_code == 200:
                match = re.search(r'name="__RequestVerificationToken"\s+type="hidden"\s+value="([^"]+)"', r_page.text)
                if match:
                    token = match.group(1)
        except Exception as _e_tok:
            logger.debug(f"Checkin token alma uyarisi: {_e_tok}")

        # Eğer ürün listesi verilmemişse veya boş geldiyse, Bakanlıktan detay kalemlerini çek
        if not products and header_id:
            try:
                r_det = session.post(
                    f"{self.BASE_URL}/Main/GetNotificationDetailList",
                    data={"CompanyAddressId": gln_guid, "HeaderId": header_id, "__RequestVerificationToken": token or ""},
                    verify=self.ssl_verify,
                    timeout=(6, 20)
                )
                if r_det.status_code == 200:
                    jd = r_det.json()
                    products = jd if isinstance(jd, list) else (jd.get("Data", []) if isinstance(jd, dict) else [])
            except Exception as e_fetch:
                logger.warning(f"accept_received_notification detay çekme hatası: {e_fetch}")

        if not products:
            return False, "Kabul edilecek ürün detayı bulunamadı.", 0

        # Başlık ve gönderici bilgilerini gerekirse GetReceivedNotificationList üzerinden tamamla
        doc_no = (waybill_number or "").strip()
        doc_date = ""
        sender_ident = (sender_gln or "").strip()

        if not sender_ident or not doc_no or doc_no == "-" or not doc_date:
            try:
                r_notifs = session.post(
                    f"{self.BASE_URL}/Main/GetReceivedNotificationList",
                    data={
                        "CompanyAddressId": gln_guid,
                        "SenderGln": "",
                        "DocumentNo": doc_no if doc_no and doc_no != "-" else "",
                        "StartDate": "",
                        "EndDate": "",
                        "NotificationType": "",
                        "page": 1,
                        "pageSize": 100,
                        "__RequestVerificationToken": token or ""
                    },
                    verify=self.ssl_verify,
                    timeout=(6, 20)
                )
                if r_notifs.status_code == 200:
                    raw_heads = r_notifs.json().get("Data", []) if isinstance(r_notifs.json(), dict) else []
                    for h in raw_heads:
                        if (str(h.get("HEADERID") or "").strip().lower() == str(header_id).strip().lower()
                                or (doc_no and doc_no != "-" and str(h.get("WAYBILLNUMBER") or "").strip() == doc_no)):
                            if not sender_ident:
                                sender_ident = str(h.get("SENDER") or h.get("SenderGln") or "").strip()
                            if not doc_no or doc_no == "-":
                                doc_no = str(h.get("WAYBILLNUMBER") or "").strip()
                            raw_d = h.get("WAYBILLDATE") or h.get("OPERATIONDATE")
                            if raw_d:
                                doc_date = format_bkst_date(raw_d)
                            break
            except Exception as _e_head:
                logger.debug(f"Header tamamlama sorgusu uyarisi: {_e_head}")

        if not doc_date:
            doc_date = datetime.now().strftime("%d.%m.%Y")
        if not doc_no or doc_no == "-":
            doc_no = f"IRS_{datetime.now().strftime('%Y%m%d%H%M')}"

        # Gönderici Tedarikçi Firmanın StockCompanyAddressId bilgisini bul
        supplier_address_id = ""
        id_tax_no = ""
        if sender_ident:
            try:
                r_firm = session.post(
                    f"{self.BASE_URL}/Partial/GetFirmList",
                    data={"Gln_Pn": sender_ident, "__RequestVerificationToken": token or ""},
                    verify=self.ssl_verify,
                    timeout=(6, 15)
                )
                if r_firm.status_code == 200:
                    f_list = r_firm.json().get("Data", []) if isinstance(r_firm.json(), dict) else []
                    if f_list:
                        supplier_address_id = str(f_list[0].get("StockCompanyAddressId") or "").strip()
                        id_tax_no = str(f_list[0].get("IdTaxNo") or "").strip()
            except Exception as _e_firm:
                logger.warning(f"Firma adresi bulma hatasi: {_e_firm}")

        if not supplier_address_id:
            return False, f"Gönderici firma ({sender_ident or 'Bilinmeyen'}) Bakanlık adres kaydı bulunamadı.", 0

        # Bakanlık Checkin kendoGrid schema formatına göre ürünleri hazırla
        grid_data = []
        for p in products:
            d_state = str(p.get("DETAILSTATE") or p.get("durum") or "").upper()
            if "ALIMA UYGUN DEĞİL" in d_state or "ALIMA UYGUN DEGIL" in d_state:
                continue

            qr = str(p.get("KAREKOD") or p.get("Karekod") or p.get("HAMKAREKOD") or "").strip()
            gtin = str(p.get("BARCODE") or p.get("Gtin / Barkod") or p.get("gtin") or p.get("GTIN") or "").strip()
            if not gtin and qr:
                from services.gs1_parser import parse_gs1_qr
                parsed_qr = parse_gs1_qr(qr)
                if parsed_qr and parsed_qr.get("gtin"):
                    gtin = str(parsed_qr["gtin"]).strip()

            grid_data.append({
                "HEADERSTATE": None,
                "OPERATION": None,
                "BARCODE": gtin,
                "LOTNUMBER": str(p.get("LOTNUMBER") or p.get("Parti Numarası") or p.get("SARJNO") or p.get("LOT") or ""),
                "SERIALNUMBER": str(p.get("SERIALNUMBER") or p.get("Seri Numarası") or p.get("SERINO") or ""),
                "PRODUCTIONDATE": format_bkst_date(p.get("PRODUCTIONDATE") or p.get("Üretim Tarihi") or p.get("URETIMTARIHI")),
                "SKT": format_bkst_date(p.get("SKT") or p.get("Son Kullanma Tarihi") or p.get("EXPIRATIONDATE")),
                "DETAILSTATE": None,
                "OPERATIONDATE": format_bkst_date(p.get("OPERATIONDATE") or doc_date),
                "EXPIRATIONDATE": format_bkst_date(p.get("EXPIRATIONDATE") or p.get("SKT") or p.get("Son Kullanma Tarihi")),
                "KAREKOD": qr,
                "OPERATIONATABLE": None,
                "CARRIERLABEL1": str(p.get("CARRIERLABEL1") or p.get("Palet Numarası") or p.get("PALETNO") or ""),
                "CARRIERLABEL2": str(p.get("CARRIERLABEL2") or p.get("Koli Numarası") or p.get("PAKETNO") or p.get("KOLINO") or ""),
                "BKUStokName": str(p.get("STOCKNAME") or p.get("BKUStokName") or p.get("Ürün Adı") or p.get("URUNADI") or "")
            })

        if not grid_data:
            return False, "Seçilen belgede stoğa kabul edilmeye uygun (ALIMA UYGUN) ürün kalemi bulunamadı veya tüm ürünler daha önce kabul edilmiş.", 0

        # Resmi Bakanlık Mal Alım Bildirimi (MakeCheckInNotification)
        checkin_payload = {
            "OperationType": "1",  # 1: Mal Alım
            "SenderAddress": gln_guid,
            "IdTaxNo": id_tax_no,
            "DocumentNo": doc_no,
            "DocumentDate": doc_date,
            "ReceiverAddress": supplier_address_id,
            "Desc": f"Mal Alım Bildirimi - Belge: {doc_no}",
            "DataSource": json.dumps(grid_data),
            "__RequestVerificationToken": token or ""
        }

        try:
            res = session.post(
                f"{self.BASE_URL}/Main/MakeCheckInNotification",
                data=checkin_payload,
                verify=self.ssl_verify,
                timeout=(10, 45)
            )
        except Exception as e_req:
            logger.error(f"MakeCheckInNotification HTTP hatası: {e_req}")
            return False, f"Bakanlık mal alım sunucusuna bağlanırken hata: {str(e_req)}", 0

        if res.status_code != 200:
            return False, f"Bakanlık sunucusu hata döndürdü (HTTP {res.status_code}): {res.text[:300]}", 0

        try:
            resp_json = res.json()
        except Exception:
            return False, f"Bakanlık sunucusundan geçersiz yanıt alındı: {res.text[:300]}", 0

        # Hata kontrolü ve pozitif başarı doğrulaması
        if resp_json == 1:
            return False, "Bakanlık hatası: Lütfen ürün giriniz.", 0

        if not isinstance(resp_json, dict):
            return False, f"Bakanlık sunucusundan geçersiz yanıt alındı: {res.text[:300]}", 0

        is_success = (
            resp_json.get("Result") is True
            or resp_json.get("IsSuccess") is True
            or resp_json.get("Success") is True
        )

        if not is_success:
            final_err = _parse_bkst_error_message(resp_json, "Bakanlık mal alım bildirimini onaylamadı.")
            return False, final_err, 0

        # BAKANLIK BAŞARIYLA KABUL ETTİ -> Yerel SQLite ve önbellek güncellenir
        from services.stock_service import append_bkst_items_to_db, invalidate_bkst_cache
        from services.dealer_service import get_dealer_bkst_context, read_bkst_credentials

        ctx = get_dealer_bkst_context(username=username)
        storage_username = ctx.get('storage_user') or username
        if not storage_username:
            u_cred, _, _, _ = read_bkst_credentials()
            storage_username = u_cred or "default"

        new_rows = []
        for g_item in grid_data:
            new_rows.append({
                "Koli Numarası": g_item.get("CARRIERLABEL2") or "",
                "Ürün Adı": g_item.get("BKUStokName") or "",
                "Karekod": g_item.get("KAREKOD") or "",
                "tam_karekod": g_item.get("KAREKOD") or "",
                "Gtin Numarası": g_item.get("BARCODE") or "",
                "Gtin / Barkod": g_item.get("BARCODE") or "",
                "gtin": g_item.get("BARCODE") or "",
                "Seri Numarası": g_item.get("SERIALNUMBER") or "",
                "Parti Numarası": g_item.get("LOTNUMBER") or "",
                "Palet Numarası": g_item.get("CARRIERLABEL1") or "",
                "Üretim Tarihi": g_item.get("PRODUCTIONDATE") or "",
                "Son Kullanma Tarihi": g_item.get("EXPIRATIONDATE") or ""
            })

        added_count = append_bkst_items_to_db(
            new_rows,
            username=storage_username,
            gln=gln_guid,
            adres_id=supplier_address_id
        )
        invalidate_bkst_cache(storage_username)

        return True, f"🟢 Bakanlık (BKST) Mal Alım bildirimi başarıyla onaylandı ve {added_count} adet ürün deponuza eklendi.", added_count

    def send_checkout_notification(
        self,
        operation_type: str,
        document_no: str,
        document_date: str,
        receiver_gln: str,
        items: List[Dict[str, Any]],
        description: str = "",
        reason_type: str = "",
        username: Optional[str] = None
    ) -> Tuple[bool, str, int]:
        """
        Bakanlık (BKST) MakeCheckOutNotification servisini kullanarak bayiye çıkış / iade / transfer bildirimini
        resmi olarak Bakanlığa iletir. Kesinlikle sahte veya simüle onay üretmez.
        Dönüş: (is_success: bool, message: str, count: int)
        """
        import json
        from datetime import datetime

        if not items:
            return False, "Bakanlığa bildirilecek ürün listesi boş olamaz.", 0

        session, gln_guid, token, err = get_bkst_authenticated_session()
        if err or not session or not gln_guid:
            return False, f"Bakanlık oturumu açılamadı: {err or 'Geçersiz oturum'}. Lütfen BKST kullanıcı bilgilerinizi kontrol ediniz.", 0

        # CheckoutNotification sayfasından en güncel __RequestVerificationToken değerini al
        try:
            r_page = session.get(f"{self.BASE_URL}/Main/CheckoutNotification", verify=self.ssl_verify, timeout=(5, 10))
            if r_page.status_code == 200:
                match = re.search(r'name="__RequestVerificationToken"\s+type="hidden"\s+value="([^"]+)"', r_page.text)
                if match:
                    token = match.group(1)
        except Exception as _e_tok:
            logger.debug(f"Checkout token alma uyarisi: {_e_tok}")

        doc_no = (document_no or "").strip()
        doc_date = (document_date or "").strip()
        if not doc_date:
            doc_date = datetime.now().strftime("%d.%m.%Y")
        if not doc_no or doc_no == "-":
            doc_no = f"IRS_{datetime.now().strftime('%Y%m%d%H%M')}"

        # Alıcı Firma Bilgilerini GetFirmList üzerinden doğrula/tamamla
        receiver_address_id = ""
        id_tax_no = ""
        receiver_ident = (receiver_gln or "").strip()

        if receiver_ident:
            try:
                is_gln = receiver_ident.isdigit() and len(receiver_ident) == 13
                is_tax = receiver_ident.isdigit() and len(receiver_ident) in (10, 11)
                firm_payload = {
                    "CompanyTitle": "" if (is_gln or is_tax) else receiver_ident,
                    "Gln_Pn": receiver_ident if is_gln else "",
                    "IdTaxNo": receiver_ident if is_tax else "",
                    "__RequestVerificationToken": token or ""
                }
                r_firm = session.post(
                    f"{self.BASE_URL}/Partial/GetFirmList",
                    data=firm_payload,
                    verify=self.ssl_verify,
                    timeout=(6, 15)
                )
                if r_firm.status_code == 200:
                    f_data = r_firm.json()
                    f_list = f_data.get("Data", []) if isinstance(f_data, dict) else (f_data if isinstance(f_data, list) else [])
                    if f_list:
                        receiver_address_id = str(f_list[0].get("StockCompanyAddressId") or f_list[0].get("Id") or "").strip()
                        id_tax_no = str(f_list[0].get("IdTaxNo") or "").strip()
            except Exception as _e_firm:
                logger.warning(f"Alıcı firma adresi bulma hatasi: {_e_firm}")

        # Eğer GetFirmList'ten id gelmediyse ve receiver_ident geçerli bir kimlikse doğrudan kullan
        if not receiver_address_id and receiver_ident:
            receiver_address_id = receiver_ident

        if not receiver_address_id and str(operation_type) not in ('5',):  # 5: Deaktivasyon hariç alıcı zorunludur
            return False, f"Alıcı firma ({receiver_ident or 'Bilinmeyen'}) Bakanlık sisteminde bulunamadı veya GLN adresi geçersiz.", 0

        # Bakanlık CheckOut kendoGrid DataSource şemasına göre ürünleri hazırla
        grid_data = []
        for idx, itm in enumerate(items):
            hk = str(itm.get('karekod') or itm.get('ham_karekod') or itm.get('KAREKOD') or '').strip()
            if not hk:
                continue
            gtin = str(itm.get('barkod') or itm.get('gtin') or itm.get('BARCODE') or '').strip()
            if not gtin and hk:
                from services.gs1_parser import parse_gs1_qr
                parsed_qr = parse_gs1_qr(hk)
                if parsed_qr and parsed_qr.get("gtin"):
                    gtin = str(parsed_qr["gtin"]).strip()

            seri = str(itm.get('seri_no') or itm.get('SERIALNUMBER') or '').strip()
            parti = str(itm.get('parti_no') or itm.get('LOTNUMBER') or '').strip()
            koli = str(itm.get('koli_no') or itm.get('CARRIERLABEL2') or '').strip()
            palet = str(itm.get('palet_no') or itm.get('CARRIERLABEL1') or '').strip()
            skt_val = format_bkst_date(itm.get('skt') or itm.get('EXPIRATIONDATE') or '')
            u_adi = str(itm.get('urun_adi') or itm.get('STOCKNAME') or itm.get('BKUStokName') or 'BKÜ İlaç').strip()

            grid_data.append({
                "HEADERSTATE": None,
                "OPERATION": None,
                "BARCODE": gtin,
                "LOTNUMBER": parti,
                "SERIALNUMBER": seri,
                "PRODUCTIONDATE": None,
                "SKT": skt_val,
                "DETAILSTATE": None,
                "OPERATIONDATE": format_bkst_date(doc_date),
                "EXPIRATIONDATE": skt_val,
                "KAREKOD": hk,
                "OPERATIONATABLE": None,
                "CARRIERLABEL1": palet,
                "CARRIERLABEL2": koli,
                "BKUStokName": u_adi,
                "ROWNUMBER": idx + 1
            })

        if not grid_data:
            return False, "Bakanlığa bildirilecek geçerli ürün/karekod bulunamadı.", 0

        # İşlem türü etiketleri
        op_names = {
            '1': 'Satış (Bayi)',
            '2': 'İade',
            '3': 'İhracat',
            '4': 'Depolar Arası Transfer',
            '5': 'Deaktivasyon'
        }
        op_label = op_names.get(str(operation_type), 'Bayiye Çıkış')

        checkout_payload = {
            "OperationType": str(operation_type),
            "SenderAddress": gln_guid,
            "ReceiverAddress": receiver_address_id,
            "IdTaxNo": id_tax_no,
            "DocumentNo": doc_no,
            "DocumentDate": doc_date,
            "Desc": description or f"{op_label} - Belge: {doc_no}",
            "DataSource": json.dumps(grid_data),
            "__RequestVerificationToken": token or ""
        }
        if reason_type:
            checkout_payload["ReasonType"] = str(reason_type)
            checkout_payload["ReturnCause"] = str(reason_type)
            checkout_payload["DeactivationCause"] = str(reason_type)

        try:
            res = session.post(
                f"{self.BASE_URL}/Main/MakeCheckOutNotification",
                data=checkout_payload,
                verify=self.ssl_verify,
                timeout=(10, 45)
            )
        except Exception as e_req:
            logger.error(f"MakeCheckOutNotification HTTP hatası: {e_req}")
            return False, f"Bakanlık çıkış sunucusuna bağlanırken hata: {str(e_req)}", 0

        if res.status_code != 200:
            return False, f"Bakanlık sunucusu hata döndürdü (HTTP {res.status_code}): {res.text[:300]}", 0

        try:
            resp_json = res.json()
        except Exception:
            return False, f"Bakanlık sunucusundan geçersiz yanıt alındı: {res.text[:300]}", 0

        # Bakanlık Hata Kontrolü ve pozitif başarı doğrulaması
        if resp_json == 1:
            return False, "Bakanlık hatası: Lütfen geçerli ürün kalemleri giriniz.", 0

        if not isinstance(resp_json, dict):
            return False, f"Bakanlık sunucusundan geçersiz yanıt alındı: {res.text[:300]}", 0

        is_success = (
            resp_json.get("Result") is True
            or resp_json.get("IsSuccess") is True
            or resp_json.get("Success") is True
        )

        if not is_success:
            final_err = _parse_bkst_error_message(resp_json, "Bakanlık çıkış bildirimini onaylamadı.")
            return False, final_err, 0

        # BAKANLIK BAŞARIYLA ONAYLADI -> Yerel veritabanı kayıtları güncellenir
        now_str = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        try:
            from core.database import DATABASE_PATH
            import sqlite3
            conn = sqlite3.connect(DATABASE_PATH, timeout=15.0)
            c = conn.cursor()
            for itm in grid_data:
                hk = itm["KAREKOD"]
                c.execute("""
                    INSERT INTO cikis_kayitlari (
                        tarih, urun_adi, barkod, koli_no, seri_no, parti_no, palet_no,
                        skt, ham_karekod, kullanici_adi, bayi_kodu, sync_durum,
                        cihaz_adi, cihaz_id, silindi
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'BEKLIYOR', ?, ?, 1)
                """, (
                    now_str, itm["BKUStokName"], itm["BARCODE"], itm["CARRIERLABEL2"],
                    itm["SERIALNUMBER"], itm["LOTNUMBER"], itm["CARRIERLABEL1"],
                    itm["SKT"], hk, username or "default", username or "bayi_1",
                    f"{op_label}: {receiver_ident or receiver_address_id}", doc_no
                ))
                c.execute("""
                    INSERT INTO satis_arsivi (
                        tarih, urun_adi, barkod, koli_no, seri_no, parti_no, palet_no,
                        skt, ham_karekod, kullanici_adi, durum, bayi_kodu, sync_durum, cihaz_adi
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'BEKLIYOR', ?)
                """, (
                    now_str, itm["BKUStokName"], itm["BARCODE"], itm["CARRIERLABEL2"],
                    itm["SERIALNUMBER"], itm["LOTNUMBER"], itm["CARRIERLABEL1"],
                    itm["SKT"], hk, username or "default", f"BKST {op_label} - Belge: {doc_no}",
                    username or "bayi_1", f"Belge: {doc_no} / {doc_date}"
                ))
            conn.commit()
            conn.close()
        except Exception as e_db:
            logger.error(f"Yerel çıkış veritabanı kayıt hatası: {e_db}")

        return True, f"🟢 BAŞARILI! Bakanlık BKST sistemine {len(grid_data)} adet ürün için '{op_label}' bildirimi resmi olarak tamamlandı.", len(grid_data)



def format_bkst_date(val) -> str:
    if not val:
        return ""
    val_str = str(val).strip()
    if "/Date(" in val_str:
        try:
            m = re.search(r"\d+", val_str)
            if m:
                ts = int(m.group(0)) / 1000.0
                from datetime import datetime
                return datetime.fromtimestamp(ts).strftime("%d.%m.%Y")
        except Exception as _e_ign:
            logger.debug("Date parse notice: %s", _e_ign)
    if "T" in val_str:
        try:
            from datetime import datetime
            dt = datetime.fromisoformat(val_str.replace("Z", "+00:00"))
            return dt.strftime("%d.%m.%Y")
        except Exception as _e_ign:
            logger.debug("Date parse notice: %s", _e_ign)
    for fmt in ("%d.%m.%Y", "%Y-%m-%d", "%d/%m/%Y"):
        try:
            from datetime import datetime
            return datetime.strptime(val_str.split()[0], fmt).strftime("%d.%m.%Y")
        except Exception:
            continue
    return val_str


def get_bkst_authenticated_session():
    """Bakanlık (BKST) oturumu açar veya önbellekteki canlı oturumu döndürür."""
    from app import read_bkst_credentials, _bkst_session_lock, _bkst_session_cache, SSL_VERIFY
    username, password, address_id, api_key = read_bkst_credentials()
    if not username or not password:
        return None, None, None, "Kullanıcı adı veya şifre bulunamadı."

    now = time.monotonic()
    with _bkst_session_lock:
        if (_bkst_session_cache.get("session") is not None
            and _bkst_session_cache.get("gln")
            and _bkst_session_cache.get("user") == username
            and (now - _bkst_session_cache.get("ts", 0) < 300)):
            return _bkst_session_cache["session"], _bkst_session_cache["gln"], _bkst_session_cache["token2"], None

    import requests
    import urllib3
    import re
    urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

    session = requests.Session()
    session.headers.update({
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Accept": "*/*",
        "X-Requested-With": "XMLHttpRequest"
    })
    if api_key:
        session.headers.update({"Authorization": f"Bearer {api_key}", "Key": api_key})

    try:
        r_home = session.get("https://bkst.tarbil.gov.tr/", verify=SSL_VERIFY, timeout=(5, 10))
        token_match = re.search(r'name="__RequestVerificationToken"\s+type="hidden"\s+value="([^"]+)"', r_home.text)
        token1 = token_match.group(1) if token_match else ""

        login_payload = {"tcNo": username, "sifre": password, "__RequestVerificationToken": token1}
        res_login = session.post("https://bkst.tarbil.gov.tr/UserOperation/GetUserInf", data=login_payload, verify=SSL_VERIFY, timeout=(5, 15))
        is_ok, msg, _ = validate_bkst_login_response(res_login.text, res_login.status_code)
        if not is_ok:
            return None, None, None, msg or "Bakanlık kullanıcı adı veya şifreniz hatalı."

        r_stock_page = session.get("https://bkst.tarbil.gov.tr/Main/StockList", verify=SSL_VERIFY, timeout=(5, 10))
        token2_match = re.search(r'name="__RequestVerificationToken"\s+type="hidden"\s+value="([^"]+)"', r_stock_page.text)
        token2 = token2_match.group(1) if token2_match else token1

        gln_guid = address_id or ""
        try:
            r_gln = session.post("https://bkst.tarbil.gov.tr/Partial/GetGLN", data={"FirmType": "0", "__RequestVerificationToken": token2}, verify=SSL_VERIFY, timeout=(5, 10))
            if r_gln.status_code == 200:
                gln_data = r_gln.json()
                if isinstance(gln_data, list) and len(gln_data) > 0:
                    val = str(gln_data[0].get("Value") or "").strip()
                    if val and len(val) >= 32 and '-' in val:
                        gln_guid = val
        except Exception as _e_ign:
            logger.debug('Operation notice: %s', _e_ign if '_e_ign' in locals() else 'suppressed')

        # GUID Format Doğrulama: Bakanlık CompanyAddressId kesinlikle GUID formatında (32 hane + 4 tire) olmalıdır
        if not gln_guid or len(gln_guid) < 32 or '-' not in gln_guid:
            from services.dealer_service import get_system_setting
            for k in ("bkst_address_id", "bkst_adres_id"):
                cand = get_system_setting(k, "").strip()
                if cand and len(cand) >= 32 and '-' in cand:
                    gln_guid = cand
                    break

        with _bkst_session_lock:
            _bkst_session_cache["session"] = session
            _bkst_session_cache["gln"] = gln_guid
            _bkst_session_cache["token2"] = token2
            _bkst_session_cache["user"] = username
            _bkst_session_cache["ts"] = now

        return session, gln_guid, token2, None
    except Exception as e:
        return None, None, None, str(e)
