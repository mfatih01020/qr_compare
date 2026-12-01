# -*- coding: utf-8 -*-
"""
Bitki ve Alt Ürün Türleri Veri Havuzu
"""

PREDEFINED_CROP_SUB_PLANTS = {
    'FINDIK': [
        {'id': '71', 'name': 'FINDIK'},
        {'id': '272', 'name': 'KÜLTÜR BİTKİLERİ'},
        {'id': '473', 'name': 'FINDIK BAHÇELERİ'},
        {'id': '288', 'name': 'MEYVE AĞAÇLARI'}
    ],
    'MISIR': [
        {'id': '2', 'name': 'MISIR'},
        {'id': '272', 'name': 'KÜLTÜR BİTKİLERİ'},
        {'id': '101', 'name': 'HUBUBAT'},
        {'id': '302', 'name': 'BOŞ AMBAR İLAÇLAMASI'}
    ],
    'BUGDAY': [
        {'id': '1', 'name': 'BUĞDAY'},
        {'id': '272', 'name': 'KÜLTÜR BİTKİLERİ'},
        {'id': '101', 'name': 'HUBUBAT'}
    ],
    'BUĞDAY': [
        {'id': '1', 'name': 'BUĞDAY'},
        {'id': '272', 'name': 'KÜLTÜR BİTKİLERİ'},
        {'id': '101', 'name': 'HUBUBAT'}
    ],
    'ARPA': [
        {'id': '3', 'name': 'ARPA'},
        {'id': '272', 'name': 'KÜLTÜR BİTKİLERİ'},
        {'id': '101', 'name': 'HUBUBAT'}
    ],
    'CELTIK': [
        {'id': '4', 'name': 'ÇELTİK'},
        {'id': '272', 'name': 'KÜLTÜR BİTKİLERİ'},
        {'id': '101', 'name': 'HUBUBAT'}
    ],
    'ÇELTİK': [
        {'id': '4', 'name': 'ÇELTİK'},
        {'id': '272', 'name': 'KÜLTÜR BİTKİLERİ'},
        {'id': '101', 'name': 'HUBUBAT'}
    ],
    'ELMA': [
        {'id': '8', 'name': 'ELMA'},
        {'id': '272', 'name': 'KÜLTÜR BİTKİLERİ'},
        {'id': '288', 'name': 'MEYVE AĞAÇLARI'}
    ],
    'ARMUT': [
        {'id': '9', 'name': 'ARMUT'},
        {'id': '272', 'name': 'KÜLTÜR BİTKİLERİ'},
        {'id': '288', 'name': 'MEYVE AĞAÇLARI'}
    ],
    'KIRAZ': [
        {'id': '12', 'name': 'KİRAZ'},
        {'id': '272', 'name': 'KÜLTÜR BİTKİLERİ'},
        {'id': '288', 'name': 'MEYVE AĞAÇLARI'}
    ],
    'KİRAZ': [
        {'id': '12', 'name': 'KİRAZ'},
        {'id': '272', 'name': 'KÜLTÜR BİTKİLERİ'},
        {'id': '288', 'name': 'MEYVE AĞAÇLARI'}
    ],
    'VISNE': [
        {'id': '13', 'name': 'VİŞNE'},
        {'id': '272', 'name': 'KÜLTÜR BİTKİLERİ'},
        {'id': '288', 'name': 'MEYVE AĞAÇLARI'}
    ],
    'VİŞNE': [
        {'id': '13', 'name': 'VİŞNE'},
        {'id': '272', 'name': 'KÜLTÜR BİTKİLERİ'},
        {'id': '288', 'name': 'MEYVE AĞAÇLARI'}
    ],
    'SEFTALI': [
        {'id': '14', 'name': 'ŞEFTALİ'},
        {'id': '272', 'name': 'KÜLTÜR BİTKİLERİ'},
        {'id': '288', 'name': 'MEYVE AĞAÇLARI'}
    ],
    'ŞEFTALİ': [
        {'id': '14', 'name': 'ŞEFTALİ'},
        {'id': '272', 'name': 'KÜLTÜR BİTKİLERİ'},
        {'id': '288', 'name': 'MEYVE AĞAÇLARI'}
    ],
    'KAYISI': [
        {'id': '15', 'name': 'KAYISI'},
        {'id': '272', 'name': 'KÜLTÜR BİTKİLERİ'},
        {'id': '288', 'name': 'MEYVE AĞAÇLARI'}
    ],
    'ERIK': [
        {'id': '16', 'name': 'ERİK'},
        {'id': '272', 'name': 'KÜLTÜR BİTKİLERİ'},
        {'id': '288', 'name': 'MEYVE AĞAÇLARI'}
    ],
    'ERİK': [
        {'id': '16', 'name': 'ERİK'},
        {'id': '272', 'name': 'KÜLTÜR BİTKİLERİ'},
        {'id': '288', 'name': 'MEYVE AĞAÇLARI'}
    ],
    'CEVIZ': [
        {'id': '70', 'name': 'CEVİZ'},
        {'id': '272', 'name': 'KÜLTÜR BİTKİLERİ'},
        {'id': '288', 'name': 'MEYVE AĞAÇLARI'}
    ],
    'CEVİZ': [
        {'id': '70', 'name': 'CEVİZ'},
        {'id': '272', 'name': 'KÜLTÜR BİTKİLERİ'},
        {'id': '288', 'name': 'MEYVE AĞAÇLARI'}
    ],
    'BADEM': [
        {'id': '72', 'name': 'BADEM'},
        {'id': '272', 'name': 'KÜLTÜR BİTKİLERİ'},
        {'id': '288', 'name': 'MEYVE AĞAÇLARI'}
    ],
    'ZEYTIN': [
        {'id': '25', 'name': 'ZEYTİN'},
        {'id': '272', 'name': 'KÜLTÜR BİTKİLERİ'},
        {'id': '288', 'name': 'MEYVE AĞAÇLARI'}
    ],
    'ZEYTİN': [
        {'id': '25', 'name': 'ZEYTİN'},
        {'id': '272', 'name': 'KÜLTÜR BİTKİLERİ'},
        {'id': '288', 'name': 'MEYVE AĞAÇLARI'}
    ],
    'BAG': [
        {'id': '24', 'name': 'BAĞ'},
        {'id': '272', 'name': 'KÜLTÜR BİTKİLERİ'},
        {'id': '288', 'name': 'MEYVE AĞAÇLARI'}
    ],
    'BAĞ': [
        {'id': '24', 'name': 'BAĞ'},
        {'id': '272', 'name': 'KÜLTÜR BİTKİLERİ'},
        {'id': '288', 'name': 'MEYVE AĞAÇLARI'}
    ],
    'DOMATES': [
        {'id': '28', 'name': 'DOMATES'},
        {'id': '272', 'name': 'KÜLTÜR BİTKİLERİ'},
        {'id': '150', 'name': 'SEBZE'}
    ],
    'BIBER': [
        {'id': '29', 'name': 'BİBER'},
        {'id': '272', 'name': 'KÜLTÜR BİTKİLERİ'},
        {'id': '150', 'name': 'SEBZE'}
    ],
    'BİBER': [
        {'id': '29', 'name': 'BİBER'},
        {'id': '272', 'name': 'KÜLTÜR BİTKİLERİ'},
        {'id': '150', 'name': 'SEBZE'}
    ],
    'PATATES': [
        {'id': '27', 'name': 'PATATES'},
        {'id': '272', 'name': 'KÜLTÜR BİTKİLERİ'},
        {'id': '150', 'name': 'SEBZE'}
    ],
    'PATLICAN': [
        {'id': '30', 'name': 'PATLICAN'},
        {'id': '272', 'name': 'KÜLTÜR BİTKİLERİ'},
        {'id': '150', 'name': 'SEBZE'}
    ],
    'HIYAR': [
        {'id': '31', 'name': 'HIYAR'},
        {'id': '272', 'name': 'KÜLTÜR BİTKİLERİ'},
        {'id': '150', 'name': 'SEBZE'}
    ],
    'AYCICEGI': [
        {'id': '6', 'name': 'AYÇİÇEĞİ'},
        {'id': '272', 'name': 'KÜLTÜR BİTKİLERİ'}
    ],
    'AYÇİÇEĞİ': [
        {'id': '6', 'name': 'AYÇİÇEĞİ'},
        {'id': '272', 'name': 'KÜLTÜR BİTKİLERİ'}
    ],
    'PAMUK': [
        {'id': '5', 'name': 'PAMUK'},
        {'id': '272', 'name': 'KÜLTÜR BİTKİLERİ'}
    ],
    'SOGAN': [
        {'id': '37', 'name': 'SOĞAN'},
        {'id': '272', 'name': 'KÜLTÜR BİTKİLERİ'},
        {'id': '150', 'name': 'SEBZE'}
    ],
    'SOĞAN': [
        {'id': '37', 'name': 'SOĞAN'},
        {'id': '272', 'name': 'KÜLTÜR BİTKİLERİ'},
        {'id': '150', 'name': 'SEBZE'}
    ],
    'CILEK': [
        {'id': '47', 'name': 'ÇİLEK'},
        {'id': '272', 'name': 'KÜLTÜR BİTKİLERİ'}
    ],
    'ÇİLEK': [
        {'id': '47', 'name': 'ÇİLEK'},
        {'id': '272', 'name': 'KÜLTÜR BİTKİLERİ'}
    ],
    'CAY': [
        {'id': '73', 'name': 'ÇAY'},
        {'id': '272', 'name': 'KÜLTÜR BİTKİLERİ'}
    ],
    'ÇAY': [
        {'id': '73', 'name': 'ÇAY'},
        {'id': '272', 'name': 'KÜLTÜR BİTKİLERİ'}
    ],
    'TURUNCGIL': [
        {'id': '18', 'name': 'TURUNÇGİLLER'},
        {'id': '272', 'name': 'KÜLTÜR BİTKİLERİ'},
        {'id': '288', 'name': 'MEYVE AĞAÇLARI'}
    ],
    'TURUNÇGİL': [
        {'id': '18', 'name': 'TURUNÇGİLLER'},
        {'id': '272', 'name': 'KÜLTÜR BİTKİLERİ'},
        {'id': '288', 'name': 'MEYVE AĞAÇLARI'}
    ],
    'LIMON': [
        {'id': '18', 'name': 'TURUNÇGİLLER'},
        {'id': '272', 'name': 'KÜLTÜR BİTKİLERİ'},
        {'id': '288', 'name': 'MEYVE AĞAÇLARI'}
    ],
    'PORTAKAL': [
        {'id': '18', 'name': 'TURUNÇGİLLER'},
        {'id': '272', 'name': 'KÜLTÜR BİTKİLERİ'},
        {'id': '288', 'name': 'MEYVE AĞAÇLARI'}
    ],
    'MANDALINA': [
        {'id': '18', 'name': 'TURUNÇGİLLER'},
        {'id': '272', 'name': 'KÜLTÜR BİTKİLERİ'},
        {'id': '288', 'name': 'MEYVE AĞAÇLARI'}
    ],
    'SEKER PANCARI': [
        {'id': '7', 'name': 'ŞEKER PANCARI'},
        {'id': '272', 'name': 'KÜLTÜR BİTKİLERİ'}
    ],
    'ŞEKER PANCARI': [
        {'id': '7', 'name': 'ŞEKER PANCARI'},
        {'id': '272', 'name': 'KÜLTÜR BİTKİLERİ'}
    ],
    'KIVI': [
        {'id': '74', 'name': 'KİVİ'},
        {'id': '272', 'name': 'KÜLTÜR BİTKİLERİ'},
        {'id': '288', 'name': 'MEYVE AĞAÇLARI'}
    ],
    'KİVİ': [
        {'id': '74', 'name': 'KİVİ'},
        {'id': '272', 'name': 'KÜLTÜR BİTKİLERİ'},
        {'id': '288', 'name': 'MEYVE AĞAÇLARI'}
    ],
    'ANTEP FISTIGI': [
        {'id': '26', 'name': 'ANTEPFISTIĞI'},
        {'id': '272', 'name': 'KÜLTÜR BİTKİLERİ'},
        {'id': '288', 'name': 'MEYVE AĞAÇLARI'}
    ],
    'ANTEP FISTIĞI': [
        {'id': '26', 'name': 'ANTEPFISTIĞI'},
        {'id': '272', 'name': 'KÜLTÜR BİTKİLERİ'},
        {'id': '288', 'name': 'MEYVE AĞAÇLARI'}
    ],
    'KARPUZ': [
        {'id': '32', 'name': 'KARPUZ'},
        {'id': '272', 'name': 'KÜLTÜR BİTKİLERİ'},
        {'id': '150', 'name': 'SEBZE'}
    ],
    'KAVUN': [
        {'id': '33', 'name': 'KAVUN'},
        {'id': '272', 'name': 'KÜLTÜR BİTKİLERİ'},
        {'id': '150', 'name': 'SEBZE'}
    ],
    'FASULYE': [
        {'id': '34', 'name': 'FASULYE'},
        {'id': '272', 'name': 'KÜLTÜR BİTKİLERİ'},
        {'id': '150', 'name': 'SEBZE'}
    ],
    'NOHUT': [
        {'id': '40', 'name': 'NOHUT'},
        {'id': '272', 'name': 'KÜLTÜR BİTKİLERİ'}
    ],
    'MERCIMEK': [
        {'id': '41', 'name': 'MERCİMEK'},
        {'id': '272', 'name': 'KÜLTÜR BİTKİLERİ'}
    ],
    'MERCİMEK': [
        {'id': '41', 'name': 'MERCİMEK'},
        {'id': '272', 'name': 'KÜLTÜR BİTKİLERİ'}
    ],
    'YONCA': [
        {'id': '45', 'name': 'YONCA'},
        {'id': '272', 'name': 'KÜLTÜR BİTKİLERİ'}
    ]
}

