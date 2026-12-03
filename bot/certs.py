# -*- coding: utf-8 -*-
"""
Проверка сертификатов HTTPS.

На этом компьютере в хранилище Windows не хватает корневого сертификата SSL.com,
поэтому обычная проверка обрывала связь с сервером событий ВКонтакте.
Бот берёт полный набор корневых сертификатов из файла cacert.pem рядом с собой.
"""
import os
import ssl

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
BUNDLE = os.path.join(BASE_DIR, "cacert.pem")
# Российские корневые сертификаты: нужны для MAX (platform-api2.max.ru).
BUNDLE_RU = os.path.join(BASE_DIR, "cacert-ru.pem")

_found = None


def bundle_path():
    """Ищет файл с корневыми сертификатами. Возвращает путь или пустую строку."""
    global _found
    if _found is not None:
        return _found

    variants = []
    env = os.environ.get("SSL_CERT_FILE", "")
    if env:
        variants.append(env)
    variants.append(BUNDLE)

    for path in variants:
        if path and os.path.isfile(path) and os.path.getsize(path) > 10000:
            _found = path
            return _found

    try:
        import certifi  # noqa: F401
        _found = certifi.where()
        return _found
    except ImportError:
        pass

    try:
        import pip._vendor.certifi as vendor
        _found = vendor.where()
        return _found
    except Exception:  # noqa: BLE001
        pass

    _found = ""
    return _found


def context():
    """Контекст HTTPS: проверка сертификата включена всегда."""
    path = bundle_path()
    ctx = None
    if path:
        try:
            ctx = ssl.create_default_context(cafile=path)
        except (ssl.SSLError, OSError):
            ctx = None
    if ctx is None:
        ctx = ssl.create_default_context()
    # Добавляем российские корневые сертификаты (для MAX), если файл есть.
    if os.path.isfile(BUNDLE_RU) and os.path.getsize(BUNDLE_RU) > 1000:
        try:
            ctx.load_verify_locations(cafile=BUNDLE_RU)
        except (ssl.SSLError, OSError):
            pass
    return ctx
