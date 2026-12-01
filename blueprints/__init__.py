# -*- coding: utf-8 -*-
"""
QR COMPARE AND BKST - BLUEPRINT KAYIT MERKEZI
Tum moduler Blueprint'leri tek merkezden Flask uygulamasina baglar.
"""
from flask import Flask

def register_all_blueprints(app: Flask):
    """Mevcut tum blueprint'leri uygulamaya kaydeder."""
    from blueprints.pages_bp import pages_bp
    app.register_blueprint(pages_bp)

    from blueprints.stats_bp import stats_bp
    app.register_blueprint(stats_bp)

    from blueprints.compare_bp import compare_bp
    app.register_blueprint(compare_bp)

    from blueprints.cikis_bp import cikis_bp
    app.register_blueprint(cikis_bp)

    from blueprints.bkst_bp import bkst_bp
    app.register_blueprint(bkst_bp)

    from blueprints.stock_bp import stock_bp
    app.register_blueprint(stock_bp)

    from blueprints.auth_bp import auth_bp
    app.register_blueprint(auth_bp)

    from blueprints.system_bp import system_bp
    app.register_blueprint(system_bp)

    from blueprints.admin_bp import admin_bp
    app.register_blueprint(admin_bp)

    from blueprints.sync_bp import sync_bp
    app.register_blueprint(sync_bp)

    from blueprints.mobile_bp import mobile_bp
    app.register_blueprint(mobile_bp)

    from blueprints.release_bp import release_bp
    app.register_blueprint(release_bp)

register_blueprints = register_all_blueprints
