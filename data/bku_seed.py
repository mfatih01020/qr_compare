# -*- coding: utf-8 -*-
"""
İlk Kurulum BKU Tohum Veri Havuzu
"""

INITIAL_BKU_SEED_DATA = [
    # Salyangoz / Pelet (Tüm Mahsullere Geçerli Kültür Bitkisi Ruhsatı)
    {
        'clean_brand': 'TALDEX', 'sample_urun': 'TALDEX PELLET 250 GR', 'mahsul_grubu': '*',
        'bitki_no': '272', 'bitki_adi': 'KÜLTÜR BİTKİLERİ',
        'zararli_no': '1606', 'zararli_adi': 'Salyangozlar (Helix spp., Helicella spp., Eobania spp.)',
        'doz_miktar': 5.0, 'birim': 'kg', 'olcu': '1 da',
        'active_no': '224', 'active_name': 'Metaldehyde', 'form_no': '95', 'form_name': 'GB',
        'ruhsat_no': '5188', 'bku_adi': 'TALDEX PELLET (İMAL)', 'oncelik_sirasi': 1
    },
    {
        'clean_brand': 'TALDEX', 'sample_urun': 'TALDEX PELLET 250 GR', 'mahsul_grubu': '*',
        'bitki_no': '272', 'bitki_adi': 'KÜLTÜR BİTKİLERİ',
        'zararli_no': '948', 'zararli_adi': 'SÜMÜKLÜ BÖCEKLER (Agriolimax agrestis, Arion spp. limax spp.)',
        'doz_miktar': 5.0, 'birim': 'kg', 'olcu': '1 da',
        'active_no': '224', 'active_name': 'Metaldehyde', 'form_no': '95', 'form_name': 'GB',
        'ruhsat_no': '5188', 'bku_adi': 'TALDEX PELLET (İMAL)', 'oncelik_sirasi': 2
    },
    {
        'clean_brand': 'HELIM', 'sample_urun': 'HELİM PELLET', 'mahsul_grubu': '*',
        'bitki_no': '272', 'bitki_adi': 'KÜLTÜR BİTKİLERİ',
        'zararli_no': '1606', 'zararli_adi': 'Salyangozlar (Helix spp., Helicella spp., Eobania spp.)',
        'doz_miktar': 5.0, 'birim': 'kg', 'olcu': '1 da',
        'active_no': '224', 'active_name': 'Metaldehyde', 'form_no': '95', 'form_name': 'GB',
        'ruhsat_no': '6076', 'bku_adi': 'HELİM PELLET (İTHAL)', 'oncelik_sirasi': 1
    },
    {
        'clean_brand': 'HELIM', 'sample_urun': 'HELİM PELLET', 'mahsul_grubu': '*',
        'bitki_no': '272', 'bitki_adi': 'KÜLTÜR BİTKİLERİ',
        'zararli_no': '948', 'zararli_adi': 'SÜMÜKLÜ BÖCEKLER (Agriolimax agrestis, Arion spp. limax spp.)',
        'doz_miktar': 5.0, 'birim': 'kg', 'olcu': '1 da',
        'active_no': '224', 'active_name': 'Metaldehyde', 'form_no': '95', 'form_name': 'GB',
        'ruhsat_no': '6076', 'bku_adi': 'HELİM PELLET (İTHAL)', 'oncelik_sirasi': 2
    },
    # Kortaç (Fındık, Mısır, Buğday, Elma, Ceviz)
    {
        'clean_brand': 'KORTAC', 'sample_urun': 'KORTAC 100 EC 1 LT', 'mahsul_grubu': 'FINDIK',
        'bitki_no': '71', 'bitki_adi': 'FINDIK',
        'zararli_no': '326', 'zararli_adi': 'Fındık kurdu (Curculio nucum)',
        'doz_miktar': 40.0, 'birim': 'ml', 'olcu': '1 da',
        'active_no': '14', 'active_name': 'Alpha-cypermethrin', 'form_no': '47', 'form_name': 'EC',
        'ruhsat_no': '387', 'bku_adi': 'KORTAC 100 EC (İMAL)', 'oncelik_sirasi': 1
    },
    {
        'clean_brand': 'KORTAC', 'sample_urun': 'KORTAC 100 EC 1 LT', 'mahsul_grubu': 'MISIR',
        'bitki_no': '2', 'bitki_adi': 'MISIR',
        'zararli_no': '208', 'zararli_adi': 'Mısır koçan kurdu (Sesamia nonagrioides)',
        'doz_miktar': 50.0, 'birim': 'ml', 'olcu': '1 da',
        'active_no': '14', 'active_name': 'Alpha-cypermethrin', 'form_no': '47', 'form_name': 'EC',
        'ruhsat_no': '387', 'bku_adi': 'KORTAC 100 EC (İMAL)', 'oncelik_sirasi': 1
    },
    {
        'clean_brand': 'KORTAC', 'sample_urun': 'KORTAC 100 EC 1 LT', 'mahsul_grubu': 'BUGDAY',
        'bitki_no': '1', 'bitki_adi': 'BUĞDAY',
        'zararli_no': '3', 'zararli_adi': 'Kımıl (Aelia rostrata)',
        'doz_miktar': 20.0, 'birim': 'ml', 'olcu': '1 da',
        'active_no': '14', 'active_name': 'Alpha-cypermethrin', 'form_no': '47', 'form_name': 'EC',
        'ruhsat_no': '387', 'bku_adi': 'KORTAC 100 EC (İMAL)', 'oncelik_sirasi': 1
    },
    {
        'clean_brand': 'KORTAC', 'sample_urun': 'KORTAC 100 EC 1 LT', 'mahsul_grubu': 'BUĞDAY',
        'bitki_no': '1', 'bitki_adi': 'BUĞDAY',
        'zararli_no': '3', 'zararli_adi': 'Kımıl (Aelia rostrata)',
        'doz_miktar': 20.0, 'birim': 'ml', 'olcu': '1 da',
        'active_no': '14', 'active_name': 'Alpha-cypermethrin', 'form_no': '47', 'form_name': 'EC',
        'ruhsat_no': '387', 'bku_adi': 'KORTAC 100 EC (İMAL)', 'oncelik_sirasi': 1
    },
    {
        'clean_brand': 'KORTAC', 'sample_urun': 'KORTAC 100 EC 1 LT', 'mahsul_grubu': 'ELMA',
        'bitki_no': '8', 'bitki_adi': 'ELMA',
        'zararli_no': '133', 'zararli_adi': 'Elma içkurdu (Cydia pomonella)',
        'doz_miktar': 15.0, 'birim': 'ml', 'olcu': '1 da',
        'active_no': '14', 'active_name': 'Alpha-cypermethrin', 'form_no': '47', 'form_name': 'EC',
        'ruhsat_no': '387', 'bku_adi': 'KORTAC 100 EC (İMAL)', 'oncelik_sirasi': 1
    },
    {
        'clean_brand': 'KORTAC', 'sample_urun': 'KORTAC 100 EC 1 LT', 'mahsul_grubu': '*',
        'bitki_no': '71', 'bitki_adi': 'FINDIK',
        'zararli_no': '326', 'zararli_adi': 'Fındık kurdu (Curculio nucum)',
        'doz_miktar': 40.0, 'birim': 'ml', 'olcu': '1 da',
        'active_no': '14', 'active_name': 'Alpha-cypermethrin', 'form_no': '47', 'form_name': 'EC',
        'ruhsat_no': '387', 'bku_adi': 'KORTAC 100 EC (İMAL)', 'oncelik_sirasi': 5
    },
    # Korfosat / Agnoround (Glifosat - Fındık Bahçeleri, Meyve Ağaçları)
    {
        'clean_brand': 'KORFOSAT', 'sample_urun': 'KORFOSAT 48 SL 1LT', 'mahsul_grubu': 'FINDIK',
        'bitki_no': '473', 'bitki_adi': 'FINDIK BAHÇELERİ',
        'zararli_no': '921', 'zararli_adi': 'Kanyaş (Sorghum halepense)',
        'doz_miktar': 600.0, 'birim': 'ml', 'olcu': '1 da',
        'active_no': '153', 'active_name': 'Glyphosate isopropylamine tuzu', 'form_no': '106', 'form_name': 'SL',
        'ruhsat_no': '3855', 'bku_adi': 'KORFOSAT 48 SL (İMAL)', 'oncelik_sirasi': 1
    },
    {
        'clean_brand': 'KORFOSAT', 'sample_urun': 'KORFOSAT 48 SL 1LT', 'mahsul_grubu': 'FINDIK',
        'bitki_no': '473', 'bitki_adi': 'FINDIK BAHÇELERİ',
        'zararli_no': '885', 'zararli_adi': 'Tek yıllık dar ve geniş yapraklı yabancı otlar',
        'doz_miktar': 300.0, 'birim': 'ml', 'olcu': '1 da',
        'active_no': '153', 'active_name': 'Glyphosate isopropylamine tuzu', 'form_no': '106', 'form_name': 'SL',
        'ruhsat_no': '3855', 'bku_adi': 'KORFOSAT 48 SL (İMAL)', 'oncelik_sirasi': 2
    },
    {
        'clean_brand': 'AGNOROUND', 'sample_urun': 'Agnoround 20x1 LT', 'mahsul_grubu': 'FINDIK',
        'bitki_no': '473', 'bitki_adi': 'FINDIK BAHÇELERİ',
        'zararli_no': '921', 'zararli_adi': 'Kanyaş (Sorghum halepense)',
        'doz_miktar': 600.0, 'birim': 'ml', 'olcu': '1 da',
        'active_no': '153', 'active_name': 'Glyphosate isopropylamine tuzu', 'form_no': '106', 'form_name': 'SL',
        'ruhsat_no': '3855', 'bku_adi': 'AGNOROUND (İMAL)', 'oncelik_sirasi': 1
    },
    {
        'clean_brand': 'AGNOROUND', 'sample_urun': 'Agnoround 20x1 LT', 'mahsul_grubu': '*',
        'bitki_no': '473', 'bitki_adi': 'FINDIK BAHÇELERİ',
        'zararli_no': '885', 'zararli_adi': 'Tek yıllık dar ve geniş yapraklı yabancı otlar',
        'doz_miktar': 300.0, 'birim': 'ml', 'olcu': '1 da',
        'active_no': '153', 'active_name': 'Glyphosate isopropylamine tuzu', 'form_no': '106', 'form_name': 'SL',
        'ruhsat_no': '3855', 'bku_adi': 'AGNOROUND (İMAL)', 'oncelik_sirasi': 5
    },
    {
        'clean_brand': 'KORFOSAT', 'sample_urun': 'KORFOSAT 48 SL 1LT', 'mahsul_grubu': '*',
        'bitki_no': '473', 'bitki_adi': 'FINDIK BAHÇELERİ',
        'zararli_no': '885', 'zararli_adi': 'Tek yıllık dar ve geniş yapraklı yabancı otlar',
        'doz_miktar': 300.0, 'birim': 'ml', 'olcu': '1 da',
        'active_no': '153', 'active_name': 'Glyphosate isopropylamine tuzu', 'form_no': '106', 'form_name': 'SL',
        'ruhsat_no': '3855', 'bku_adi': 'KORFOSAT 48 SL (İMAL)', 'oncelik_sirasi': 5
    },
    # Kung-Fu / Karate / Deltamethrin
    {
        'clean_brand': 'KUNG-FU', 'sample_urun': 'KUNG-FU 5 EC 250 CC', 'mahsul_grubu': 'FINDIK',
        'bitki_no': '71', 'bitki_adi': 'FINDIK',
        'zararli_no': '326', 'zararli_adi': 'Fındık kurdu (Curculio nucum)',
        'doz_miktar': 30.0, 'birim': 'ml', 'olcu': '1 da',
        'active_no': '14', 'active_name': 'Lambda-cyhalothrin', 'form_no': '47', 'form_name': 'EC',
        'ruhsat_no': '4342', 'bku_adi': 'KUNG-FU 5 EC (İMAL)', 'oncelik_sirasi': 1
    },
    {
        'clean_brand': 'KUNG-FU', 'sample_urun': 'KUNG-FU 5 EC 250 CC', 'mahsul_grubu': 'MISIR',
        'bitki_no': '2', 'bitki_adi': 'MISIR',
        'zararli_no': '208', 'zararli_adi': 'Mısır koçan kurdu (Sesamia nonagrioides)',
        'doz_miktar': 30.0, 'birim': 'ml', 'olcu': '1 da',
        'active_no': '14', 'active_name': 'Lambda-cyhalothrin', 'form_no': '47', 'form_name': 'EC',
        'ruhsat_no': '4342', 'bku_adi': 'KUNG-FU 5 EC (İMAL)', 'oncelik_sirasi': 1
    },
    {
        'clean_brand': 'KUNG-FU', 'sample_urun': 'KUNG-FU 5 EC 250 CC', 'mahsul_grubu': '*',
        'bitki_no': '71', 'bitki_adi': 'FINDIK',
        'zararli_no': '326', 'zararli_adi': 'Fındık kurdu (Curculio nucum)',
        'doz_miktar': 30.0, 'birim': 'ml', 'olcu': '1 da',
        'active_no': '14', 'active_name': 'Lambda-cyhalothrin', 'form_no': '47', 'form_name': 'EC',
        'ruhsat_no': '4342', 'bku_adi': 'KUNG-FU 5 EC (İMAL)', 'oncelik_sirasi': 5
    },
    {
        'clean_brand': 'DECIS', 'sample_urun': 'DECIS 2.5 EC', 'mahsul_grubu': 'FINDIK',
        'bitki_no': '71', 'bitki_adi': 'FINDIK',
        'zararli_no': '326', 'zararli_adi': 'Fındık kurdu (Curculio nucum)',
        'doz_miktar': 30.0, 'birim': 'ml', 'olcu': '1 da',
        'active_no': '70', 'active_name': 'Deltamethrin', 'form_no': '47', 'form_name': 'EC',
        'ruhsat_no': '1965', 'bku_adi': 'DECIS 2.5 EC (İMAL)', 'oncelik_sirasi': 1
    },
    {
        'clean_brand': 'DECIS', 'sample_urun': 'DECIS 2.5 EC', 'mahsul_grubu': '*',
        'bitki_no': '71', 'bitki_adi': 'FINDIK',
        'zararli_no': '326', 'zararli_adi': 'Fındık kurdu (Curculio nucum)',
        'doz_miktar': 30.0, 'birim': 'ml', 'olcu': '1 da',
        'active_no': '70', 'active_name': 'Deltamethrin', 'form_no': '47', 'form_name': 'EC',
        'ruhsat_no': '1965', 'bku_adi': 'DECIS 2.5 EC (İMAL)', 'oncelik_sirasi': 5
    },
    # Tagula & Ribasso (Mısır)
    {
        'clean_brand': 'TAGULA', 'sample_urun': 'TAGULA OD 1 LT', 'mahsul_grubu': 'MISIR',
        'bitki_no': '2', 'bitki_adi': 'MISIR',
        'zararli_no': '1345', 'zararli_adi': 'Yabancı otlar',
        'doz_miktar': 125.0, 'birim': 'ml', 'olcu': '1 da',
        'active_no': '247', 'active_name': 'Nicosulfuron', 'form_no': '82', 'form_name': 'OD',
        'ruhsat_no': '7085', 'bku_adi': 'TAGULA (İMAL)', 'oncelik_sirasi': 1
    },
    {
        'clean_brand': 'TAGULA', 'sample_urun': 'TAGULA OD 1 LT', 'mahsul_grubu': '*',
        'bitki_no': '2', 'bitki_adi': 'MISIR',
        'zararli_no': '1345', 'zararli_adi': 'Yabancı otlar',
        'doz_miktar': 125.0, 'birim': 'ml', 'olcu': '1 da',
        'active_no': '247', 'active_name': 'Nicosulfuron', 'form_no': '82', 'form_name': 'OD',
        'ruhsat_no': '7085', 'bku_adi': 'TAGULA (İMAL)', 'oncelik_sirasi': 5
    },
    {
        'clean_brand': 'RIBASSO', 'sample_urun': 'RIBASSO 4 OD 500 CC', 'mahsul_grubu': 'MISIR',
        'bitki_no': '2', 'bitki_adi': 'MISIR',
        'zararli_no': '1345', 'zararli_adi': 'Yabancı otlar',
        'doz_miktar': 150.0, 'birim': 'ml', 'olcu': '1 da',
        'active_no': '142', 'active_name': 'Foramsulfuron', 'form_no': '82', 'form_name': 'OD',
        'ruhsat_no': '7120', 'bku_adi': 'RIBASSO 4 OD (İMAL)', 'oncelik_sirasi': 1
    },
    {
        'clean_brand': 'RIBASSO', 'sample_urun': 'RIBASSO 4 OD 500 CC', 'mahsul_grubu': '*',
        'bitki_no': '2', 'bitki_adi': 'MISIR',
        'zararli_no': '1345', 'zararli_adi': 'Yabancı otlar',
        'doz_miktar': 150.0, 'birim': 'ml', 'olcu': '1 da',
        'active_no': '142', 'active_name': 'Foramsulfuron', 'form_no': '82', 'form_name': 'OD',
        'ruhsat_no': '7120', 'bku_adi': 'RIBASSO 4 OD (İMAL)', 'oncelik_sirasi': 5
    },
    # Surrender (Sebze, Domates, Bağ, Elma)
    {
        'clean_brand': 'SURRENDER', 'sample_urun': 'SURRENDER 5 SG GR100', 'mahsul_grubu': 'DOMATES',
        'bitki_no': '28', 'bitki_adi': 'DOMATES',
        'zararli_no': '337', 'zararli_adi': 'Yeşilkurt (Helicoverpa armigera)',
        'doz_miktar': 40.0, 'birim': 'g', 'olcu': '1 da',
        'active_no': '109', 'active_name': 'Emamectin benzoate', 'form_no': '99', 'form_name': 'SG',
        'ruhsat_no': '6180', 'bku_adi': 'SURRENDER 5 SG (İMAL)', 'oncelik_sirasi': 1
    },
    {
        'clean_brand': 'SURRENDER', 'sample_urun': 'SURRENDER 5 SG GR100', 'mahsul_grubu': 'BAĞ',
        'bitki_no': '24', 'bitki_adi': 'BAĞ',
        'zararli_no': '212', 'zararli_adi': 'Salkım güvesi (Lobesia botrana)',
        'doz_miktar': 25.0, 'birim': 'g', 'olcu': '1 da',
        'active_no': '109', 'active_name': 'Emamectin benzoate', 'form_no': '99', 'form_name': 'SG',
        'ruhsat_no': '6180', 'bku_adi': 'SURRENDER 5 SG (İMAL)', 'oncelik_sirasi': 1
    },
    {
        'clean_brand': 'SURRENDER', 'sample_urun': 'SURRENDER 5 SG GR100', 'mahsul_grubu': '*',
        'bitki_no': '28', 'bitki_adi': 'DOMATES',
        'zararli_no': '337', 'zararli_adi': 'Yeşilkurt (Helicoverpa armigera)',
        'doz_miktar': 40.0, 'birim': 'g', 'olcu': '1 da',
        'active_no': '109', 'active_name': 'Emamectin benzoate', 'form_no': '99', 'form_name': 'SG',
        'ruhsat_no': '6180', 'bku_adi': 'SURRENDER 5 SG (İMAL)', 'oncelik_sirasi': 5
    },
    # Score / Difenoconazole
    {
        'clean_brand': 'SCORE', 'sample_urun': 'Syngenta Score 250 EC (250 ML)', 'mahsul_grubu': 'ELMA',
        'bitki_no': '8', 'bitki_adi': 'ELMA',
        'zararli_no': '271', 'zararli_adi': 'Elma karalekesi (Venturia inaequalis)',
        'doz_miktar': 15.0, 'birim': 'ml', 'olcu': '1 da',
        'active_no': '73', 'active_name': 'Difenoconazole', 'form_no': '47', 'form_name': 'EC',
        'ruhsat_no': '2560', 'bku_adi': 'SCORE 250 EC (İTHAL)', 'oncelik_sirasi': 1
    },
    {
        'clean_brand': 'SCORE', 'sample_urun': 'Syngenta Score 250 EC (250 ML)', 'mahsul_grubu': 'FINDIK',
        'bitki_no': '71', 'bitki_adi': 'FINDIK',
        'zararli_no': '1673', 'zararli_adi': 'Fındık küllemesi (Erysiphe coryli)',
        'doz_miktar': 20.0, 'birim': 'ml', 'olcu': '1 da',
        'active_no': '73', 'active_name': 'Difenoconazole', 'form_no': '47', 'form_name': 'EC',
        'ruhsat_no': '2560', 'bku_adi': 'SCORE 250 EC (İTHAL)', 'oncelik_sirasi': 1
    },
    {
        'clean_brand': 'SCORE', 'sample_urun': 'Syngenta Score 250 EC (250 ML)', 'mahsul_grubu': '*',
        'bitki_no': '8', 'bitki_adi': 'ELMA',
        'zararli_no': '271', 'zararli_adi': 'Elma karalekesi (Venturia inaequalis)',
        'doz_miktar': 15.0, 'birim': 'ml', 'olcu': '1 da',
        'active_no': '73', 'active_name': 'Difenoconazole', 'form_no': '47', 'form_name': 'EC',
        'ruhsat_no': '2560', 'bku_adi': 'SCORE 250 EC (İTHAL)', 'oncelik_sirasi': 5
    },
    # Antracol
    {
        'clean_brand': 'ANTRACOL', 'sample_urun': 'Bayer Antracol WP 70 (800 GR)', 'mahsul_grubu': 'ELMA',
        'bitki_no': '8', 'bitki_adi': 'ELMA',
        'zararli_no': '271', 'zararli_adi': 'Elma karalekesi (Venturia inaequalis)',
        'doz_miktar': 200.0, 'birim': 'g', 'olcu': '1 da',
        'active_no': '312', 'active_name': 'Propineb', 'form_no': '138', 'form_name': 'WP',
        'ruhsat_no': '1050', 'bku_adi': 'ANTRACOL WP 70 (İMAL)', 'oncelik_sirasi': 1
    },
    {
        'clean_brand': 'ANTRACOL', 'sample_urun': 'Bayer Antracol WP 70 (800 GR)', 'mahsul_grubu': '*',
        'bitki_no': '8', 'bitki_adi': 'ELMA',
        'zararli_no': '271', 'zararli_adi': 'Elma karalekesi (Venturia inaequalis)',
        'doz_miktar': 200.0, 'birim': 'g', 'olcu': '1 da',
        'active_no': '312', 'active_name': 'Propineb', 'form_no': '138', 'form_name': 'WP',
        'ruhsat_no': '1050', 'bku_adi': 'ANTRACOL WP 70 (İMAL)', 'oncelik_sirasi': 5
    },
    # Bakır
    {
        'clean_brand': 'BAKIR', 'sample_urun': 'Koruma Bakır 50 WP (1 KG)', 'mahsul_grubu': 'FINDIK',
        'bitki_no': '71', 'bitki_adi': 'FINDIK',
        'zararli_no': '815', 'zararli_adi': 'Fındıkta bakteriyel yanıklık (Xanthomonas arboricola)',
        'doz_miktar': 400.0, 'birim': 'g', 'olcu': '1 da',
        'active_no': '42', 'active_name': 'Bakır oksiklorür', 'form_no': '138', 'form_name': 'WP',
        'ruhsat_no': '1120', 'bku_adi': 'KORUMA BAKIR 50 WP (İMAL)', 'oncelik_sirasi': 1
    },
    {
        'clean_brand': 'BAKIR', 'sample_urun': 'Koruma Bakır 50 WP (1 KG)', 'mahsul_grubu': 'ZEYTİN',
        'bitki_no': '25', 'bitki_adi': 'ZEYTİN',
        'zararli_no': '538', 'zararli_adi': 'Zeytinde halkalı leke (Spilocaea oleagina)',
        'doz_miktar': 300.0, 'birim': 'g', 'olcu': '1 da',
        'active_no': '42', 'active_name': 'Bakır oksiklorür', 'form_no': '138', 'form_name': 'WP',
        'ruhsat_no': '1120', 'bku_adi': 'KORUMA BAKIR 50 WP (İMAL)', 'oncelik_sirasi': 1
    },
    {
        'clean_brand': 'BAKIR', 'sample_urun': 'Koruma Bakır 50 WP (1 KG)', 'mahsul_grubu': '*',
        'bitki_no': '71', 'bitki_adi': 'FINDIK',
        'zararli_no': '815', 'zararli_adi': 'Fındıkta bakteriyel yanıklık (Xanthomonas arboricola)',
        'doz_miktar': 400.0, 'birim': 'g', 'olcu': '1 da',
        'active_no': '42', 'active_name': 'Bakır oksiklorür', 'form_no': '138', 'form_name': 'WP',
        'ruhsat_no': '1120', 'bku_adi': 'KORUMA BAKIR 50 WP (İMAL)', 'oncelik_sirasi': 5
    },
    # Mospilan / Acetamiprid
    {
        'clean_brand': 'MOSPILAN', 'sample_urun': 'MOSPILAN 20 SP', 'mahsul_grubu': 'DOMATES',
        'bitki_no': '28', 'bitki_adi': 'DOMATES',
        'zararli_no': '245', 'zararli_adi': 'Beyazsinek (Bemisia tabaci)',
        'doz_miktar': 30.0, 'birim': 'g', 'olcu': '1 da',
        'active_no': '4', 'active_name': 'Acetamiprid', 'form_no': '107', 'form_name': 'SP',
        'ruhsat_no': '3412', 'bku_adi': 'MOSPILAN 20 SP (İTHAL)', 'oncelik_sirasi': 1
    },
    {
        'clean_brand': 'MOSPILAN', 'sample_urun': 'MOSPILAN 20 SP', 'mahsul_grubu': '*',
        'bitki_no': '28', 'bitki_adi': 'DOMATES',
        'zararli_no': '245', 'zararli_adi': 'Beyazsinek (Bemisia tabaci)',
        'doz_miktar': 30.0, 'birim': 'g', 'olcu': '1 da',
        'active_no': '4', 'active_name': 'Acetamiprid', 'form_no': '107', 'form_name': 'SP',
        'ruhsat_no': '3412', 'bku_adi': 'MOSPILAN 20 SP (İTHAL)', 'oncelik_sirasi': 5
    },
    # Coragen / Chlorantraniliprole
    {
        'clean_brand': 'CORAGEN', 'sample_urun': 'CORAGEN 20 SC', 'mahsul_grubu': 'MISIR',
        'bitki_no': '2', 'bitki_adi': 'MISIR',
        'zararli_no': '208', 'zararli_adi': 'Mısır koçan kurdu (Sesamia nonagrioides)',
        'doz_miktar': 15.0, 'birim': 'ml', 'olcu': '1 da',
        'active_no': '55', 'active_name': 'Chlorantraniliprole', 'form_no': '96', 'form_name': 'SC',
        'ruhsat_no': '6820', 'bku_adi': 'CORAGEN 20 SC (İTHAL)', 'oncelik_sirasi': 1
    },
    {
        'clean_brand': 'CORAGEN', 'sample_urun': 'CORAGEN 20 SC', 'mahsul_grubu': '*',
        'bitki_no': '2', 'bitki_adi': 'MISIR',
        'zararli_no': '208', 'zararli_adi': 'Mısır koçan kurdu (Sesamia nonagrioides)',
        'doz_miktar': 15.0, 'birim': 'ml', 'olcu': '1 da',
        'active_no': '55', 'active_name': 'Chlorantraniliprole', 'form_no': '96', 'form_name': 'SC',
        'ruhsat_no': '6820', 'bku_adi': 'CORAGEN 20 SC (İTHAL)', 'oncelik_sirasi': 5
    }
]

