# -*- coding: utf-8 -*-
"""
Bitki Koruma Ürünleri (BKU) Bilgi Tabanı
"""

PESTICIDE_KNOWLEDGE_BASE = [
    {
        'keywords': ['taldex', 'helim', 'metadex', 'metaldehyde', 'pelet', 'pellet', 'salyangoz'],
        'urun_grubu': 'Molluskisit (Salyangoz ve Sümüklü Böcek Yemi)',
        'etken_madde': 'Metaldehyde (%5 Granül Yem / Pellet)',
        'hedef_zararlilar': 'Salyangozlar (Helix spp.), Sümüklü Böcekler (Agriolimax agrestis, Arion spp.)',
        'en_yuksek_doz_birim': 'kg/Dekar',
        'maksimum_dozaj': 'Maksimum 5 kg / Dekar',
        'dozaj_detay': 'Salyangozlar ve Sümüklü Böcekler: 5.0 kg / Dekar (Kültür Bitkileri)',
        'uygulama_zamani': 'Yağıştan veya sulamadan sonra akşam saatlerinde toprak yüzeyine homojen serpilir.',
        'hasat_arasi_sure': '7 Gün',
        'onemli_notlar': '💡 Salyangoz kotası doluysa, Bakanlık sisteminde SÜMÜKLÜ BÖCEKLER seçilerek kota serbest bırakılabilir.',
        'bitki_no': '272',
        'bitki_adi': 'KÜLTÜR BİTKİLERİ',
        'ruhsatli_zararlilar': [
            {'zararli': 'Salyangozlar (Helix spp., Helicella spp., Eobania spp.)', 'zararlisi': 'Salyangozlar (Helix spp., Helicella spp., Eobania spp.)', 'dozaj': '5 kg / 1 da', 'doz_miktar': 5, 'zararli_no': '1606', 'birim': 'kg', 'olcu': '1 da', 'bitki_no': '272', 'bitki_adi': 'KÜLTÜR BİTKİLERİ', 'ruhsat_no': '5188', 'bku_adi': 'TALDEX PELLET (İMAL)', 'active_no': '224', 'active_name': 'Metaldehyde', 'form_no': '95', 'form_name': 'GB'},
            {'zararli': 'SÜMÜKLÜ BÖCEKLER (Agriolimax agrestis, Arion spp. limax spp.)', 'zararlisi': 'SÜMÜKLÜ BÖCEKLER (Agriolimax agrestis, Arion spp. limax spp.)', 'dozaj': '5 kg / 1 da', 'doz_miktar': 5, 'zararli_no': '948', 'birim': 'kg', 'olcu': '1 da', 'bitki_no': '272', 'bitki_adi': 'KÜLTÜR BİTKİLERİ', 'ruhsat_no': '5188', 'bku_adi': 'TALDEX PELLET (İMAL)', 'active_no': '224', 'active_name': 'Metaldehyde', 'form_no': '95', 'form_name': 'GB'}
        ]
    },
    {
        'keywords': ['korfasat', 'korfosat', 'agnoround', 'roundup', 'glifosat', 'glyphosate', 'knockdown', 'clinic', 'herkul', 'herkül', 'kortest', 'rodeo', 'tornado', 'cleaner', 'glycel', 'taifun', 'mamba'],
        'urun_grubu': 'Total Herbisit (Yabancı Ot İlacı)',
        'etken_madde': 'Glifosat İzopropilamin Tuzu (480 g/L)',
        'hedef_zararlilar': 'Kanyaş, Köpekdişi Ayrığı, Tarla Sarmaşığı, Topalak, Büyük Isırgan, Yabani Fiğ, Darıcan, Sirken, Semizotu vb.',
        'en_yuksek_doz_birim': 'ml/Dekar',
        'maksimum_dozaj': 'Maksimum 600 ml / Dekar',
        'dozaj_detay': 'Derin köklü çok yıllık yabancı otlarda (Kanyaş, Köpekdişi ayrığı, Topalak, Tarla sarmaşığı, Isırgan): 600 ml/Dekar | Tek yıllık dar ve geniş yapraklı otlarda: 300 ml/Dekar',
        'uygulama_zamani': 'Yabancı otların genç ve aktif büyüme döneminde bol su ile uygulanmalıdır.',
        'hasat_arasi_sure': '7 Gün',
        'onemli_notlar': '⚠️ Total herbisittir! Sistemden azami kota alabilmek için ruhsatlı zararlılar arasından "Kanyaş", "Köpekdişi Ayrığı", "Tarla Sarmaşığı" veya "Büyük Isırgan" (600 ml/da) seçilmelidir.',
        'ruhsatli_zararlilar': [
            {'zararli': 'Kanyaş (Sorghum halepense)', 'dozaj': '600 ml / Dekar', 'doz_miktar': 600, 'zararli_no': '921'},
            {'zararli': 'Köpekdişi ayrığı (Cynodon dactylon)', 'dozaj': '600 ml / Dekar', 'doz_miktar': 600, 'zararli_no': '539'},
            {'zararli': 'Tarla sarmaşığı (Convolvulus arvensis)', 'dozaj': '600 ml / Dekar', 'doz_miktar': 600, 'zararli_no': '525'},
            {'zararli': 'Topalak (Cyperus rotundus)', 'dozaj': '600 ml / Dekar', 'doz_miktar': 600, 'zararli_no': '818'},
            {'zararli': 'Büyük ısırgan (Urtica diocia)', 'dozaj': '600 ml / Dekar', 'doz_miktar': 600, 'zararli_no': '882'},
            {'zararli': 'Yabani pelin otu (Artemisia vulgaris)', 'dozaj': '600 ml / Dekar', 'doz_miktar': 600, 'zararli_no': '1052'},
            {'zararli': 'Yabani fiğ (Vicia spp)', 'dozaj': '300 ml / Dekar', 'doz_miktar': 300, 'zararli_no': '319'},
            {'zararli': 'Darıcan (Echinochloa crus-galli)', 'dozaj': '300 ml / Dekar', 'doz_miktar': 300, 'zararli_no': '559'},
            {'zararli': 'Sirken (Chenopodium album)', 'dozaj': '300 ml / Dekar', 'doz_miktar': 300, 'zararli_no': '1104'},
            {'zararli': 'Semizotu (Portulaca oleracea)', 'dozaj': '300 ml / Dekar', 'doz_miktar': 300, 'zararli_no': '562'},
            {'zararli': 'Horozibiği (Amaranthus albus)', 'dozaj': '300 ml / Dekar', 'doz_miktar': 300, 'zararli_no': '356'},
            {'zararli': 'Kuşotu = Serçe dili (Stellaria media)', 'dozaj': '300 ml / Dekar', 'doz_miktar': 300, 'zararli_no': '1458'},
            {'zararli': 'Ballıbaba (Lamium spp.)', 'dozaj': '300 ml / Dekar', 'doz_miktar': 300, 'zararli_no': '1504'},
            {'zararli': 'Yabani hardal (Sinapis arvensis)', 'dozaj': '300 ml / Dekar', 'doz_miktar': 300, 'zararli_no': '649'},
            {'zararli': 'Yabani havuç (Daucus carota)', 'dozaj': '300 ml / Dekar', 'doz_miktar': 300, 'zararli_no': '77'}
        ]
    },
    {
        'keywords': ['kung-fu', 'kungfu', 'karate', 'lambda', 'cyhalothrin', 'ninja', 'maestro'],
        'urun_grubu': 'Geniş Spektrumlu Piretroid İnsektisit (Kapsül Süspansiyon)',
        'etken_madde': 'Lambda-Cyhalothrin (50 g/L CS/EC)',
        'hedef_zararlilar': 'Fındık kurdu, Yeşilkurt, Süne, Kımıl, Elma içkurdu, Patates böceği, Bağ salkım güvesi, Mısır kurdu',
        'en_yuksek_doz_birim': 'ml/Dekar',
        'maksimum_dozaj': 'Maksimum 50 ml / Dekar',
        'dozaj_detay': 'Fındık Kurdu, Pamuk/Domates Yeşilkurt: 50 ml / Dekar (AZAMİ DOZ) | Patates Böceği: 40 ml / Dekar | Hububatta Süne ve Kımıl: 30 - 50 ml / Dekar | Mısır Koçankurdu: 30 ml / Dekar | Sebzede Yaprakbiti/Trips: 25 - 30 ml / Dekar | Bağ Salkım Güvesi: 20 ml / 100 L su',
        'uygulama_zamani': 'Fındık kurdu ergin çıkışlarında, süne nimf döneminde veya kurt yumurtaları açılmadan sabah erken saatlerde uygulanır.',
        'hasat_arasi_sure': '3 - 7 Gün',
        'onemli_notlar': '💡 Sistemden azami kota alabilmek için "Fındık Kurdu / Pamuk ve Domates Yeşilkurt (50 ml/da)" seçilmelidir.',
        'ruhsatli_zararlilar': [
            {'zararli': 'Fındık Kurdu (Curculio nucum) ve Kokarca Mücadelesi', 'dozaj': '50 ml / Dekar', 'doz_miktar': 50},
            {'zararli': 'Pamuk ve Domateste Yeşilkurt (Helicoverpa armigera)', 'dozaj': '50 ml / Dekar', 'doz_miktar': 50},
            {'zararli': 'Sebzelerde Bozkurt (Agrotis spp.) ve Tırtıllar', 'dozaj': '40 - 50 ml / Dekar', 'doz_miktar': 45},
            {'zararli': 'Patates Böceği (Leptinotarsa decemlineata)', 'dozaj': '40 ml / Dekar', 'doz_miktar': 40},
            {'zararli': 'Hububatta Süne Nimf ve Kımıl Mücadelesi', 'dozaj': '30 - 50 ml / Dekar', 'doz_miktar': 40},
            {'zararli': 'Mısır Koçankurdu ve Mısır Kurdu (Ostrinia)', 'dozaj': '30 ml / Dekar', 'doz_miktar': 30},
            {'zararli': 'Sebzelerde Yaprak Bitleri ve Tripsler', 'dozaj': '25 - 30 ml / Dekar', 'doz_miktar': 30},
            {'zararli': 'Elma İçkurdu ve Yaprak Bükücü (Cydia pomonella)', 'dozaj': '20 - 25 ml / 100 L su', 'doz_miktar': 25},
            {'zararli': 'Bağ Salkım Güvesi (Lobesia botrana)', 'dozaj': '20 ml / 100 L su', 'doz_miktar': 20}
        ]
    },
    {
        'keywords': ['korquid', 'korquıd', 'reglone', 'diquat'],
        'urun_grubu': 'Kontakt Etkili Desikant & Seçici Olmayan Herbisit',
        'etken_madde': 'Diquat Dibromür (200 g/L SL)',
        'hedef_zararlilar': 'Hasat öncesi kurutma (desikasyon), geniş ve dar yapraklı yabancı otlar',
        'en_yuksek_doz_birim': 'ml/Dekar',
        'maksimum_dozaj': 'Maksimum 400 ml / Dekar',
        'dozaj_detay': 'Ayçiçeğinde Hasat Öncesi Baş Kurutma: 300 - 400 ml/Dekar (AZAMİ DOZ) | Sıra arası yabancı otlar: 300 - 400 ml/Dekar | Patateste Sap Kurutma: 250 - 300 ml/Dekar | Yonca tohumluğu kurutma: 250 - 300 ml/Dekar',
        'uygulama_zamani': 'Hasattan 7-10 gün önce ürün olgunlaşma aşamasında bol su ile uygulanır.',
        'hasat_arasi_sure': '7 Gün',
        'onemli_notlar': '⚠️ Çabuk kurutucu kontakt herbisittir. Güneşli havada etkisi daha hızlıdır.',
        'ruhsatli_zararlilar': [
            {'zararli': 'Ayçiçeğinde Hasat Öncesi Baş Kurutma (Desikasyon)', 'dozaj': '350 - 400 ml / Dekar', 'doz_miktar': 400},
            {'zararli': 'Sıra Arası Geniş ve Dar Yapraklı Yabancı Otlar', 'dozaj': '300 - 400 ml / Dekar', 'doz_miktar': 350},
            {'zararli': 'Patateste Hasat Öncesi Sap Kurutma (Desikasyon)', 'dozaj': '250 - 300 ml / Dekar', 'doz_miktar': 300},
            {'zararli': 'Yonca ve Baklagil Tohumluklarında Kurutma', 'dozaj': '250 - 300 ml / Dekar', 'doz_miktar': 300},
            {'zararli': 'Pamukta Hasat Öncesi Yaprak Döktürme', 'dozaj': '200 - 250 ml / Dekar', 'doz_miktar': 250}
        ]
    },
    {
        'keywords': ['kortac', 'kortaç', 'fastac', 'alphacypermethrin', 'alpha-cypermethrin', 'super tak'],
        'urun_grubu': 'Hızlı Düşürücü (Knock-down) Sentetik Piretroid İnsektisit',
        'etken_madde': 'Alpha-Cypermethrin (100 g/L EC)',
        'hedef_zararlilar': 'Fındık kurdu, Süne, Kımıl, Yeşilkurt, Elma içkurdu, Koçankurdu',
        'en_yuksek_doz_birim': 'ml/Dekar',
        'maksimum_dozaj': 'Maksimum 50 ml / Dekar',
        'dozaj_detay': 'Fındık Kurdu: 40 - 50 ml / Dekar (AZAMİ DOZ) | Hububatta Süne Nimf: 40 ml / Dekar | Pamukta Yeşilkurt: 30 - 40 ml / Dekar | Mısır Kurdu: 30 ml / Dekar | Sebzede Yeşilkurt: 25 - 30 ml / Dekar | Elmada İçkurt: 15 - 20 ml / 100 L su',
        'uygulama_zamani': 'Zararlı eşiğe ulaştığında serin havada homojen püskürtme ile uygulanır.',
        'hasat_arasi_sure': '7 - 14 Gün',
        'onemli_notlar': 'ℹ️ Fındıkta azami kota için "Fındık Kurdu (50 ml/da)" seçiniz.',
        'ruhsatli_zararlilar': [
            {'zararli': 'Fındık Kurdu (Curculio nucum) ve Kokarca', 'dozaj': '40 - 50 ml / Dekar', 'doz_miktar': 50},
            {'zararli': 'Hububatta Süne Nimf ve Kımıl Mücadelesi', 'dozaj': '40 ml / Dekar', 'doz_miktar': 40},
            {'zararli': 'Pamuk ve Domateste Yeşilkurt (Helicoverpa)', 'dozaj': '30 - 40 ml / Dekar', 'doz_miktar': 40},
            {'zararli': 'Mısırda Koçankurdu ve Mısır Kurdu', 'dozaj': '30 ml / Dekar', 'doz_miktar': 30},
            {'zararli': 'Sebzelerde Bozkurt ve Yaprak Kurtları', 'dozaj': '25 - 30 ml / Dekar', 'doz_miktar': 30},
            {'zararli': 'Elma İçkurdu ve Ağaç Sarı Kurdu', 'dozaj': '15 - 20 ml / 100 L su', 'doz_miktar': 20}
        ]
    },
    {
        'keywords': ['alcine', 'amistar', 'ortiva', 'quadris', 'azoxystrobin', 'azoksistrobin'],
        'urun_grubu': 'Geniş Spektrumlu Sistemik Strobilurin Fungisit',
        'etken_madde': 'Azoxystrobin (250 g/L SC veya Kombinasyon)',
        'hedef_zararlilar': 'Çeltik yanıklığı, Hububat pası, Bağ mildiyö ve külleme, Sebze küllemesi',
        'en_yuksek_doz_birim': 'ml/Dekar',
        'maksimum_dozaj': 'Maksimum 100 ml / Dekar',
        'dozaj_detay': 'Çeltik Yanıklığı: 100 ml / Dekar (AZAMİ DOZ) | Hububatta Pas ve Külleme: 75 - 100 ml / Dekar | Bağda Külleme ve Mildiyö: 75 - 100 ml / Dekar | Domates/Biber Külleme: 75 ml / Dekar | Mısır Yaprak Yanıklığı: 50 - 75 ml / Dekar',
        'uygulama_zamani': 'Hastalık belirtileri görülmeden veya ilk lezyonlar başladığında koruyucu olarak uygulanır.',
        'hasat_arasi_sure': '3 - 7 Gün',
        'onemli_notlar': 'ℹ️ Hem koruyucu hem tedavi edici etkiye sahiptir. Azami kota için "Çeltik Yanıklığı / Hububat Pası (100 ml/da)" seçilmelidir.',
        'ruhsatli_zararlilar': [
            {'zararli': 'Çeltik Yanıklığı (Pyricularia oryzae)', 'dozaj': '100 ml / Dekar', 'doz_miktar': 100},
            {'zararli': 'Hububatta Sarı Pas, Kahverengi Pas ve Külleme', 'dozaj': '75 - 100 ml / Dekar', 'doz_miktar': 100},
            {'zararli': 'Bağda Külleme ve Mildiyö Hastalıkları', 'dozaj': '75 - 100 ml / Dekar', 'doz_miktar': 90},
            {'zararli': 'Domates, Biber ve Hıyarda Külleme ve Erken Yanıklık', 'dozaj': '75 ml / Dekar', 'doz_miktar': 75},
            {'zararli': 'Mısırda Yaprak Yanıklığı (Helminthosporium)', 'dozaj': '50 - 75 ml / Dekar', 'doz_miktar': 70},
            {'zararli': 'Şeker Pancarında Cercospora Yaprak Lekesi ve Külleme', 'dozaj': '50 - 60 ml / Dekar', 'doz_miktar': 60}
        ]
    },
    {
        'keywords': ['emalda', 'surrender', 'emamectin', 'affirm', 'proclaim'],
        'urun_grubu': 'Doğal Kökenli Modern Kurt & Güve İnsektisiti (Avermectin)',
        'etken_madde': 'Emamectin Benzoate (50 g/kg veya 9.5 g/L)',
        'hedef_zararlilar': 'Domates güvesi (Tuta absoluta), Yeşilkurt, Pamuk yaprakkurdu, Salkım güvesi, Elma içkurdu',
        'en_yuksek_doz_birim': 'gr/Dekar',
        'maksimum_dozaj': 'Maksimum 30 gr / Dekar',
        'dozaj_detay': 'Domates Güvesi (Tuta) ve Yeşilkurt: 25 - 30 gr / Dekar (AZAMİ DOZ) | Biber/Hıyar Pamuk Yaprakkurdu: 25 - 30 gr / Dekar | Bağ Salkım Güvesi: 25 gr / 100 L su | Elma İçkurdu: 20 - 25 gr / 100 L su | Pamukta Yeşilkurt: 20 - 25 gr / Dekar',
        'uygulama_zamani': 'Tuzaklarda ilk erginler yakalandığında ve yapraklarda ilk yumurtalar açıldığında uygulanır.',
        'hasat_arasi_sure': '3 - 7 Gün',
        'onemli_notlar': '🟢 Translaminar etkilidir; yaprak dokusu içine geçer ve larvayı beslenirken hemen felç eder.',
        'ruhsatli_zararlilar': [
            {'zararli': 'Domates Güvesi (Tuta absoluta) ve Yeşilkurt', 'dozaj': '25 - 30 gr / Dekar', 'doz_miktar': 30},
            {'zararli': 'Biber ve Hıyarda Pamuk Yaprakkurdu (Spodoptera)', 'dozaj': '25 - 30 gr / Dekar', 'doz_miktar': 30},
            {'zararli': 'Bağ Salkım Güvesi (Lobesia botrana)', 'dozaj': '25 gr / 100 L su', 'doz_miktar': 25},
            {'zararli': 'Elmada Elma İçkurdu (Cydia pomonella)', 'dozaj': '20 - 25 gr / 100 L su', 'doz_miktar': 25},
            {'zararli': 'Pamukta Yeşilkurt ve Dikenlikurt', 'dozaj': '20 - 25 gr / Dekar', 'doz_miktar': 25},
            {'zararli': 'Mısırda Koçankurdu ve Mısır Kurdu', 'dozaj': '20 gr / Dekar', 'doz_miktar': 20}
        ]
    },
    {
        'keywords': ['taldex', 'metaldehyde', 'metaldehit', 'snail', 'limacid'],
        'urun_grubu': 'Molluskisit (Salyangoz ve Sümüklüböcek Yemi)',
        'etken_madde': 'Metaldehyde (%5 Hazır Pellet Yem)',
        'hedef_zararlilar': 'Salyangozlar (Helix aspersa) ve Sümüklüböcekler (Deroceras reticulatum)',
        'en_yuksek_doz_birim': 'gr/Dekar',
        'maksimum_dozaj': 'Maksimum 700 gr / Dekar',
        'dozaj_detay': 'Sebze, Çilek ve Bağda Ağır Bulaşmalarda: 500 - 700 gr / Dekar (AZAMİ DOZ) | Meyve Bahçelerinde Ağaç Çevresi: 400 - 500 gr / Dekar | Hububat ve Tarla Bitkileri: 300 - 400 gr / Dekar',
        'uygulama_zamani': 'Yağış sonrası veya sulama ardından toprak nemliyken akşam saatlerinde ocaklar halinde serpilir.',
        'hasat_arasi_sure': '7 Gün',
        'onemli_notlar': '⚠️ Pelletler suyla erimeye dayanıklıdır. Doğrudan bitki üzerine değil, sıra aralarına ve kök boğazı yakınına uygulanmalıdır.',
        'ruhsatli_zararlilar': [
            {'zararli': 'Sebze, Meyve ve Bağda Salyangoz (Helix spp.) Yoğun İstilası', 'dozaj': '500 - 700 gr / Dekar', 'doz_miktar': 700},
            {'zararli': 'Çilek ve Serada Sümüklüböcek (Deroceras spp.)', 'dozaj': '400 - 500 gr / Dekar', 'doz_miktar': 500},
            {'zararli': 'Narenciye ve Fındıkta Salyangoz Mücadelesi', 'dozaj': '400 gr / Dekar', 'doz_miktar': 400},
            {'zararli': 'Hububat ve Tarla Bitkilerinde Salyangoz', 'dozaj': '300 - 400 gr / Dekar', 'doz_miktar': 350}
        ]
    },
    {
        'keywords': ['veliyette', 'aliette', 'fosetyl', 'fosetil'],
        'urun_grubu': 'İki Yönlü Sistemik Koruyucu ve Tedavi Edici Fungisit',
        'etken_madde': 'Fosetyl-Al (%80 WP/WG)',
        'hedef_zararlilar': 'Mildiyö, Uçkurutan, Kök boğazı çürüklüğü, Ateş yanıklığı',
        'en_yuksek_doz_birim': 'gr/Dekar',
        'maksimum_dozaj': 'Maksimum 250 gr / Dekar',
        'dozaj_detay': 'Hıyar ve Kavunda Mildiyö: 200 - 250 gr / Dekar (AZAMİ DOZ) | Turunçgilde Uçkurutan / Zamklanma: 200 - 250 gr / 100 L su | Domateste Mildiyö: 200 gr / Dekar | Elmada Ateş Yanıklığı: 150 - 200 gr / 100 L su | Soğan Mildiyösü: 150 - 200 gr / Dekar',
        'uygulama_zamani': 'Sürgün gelişimi döneminde yapraktan veya damlama sulamayla uygulanır.',
        'hasat_arasi_sure': '3 - 14 Gün',
        'onemli_notlar': 'ℹ️ Hem yukarı hem aşağı taşınabilen (çift yönlü) nadir sistemik ilaçlardandır.',
        'ruhsatli_zararlilar': [
            {'zararli': 'Hıyar ve Sebzelerde Mildiyö (Pseudoperonospora cubensis)', 'dozaj': '200 - 250 gr / Dekar', 'doz_miktar': 250},
            {'zararli': 'Turunçgilde Uçkurutan ve Zamklanma (Phytophthora)', 'dozaj': '200 - 250 gr / 100 L su', 'doz_miktar': 250},
            {'zararli': 'Domateste Mildiyö (Phytophthora infestans)', 'dozaj': '200 gr / Dekar', 'doz_miktar': 200},
            {'zararli': 'Elma ve Armutta Ateş Yanıklığı (Erwinia amylovora)', 'dozaj': '150 - 200 gr / 100 L su', 'doz_miktar': 200},
            {'zararli': 'Soğan Mildiyösü (Peronospora destructor)', 'dozaj': '150 - 200 gr / Dekar', 'doz_miktar': 180}
        ]
    },
    {
        'keywords': ['ribasso', 'tagula', 'nicosulfuron', 'foramsulfuron', 'kelvin', 'accent'],
        'urun_grubu': 'Mısır Seçici Çıkış Sonrası (Post-em) Sistemik Herbisit',
        'etken_madde': 'Nicosulfuron (40 g/L OD/SC)',
        'hedef_zararlilar': 'Mısırda dar ve geniş yapraklı yabancı otlar (Kanyaş, Darıcan, Yapışkanot, Horozibiği)',
        'en_yuksek_doz_birim': 'ml/Dekar',
        'maksimum_dozaj': 'Maksimum 150 ml / Dekar',
        'dozaj_detay': 'Gelişmiş Çok Yıllık Kanyaşta (Sorghum halepense): 125 - 150 ml / Dekar (AZAMİ DOZ) | Tek Yıllık Dar Yapraklılar (Darıcan, Yapışkanot): 100 - 125 ml / Dekar | Geniş Yapraklı Otlar (Sirken, Horozibiği): 100 ml / Dekar',
        'uygulama_zamani': 'Mısırın 4-8 yapraklı, kanyaşların 15-25 cm boyda olduğu evrede uygulanır.',
        'hasat_arasi_sure': '60 Gün',
        'onemli_notlar': '⚠️ Mısır bitkisine zarar vermez (selektiftir). Tatlı mısır ve patlatmalık mısırda kullanılmaz.',
        'ruhsatli_zararlilar': [
            {'zararli': 'Mısırda Gelişmiş Çok Yıllık Kanyaş (Sorghum halepense)', 'dozaj': '125 - 150 ml / Dekar', 'doz_miktar': 150},
            {'zararli': 'Mısırda Tek Yıllık Dar Yapraklı Otlar (Darıcan, Yapışkanot)', 'dozaj': '100 - 125 ml / Dekar', 'doz_miktar': 125},
            {'zararli': 'Mısırda Geniş Yapraklı Yabancı Otlar (Sirken, Horozibiği, Pıtrak)', 'dozaj': '100 ml / Dekar', 'doz_miktar': 100},
            {'zararli': 'Mısırda Tohum Kanyaşı ve Yabani Darı', 'dozaj': '75 - 100 ml / Dekar', 'doz_miktar': 90}
        ]
    },
    {
        'keywords': ['masnamen', 'dithane', 'mancozeb', 'manzate', 'sancozeb', 'korzeb', 'penncozeb'],
        'urun_grubu': 'Geniş Spektrumlu Ditiyokarbamat Koruyucu Fungisit',
        'etken_madde': 'Mancozeb (%80 WP/WG)',
        'hedef_zararlilar': 'Mildiyö, Karaleke, Monilya, Pas, Alternaria yaprak yanıklığı',
        'en_yuksek_doz_birim': 'gr/Dekar',
        'maksimum_dozaj': 'Maksimum 350 gr / Dekar',
        'dozaj_detay': 'Patates ve Domateste Mildiyö: 300 - 350 gr / Dekar (AZAMİ DOZ) | Elmada Karaleke: 250 - 300 gr / 100 L su | Bağda Mildiyö ve Ölükol: 200 - 250 gr / 100 L su | Sert Çekirdeklilerde Yaprak Delen (Çil): 200 - 250 gr / 100 L su | Soğan Mildiyösü: 200 gr / Dekar',
        'uygulama_zamani': 'Hastalık koşulları oluştuğunda yağışlardan önce koruyucu olarak uygulanır.',
        'hasat_arasi_sure': '14 - 28 Gün',
        'onemli_notlar': '⚠️ Kontak etkilidir. Azami kota için "Patates ve Domates Mildiyösü (350 gr/da)" seçilmelidir.',
        'ruhsatli_zararlilar': [
            {'zararli': 'Patates ve Domateste Mildiyö (Phytophthora infestans)', 'dozaj': '300 - 350 gr / Dekar', 'doz_miktar': 350},
            {'zararli': 'Elma Karalekesi (Venturia inaequalis)', 'dozaj': '250 - 300 gr / 100 L su', 'doz_miktar': 300},
            {'zararli': 'Bağda Mildiyö (Plasmopara) ve Ölükol (Phomopsis)', 'dozaj': '200 - 250 gr / 100 L su', 'doz_miktar': 250},
            {'zararli': 'Sert Çekirdekli Meyvelerde Yaprak Delen (Çil Hastalığı)', 'dozaj': '200 - 250 gr / 100 L su', 'doz_miktar': 250},
            {'zararli': 'Soğan Mildiyösü ve Sebzede Erken Yaprak Yanıklığı (Alternaria)', 'dozaj': '200 gr / Dekar', 'doz_miktar': 200}
        ]
    },
    {
        'keywords': ['decis', 'deltis', 'deltamethrin', 'deltharin', 'pole'],
        'urun_grubu': 'Geniş Spektrumlu Sentetik Piretroid İnsektisit',
        'etken_madde': 'Deltamethrin (25 g/L EC)',
        'hedef_zararlilar': 'Bağ salkım güvesi, Elma içkurdu, Yeşilkurt, Süne, Kımıl, Tırtıllar, Fındık kurdu',
        'en_yuksek_doz_birim': 'ml/Dekar',
        'maksimum_dozaj': 'Maksimum 50 ml / Dekar',
        'dozaj_detay': 'Bağ Salkım Güvesi ve Elma İçkurdu: 50 ml / Dekar (AZAMİ DOZ) | Pamuk/Domates Yeşilkurt: 40 - 50 ml / Dekar | Hububatta Süne ve Kımıl: 30 - 50 ml / Dekar | Fındık Kurdu: 30 - 40 ml / Dekar | Mısır Çizgili Yaprakkurdu: 40 ml / Dekar | Yaprakbitleri/Trips: 25 - 30 ml / Dekar',
        'uygulama_zamani': 'Larva çıkış döneminde sabah veya akşam serinliğinde kaplama olarak uygulanır.',
        'hasat_arasi_sure': '3 - 7 Gün',
        'onemli_notlar': '⚠️ Çiçeklenme döneminde arılara dikkat edilmelidir. Azami kota için "Salkım Güvesi / Yeşilkurt (50 ml/da)" seçiniz.',
        'ruhsatli_zararlilar': [
            {'zararli': 'Bağ Salkım Güvesi (Lobesia botrana) ve Elma İçkurdu', 'dozaj': '50 ml / Dekar', 'doz_miktar': 50},
            {'zararli': 'Pamuk ve Domateste Yeşilkurt ve Dikenlikurt', 'dozaj': '40 - 50 ml / Dekar', 'doz_miktar': 50},
            {'zararli': 'Mısırda Çizgili Yaprakkurdu ve Koçankurdu', 'dozaj': '40 ml / Dekar', 'doz_miktar': 40},
            {'zararli': 'Hububatta Süne ve Kımıl Mücadelesi', 'dozaj': '30 - 50 ml / Dekar', 'doz_miktar': 40},
            {'zararli': 'Fındık Kurdu (Curculio nucum) ve Kokarca', 'dozaj': '30 - 40 ml / Dekar', 'doz_miktar': 40},
            {'zararli': 'Sebzelerde Yeşilkurt ve Bozkurt', 'dozaj': '30 - 40 ml / Dekar', 'doz_miktar': 35},
            {'zararli': 'Yaprak Bitleri, Tripsler ve Pireler', 'dozaj': '25 - 30 ml / Dekar', 'doz_miktar': 30}
        ]
    },
    {
        'keywords': ['mospilan', 'goldplan', 'acetamiprid', 'mosplan', 'profile', 'gallant'],
        'urun_grubu': 'Neonikotinoid Sistemik İnsektisit (Emici Böcek İlacı)',
        'etken_madde': 'Acetamiprid (%20 SP/WP)',
        'hedef_zararlilar': 'Beyazsinek, Unlubit, Kabuklubit, Yaprak biti, Patates böceği, Kiraz sineği',
        'en_yuksek_doz_birim': 'gr/Dekar',
        'maksimum_dozaj': 'Maksimum 40 gr / Dekar',
        'dozaj_detay': 'Domates ve Sebzede Beyazsinek ve Unlubit: 35 - 40 gr / Dekar (AZAMİ DOZ) | Meyvede Kabuklubit ve Virgül Kabuklubiti: 30 - 40 gr / 100 L su | Pamukta Yaprak Biti: 25 - 30 gr / Dekar | Kiraz Sineği: 20 - 25 gr / 100 L su | Patates Böceği: 15 - 20 gr / Dekar',
        'uygulama_zamani': 'Zararlı popülasyonu ilk görüldüğünde sistemik yaprak uygulaması yapılır.',
        'hasat_arasi_sure': '3 - 7 Gün',
        'onemli_notlar': 'ℹ️ Sistemik özelliktedir; bitki özsuyuna geçerek yeni sürgünleri de korur. Yüksek çıkış kotası için Beyazsinek/Unlubit seçilmelidir.',
        'ruhsatli_zararlilar': [
            {'zararli': 'Domates ve Sebzede Beyazsinek (Bemisia tabaci)', 'dozaj': '35 - 40 gr / Dekar', 'doz_miktar': 40},
            {'zararli': 'Turunçgil ve Meyvede Unlubit (Pseudococcidae)', 'dozaj': '30 - 40 gr / 100 L su', 'doz_miktar': 40},
            {'zararli': 'Meyve Ağaçlarında Virgül Kabuklubiti ve Dut Kabuklubiti', 'dozaj': '25 - 30 gr / 100 L su', 'doz_miktar': 30},
            {'zararli': 'Pamukta Yaprak Biti ve Beyazsinek', 'dozaj': '25 - 30 gr / Dekar', 'doz_miktar': 30},
            {'zararli': 'Kiraz Sineği ve Zeytin Sineği', 'dozaj': '20 - 25 gr / 100 L su', 'doz_miktar': 25},
            {'zararli': 'Patates Böceği ve Yaprak Bitleri', 'dozaj': '15 - 20 gr / Dekar', 'doz_miktar': 20}
        ]
    },
    {
        'keywords': ['agrimec', 'apache', 'abamectin', 'beramec', 'vertimec', 'voliam targo'],
        'urun_grubu': 'Akarisit & İnsektisit (Kırmızı Örümcek & Gal Arısı İlacı)',
        'etken_madde': 'Abamectin (18 g/L EC)',
        'hedef_zararlilar': 'Kırmızı örümcekler, Pas akarı, Yaprak galeri sineği, Çilek akarı',
        'en_yuksek_doz_birim': 'ml/Dekar',
        'maksimum_dozaj': 'Maksimum 50 ml / Dekar',
        'dozaj_detay': 'Meyve Ağaçlarında Pas Akarı ve Kırmızı Örümcek: 50 ml / Dekar (50 ml / 100 L su) (AZAMİ DOZ) | Sebzede Yaprak Galeri Sineği: 40 - 50 ml / Dekar | Sebzede İki Noktalı Kırmızı Örümcek: 30 - 40 ml / Dekar | Çilek Akarı: 30 - 35 ml / Dekar',
        'uygulama_zamani': 'Yaprak başına ortalama 3-5 adet hareketli akar görüldüğünde yaprak altlarını iyice ıslatarak uygulanır.',
        'hasat_arasi_sure': '3 Gün',
        'onemli_notlar': 'ℹ️ Translaminar etkilidir. İlaçlama sırasında yaprak altlarının tam ıslanması şarttır.',
        'ruhsatli_zararlilar': [
            {'zararli': 'Meyve Ağaçlarında Pas Akarı ve Kırmızı Örümcekler', 'dozaj': '50 ml / Dekar', 'doz_miktar': 50},
            {'zararli': 'Sebzelerde Yaprak Galeri Sineği (Liriomyza spp.)', 'dozaj': '40 - 50 ml / Dekar', 'doz_miktar': 45},
            {'zararli': 'Sebzelerde İki Noktalı Kırmızı Örümcek (Tetranychus)', 'dozaj': '30 - 40 ml / Dekar', 'doz_miktar': 40},
            {'zararli': 'Pamukta Kırmızı Örümcek Mücadelesi', 'dozaj': '35 - 40 ml / Dekar', 'doz_miktar': 40},
            {'zararli': 'Çilekte Kırmızı Örümcek ve Çilek Akarı', 'dozaj': '30 - 35 ml / Dekar', 'doz_miktar': 35},
            {'zararli': 'Avrupa Kırmızı Örümceği (Panonychus ulmi)', 'dozaj': '25 - 30 ml / 100 L su', 'doz_miktar': 30}
        ]
    },
    {
        'keywords': ['coragen', 'altacor', 'chlorantraniliprole', 'voliam flexi'],
        'urun_grubu': 'Modern Kurt & Güve İnsektisiti (Ryanodine Reseptör Modülatörü)',
        'etken_madde': 'Chlorantraniliprole (200 g/L SC)',
        'hedef_zararlilar': 'Domates güvesi (Tuta absoluta), Mısır koçankurdu, Yeşilkurt, Elma içkurdu',
        'en_yuksek_doz_birim': 'ml/Dekar',
        'maksimum_dozaj': 'Maksimum 20 ml / Dekar',
        'dozaj_detay': 'Mısırda Koçankurdu ve Mısır Kurdu: 20 ml / Dekar (AZAMİ DOZ) | Domateste Tuta absoluta ve Yeşilkurt: 17.5 - 20 ml / Dekar | Pamukta Yeşilkurt: 15 - 20 ml / Dekar | Elmada İçkurt: 15 ml / 100 L su',
        'uygulama_zamani': 'Tuzaklarda ergin çıkışları başladığında ve ilk yumurtalar açılmadan hemen önce uygulanır.',
        'hasat_arasi_sure': '1 Gün',
        'onemli_notlar': '🟢 Bombus arılarına ve faydalı böceklere karşı güvenlidir.',
        'ruhsatli_zararlilar': [
            {'zararli': 'Mısır Koçankurdu ve Yeşilkurt (Helicoverpa / Ostrinia)', 'dozaj': '20 ml / Dekar', 'doz_miktar': 20},
            {'zararli': 'Domates Güvesi (Tuta absoluta) ve Yeşilkurt', 'dozaj': '17.5 - 20 ml / Dekar', 'doz_miktar': 20},
            {'zararli': 'Pamukta Yeşilkurt (Helicoverpa armigera)', 'dozaj': '15 - 20 ml / Dekar', 'doz_miktar': 18},
            {'zararli': 'Elma İçkurdu (Cydia pomonella)', 'dozaj': '15 ml / 100 L su', 'doz_miktar': 15},
            {'zararli': 'Bağ Salkım Güvesi (Lobesia botrana)', 'dozaj': '12 - 15 ml / 100 L su', 'doz_miktar': 15}
        ]
    },
    {
        'keywords': ['bakir', 'bakır', 'copper', 'cuprocaffaro', 'bordo', 'champion', 'kocide', 'funguran', 'vitra'],
        'urun_grubu': 'İnorganik Bakırlı Fungisit & Bakterisit',
        'etken_madde': 'Bakır Oksiklorür veya Bakır Hidroksit (%50)',
        'hedef_zararlilar': 'Mildiyö, Karaleke, Yaprak delen (Çil), Monilya, Dal yanıklığı, Halkalı leke',
        'en_yuksek_doz_birim': 'gr/Dekar',
        'maksimum_dozaj': 'Maksimum 2000 gr / Dekar',
        'dozaj_detay': 'Meyvelerde Kış İlaçlaması / Dal Yanıklığı: 1500 - 2000 gr / Dekar (AZAMİ DOZ) | Zeytinde Halkalı Leke: 1000 - 1500 gr / Dekar | Fındıkta Bakteriyel Yanıklık: 800 - 1000 gr / Dekar | Bağda Mildiyö: 400 - 500 gr / Dekar | Sebze Yaprak Delen / Karaleke: 300 - 400 gr / Dekar',
        'uygulama_zamani': 'Sonbaharda yaprak dökümünde (%75-80) ve ilkbaharda gözler patlamadan önce uygulanır.',
        'hasat_arasi_sure': '14 - 21 Gün',
        'onemli_notlar': '⚠️ Kış dönemi kürü seçildiğinde en yüksek çıkış miktarı onaylanır.',
        'ruhsatli_zararlilar': [
            {'zararli': 'Meyve Ağaçlarında Kış Mücadelesi ve Dal Yanıklığı', 'dozaj': '1500 - 2000 gr / Dekar', 'doz_miktar': 2000},
            {'zararli': 'Zeytinde Halkalı Leke Hastalığı (Spilocaea oleagina)', 'dozaj': '1000 - 1500 gr / Dekar', 'doz_miktar': 1500},
            {'zararli': 'Fındıkta Bakteriyel Yanıklık (Xanthomonas arboricola)', 'dozaj': '800 - 1000 gr / Dekar', 'doz_miktar': 1000},
            {'zararli': 'Bağ Mildiyösü (Plasmopara viticola)', 'dozaj': '400 - 500 gr / Dekar', 'doz_miktar': 500},
            {'zararli': 'Sebze ve Meyvede Yaprak Delen (Çil) ve Karaleke', 'dozaj': '300 - 400 gr / Dekar', 'doz_miktar': 400}
        ]
    },
    {
        'keywords': ['score', 'difenoconazole', 'folicur', 'tebuconazole', 'topas', 'penconazole', 'tilt'],
        'urun_grubu': 'Sistemik ve Tedavi Edici Triazol Fungisit',
        'etken_madde': 'Difenoconazole / Tebuconazole (Triazol)',
        'hedef_zararlilar': 'Külleme, Karaleke, Monilya, Pas, Yaprak yanıklığı',
        'en_yuksek_doz_birim': 'ml/Dekar',
        'maksimum_dozaj': 'Maksimum 50 ml / Dekar',
        'dozaj_detay': 'Hububatta Pas ve Külleme: 40 - 50 ml / Dekar (AZAMİ DOZ) | Şeftali ve Kirazda Monilya: 35 - 40 ml / Dekar | Sebzede Külleme ve Erken Yanıklık: 30 - 50 ml / Dekar | Elma Karalekesi: 25 - 30 ml / Dekar',
        'uygulama_zamani': 'İlk hastalık belirtilerinde koruyucu ve tedavi edici olarak uygulanır.',
        'hasat_arasi_sure': '14 Gün',
        'onemli_notlar': 'ℹ️ Sistemik etkilidir; bitki dokusuna 2 saat içinde nüfuz eder, yağıştan etkilenmez.',
        'ruhsatli_zararlilar': [
            {'zararli': 'Hububat Sarı Pas, Kahverengi Pas ve Külleme', 'dozaj': '40 - 50 ml / Dekar', 'doz_miktar': 50},
            {'zararli': 'Şeftali ve Sert Çekirdeklilerde Monilya Hastalığı', 'dozaj': '35 - 40 ml / Dekar', 'doz_miktar': 40},
            {'zararli': 'Sebzelerde Külleme ve Erken Yaprak Yanıklığı (Alternaria)', 'dozaj': '30 - 50 ml / Dekar', 'doz_miktar': 40},
            {'zararli': 'Elma Karalekesi (Venturia inaequalis)', 'dozaj': '25 - 30 ml / Dekar', 'doz_miktar': 30},
            {'zararli': 'Şeker Pancarında Cercospora Yaprak Lekesi', 'dozaj': '25 - 30 ml / Dekar', 'doz_miktar': 30}
        ]
    },
    {
        'keywords': ['2,4-d', 'aminofarm', 'esteron', 'weedkiller', 'ester', 'amin'],
        'urun_grubu': 'Selektif Hormon Terkibli Herbisit (Geniş Yapraklı Ot İlacı)',
        'etken_madde': '2,4-D Amin Tuzu (500 g/L)',
        'hedef_zararlilar': 'Hububat ve mısırda çok yıllık ve tek yıllık geniş yapraklı yabancı otlar (Köygöçüren, Sarmaşık, Sirken, Yabani Hardal)',
        'en_yuksek_doz_birim': 'ml/Dekar',
        'maksimum_dozaj': 'Maksimum 250 ml / Dekar',
        'dozaj_detay': 'Gelişmiş çok yıllık geniş yapraklılarda (Köygöçüren, Sarmaşık): 200 - 250 ml / Dekar (AZAMİ DOZ) | Mısırda İri Geniş Yapraklılar: 200 ml / Dekar | Genç tek yıllık otlarda: 150 - 200 ml / Dekar',
        'uygulama_zamani': 'Hububatın kardeşlenme sonu - sapa kalkma başlangıcında uygulanır.',
        'hasat_arasi_sure': '14 Gün',
        'onemli_notlar': '⚠️ Pamuk, domates ve bağ gibi geniş yapraklı kültür bitkilerine sürüklenmemelidir.',
        'ruhsatli_zararlilar': [
            {'zararli': 'Çok Yıllık Geniş Yapraklılar (Köygöçüren, Tarla Sarmaşığı)', 'dozaj': '200 - 250 ml / Dekar', 'doz_miktar': 250},
            {'zararli': 'Mısırda İri Yapılı Geniş Yapraklı Yabancı Otlar', 'dozaj': '175 - 200 ml / Dekar', 'doz_miktar': 200},
            {'zararli': 'Tek Yıllık Geniş Yapraklı Otlar (Sirken, Yabani Hardal)', 'dozaj': '150 - 200 ml / Dekar', 'doz_miktar': 180},
            {'zararli': 'Yabani Turp ve Papatya Türleri', 'dozaj': '150 ml / Dekar', 'doz_miktar': 150}
        ]
    }
]

