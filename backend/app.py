from flask import Flask, request, jsonify
from flask_cors import CORS
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from werkzeug.middleware.proxy_fix import ProxyFix
from dotenv import load_dotenv
from config import DATABASE_CONFIG, WAPIO_CONFIG, CODE_EXPIRATION_SECONDS, SITE_CONFIG, get_evolution_config, save_evolution_config, get_google_calendar_config, save_google_calendar_config
# Wapio (legacy — dosyalar repoda; runtime devre dışı)
# from config import get_wapio_config, save_wapio_config
# from wapio_compat import run_wapio_compat_check
# from wapio_api_contract import CONTRACT_VERSION
# from wapio_client import (
#     check_session_status as wapio_check_session_status,
#     create_device as wapio_create_device,
#     extract_qr_image,
#     extract_session_id_from_response,
#     get_qr as wapio_get_qr,
#     interpret_session_status,
#     send_text as wapio_send_text,
#     update_webhook as wapio_update_webhook,
# )
from whatsapp_messages import (
    build_aftercare_reminder_message,
    build_appointment_cancelled_message,
    build_appointment_confirmed_message,
    build_appointment_created_customer_message,
    build_appointment_created_staff_message,
    build_appointment_reminder_message,
    build_appointment_rescheduled_customer_message,
    build_appointment_rescheduled_staff_message,
    build_customer_cancel_confirmation_message,
    build_staff_cancel_notification_message,
    build_tattoo_request_received_message,
    build_tattoo_request_staff_message,
    build_verification_code_message,
    build_welcome_message,
    default_welcome_message_template,
    get_welcome_message_template,
    render_welcome_message,
    save_welcome_message_template,
    welcome_placeholder_values,
    WELCOME_MESSAGE_MAX_LEN,
    WELCOME_PLACEHOLDERS,
    get_reminder_hours_before,
    get_webhook_cooldown_seconds,
    get_webhook_url,
    get_webhook_secret,
    format_try,
)
from google_calendar_sync import (
    recolor_staff_events_async,
    link_open_tattoo_request,
    enqueue_appointment_sync,
    enqueue_time_off_sync,
    enqueue_event_delete,
    enqueue_event_deletes,
    kick_queue_worker as kick_gcal_queue,
    drain_queue as drain_gcal_queue,
    ensure_queue_table as ensure_gcal_queue_table,
    ensure_time_off_multi_day_support,
    queue_stats as gcal_queue_stats,
    inbound_sync_health as gcal_inbound_sync_health,
    reset_calendar_service as reset_gcal_service,
    set_connection_provider as set_gcal_connection_provider,
    is_google_calendar_enabled,
    credentials_file_ok,
    get_service_account_email,
    google_api_reachable,
    probe_google_calendar,
    load_external_busy_minutes,
    set_slot_validator as set_gcal_slot_validator,
    run_gcal_inbound_tick,
    reset_inbound_state as reset_gcal_inbound_state,
    parse_calendar_aliases,
    merge_calendar_aliases,
    reset_artists_cache as reset_gcal_artists_cache,
    set_cancel_notifier as set_gcal_cancel_notifier,
    set_reschedule_notifier as set_gcal_reschedule_notifier,
    set_import_notifier as set_gcal_import_notifier,
    set_push_notifier as set_gcal_push_notifier,
    is_real_customer_phone,
)
from whatsapp_provider import (
    WAPIO_INTEGRATION_ENABLED,
    check_whatsapp_health,
    get_whatsapp_provider,
    is_whatsapp_demo_mode,
    send_whatsapp_message,
    welcome_message_enabled,
)
from evolution_webhook import parse_evolution_inbound
from evolution_client import (
    connect_instance as evolution_connect_instance,
    create_instance as evolution_create_instance,
    extract_instance_name_from_response,
    extract_qr_image as evolution_extract_qr_image,
    interpret_connection_status as evolution_interpret_connection_status,
    resolve_evolution_connection,
    set_webhook as evolution_set_webhook,
)

def _wapio_disabled_json():
    """Wapio admin/health uçları — WAPIO_INTEGRATION_ENABLED=False iken."""
    return jsonify({
        'success': False,
        'status': 'disabled',
        'message': 'Wapio devre dışı. Evolution API kullanılıyor.',
    }), 503

from uptime_monitor import (
    check_google_calendar_uptime,
    http_status_for_probe,
    monitor_payload,
    ping_uptimerobot_heartbeat,
    uptime_catalog,
)
from loyalty_points import (
    LoyaltyCodeError,
    apply_percent_discount,
    attach_loyalty_code_to_request,
    award_loyalty_on_completion,
    build_loyalty_summary,
    get_request_loyalty_discount,
    mark_redemption_used,
    redeem_loyalty_discount,
    validate_loyalty_code_for_customer,
)
import push_notifications as push_notif
import staff_settings
from customer_contact import (
    display_phone, is_placeholder_phone, make_placeholder_phone, normalize_instagram,
)
import math
import os
import random
import time
import psycopg2
from psycopg2 import pool
import hashlib
import hmac
import secrets
from decimal import Decimal
import bcrypt
import jwt
import logging
import re
import phonenumbers
import atexit
from functools import wraps
from datetime import datetime, timedelta, time as dt_time
from urllib.parse import urlparse
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from threading import Lock, Thread
from marshmallow import Schema, fields, ValidationError
import psutil

from logging_setup import setup_logging, log_error, log_warning
from error_codes import (
    E_AUTH_001,
    E_BKP_001,
    E_DB_001,
    E_DB_002,
    E_DB_003,
    E_GCAL_005,
    E_REQ_001,
    E_SCH_001,
    E_UNK_001,
    E_WA_002,
    E_WA_003,
    E_WA_004,
    E_WA_005,
    W_CFG_001,
)

load_dotenv()

# =============================================
# LOGGING CONFIGURATION
# =============================================
import sys

# Force UTF-8 encoding for stdout/stderr
if sys.platform == 'win32':
    sys.stdout.reconfigure(encoding='utf-8')
    sys.stderr.reconfigure(encoding='utf-8')

setup_logging()
logger = logging.getLogger(__name__)

app = Flask(__name__)
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024  # 16 MB max upload size

def build_cors_origins():
    """CORS origin listesini env + varsayılanlardan üret."""
    defaults = [
        "http://localhost", "http://localhost:80", "http://127.0.0.1", "http://127.0.0.1:80",
        "http://localhost:8000", "http://localhost:8080", "http://127.0.0.1:8000", "http://127.0.0.1:8080",
        "https://randevu-rooftattoogallery.com", "http://randevu-rooftattoogallery.com"
    ]

    env_list = []
    raw_origins = (os.getenv('CORS_ALLOWED_ORIGINS') or '').strip()
    if raw_origins:
        env_list = [o.strip() for o in raw_origins.split(',') if o.strip()]

    # Env tanımlı olsa bile lokal geliştirme origin'lerini koru (sadece prod URL ile ezme)
    origins = list(dict.fromkeys((env_list or []) + defaults))

    frontend_origin = (os.getenv('FRONTEND_ORIGIN') or '').strip()
    if frontend_origin and frontend_origin not in origins:
        origins.append(frontend_origin)

    randevu_url = (SITE_CONFIG.get('randevu_url') or '').strip().rstrip('/')
    if randevu_url and randevu_url not in origins:
        origins.append(randevu_url)

    return origins


CORS(app, resources={r"/api/*": {
    "origins": build_cors_origins(),
    "methods": ["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    "allow_headers": ["Content-Type", "Authorization"],
    "supports_credentials": True,
    "max_age": 600
}})

# =============================================
# RATE LIMITING
# =============================================
# "memory://" her gunicorn worker'inda ayri bir sayac tutar — birden fazla
# worker'da giris/OTP gibi hassas endpoint'lerin dakikalik limiti fiilen
# worker sayisiyla katlanir. REDIS_URL tanimliysa paylasimli sayac icin
# Redis kullanilir; tanimli degilse (yerel gelistirme) memory'ye duser.
# Uygulamaya yalnizca nginx (unix socket) uzerinden ulasilir; nginx istemci IP'sini
# X-Forwarded-For'a ekler. ProxyFix olmadan get_remote_address hep ayni (proxy) IP'yi
# gorur ve TUM kullanicilar ayni rate-limit kovasini paylasir (bir kisi herkesi
# giristen kilitleyebilir). Proxy'nin son eklemesine guvenilir (x_for=1).
TRUSTED_PROXY_COUNT = int(os.getenv('TRUSTED_PROXY_COUNT', '1'))
if TRUSTED_PROXY_COUNT > 0:
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=TRUSTED_PROXY_COUNT, x_proto=TRUSTED_PROXY_COUNT)

limiter = Limiter(
    app=app,
    key_func=get_remote_address,
    default_limits=["10000 per day", "2000 per hour"],
    storage_uri=os.getenv("REDIS_URL") or "memory://",
    strategy="fixed-window"
)
logger.info("Rate limiter initialized (storage=%s)", "redis" if os.getenv("REDIS_URL") else "memory")

# JWT Secret Key — .env'de zorunlu; eksik/placeholder/kısa ise prod'da admin
# token'ları sahtelenebilir hale gelir, bu yüzden başlangıçta sert şekilde durdurur.
_JWT_SECRET_PLACEHOLDERS = {
    '', 'change-me', 'changeme', 'change_me',
    'change_me_to_a_long_random_secret', 'roof-tattoo-admin-secret-change-me',
}
JWT_SECRET = os.getenv('JWT_SECRET', '')
_app_debug = os.getenv('APP_DEBUG', 'false').strip().lower() == 'true'
if JWT_SECRET.strip().lower() in _JWT_SECRET_PLACEHOLDERS or len(JWT_SECRET.strip()) < 32:
    if _app_debug:
        JWT_SECRET = secrets.token_urlsafe(48)
        logger.warning(
            "JWT_SECRET eksik/zayıf — APP_DEBUG=true olduğu için geçici, "
            "her yeniden başlatmada değişen bir secret üretildi. Bu secret ile "
            "üretilmiş token'lar restart sonrası geçersiz olur. Production'da "
            "JWT_SECRET'i .env'de 32+ karakterlik rastgele bir değerle mutlaka set edin."
        )
    else:
        raise RuntimeError(
            "JWT_SECRET .env dosyasında eksik, placeholder veya çok kısa (32+ "
            "karakter gerekli). Bu haliyle admin JWT'leri sahtelenebilir. "
            "Uygulamayı başlatmadan önce güçlü, rastgele bir JWT_SECRET tanımlayın "
            "(örn: python3 -c \"import secrets; print(secrets.token_urlsafe(48))\")."
        )

# Bot Phone Number (webhook filtreleme için)
BOT_PHONE_NUMBER = os.getenv('BOT_PHONE_NUMBER', '5359708001')

# Doğrulama kodları artık database'de saklanıyor (verification_codes tablosu),
# worker'lar arası paylaşımlı. Bkz: verify_phone_code_from_db(), send_whatsapp_code().

# Doğrulama kodu gönderme istatistikleri (Uptime Robot monitoring için)
verification_stats = []  # List of {'timestamp': float, 'success': bool}
verification_stats_lock = Lock()  # Thread safety için Lock
VERIFICATION_STATS_MAX_AGE = 600  # 10 dakika (sadece son 10 dakikanın istatistikleri tutulur)

# Generic error messages - never expose system details to users
ERROR_MESSAGES = {
    'general': 'Bir hata oluştu. Lütfen tekrar deneyin.',
    'not_found': 'Kayıt bulunamadı.',
    'invalid_input': 'Geçersiz veri girişi.',
    'unauthorized': 'Bu işlem için yetkiniz yok.',
    'database': 'Veritabanı hatası. Lütfen daha sonra tekrar deneyin.',
    'validation': 'Girdiğiniz bilgiler geçerli değil.',
    'duplicate': 'Bu kayıt zaten mevcut.',
}

_TR_MOBILE_RE = re.compile(r'^5[0-9]{9}$')
TR_MOBILE_ERROR = (
    'Geçerli bir cep telefonu girin: 5 ile başlayan 10 hane '
    '(ör. 5301234567). Başında 0 veya +90 yazmayın.'
)


def parse_tr_mobile(phone):
    """TR cep: 5XXXXXXXXX. 05xx / +90 5xx kabul, 0530682054 gibi eksik/hatalı red."""
    raw = str(phone or '').strip()
    if not raw or '@' in raw:
        return None
    digits = ''.join(c for c in raw if c.isdigit())
    if digits.startswith('90'):
        digits = digits[2:]
    if digits.startswith('0'):
        digits = digits.lstrip('0')
    if _TR_MOBILE_RE.fullmatch(digits):
        return digits
    return None


MOBILE_ERROR = (
    'Geçerli bir telefon numarası girin — Türkiye için 5 ile başlayan 10 hane '
    '(ör. 5301234567), yurt dışı için ülke koduyla birlikte (ör. +44 7911 123456).'
)


def parse_mobile_number(phone):
    """TR (varsayilan bolge) veya '+' ile baslayan herhangi bir ulke icin
    telefon numarasini ayristirip DB'ye yazilacak formata cevirir.

    - Turk numaralari: geriye donuk uyumluluk icin CIPLAK 10 hane
      (5XXXXXXXXX) — mevcut musteri kayitlari, arama/eslestirme mantigi
      bu formata gore calisiyor.
    - Yurt disi numaralar: ulke kodu dahil TAM basamaklar (ör. Ingiltere
      +44 7911 123456 -> '447911123456'), hic kirpma yapilmadan.

    Bu fonksiyon hem HAM kullanici girdisiyle (orn. "+44 7911 123456")
    hem de daha once bu fonksiyondan gecmis, zaten normallestirilmis bir
    degerle (orn. "447911123456", "+" olmadan) tekrar cagrilabilir —
    booking akisinin sonraki adimlari (register-customer, tattoo-requests
    vb.) ayni "phone" degerini tekrar backend'e gonderiyor. Bu yuzden
    "+" ile baslamayan ama TR olarak gecerli olmayan bir girdi icin de
    uluslararasi yorum denenir.

    Turk SABIT hatlari kabul edilmez (WhatsApp/cep bekleniyor). Eskiden "+"si
    dusmus 10 haneli yurt disi numaralar (ör. 4366012345 = +43...) 0436'li bir
    sabit hat sanilip basina 90 ekleniyordu.

    Gecersiz/ayristirilamayan girdi icin None doner.
    """
    raw = str(phone or '').strip()
    if not raw or '@' in raw:
        return None

    if raw.startswith('00'):
        raw = f'+{raw[2:]}'
    candidates = [(raw, None)] if raw.startswith('+') else [(raw, 'TR'), (f'+{raw}', None)]
    for value, region in candidates:
        try:
            parsed = phonenumbers.parse(value, region)
        except phonenumbers.NumberParseException:
            continue
        if not phonenumbers.is_valid_number(parsed):
            continue
        e164_digits = phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164).lstrip('+')
        if parsed.country_code == 90:
            if len(e164_digits) == 12 and e164_digits.startswith('905'):
                return e164_digits[2:]  # Turk numarasi: ciplak 10 hane
            continue
        if _TR_MOBILE_RE.fullmatch(e164_digits):
            # Kayit bicimi "+"siz oldugundan TR cep numarasiyla karisir
            # (ör. Kuba +53, 10 hane); yanlis kisiye mesaj gitmesin.
            continue
        return e164_digits
    return None


# =============================================
# INPUT VALIDATION SCHEMAS (Marshmallow)
# =============================================
class SendCodeSchema(Schema):
    """Doğrulama kodu gönderme için input validation schema"""
    phone = fields.String(required=True)

# =============================================
# DATABASE CONNECTION POOL
# =============================================
# Connection pool ayarları (100+ eşzamanlı kullanıcı için optimize edildi)
# ÖNEMLİ: Bu, TEK bir gunicorn worker'ının havuzu — her worker kendi pool'unu
# oluşturur (bkz. init_db_pool). Gerçek toplam bağlantı sayısı yaklaşık
# (worker sayısı × DB_POOL_MAX_CONN)'dur. Varsayılan gunicorn worker sayısı
# cpu_count()*2+1 olduğundan, eski varsayılanlar (10/50) 4 CPU'lu bir
# sunucuda 9 worker × 50 = 450 bağlantıya kadar çıkabiliyordu — PostgreSQL'in
# tipik max_connections=100 sınırını fazlasıyla aşıp tüm veritabanını
# kilitleyebilirdi. Küçük/orta ölçekli bir stüdyo için düşük varsayılanlar
# yeterli; yüksek trafikte .env üzerinden worker sayısına göre ayarlayın.
DB_POOL_MIN_CONN = int(os.getenv('DB_POOL_MIN_CONN', '2'))   # Minimum bağlantı sayısı (worker başına)
DB_POOL_MAX_CONN = int(os.getenv('DB_POOL_MAX_CONN', '8'))   # Maksimum bağlantı sayısı (worker başına)
DB_CONNECTION_TIMEOUT = int(os.getenv('DB_CONNECTION_TIMEOUT', '10'))  # Bağlantı alma timeout (saniye)

# Connection pool - her worker process başladığında oluşturulacak
# --preload ile paylaşılan pool yerine, her worker'ın kendi pool'u olacak
db_pool = None

def init_db_pool():
    """Veritabanı bağlantı havuzunu başlat (worker başlangıcında çağrılır)"""
    global db_pool
    if db_pool is None:
        try:
            db_pool = pool.ThreadedConnectionPool(
                minconn=DB_POOL_MIN_CONN,
                maxconn=DB_POOL_MAX_CONN,
                **DATABASE_CONFIG
            )
            logger.info(
                "Veritabani baglanti havuzu olusturuldu | min=%s max=%s",
                DB_POOL_MIN_CONN,
                DB_POOL_MAX_CONN,
            )
        except Exception as e:
            log_error(
                logger,
                E_DB_001,
                "Veritabani baglanti havuzu olusturulamadi",
                exc=e,
            )
            if 'SSL' in str(e) and os.getenv('DATABASE_SSLMODE'):
                log_warning(
                    logger,
                    W_CFG_001,
                    "Yerel PostgreSQL kullaniliyorsa .env icinden DATABASE_SSLMODE satirini kaldirin",
                )
            db_pool = None

# İlk başlatma
init_db_pool()


def _is_connection_alive(conn):
    """Havuzdan gelen bağlantının gerçekten çalıştığını doğrula."""
    try:
        prev_autocommit = conn.autocommit
        conn.autocommit = True
        with conn.cursor() as cur:
            cur.execute('SELECT 1')
        conn.autocommit = prev_autocommit
        return True
    except Exception:
        return False


def get_db_connection(timeout=None):
    """
    Havuzdan veritabanı bağlantısı al
    
    Args:
        timeout: Bağlantı alma timeout süresi (saniye). None ise DB_CONNECTION_TIMEOUT kullanılır.
    
    Returns:
        psycopg2 connection object
        
    Raises:
        Exception: Veritabanı havuzu kullanılamıyor veya timeout
    """
    if db_pool is None:
        raise Exception("Veritabanı havuzu kullanılamıyor")
    
    timeout = timeout or DB_CONNECTION_TIMEOUT
    start_time = time.time()
    
    try:
        # getconn() blocking bir çağrı - timeout kontrolü için manuel kontrol
        # Not: psycopg2 pool'un kendi timeout mekanizması yok, bu yüzden manuel kontrol
        while True:
            try:
                conn = db_pool.getconn()
                if conn:
                    # Havuzdan kapalı/bozuk bağlantı geldiyse at ve yenisini iste
                    if getattr(conn, 'closed', 0) or not _is_connection_alive(conn):
                        try:
                            db_pool.putconn(conn, close=True)
                        except Exception:
                            pass
                        continue
                    conn.autocommit = False
                    elapsed = time.time() - start_time
                    if elapsed > 0.5:  # 0.5 saniyeden fazla beklediyse logla
                        logger.warning(f"DB bağlantısı {elapsed:.2f} saniyede alındı (yavaş)")
                    return conn
            except pool.PoolError:
                # Pool exhausted - kısa bir süre bekle ve tekrar dene
                elapsed = time.time() - start_time
                if elapsed >= timeout:
                    log_error(
                        logger,
                        E_DB_002,
                        "Veritabani baglanti havuzu doldu",
                        timeout_s=timeout,
                    )
                    raise Exception("Sistem yoğun, lütfen tekrar deneyin")
                time.sleep(0.1)  # 100ms bekle
                
    except Exception as e:
        if str(e) == "Sistem yoğun, lütfen tekrar deneyin":
            raise
        log_error(logger, E_DB_002, "Veritabani baglantisi alinamadi", exc=e)
        raise


def release_db_connection(conn, close=False):
    """Bağlantıyı havuza geri ver (hatalı bağlantıları close=True ile kapat).

    Havuzdaki baglantilar autocommit=False ile olusturuluyor; bazi
    fonksiyonlar (ozellikle salt-okunur SELECT'ler) commit/rollback
    cagirmadan bu fonksiyonu cagirirsa, baglanti "acik transaction"
    durumunda havuza geri doner. Bir sonraki kullanici o baglantiyi
    alip conn.autocommit degistirmeye calisirsa (orn. drain_whatsapp_queue,
    send_appointment_reminders) psycopg2.ProgrammingError: "set_session
    cannot be used inside a transaction" ile coker — hatanin kaynagi ile
    ortaya ciktigi yer farkli oldugundan tespiti zor. Tek tek her cagri
    yerini duzeltmek yerine, burada merkezi bir savunma: kapatilmiyorsa
    ve baglanti acik bir transaction'daysa once rollback et.
    """
    if db_pool and conn:
        try:
            if not close and not getattr(conn, 'closed', 0):
                try:
                    if conn.get_transaction_status() != psycopg2.extensions.TRANSACTION_STATUS_IDLE:
                        conn.rollback()
                except Exception:
                    close = True  # rollback da basarisizsa baglantiyi guvenli tarafta kapat

            if close or getattr(conn, 'closed', 0):
                db_pool.putconn(conn, close=True)
            else:
                db_pool.putconn(conn)
        except Exception as e:
            log_error(logger, E_DB_003, "Veritabani baglantisi havuza geri verilemedi", exc=e)


# Takvim senkronu kendi bağlantısını açmak yerine bu havuzu kullansın
set_gcal_connection_provider(get_db_connection, release_db_connection)


# =============================================
# HEALTH CHECK ENDPOINT (UptimeRobot için)
# =============================================
@app.route('/api/health', methods=['GET'])
@limiter.exempt
def health_check():
    """Sistem sağlık kontrolü - UptimeRobot için"""
    status = {
        'status': 'healthy',
        'timestamp': datetime.now().isoformat(),
        'database': {'connected': False},  # Dictionary olarak başlat
        'services': {
            'flask': True,
            'scheduler': scheduler.running if scheduler else False
        }
    }
    
    # Veritabanı bağlantı kontrolü
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT 1")
        cursor.close()
        status['database']['connected'] = True
    except Exception as e:
        status['status'] = 'unhealthy'
        status['database_error'] = str(e)
        logger.error(f"Health check - DB hatası: {e}")
    finally:
        release_db_connection(conn)
    
    # Memory kullanımı (monitoring için)
    try:
        process = psutil.Process(os.getpid())
        memory_info = process.memory_info()
        status['memory'] = {
            'rss_mb': round(memory_info.rss / 1024 / 1024, 2),  # Resident Set Size (MB)
            'vms_mb': round(memory_info.vms / 1024 / 1024, 2),  # Virtual Memory Size (MB)
            'percent': round(process.memory_percent(), 2)  # Memory kullanım yüzdesi
        }
        
        # Dictionary boyutları (memory leak takibi için)
        # Verification codes artık database'de, count al
        conn = None
        try:
            conn = get_db_connection()
            cursor = conn.cursor()
            cursor.execute("SELECT COUNT(*) FROM verification_codes WHERE expires_at > NOW()")
            verification_count = cursor.fetchone()[0]
            cursor.close()
            status['memory']['verification_codes_count'] = verification_count
        except Exception as e:
            status['memory']['verification_codes_count'] = -1
            logger.warning(f"Verification codes count hatası: {e}")
        finally:
            release_db_connection(conn)
        # Database'deki webhook cooldown kayıt sayısı
        conn = None
        try:
            conn = get_db_connection()
            cursor = conn.cursor()
            cursor.execute("SELECT COUNT(*) FROM webhook_cooldown")
            webhook_count = cursor.fetchone()[0]
            cursor.close()
            status['database']['webhook_cooldown_count'] = webhook_count
        except Exception as e:
            status['database']['webhook_cooldown_count'] = -1
            logger.warning(f"Webhook cooldown count hatası: {e}")
        finally:
            release_db_connection(conn)
        status['memory']['webhook_processed_ids_count'] = len(webhook_processed_message_ids)
        
    except Exception as e:
        logger.warning(f"Memory monitoring hatası: {e}")
        status['memory'] = {'error': 'Could not retrieve memory info'}
    
    status['probe'] = 'up' if status['status'] == 'healthy' else 'down'
    http_status = 200 if status['status'] == 'healthy' else 503
    return jsonify(status), http_status


@app.route('/api/health/verification-codes', methods=['GET'])
@limiter.exempt  # Monitoring endpoint'i rate limit'ten muaf
def health_check_verification_codes():
    """Doğrulama kodu gönderme sağlık kontrolü - UptimeRobot için
    
    Son 10 dakika içindeki başarı/başarısızlık oranını kontrol eder.
    Başarısızlık oranı %50'den fazlaysa veya son 5 dakika içinde hiç başarılı gönderim yoksa 503 döndürür.
    """
    current_time = time.time()
    
    with verification_stats_lock:
        # Son 10 dakika içindeki istatistikleri al
        cutoff_time_10min = current_time - VERIFICATION_STATS_MAX_AGE
        recent_stats = [stat for stat in verification_stats if stat['timestamp'] > cutoff_time_10min]
        
        # Son 5 dakika içindeki istatistikleri al
        cutoff_time_5min = current_time - 300  # 5 dakika
        recent_5min_stats = [stat for stat in recent_stats if stat['timestamp'] > cutoff_time_5min]
    
    # İstatistikleri hesapla
    total_count = len(recent_stats)
    success_count = sum(1 for stat in recent_stats if stat['success'])
    failure_count = total_count - success_count
    
    total_5min_count = len(recent_5min_stats)
    success_5min_count = sum(1 for stat in recent_5min_stats if stat['success'])
    
    # Başarı oranı
    success_rate = (success_count / total_count * 100) if total_count > 0 else 100.0
    
    status_data = {
        'status': 'healthy',
        'timestamp': datetime.now().isoformat(),
        'last_10_minutes': {
            'total': total_count,
            'success': success_count,
            'failure': failure_count,
            'success_rate': round(success_rate, 2)
        },
        'last_5_minutes': {
            'total': total_5min_count,
            'success': success_5min_count,
            'failure': total_5min_count - success_5min_count
        }
    }
    
    # Sağlık kontrolü kriterleri
    # 1. Son 10 dakika içinde en az 3 deneme varsa ve başarı oranı %50'den düşükse
    # 2. VEYA son 5 dakika içinde en az 2 deneme varsa ama hiç başarılı gönderim yoksa
    is_unhealthy = False
    
    if total_count >= 3 and success_rate < 50:
        is_unhealthy = True
        status_data['status'] = 'unhealthy'
        status_data['reason'] = f'Başarı oranı çok düşük: %{round(success_rate, 2)}'
    
    if total_5min_count >= 2 and success_5min_count == 0:
        is_unhealthy = True
        status_data['status'] = 'unhealthy'
        status_data['reason'] = 'Son 5 dakika içinde hiç başarılı gönderim yok'
    
    http_status = 503 if is_unhealthy else 200
    return jsonify(status_data), http_status


@app.route('/api/health/whatsapp', methods=['GET'])
@limiter.exempt
def health_check_whatsapp():
    """Aktif WhatsApp sağlayıcısı (Evolution veya Wapio) — UptimeRobot."""
    try:
        debug_mode = request.args.get('debug', '').lower() == 'true'
        result = check_whatsapp_health()
        healthy = bool(result.get('healthy'))
        response_data = {
            'probe': 'up' if healthy else 'down',
            'status': 'healthy' if healthy else 'unhealthy',
            'timestamp': datetime.now().isoformat(),
            'provider': result.get('provider'),
            'connection': result.get('connection'),
        }
        if debug_mode:
            response_data['http_status'] = result.get('http_status')
        if not healthy:
            response_data['reason'] = result.get('reason') or 'WhatsApp bağlantısı yok'
            return jsonify(response_data), 503
        return jsonify(response_data), 200
    except Exception as e:
        logger.error(f"WhatsApp health check hatası: {e}")
        return jsonify({
            'probe': 'down',
            'status': 'unhealthy',
            'reason': str(e),
            'timestamp': datetime.now().isoformat(),
        }), 503


@app.route('/api/health/google-calendar', methods=['GET'])
@limiter.exempt
def health_check_google_calendar():
    """Google Takvim ağı / kimlik — UptimeRobot. Senkron kapalıysa skip."""
    probe, extra = check_google_calendar_uptime()
    return jsonify(monitor_payload(probe, extra)), http_status_for_probe(probe)


@app.route('/api/uptime', methods=['GET'])
@limiter.exempt
def uptime_monitor_catalog():
    """UptimeRobot monitör listesi (URL’ler ve açıklamalar)."""
    return jsonify(uptime_catalog()), 200


@app.route('/api/health/wapio', methods=['GET'])
@limiter.exempt  # Monitoring endpoint'i rate limit'ten muaf
def health_check_wapio():
    """Legacy Wapio health — devre dışı; /api/health/whatsapp kullanın."""
    return jsonify({
        'status': 'disabled',
        'provider': get_whatsapp_provider(),
        'message': 'Wapio devre dışı — /api/health/whatsapp kullanın',
        'timestamp': datetime.now().isoformat(),
    }), 200


def cleanup_expired_verification_codes():
    """
    Expire olan doğrulama kodlarını temizle (Database tabanlı)
    Her 5 dakikada bir çalışır (scheduler ile)
    Artık database tabanlı olduğu için worker'lar arası paylaşımlı
    """
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        # Süresi dolan kodları sil
        cursor.execute("DELETE FROM verification_codes WHERE expires_at < NOW()")
        deleted_count = cursor.rowcount
        conn.commit()
        cursor.close()
        
        if deleted_count > 0:
            logger.info(f"Expired verification codes cleaned: {deleted_count}")
        
        return deleted_count
    except Exception as e:
        if conn:
            conn.rollback()
        logger.error(f"cleanup_expired_verification_codes hatası: {e}")
        return 0
    finally:
        release_db_connection(conn)


def cleanup_expired_webhook_messages():
    """
    Expire olan webhook cooldown kayıtlarını temizle (Database tabanlı)
    Cooldown süresi (48 saat) geçmiş kayıtları sil
    Her 1 saatte bir çalışır (scheduler ile)
    Artık database tabanlı olduğu için worker'lar arası paylaşımlı ve memory leak sorunu yok
    """
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        # 24 saatten eski kayıtları sil
        cursor.execute("""
            DELETE FROM webhook_cooldown 
            WHERE last_sent_at < NOW() - INTERVAL '%s seconds'
        """, (WEBHOOK_COOLDOWN_SECONDS,))
        
        deleted_count = cursor.rowcount
        conn.commit()
        cursor.close()
        
        if deleted_count > 0:
            logger.info(f"Expired webhook cooldown records cleaned: {deleted_count}")
        
        return deleted_count
    except Exception as e:
        if conn:
            conn.rollback()
        logger.error(f"cleanup_expired_webhook_messages hatası: {e}")
        return 0
    finally:
        release_db_connection(conn)


def cleanup_expired_pending_appointments():
    """Geçmiş tarihli ve hala 'pending' durumundaki randevuları sil (iptal yerine direkt sil)"""
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        # Bugünden önceki tarihli ve pending durumundaki randevuları sil (iptal yerine direkt sil)
        cursor.execute("""
            DELETE FROM appointments 
            WHERE status = 'pending' 
              AND appointment_date < CURRENT_DATE
            RETURNING id, appointment_date, google_event_id
        """)
        
        deleted = cursor.fetchall()
        # Takvimdeki etkinlikler de gitmeli; silme işi satırla aynı commit'e girer
        enqueue_event_deletes(cursor, [row[2] for row in deleted if row[2]])
        conn.commit()
        cursor.close()
        
        if deleted:
            logger.info(f"Geçmiş tarihli {len(deleted)} bekleyen randevu otomatik silindi: {deleted}")
            kick_gcal_queue()
        
        return len(deleted)
    except Exception as e:
        if conn:
            conn.rollback()
        logger.error(f"cleanup_expired_pending_appointments hatası: {e}")
        return 0
    finally:
        release_db_connection(conn)


def cleanup_old_cancelled_appointments():
    """30 günden eski cancelled randevuları sil (veritabanı şişmesini önler)"""
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        # 30 günden eski cancelled randevuları sil
        cursor.execute("""
            DELETE FROM appointments 
            WHERE status = 'cancelled' 
            AND created_at < NOW() - INTERVAL '30 days'
            RETURNING id, appointment_date, appointment_time, google_event_id
        """)
        
        deleted = cursor.fetchall()
        enqueue_event_deletes(cursor, [row[3] for row in deleted if row[3]])
        conn.commit()
        cursor.close()
        
        if deleted:
            logger.info(f"{len(deleted)} eski cancelled randevu temizlendi (30+ gün)")
            kick_gcal_queue()
        
        return len(deleted)
    except Exception as e:
        if conn:
            conn.rollback()
        logger.error(f"cleanup_old_cancelled_appointments hatası: {e}")
        return 0
    finally:
        release_db_connection(conn)


# Takvim kuyruğu tablosu, randevu silen temizlik işinden önce hazır olmalı
try:
    ensure_gcal_queue_table()
except Exception as e:
    logger.warning(f"Takvim senkron kuyruğu hazırlanamadı: {e}")

try:
    ensure_time_off_multi_day_support()
except Exception as e:
    logger.warning(f"Coklu gunluk Off Day destegi hazirlanamadi: {e}")

# Uygulama başlatıldığında temizlik yap
try:
    cleanup_expired_pending_appointments()
except Exception as e:
    logger.warning(f"Başlangıç temizliği yapılamadı: {e}")


def get_phone_from_lid(lid_number):
    """@lid numarası — OpenAPI'de GetContact yok; numara olduğu gibi kullanılır."""
    logger.info(f"@lid formatı korunuyor (GetContact OpenAPI'de yok): {lid_number}")
    return None


def ensure_whatsapp_queue_table():
    """Kalici WhatsApp retry kuyrugu icin tabloyu olusturur (yoksa).

    Evolution API anlik olarak kapaliysa/hata donuyorsa send_wapio_message
    tek seferlik denemeyle basarisiz oluyordu ve mesaj kalici olarak
    kayboluyordu (talep bildirimi, randevu onayi, iptal bildirimi gibi tekrar
    denenmeyen tum mesajlar icin). Bu tablo basarisiz mesajlari kuyruklar,
    drain_whatsapp_queue (2 dk'da bir) ustel geri cekilmeyle tekrar dener.
    """
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS whatsapp_message_queue (
                id SERIAL PRIMARY KEY,
                phone VARCHAR(40) NOT NULL,
                message TEXT NOT NULL,
                status VARCHAR(20) NOT NULL DEFAULT 'pending',
                attempts INTEGER NOT NULL DEFAULT 0,
                max_attempts INTEGER NOT NULL DEFAULT 6,
                next_attempt_at TIMESTAMP NOT NULL DEFAULT NOW(),
                last_error TEXT,
                created_at TIMESTAMP NOT NULL DEFAULT NOW(),
                sent_at TIMESTAMP
            )
            """
        )
        cursor.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_whatsapp_queue_pending
            ON whatsapp_message_queue (next_attempt_at)
            WHERE status = 'pending'
            """
        )
        conn.commit()
        cursor.close()
    except Exception as e:
        if conn:
            conn.rollback()
        logger.warning('ensure_whatsapp_queue_table: %s', e)
    finally:
        release_db_connection(conn)


def _enqueue_whatsapp_retry(phone, message, error=None):
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO whatsapp_message_queue (phone, message, last_error)
            VALUES (%s, %s, %s)
            """,
            (phone, message, (str(error)[:300] if error else None)),
        )
        conn.commit()
        cursor.close()
        logger.info("WhatsApp mesaji retry kuyruguna eklendi | phone=%s", phone)
    except Exception as e:
        if conn:
            conn.rollback()
        logger.warning(f"WhatsApp retry kuyruguna eklenemedi: {e}")
    finally:
        release_db_connection(conn)


# Ban riski azaltma: toplu WhatsApp gonderimlerinde (hatirlatma job'lari,
# retry kuyrugu) mesajlar arasinda rastgele bekleme. Evolution API resmi
# olmayan bir API oldugundan, ayni numaradan kisa surede arka arkaya cok
# sayida mesaj atmak bot/spam davranisi olarak algilanip hesabin
# banlanma riskini artirir. Tek seferlik gonderimlerde (OTP vb.) kullanilmaz.
WHATSAPP_BULK_SEND_MIN_DELAY = float(os.getenv('WHATSAPP_BULK_SEND_MIN_DELAY_SECONDS', '4'))
WHATSAPP_BULK_SEND_MAX_DELAY = float(os.getenv('WHATSAPP_BULK_SEND_MAX_DELAY_SECONDS', '18'))

# Saatlik/gunluk toplu gonderim tavani (ayni amac: ban riski). Studyonun
# gercek hacmi (~7 randevu/gun, randevu basina en fazla 2 otomatik mesaj)
# gozetilerek bol paylı belirlendi — normal kullanimda hic devreye girmez,
# sadece bir bug/donguye girmis gonderim senaryosunda fren gorevi gorur.
# OTP gibi musteri bekleyen tekil gonderimler bu tavana dahil DEGILDIR.
WHATSAPP_BULK_HOURLY_CAP = int(os.getenv('WHATSAPP_BULK_HOURLY_CAP', '15'))
WHATSAPP_BULK_DAILY_CAP = int(os.getenv('WHATSAPP_BULK_DAILY_CAP', '60'))


def ensure_notifications_table():
    """Panel ici bildirim merkezi icin tabloyu olusturur (yoksa).

    Google Calendar'da mesai/cakisma nedeniyle geri alinan bir surukleme
    gibi "sistemin sessizce yaptigi" degisiklikleri gorunur kilmak icin.
    """
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS notifications (
                id SERIAL PRIMARY KEY,
                staff_id INTEGER NOT NULL REFERENCES artists(id) ON DELETE CASCADE,
                type VARCHAR(40) NOT NULL,
                title VARCHAR(200) NOT NULL,
                message TEXT NOT NULL,
                appointment_id INTEGER REFERENCES appointments(id) ON DELETE SET NULL,
                created_at TIMESTAMP NOT NULL DEFAULT NOW(),
                read_at TIMESTAMP
            )
            """
        )
        cursor.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_notifications_staff_unread
            ON notifications(staff_id, read_at) WHERE read_at IS NULL
            """
        )
        cursor.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_notifications_staff_created
            ON notifications(staff_id, created_at DESC)
            """
        )
        conn.commit()
        cursor.close()
    except Exception as e:
        if conn:
            conn.rollback()
        logger.warning('ensure_notifications_table: %s', e)
    finally:
        release_db_connection(conn)


def ensure_push_subscriptions_table():
    """PWA push bildirimleri icin personel cihaz aboneliklerini tutan tablo.

    Bir personelin birden fazla cihazi (telefon + bilgisayar) ayri ayri
    abone olabilir, o yuzden staff_id UNIQUE degil — endpoint UNIQUE'tir
    (ayni cihaz/tarayici tekrar abone olursa eski kaydin uzerine yazilir).
    """
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS push_subscriptions (
                id SERIAL PRIMARY KEY,
                staff_id INTEGER NOT NULL REFERENCES artists(id) ON DELETE CASCADE,
                endpoint TEXT NOT NULL,
                p256dh TEXT NOT NULL,
                auth TEXT NOT NULL,
                user_agent TEXT,
                created_at TIMESTAMP NOT NULL DEFAULT NOW(),
                last_used_at TIMESTAMP,
                UNIQUE (endpoint)
            )
            """
        )
        cursor.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_push_subscriptions_staff_id
            ON push_subscriptions(staff_id)
            """
        )
        conn.commit()
        cursor.close()
    except Exception as e:
        if conn:
            conn.rollback()
        logger.warning('ensure_push_subscriptions_table: %s', e)
    finally:
        release_db_connection(conn)


def _bulk_send_delay():
    """Toplu gonderim dongulerinde mesajlar arasi rastgele bekleme (ban riski icin)."""
    time.sleep(random.uniform(WHATSAPP_BULK_SEND_MIN_DELAY, WHATSAPP_BULK_SEND_MAX_DELAY))


def ensure_whatsapp_bulk_send_log_table():
    """Toplu gonderim tavani icin gonderim zaman damgalarini tutan tablo."""
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS whatsapp_bulk_send_log (
                id BIGSERIAL PRIMARY KEY,
                sent_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
            """
        )
        cursor.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_whatsapp_bulk_send_log_sent_at
            ON whatsapp_bulk_send_log (sent_at)
            """
        )
        conn.commit()
        cursor.close()
    except Exception as e:
        if conn:
            conn.rollback()
        logger.warning('ensure_whatsapp_bulk_send_log_table: %s', e)
    finally:
        release_db_connection(conn)


def _bulk_send_cap_reached():
    """Saatlik/gunluk toplu gonderim tavani asildi mi?

    Hata durumunda "fail-open" davranir (tavani asilmamis kabul eder) —
    bir izleme sorgusu hatasi yuzunden gercek hatirlatmalarin engellenmesi
    istenmiyor; tavan sadece ek bir guvenlik firkasi.
    """
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT
                COUNT(*) FILTER (WHERE sent_at > NOW() - INTERVAL '1 hour'),
                COUNT(*) FILTER (WHERE sent_at > NOW() - INTERVAL '1 day')
            FROM whatsapp_bulk_send_log
            WHERE sent_at > NOW() - INTERVAL '1 day'
            """
        )
        hourly, daily = cursor.fetchone()
        cursor.close()
        # Salt-okunur sorgu ama baglanti autocommit=False ile havuzdan
        # geliyor — commit/rollback yapilmazsa "acik transaction" durumunda
        # havuza geri doner ve bir sonraki kullanicida (orn. autocommit
        # degistirmeye calisan baska bir fonksiyon) hataya yol acar.
        conn.rollback()
        if hourly >= WHATSAPP_BULK_HOURLY_CAP:
            return True, 'saatlik'
        if daily >= WHATSAPP_BULK_DAILY_CAP:
            return True, 'gunluk'
        return False, None
    except Exception as e:
        if conn:
            try:
                conn.rollback()
            except Exception:
                pass
        logger.warning(f"Bulk gonderim tavani kontrol edilemedi (fail-open): {e}")
        return False, None
    finally:
        release_db_connection(conn)


def _record_bulk_send():
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("INSERT INTO whatsapp_bulk_send_log (sent_at) VALUES (NOW())")
        conn.commit()
        cursor.close()
    except Exception as e:
        if conn:
            conn.rollback()
        logger.warning(f"Bulk gonderim log'u yazilamadi: {e}")
    finally:
        release_db_connection(conn)


_WA_DOWN_LOG_INTERVAL_SECONDS = 600
# Evolution/WhatsApp ~50 dk'da bir kendiliginden yeniden baglaniyor (stream
# error -> reconnect, birkac sn-dk). Kopukluk bu sureden uzun surmedikce
# ERROR (e-posta/push) uretilmez.
_WA_DOWN_ALERT_GRACE_SECONDS = 300
_wa_bulk_state = {'down_since': None, 'last_logged': 0.0}


def _whatsapp_connected_now():
    """Tek olcumluk hizli baglanti kontrolu (hata verirse kopuk sayilir)."""
    try:
        return bool(check_whatsapp_health().get('healthy'))
    except Exception:
        return False


def _whatsapp_session_ready_for_bulk_send():
    """Toplu gonderim oncesi WhatsApp oturumu saglikli mi diye bakar.

    Oturum kopuksa (QR bekliyor, cikis yapilmis, banli olabilir) o turda
    HIC gonderim denenmez — kopuk bir oturuma karsi tekrar tekrar mesaj
    denemek hem sonuc vermez hem de (oturum kismen ayaktaysa) ban riskini
    artirir. Saglik kontrolunun kendisi hata verirse fail-closed davranir
    (bu turu atlar) — cunku amaci zaten temkinli olmak.

    Ilk olcum "kopuk" derse HEMEN e-posta atilmaz: Evolution API'ye anlik
    bir agi/gecikme hiccup'i (ör. VPS'te kisa bir yuk artisi) tek seferlik
    yanlis "kopuk" raporuna yol acabiliyordu (2026-09-22 17:35'te tam
    boyle bir yanlis pozitif yasandi — WhatsApp aslinda baglantiliydi).
    Bu yuzden ilk olcum basarisizsa kisa bir bekleme sonrasi IKINCI bir
    olcum yapilir; e-posta ve "bu turu atla" karari sadece iki olcum de
    basarisizsa (gercekten surekli kopuksa) verilir.
    """
    try:
        result = check_whatsapp_health()
        if bool(result.get('healthy')):
            _wa_bulk_state['down_since'] = None
            return True

        if _wa_bulk_state['down_since'] is None:
            # Ilk "kopuk" olcumu: gecici hiccup olabilir, bir kez daha bak.
            time.sleep(5)
            result = check_whatsapp_health()
            if bool(result.get('healthy')):
                return True
            _wa_bulk_state['down_since'] = time.time()

        # Oturum kopukken her 2 dakikalik turda ERROR yazmak gunluge gunde
        # binlerce satir ekliyordu; hata bildirimi (e-posta/push) zaten kendi
        # sikligiyla giden error_notifier'a bagli, bu yuzden ERROR yalnizca
        # _WA_DOWN_LOG_INTERVAL_SECONDS'te bir yazilir, arada DEBUG.
        now = time.time()
        down_for = now - _wa_bulk_state['down_since']
        if down_for < _WA_DOWN_ALERT_GRACE_SECONDS:
            # Kisa sureli kopukluk (muhtemelen otomatik yeniden baglanma):
            # alarm yok, sadece bu tur atlanir.
            logger.info(
                "WhatsApp baglantisi gecici olarak yok (%ds), yeniden baglaniyor olabilir — toplu gonderim bu turda atlandi",
                int(down_for),
            )
        elif now - _wa_bulk_state['last_logged'] >= _WA_DOWN_LOG_INTERVAL_SECONDS:
            _wa_bulk_state['last_logged'] = now
            log_error(
                logger, E_WA_005,
                "WhatsApp baglantisi %d dakikadir yok — toplu gonderim atlandi" % int(down_for // 60),
                reason=result.get('reason'),
            )
        else:
            logger.debug("WhatsApp oturumu hala kopuk — toplu gonderim atlandi")
        return False
    except Exception as e:
        log_error(logger, E_WA_005, "WhatsApp oturum saglik kontrolu basarisiz — toplu gonderim atlandi", exc=e)
        return False


def check_google_calendar_connection():
    """Google Takvim baglantisini periyodik olarak dener; kopuksa E-GCAL-005
    ile loglar (bu, e-posta + tech_support'a saatte bir, super_admin'e 2 saatte bir
    push bildirimi tetikler, bkz. error_notifier.PUSH_ALERT_CODES).

    Senkron kapaliysa (is_google_calendar_enabled() False) hicbir sey
    yapmaz — o zaten kasitli bir durum, hata degil. WhatsApp kontrolundeki
    ile ayni "iki olcum" deseni kullanilir: ilk olcum basarisiz olursa
    kisa bir bekleme sonrasi ikinci bir olcumle dogrulanir, tek seferlik
    agi hiccup'i yanlis alarm uretmesin diye.
    """
    if not is_google_calendar_enabled():
        return

    def _reachable():
        return credentials_file_ok() and google_api_reachable()

    try:
        # Barindiricinin agi Google'a yeni baglantida ara sira paket dusuruyor
        # (bkz. google_api_reachable); 2 olcum yetmedi, 4 olcumle yalanci alarm azalir.
        for attempt in range(4):
            if _reachable():
                return
            if attempt < 3:
                time.sleep(8)
        log_error(
            logger, E_GCAL_005,
            "Google Takvim bağlantısı kopuk (kimlik dosyası veya Google API'ye erişilemiyor)",
        )
    except Exception as e:
        log_error(logger, E_GCAL_005, "Google Takvim bağlantı kontrolü başarısız", exc=e)


WHATSAPP_QUEUE_MAX_AGE_HOURS = float(os.getenv('WHATSAPP_QUEUE_MAX_AGE_HOURS', '1'))


def _expire_stale_whatsapp_queue():
    """Cok eski bekleyen mesajlari gondermeden kapatir.

    WhatsApp saatlerce/gunlerce kopuk kaldiysa, baglanti donunca eski bir
    "randevunuz olusturuldu" gibi bayat mesajlar musteriye gitmesin.
    """
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(
            """
            UPDATE whatsapp_message_queue
               SET status = 'expired', last_error = 'Bekleme suresi asildi, gonderilmedi'
             WHERE status = 'pending'
               AND created_at < NOW() - (%s || ' hours')::interval
            """,
            (str(WHATSAPP_QUEUE_MAX_AGE_HOURS),),
        )
        expired = cursor.rowcount
        conn.commit()
        cursor.close()
        if expired:
            logger.warning("WhatsApp kuyrugunda %s bayat mesaj gonderilmeden kapatildi", expired)
    except Exception as e:
        if conn:
            conn.rollback()
        logger.warning(f"_expire_stale_whatsapp_queue hatasi: {e}")
    finally:
        release_db_connection(conn)


def drain_whatsapp_queue():
    """Basarisiz WhatsApp mesajlarini ustel geri cekilmeyle tekrar dener.

    max_attempts'e ulasan mesajlar 'failed' isaretlenir ve log_error ile
    loglanir — bu, error_notifier'a baglandigi icin (bkz. logging_setup)
    kalici basarisizliklar artik e-posta ile de bildirilir.
    """
    _expire_stale_whatsapp_queue()

    if not _whatsapp_session_ready_for_bulk_send():
        return

    conn = None
    try:
        conn = get_db_connection()
        conn.autocommit = False
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT id, phone, message, attempts, max_attempts
            FROM whatsapp_message_queue
            WHERE status = 'pending' AND next_attempt_at <= NOW()
            ORDER BY next_attempt_at
            LIMIT 20
            FOR UPDATE SKIP LOCKED
            """
        )
        rows = cursor.fetchall()
        # Her satir kendi commit'ini yapar: 20'lik batch tek transaction'da
        # olsaydi, N. mesajdan sonraki bir UPDATE beklenmedik sekilde
        # patlarsa tek rollback 1..N-1 icin zaten yapilmis 'sent' isaretini
        # de geri alir — musteriye tekrar (mukerrer) mesaj gitmesine yol acar.
        for idx, (row_id, phone, message, attempts, max_attempts) in enumerate(rows):
            if idx > 0:
                _bulk_send_delay()
            try:
                try:
                    # queue_on_failure=False: bu mesaj zaten kuyrukta, tekrar
                    # kuyruklamak mukerrer kayit olusturur. count_for_cap=True:
                    # toplu gonderim tavanina dahil (ban riski azaltma).
                    ok = send_wapio_message(phone, message, queue_on_failure=False, count_for_cap=True)
                except Exception as send_err:
                    ok = False
                    logger.warning(f"whatsapp queue gonderim hatasi: {send_err}")

                if ok:
                    cursor.execute(
                        "UPDATE whatsapp_message_queue SET status = 'sent', sent_at = NOW() WHERE id = %s",
                        (row_id,),
                    )
                else:
                    attempts += 1
                    if attempts >= max_attempts:
                        cursor.execute(
                            "UPDATE whatsapp_message_queue SET status = 'failed', attempts = %s WHERE id = %s",
                            (attempts, row_id),
                        )
                        log_error(
                            logger, E_WA_004,
                            "WhatsApp mesaji tum tekrar denemelerine ragmen gonderilemedi",
                            phone=phone, attempts=attempts, queue_id=row_id,
                        )
                    else:
                        backoff_minutes = min(60, 5 * attempts)
                        cursor.execute(
                            """
                            UPDATE whatsapp_message_queue
                            SET attempts = %s, next_attempt_at = NOW() + (%s || ' minutes')::interval
                            WHERE id = %s
                            """,
                            (attempts, backoff_minutes, row_id),
                        )
                conn.commit()
            except Exception as row_err:
                conn.rollback()
                logger.warning(f"whatsapp queue satir islenemedi (id={row_id}): {row_err}")
        cursor.close()
        # rows bossa (kuyrukta bekleyen mesaj yoksa) for donguesu hic
        # calismaz ve yukarideki SELECT ... FOR UPDATE'in actigi transaction
        # hicbir zaman commit/rollback edilmez — asagidaki finally'de
        # conn.autocommit = True calisirken "acik transaction" hatasi
        # verir. Bu commit onu kapatir; satirlar zaten kendi commit'ini
        # yaptiysa no-op'tur.
        conn.commit()
    except Exception as e:
        if conn:
            conn.rollback()
        logger.warning(f"drain_whatsapp_queue hatasi: {e}")
    finally:
        if conn:
            conn.autocommit = True
        release_db_connection(conn)


def send_wapio_message(phone, message, retry_count=0, queue_on_failure=True, count_for_cap=False, **kwargs):
    """Giden WhatsApp mesajı — aktif sağlayıcıya yönlendirilir (Evolution).

    Basarisizlikta (queue_on_failure=True, varsayilan) mesaj retry kuyruguna
    eklenir — Evolution gecici olarak kapaliysa/hata veriyorsa mesaj kalici
    olarak kaybolmaz. OTP gibi zaman-hassas veya kendi retry mekanizmasi
    olan (randevu hatirlatmalari) cagrilar queue_on_failure=False gecmeli.

    count_for_cap=True ise (yalnizca toplu/otomatik gonderim dongulerinde
    kullanilir — hatirlatmalar, retry kuyrugu) saatlik/gunluk tavan kontrol
    edilir ve basarili gonderim loglanir. OTP gibi musteri bekleyen tekil
    gonderimler bu parametreyi HIC gecmemeli (tavana dahil edilmemeli).
    """
    # Telefonu olmayan musteri (yer tutucu numara): hicbir mesaj gonderilmez,
    # kuyruga da alinmaz. Numara sonradan girilince normal akis devam eder.
    if is_placeholder_phone(phone):
        logger.info("WhatsApp atlandi (musterinin telefonu yok): %s", message[:40].replace('\n', ' '))
        return False

    if count_for_cap:
        reached, period = _bulk_send_cap_reached()
        if reached:
            logger.warning(
                "Toplu WhatsApp gonderim tavani asildi (%s) — bu dongude gonderilmedi: %s",
                period, phone,
            )
            return False

    ok = send_whatsapp_message(phone, message, retry_count, **kwargs)

    if ok and count_for_cap:
        _record_bulk_send()

    if not ok and queue_on_failure:
        # Oturum kopukken mesaj BIRIKTIRILMEZ: baglanti donunca eski mesajlarin
        # hepsi bir anda gider (spam + ban riski). Yalnizca baglantiyken olusan
        # gecici hatalar yeniden denenir.
        if _wa_bulk_state['down_since'] is not None or not _whatsapp_connected_now():
            logger.warning("WhatsApp kopuk — mesaj kuyruga alinmadi (birikme engellendi) | phone=%s", phone)
        else:
            _enqueue_whatsapp_retry(phone, message)
    return ok


# =============================================
# PASSWORD HASHING (bcrypt + backwards compatible)
# =============================================
def hash_password_bcrypt(password):
    """Hash password with bcrypt (recommended)"""
    return bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')


def verify_password(password, stored_hash):
    """Verify password - supports both bcrypt and legacy SHA256"""
    if stored_hash.startswith('$2'):
        try:
            return bcrypt.checkpw(password.encode('utf-8'), stored_hash.encode('utf-8'))
        except (ValueError, TypeError) as e:
            logger.warning(f"Password verification error (bcrypt): {e}")
            return False
    legacy_hash = hashlib.sha256(password.encode()).hexdigest()
    return password == stored_hash or legacy_hash == stored_hash


def hash_password(password):
    """Legacy hash function for backwards compatibility"""
    return hashlib.sha256(password.encode()).hexdigest()


def passwords_too_similar(old_password, new_password):
    """Yeni şifre mevcut şifre ile aynı veya çok benzer mi?"""
    if not old_password or not new_password:
        return False
    old_pw = old_password.strip()
    new_pw = new_password.strip()
    if old_pw == new_pw:
        return True
    if old_pw.lower() == new_pw.lower():
        return True
    old_low, new_low = old_pw.lower(), new_pw.lower()
    if len(old_low) >= 3 and old_low in new_low:
        return True
    if len(new_low) >= 3 and new_low in old_low:
        return True
    from difflib import SequenceMatcher
    if SequenceMatcher(None, old_low, new_low).ratio() >= 0.72:
        return True
    return False


def token_required(f):
    """Decorator to require valid JWT token for admin endpoints"""
    @wraps(f)
    def decorated(*args, **kwargs):
        token = request.headers.get('Authorization')
        if not token:
            return jsonify({'success': False, 'message': 'Token gerekli'}), 401

        try:
            # Remove 'Bearer ' prefix if present
            if token.startswith('Bearer '):
                token = token[7:]

            data = jwt.decode(token, JWT_SECRET, algorithms=['HS256'])
            staff_id = int(data['staff_id'])
            token_version = int(data.get('token_version') or 1)
        except jwt.ExpiredSignatureError:
            return jsonify({'success': False, 'message': 'Token süresi dolmuş'}), 401
        except (jwt.InvalidTokenError, KeyError, TypeError, ValueError):
            # Musteri token'i gibi staff_id tasimayan gecerli JWT'ler de buraya duser.
            return jsonify({'success': False, 'message': 'Geçersiz token'}), 401

        # Personel silinmiş/rolü değişmişse eski token'ın süresi dolana kadar
        # (remember_me ile 30 güne kadar) çalışmaya devam etmesin — role her
        # istekte DB'den taze okunur, token içindeki değer güvenilmez.
        # token_version da ayni sekilde kontrol edilir: cikis yapinca veya
        # sifre degisince DB'deki deger artirilir, bu token gecersiz olur.
        conn = None
        try:
            conn = get_db_connection()
            cursor = conn.cursor()
            cursor.execute(
                'SELECT role, token_version, is_active FROM artists WHERE id = %s',
                (staff_id,),
            )
            row = cursor.fetchone()
            cursor.close()
        except Exception as e:
            logger.warning(f"token_required rol dogrulama basarisiz: {e}")
            return jsonify({'success': False, 'message': 'Bir problem oluştu'}), 500
        finally:
            release_db_connection(conn)

        if not row or row[2] is False:
            return jsonify({'success': False, 'message': 'Hesap bulunamadı, tekrar giriş yapın'}), 401

        if int(row[1] or 1) != token_version:
            return jsonify({'success': False, 'message': 'Oturum sona erdi, tekrar giriş yapın'}), 401

        request.staff_id = staff_id
        request.staff_role = row[0]

        return f(*args, **kwargs)
    return decorated


STUDIO_ADMIN_ROLES = ('super_admin', 'tech_support')
ALLOWED_STAFF_ROLES = ('super_admin', 'staff', 'tech_support')


def is_studio_admin(role=None):
    """Super Admin ve Teknik Destek: stüdyo genelinde işlem yapabilir."""
    r = request.staff_role if role is None else role
    return r in STUDIO_ADMIN_ROLES


def can_access_income(role=None):
    """Gelir raporu / kazanç detayı yalnızca Super Admin."""
    r = request.staff_role if role is None else role
    return r == 'super_admin'


def can_view_income_report(role=None):
    """Gelir raporu sekmesi: Super Admin tam, Teknik Destek tutarlar sansürlü görür."""
    r = request.staff_role if role is None else role
    return r in STUDIO_ADMIN_ROLES


def can_access_tattoo_requests(role=None):
    """Dövme talepleri: personel ve super admin. Teknik destek göremez."""
    r = request.staff_role if role is None else role
    return r in ('super_admin', 'staff')


def _role_assignment_error(desired_role=None, existing_role=None):
    if desired_role is not None and desired_role not in ALLOWED_STAFF_ROLES:
        return jsonify({'success': False, 'message': 'Geçersiz rol'}), 400
    if can_access_income():
        return None
    if desired_role == 'super_admin':
        return jsonify({'success': False, 'message': 'Super Admin rolü atayamazsınız'}), 403
    if existing_role == 'super_admin':
        return jsonify({'success': False, 'message': 'Super Admin hesabı üzerinde işlem yapamazsınız'}), 403
    return None


def customer_token_required(f):
    """Decorator to require valid JWT token for customer endpoints"""
    @wraps(f)
    def decorated(*args, **kwargs):
        token = request.headers.get('Authorization')
        if not token:
            return jsonify({'success': False, 'message': 'Giriş gerekli'}), 401
        
        try:
            # Remove 'Bearer ' prefix if present
            if token.startswith('Bearer '):
                token = token[7:]
            
            data = jwt.decode(token, JWT_SECRET, algorithms=['HS256'])
            # Customer token içerir: customer_id, phone, type='customer'
            if data.get('type') != 'customer':
                return jsonify({'success': False, 'message': 'Geçersiz kullanıcı tipi'}), 401
            
            request.customer_id = data['customer_id']
            request.customer_phone = data['phone']
        except jwt.ExpiredSignatureError:
            return jsonify({'success': False, 'message': 'Oturum süresi dolmuş. Lütfen tekrar giriş yapın'}), 401
        except jwt.InvalidTokenError:
            return jsonify({'success': False, 'message': 'Geçersiz oturum'}), 401
        
        return f(*args, **kwargs)
    return decorated


# =============================================
# WHATSAPP WEBHOOK - GELEN MESAJLARI İŞLE
# =============================================

# Son mesaj gönderilen numaraları takip et (spam önleme)
# NOT: Memory-based cooldown yerine artık database tabanlı cooldown kullanılıyor
# Bu sayede worker'lar arasında cooldown paylaşılır (multi-worker desteği)
webhook_processed_message_ids = set()  # Processed message IDs (memory-based, sadece aynı worker içinde)
webhook_lock = Lock()  # Webhook thread safety için Lock (sadece message_id kontrolü için)
WEBHOOK_COOLDOWN_SECONDS = get_webhook_cooldown_seconds()
# Karsilama gonderimi hata dondurunce (mesaj yine de gitmis olabilir) ayni
# kisiye en erken bu sure sonra tekrar denenir.
WELCOME_RETRY_AFTER_SECONDS = min(1800, WEBHOOK_COOLDOWN_SECONDS)


def _handle_whatsapp_welcome_inbound(
    phone,
    body,
    cooldown_key,
    is_whatsapp_id_format,
    message_id=None,
    remote_jid=None,
    remote_jid_alt=None,
    lookup_phone=None,
):
    """Gelen müşteri mesajına karşılama (Evolution / Wapio ortak mantık)."""
    if not phone:
        logger.warning("Boş telefon numarası/WhatsApp ID")
        return jsonify({'success': True, 'message': 'Geçersiz numara'}), 200

    if not is_whatsapp_id_format and len(str(phone)) < 10:
        logger.warning(f"Geçersiz telefon numarası: {phone}")
        return jsonify({'success': True, 'message': 'Geçersiz numara'}), 200

    if BOT_PHONE_NUMBER and BOT_PHONE_NUMBER in str(phone):
        logger.info(f"Kendi numaramızdan mesaj ({BOT_PHONE_NUMBER}), işlenmeyecek")
        return jsonify({'success': True, 'message': 'Kendi numara'}), 200

    logger.info(f"WhatsApp mesajı alındı: {phone} - {body}")

    if not body or len(str(body).strip()) == 0:
        logger.info(f"Boş mesaj içeriği, karşılama mesajı gönderilmeyecek: {phone}")
        return jsonify({'success': True, 'message': 'Boş mesaj, işlenmedi'}), 200

    if len(str(body).strip()) < 2:
        logger.info(f"Çok kısa mesaj içeriği, karşılama mesajı gönderilmeyecek: {phone}")
        return jsonify({'success': True, 'message': 'Geçersiz mesaj, işlenmedi'}), 200

    if message_id and message_id in webhook_processed_message_ids:
        logger.info(f"Bu mesaj zaten işlendi (ID: {message_id}), atlanıyor")
        return jsonify({'success': True, 'message': 'Already processed'}), 200

    if not welcome_message_enabled():
        logger.info("Otomatik karsilama mesaji kapali, gonderilmedi | phone=%s", phone)
        return jsonify({'success': True, 'message': 'Karşılama mesajı devre dışı'}), 200

    # Karsilama mesaji su kisilere GONDERILMEZ (tekrar karsilama ihtimali olan
    # kisiler): personel numaralari; son 48 saatte talep olusturmus musteriler;
    # acik talebi (new/scheduled) olanlar; iptal olmayan, yaklasan veya son 2
    # gun icinde olmus randevusu olanlar (bu kisiler genelde referans no /
    # randevu hakkinda gercek bir takip mesaji yaziyor, otomatik karsilama
    # gozden kacirtabiliyor). Eski/pasif musteriler (haftalar sonra yazan)
    # normal karsilamayi almaya devam eder. Cooldown ayrica numara basina
    # 48 saatte bir karsilama sinirini uygular. LID ile yazanlarda gercek
    # telefon (remoteJidAlt) biliniyorsa onunla aranir.
    conn_lookup = None
    skip_reason = None
    try:
        conn_lookup = get_db_connection()
        cursor_lookup = conn_lookup.cursor()
        search_phone = lookup_phone or phone
        phone_values = _customer_phone_lookup_values(search_phone)
        normalized_lookup = normalize_phone_for_storage(str(search_phone))
        staff_values = list(phone_values)
        if normalized_lookup:
            staff_values.append(normalized_lookup[-10:])
        cursor_lookup.execute(
            "SELECT 1 FROM artists WHERE phone = ANY(%s) LIMIT 1",
            (staff_values,),
        )
        if cursor_lookup.fetchone() is not None:
            skip_reason = "personel numarasi"
        existing_customer = None if skip_reason else find_customer_by_phone(cursor_lookup, search_phone)
        if existing_customer:
            customer_id = existing_customer[0]
            cursor_lookup.execute(
                """
                SELECT
                    EXISTS (SELECT 1 FROM tattoo_requests
                             WHERE customer_id = %(c)s
                               AND created_at > NOW() - INTERVAL '48 hours'),
                    EXISTS (SELECT 1 FROM tattoo_requests
                             WHERE customer_id = %(c)s
                               AND status IN ('new', 'scheduled')),
                    EXISTS (SELECT 1 FROM appointments
                             WHERE customer_id = %(c)s
                               AND status::text <> 'cancelled'
                               AND appointment_date >= CURRENT_DATE - 2)
                """,
                {'c': customer_id},
            )
            new_request_48h, open_request, active_appointment = cursor_lookup.fetchone()
            reasons = []
            if new_request_48h:
                reasons.append("son 48 saatte talep olusturmus")
            if open_request:
                reasons.append("acik talebi var (new/scheduled)")
            if active_appointment:
                reasons.append("iptal olmayan yaklasan/yeni randevusu var")
            if reasons:
                skip_reason = f"musteri #{customer_id}: " + ", ".join(reasons)
        cursor_lookup.close()
    except Exception as e:
        # Kontrol basarisiz olursa fail-open: karsilama mesaji eskisi gibi
        # gonderilir, gecici bir DB hatasi yuzunden gercekten yeni bir
        # musteri karsilamasiz kalmasin.
        logger.warning(f"Mevcut musteri kontrolu basarisiz (fail-open): {e}")
        try:
            conn_lookup.rollback()
        except Exception:
            pass
    finally:
        release_db_connection(conn_lookup)

    if skip_reason:
        logger.info("Karsilama mesaji atlandi — %s | phone=%s", skip_reason, phone)
        return jsonify({'success': True, 'message': 'Karsilama atlandi'}), 200

    # Cooldown penceresi ATOMIK olarak talep edilir (INSERT ... ON CONFLICT
    # ... WHERE ... RETURNING): eski kod once SELECT ile kontrol edip mesaji
    # gonderdikten SONRA yaziyordu — iki es zamanli webhook teslimati (Evolution
    # retry, farkli gunicorn worker) ikisi de kontrolu gecip cift karsilama
    # mesaji gonderebiliyordu. webhook_processed_message_ids sadece ayni
    # worker icinde calisir, coklu worker'da bu race'i kapatmaz. DB'nin kendi
    # UNIQUE constraint'i tum worker'lar icin gecerli tek dogru kilit.
    conn = None
    claimed = False
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO webhook_cooldown (phone_key, last_sent_at)
            VALUES (%s, NOW())
            ON CONFLICT (phone_key) DO UPDATE
               SET last_sent_at = NOW()
             WHERE webhook_cooldown.last_sent_at < NOW() - (%s || ' seconds')::interval
            RETURNING phone_key
            """,
            (cooldown_key, WEBHOOK_COOLDOWN_SECONDS),
        )
        claimed = cursor.fetchone() is not None
        conn.commit()
        cursor.close()
    except Exception as e:
        logger.error(f"Cooldown claim hatası: {e}")
        if conn:
            try:
                conn.rollback()
            except Exception:
                pass
        return jsonify({'success': True, 'message': 'Webhook alındı'}), 200
    finally:
        if conn:
            release_db_connection(conn)

    if not claimed:
        logger.info(f"Cooldown aktif, mesaj gonderilmedi: {cooldown_key}")
        return jsonify({'success': True, 'message': 'Cooldown aktif'}), 200

    # Paralel webhook tekrarında aynı message_id ile çift gönderimi azalt
    # (tek worker icinde ek/ucretsiz bir koruma katmani; asil korumayi
    # yukaridaki atomik cooldown claim'i sagliyor)
    if message_id:
        webhook_processed_message_ids.add(message_id)
        if len(webhook_processed_message_ids) > 1000:
            webhook_processed_message_ids.clear()

    from evolution_client import normalize_phone_for_send

    send_to = phone if is_whatsapp_id_format else normalize_phone_for_send(phone)
    karsilama_mesaji = build_welcome_message()
    mesaj_gonderildi = send_wapio_message(
        send_to,
        karsilama_mesaji,
        remote_jid=remote_jid,
        remote_jid_alt=remote_jid_alt,
        queue_on_failure=False,  # karsilama mesaji dusuk oncelikli, kuyruk gerekmez
    )

    if mesaj_gonderildi:
        logger.info(f"Karşılama mesajı gönderildi: {cooldown_key}")
    else:
        # Gonderim basarisiz gorundu ama mesaj aslinda iletilmis olabilir
        # (zaman asimi gibi). Cooldown'u tamamen sifirlamak cift karsilamaya
        # yol acar; bu yuzden yalnizca KISA bir sure sonra yeniden denemeye
        # izin verecek sekilde geri cekilir.
        logger.warning(f"Mesaj gönderilemedi: {cooldown_key} (cooldown kisaltiliyor, {WELCOME_RETRY_AFTER_SECONDS // 60} dk sonra tekrar denenebilir)")
        if message_id:
            webhook_processed_message_ids.discard(message_id)
        conn = None
        try:
            conn = get_db_connection()
            cursor = conn.cursor()
            cursor.execute(
                """
                UPDATE webhook_cooldown
                SET last_sent_at = NOW() - (%s || ' seconds')::interval
                WHERE phone_key = %s
                """,
                (max(0, WEBHOOK_COOLDOWN_SECONDS - WELCOME_RETRY_AFTER_SECONDS), cooldown_key),
            )
            conn.commit()
            cursor.close()
        except Exception as e:
            logger.error(f"Cooldown geri alma hatası: {e}")
            if conn:
                try:
                    conn.rollback()
                except Exception:
                    pass
        finally:
            if conn:
                release_db_connection(conn)

    return jsonify({'success': True, 'message': 'Webhook alındı'}), 200


@app.route('/api/whatsapp/webhook', methods=['POST'])
@limiter.exempt
def whatsapp_webhook():
    """WhatsApp gelen mesaj webhook — Evolution API (MESSAGES_UPSERT)."""
    try:
        expected_secret = get_webhook_secret()
        if expected_secret:
            provided = (request.args.get('wtoken') or request.headers.get('X-Webhook-Secret') or '').strip()
            if not provided or not hmac.compare_digest(provided, expected_secret):
                logger.warning("WhatsApp webhook reddedildi: gecersiz/eksik wtoken")
                return jsonify({'success': False, 'message': 'Unauthorized'}), 401
        if not request.is_json:
            return jsonify({'success': True, 'message': 'Evolution JSON webhook bekleniyor'}), 200
        data = request.get_json()
        event_name = data.get("event") if isinstance(data, dict) else type(data).__name__
        logger.info("WhatsApp webhook alindi | event=%s", event_name)
        if not isinstance(data, dict):
            return jsonify({'success': True, 'message': 'Geçersiz payload'}), 200

        inbound = parse_evolution_inbound(data)
        if inbound is None:
            return jsonify({'success': True, 'message': 'Evolution event ignored'}), 200
        return _handle_whatsapp_welcome_inbound(
            inbound.phone,
            inbound.body,
            inbound.cooldown_key,
            inbound.is_whatsapp_id_format,
            inbound.message_id,
            inbound.remote_jid,
            inbound.remote_jid_alt,
            lookup_phone=inbound.lookup_phone,
        )

    except Exception as e:
        log_error(logger, E_WA_002, "WhatsApp webhook islenemedi", exc=e)
        return jsonify({'success': False, 'error': str(e)}), 500


def generate_code():
    code = random.randint(100000, 999999)
    return code


def normalize_phone_for_storage(phone):
    """Telefon numarasını storage için normalize et (tutarlı format için)"""
    phone = str(phone).strip()
    
    # WhatsApp ID formatları (@c.us, @lid) - olduğu gibi bırak
    if '@' in phone:
        return phone
    
    # 0 ile başlıyorsa kaldır
    if phone.startswith('0'):
        phone = phone[1:]
    
    # Turk cep numarasi (5 ile baslayan 10 hane) ve 90 ile baslamiyorsa ekle.
    # Herhangi bir 10 haneli diziye korusuzce "90" eklemek yurt disi
    # numaralarini (bazi ulkelerde de 10 hane olabiliyor) bozabilirdi.
    if not phone.startswith('90') and len(phone) == 10 and phone.startswith('5'):
        phone = f"90{phone}"

    # Sonuç: 90 ile başlayan 12 haneli numara veya WhatsApp ID formatı
    return phone


def customer_phone_for_db(phone):
    """customers.phone icin normalize eder.

    Turk numaralari geriye donuk uyumluluk icin CIPLAK 10 hane (5XXXXXXXXX)
    olarak saklanir. Yurt disi numaralar ulke kodu dahil TAM basamaklariyla,
    HIC KIRPILMADAN saklanir — eskiden burada "10 haneden uzunsa son 10
    haneyi al" mantigi vardi, bu yurt disi numaralari sessizce baska (ve
    yanlis) bir Turk numarasina donusturuyordu.
    """
    if '@' in str(phone):
        return str(phone).strip()
    digits = ''.join(c for c in str(phone) if c.isdigit())
    if digits.startswith('90') and len(digits) == 12 and digits[2] == '5':
        return digits[2:]  # Turk numarasi (+90 5xx...) -> ciplak 10 hane
    if digits.startswith('0') and len(digits) == 11 and digits[1] == '5':
        return digits[1:]  # 0 ile yazilmis Turk numarasi -> ciplak 10 hane
    if len(digits) == 10 and digits.startswith('5'):
        return digits  # zaten ciplak Turk numarasi
    # Taninmayan/yurt disi numara: oldugu gibi, kirpmadan dondur.
    return digits


_TR_NAME_TO_LOWER = str.maketrans('Iİ', 'ıi')
_TR_NAME_FIRST_UPPER = {'i': 'İ', 'ı': 'I'}


def format_person_name(value):
    """Ad/soyad: her kelimenin ilk harfi büyük, kalanı küçük (Türkçe İ/ı)."""
    if value is None:
        return None
    text = ' '.join(str(value).split())
    if not text:
        return None
    words = []
    for word in text.split(' '):
        lowered = word.translate(_TR_NAME_TO_LOWER).lower()
        first, rest = lowered[:1], lowered[1:]
        first = _TR_NAME_FIRST_UPPER.get(first, first.upper())
        words.append(first + rest)
    return ' '.join(words)


def _customer_phone_lookup_values(phone):
    """Kayıtlı müşteriyi bulmak için denenecek telefon formatları."""
    phone = str(phone).strip()
    db_phone = customer_phone_for_db(phone)
    normalized = normalize_phone_for_storage(phone)
    values = [phone, db_phone, normalized]
    if normalized.startswith('90') and len(normalized) == 12:
        values.append(normalized[2:])
    seen = set()
    ordered = []
    for p in values:
        if p and p not in seen:
            seen.add(p)
            ordered.append(p)
    return ordered


def find_customer_by_phone(cursor, phone):
    """Müşteri kaydını farklı telefon formatlarıyla ara."""
    for p in _customer_phone_lookup_values(phone):
        cursor.execute(
            "SELECT id, name, surname, phone FROM customers WHERE phone = %s",
            (p,),
        )
        row = cursor.fetchone()
        if row:
            return row
    return None


def _time_str_to_minutes(time_str):
    parts = str(time_str)[:5].split(':')
    return int(parts[0]) * 60 + int(parts[1])


TR_DATE_ERROR = 'Tarih formatı: GG.AA.YYYY'


def parse_tr_date(date_str):
    """'16.12.2025' -> '2025-12-16'. Geçersizse None.

    Ham split('.') yetmiyordu: hem üç parçaya bölünemeyen girdi ValueError ile
    500'e düşüyordu, hem de '32.13.2025' gibi bölünebilen ama geçersiz tarihler
    sorguya sızıp veritabanı hatası üretiyordu.
    """
    try:
        return datetime.strptime((date_str or '').strip(), '%d.%m.%Y').date().isoformat()
    except (ValueError, TypeError):
        return None


_STAFF_DAY_LOCK_NAMESPACE = 0x524F4F46  # 'ROOF'


def _staff_day_lock_key(staff_id, formatted_date):
    return f"{int(staff_id or 0)}:{formatted_date}"


def lock_staff_day(cursor, staff_id, formatted_date):
    """Bir sanatçının bir gününe randevu yazımını sıraya sok.

    Uygunluk kontrolü ile INSERT arasında araya giren ikinci bir istek çakışan
    randevu yaratabiliyordu. SELECT ... FOR UPDATE bunu kapatmıyor: yalnızca
    var olan satırları kilitler, yeni INSERT'i engellemez. Unique index de
    yalnızca birebir aynı (sanatçı, tarih, saat) çakışmasını yakalar; 120 dk'lık
    bir randevunun ikinci saati korumasız kalır.

    Kilit transaction sonunda düşer, bu yüzden çağıran commit/rollback'e kadar
    aynı transaction'da kalmalıdır.
    """
    cursor.execute(
        'SELECT pg_advisory_xact_lock(%s, hashtext(%s))',
        (_STAFF_DAY_LOCK_NAMESPACE, _staff_day_lock_key(staff_id, formatted_date)),
    )


def try_lock_staff_day(cursor, staff_id, formatted_date):
    """lock_staff_day'in bloklamayan hali. Alınamazsa False döner."""
    cursor.execute(
        'SELECT pg_try_advisory_xact_lock(%s, hashtext(%s))',
        (_STAFF_DAY_LOCK_NAMESPACE, _staff_day_lock_key(staff_id, formatted_date)),
    )
    row = cursor.fetchone()
    return bool(row and row[0])


def appointment_slot_conflicts(cursor, staff_id, formatted_date, time_str, duration_minutes, exclude_appointment_id=None):
    """Yeni randevu mevcut takvimle (süre dahil) çakışıyor mu?"""
    new_start = _time_str_to_minutes(time_str)
    new_end = new_start + int(duration_minutes or 30)
    query = """
        SELECT appointment_time, duration_minutes
        FROM appointments
        WHERE staff_id = %s AND appointment_date = %s AND status != 'cancelled'
    """
    params = [staff_id, formatted_date]
    if exclude_appointment_id:
        query += " AND id <> %s"
        params.append(int(exclude_appointment_id))
    cursor.execute(query, params)
    for appt_time, dur in cursor.fetchall():
        ex_start = _time_str_to_minutes(appt_time)
        ex_end = ex_start + int(dur or 30)
        if new_start < ex_end and ex_start < new_end:
            return True
    return False


def resolve_body_region_id(body_region=None, body_area=None):
    region = (body_region or '').strip()
    if region and region in BODY_REGIONS:
        return region
    area = (body_area or '').strip()
    if area:
        for key, meta in BODY_REGIONS.items():
            if meta.get('label') == area:
                return key
    return None


# Randevu saatleri bu adımla (dakika) listelenir. Randevuları sanatçılar yönetir:
# gün boyu her saat aday olur, yalnızca çakışmalar (randevu, izin, Google'daki
# meşgul zaman) saati eler.
SLOT_STEP_MINUTES = 60


def _ranges_overlap(start_a, end_a, start_b, end_b):
    return start_a < end_b and start_b < end_a


def _staff_day_schedule(cursor, staff_id, formatted_date, exclude_appointment_id=None):
    """Belirli gün/personel için aday saatler + meşgul aralıklar.

    compute_available_start_slots (saatlik buton listesi) ve Google'dan
    gelen izgara-dışı (ör. 14:15) saatleri doğrulayan _gcal_inbound_time_free
    tarafından ortak kullanılır, ikisi de aynı çakışma verisine bakar.
    Dönüş: (day_slots, is_day_closed, busy_intervals). is_day_closed, o gün
    tüm gün süren bir izin (Off Day) olduğunda True olur.
    """
    day_slots = [
        _time_str_from_minutes(m) for m in range(0, 24 * 60, SLOT_STEP_MINUTES)
    ]
    is_day_closed = False

    busy_intervals = []
    apt_query = """
        SELECT appointment_time, duration_minutes
        FROM appointments
        WHERE staff_id = %s AND appointment_date = %s AND status != 'cancelled'
    """
    apt_params = [staff_id, formatted_date]
    if exclude_appointment_id:
        apt_query += " AND id <> %s"
        apt_params.append(int(exclude_appointment_id))
    cursor.execute(apt_query, apt_params)
    for appt_time, dur in cursor.fetchall():
        appt_start = _time_str_to_minutes(str(appt_time)[:5])
        busy_intervals.append((appt_start, appt_start + int(dur or SLOT_STEP_MINUTES)))

    cursor.execute("""
        SELECT start_time, end_time FROM time_off
        WHERE staff_id = %s AND off_date = %s
    """, (staff_id, formatted_date))
    for start_time, end_time in cursor.fetchall():
        if start_time is None:
            is_day_closed = True
            busy_intervals.append((0, 24 * 60))
        else:
            start_m = _time_str_to_minutes(str(start_time)[:5])
            end_str = str(end_time)[:5] if end_time else "00:00"
            end_m = 24 * 60 if end_str in ("00:00", "24:00") else _time_str_to_minutes(end_str)
            if end_m <= start_m:
                end_m = 24 * 60
            busy_intervals.append((start_m, end_m))

    busy_intervals.extend(load_external_busy_minutes(cursor, formatted_date))

    return day_slots, is_day_closed, busy_intervals


def _gcal_inbound_time_free(
    cursor, staff_id, formatted_date, time_str, duration_minutes,
    exclude_appointment_id=None,
):
    """Google'dan gelen, saatlik izgaraya denk gelmeyebilen (ör. 14:15) bir
    başlangıcın gerçekten boş olup olmadığını kontrol eder.

    compute_available_start_slots'un ürettiği sabit saat-başı buton listesine
    ("starts" içinde birebir eşleşme) BAKMAZ — çünkü 14:15 o listede hiç
    olmayacaktır. Bunun yerine doğrudan çakışma aralıklarına (aynı
    _staff_day_schedule verisi) bakar.
    """
    _, is_day_closed, busy_intervals = _staff_day_schedule(
        cursor, staff_id, formatted_date, exclude_appointment_id=exclude_appointment_id,
    )
    if is_day_closed:
        return False
    start_m = _time_str_to_minutes(str(time_str or '')[:5])
    end_m = start_m + int(duration_minutes or 0)
    # Gün aşımı (gece yarısını geçme) engellenir: randevu tek bir takvim gününe ait.
    if start_m < 0 or end_m > 24 * 60:
        return False
    return not any(_ranges_overlap(start_m, end_m, b0, b1) for b0, b1 in busy_intervals)


def compute_start_slot_status(
    cursor, staff_id, formatted_date, duration_minutes,
    exclude_appointment_id=None,
):
    """Belirli gün/personel için başlangıç saatlerini duruma göre ayırır.

    Dönüş: (available, blocked, is_day_closed)
    - available: seçilebilir başlangıç saatleri
    - blocked: gün içinde başlayan ama randevu / izin / Google'daki meşgul
      zamanla çakıştığı için dolu olan başlangıç saatleri
    Gece yarısını aşan başlangıçlar iki listede de yer almaz. Geçmiş saatler de
    listelenir: randevuları sanatçılar yönetir, geçmişe kayıt açabilirler.
    """
    day_slots, is_day_closed, busy_intervals = _staff_day_schedule(
        cursor, staff_id, formatted_date, exclude_appointment_id=exclude_appointment_id,
    )

    # Gercek sure kullanilir (ör. Google'dan gelen 45 dk'lik randevu duzenlenirken).
    req = int(duration_minutes or 0)
    if req < 1:
        req = SLOT_STEP_MINUTES

    available, blocked = [], []
    for start in day_slots:
        start_m = _time_str_to_minutes(start)
        end_m = start_m + req
        # Gün aşımı (gece yarısını geçme) engellenir: appointment_date /
        # appointment_time tek bir takvim gününe ait, çakışma hesabı da aynı güne bakar.
        if end_m > 24 * 60:
            continue
        if any(_ranges_overlap(start_m, end_m, b0, b1) for b0, b1 in busy_intervals):
            blocked.append(start)
        else:
            available.append(start)

    return available, blocked, is_day_closed


def compute_available_start_slots(
    cursor, staff_id, formatted_date, duration_minutes,
    exclude_appointment_id=None,
):
    """Belirli gün/personel için uygun başlangıç saatlerini döndürür.

    Dönüş: (starts, is_day_closed).
    """
    available, _blocked, is_day_closed = compute_start_slot_status(
        cursor, staff_id, formatted_date, duration_minutes,
        exclude_appointment_id=exclude_appointment_id,
    )
    return available, is_day_closed


def _gcal_inbound_slot_allowed(
    cursor, staff_id, formatted_date, time_str, duration_minutes, exclude_id, body_area=None,
):
    # compute_available_start_slots'un sabit saat-basi buton listesindeki
    # birebir esleseme yerine (14:15 o listede hic olmaz), dogrudan calisma
    # penceresi + cakisma araliklarina bakan _gcal_inbound_time_free kullanilir
    # — boylece Google'dan gelen izgara-disi (15 dk'nin kati) saatler de
    # gercek dakikasiyla kabul edilebilir.
    return _gcal_inbound_time_free(
        cursor, staff_id, formatted_date, time_str, duration_minutes,
        exclude_appointment_id=exclude_id,
    )


set_gcal_slot_validator(_gcal_inbound_slot_allowed)


def _gcal_notify_cancelled_from_google(appointment_ids):
    """Google Takvim'den silinen randevular icin musteriye iptal WhatsApp'i.

    poll_inbound_changes commit ettikten SONRA arka plan thread'inden cagrilir,
    yani buradaki hata senkronu etkilemez. Elle olusturulan takvim
    etkinliklerinden gelen randevularda musteri sentetik numarayla kaydedilmis
    olabilir; o numaralara mesaj gonderilmez.
    """
    if not appointment_ids:
        return

    conn = None
    rows = []
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        # status='cancelled' tekrar kontrol edilir: bekleme suresi icinde admin
        # panelden randevu geri alinmissa (yanlislikla silinen takvim event'i
        # duzeltildiyse) musteriye artik yanlis iptal mesaji gitmez.
        cursor.execute(
            """
            SELECT a.id, a.appointment_date, a.appointment_time, a.staff_id,
                   c.phone, COALESCE(c.name, ''), COALESCE(c.surname, '')
              FROM appointments a
              JOIN customers c ON c.id = a.customer_id
             WHERE a.id = ANY(%s) AND a.status = 'cancelled'
            """,
            (list(appointment_ids),),
        )
        rows = cursor.fetchall() or []
        cursor.close()
        conn.commit()
    except Exception as e:
        if conn:
            try:
                conn.rollback()
            except Exception:
                pass
        logger.warning(f"Google iptal bildirimi icin randevu okunamadi: {e}")
        return
    finally:
        release_db_connection(conn)

    for apt_id, apt_date, apt_time, staff_id, phone, name, surname in rows:
        date_str = apt_date.strftime('%d.%m.%Y')
        time_str = str(apt_time)[:5]
        customer_name = f"{name} {surname}".strip() or _phone_display_for_message(phone)
        # Sanatciya push bildirimi burada DEGIL — silme algilanir algilanmaz
        # (bekleme suresi olmadan) _handle_inbound_event'teki push_events
        # kanaliyla zaten gonderildi. Burasi sadece musteriye giden, bekleme
        # suresine tabi WhatsApp icin.
        if not is_real_customer_phone(phone):
            logger.info(
                "Google iptal bildirimi atlandi (sentetik numara) | apt=%s", apt_id
            )
            continue
        try:
            send_wapio_message(
                phone,
                build_appointment_cancelled_message(customer_name, date_str, time_str),
            )
            logger.info(
                "Google iptal bildirimi gonderildi | apt=%s %s %s",
                apt_id, date_str, time_str,
            )
        except Exception as send_err:
            logger.warning(
                f"Google iptal bildirimi gonderilemedi (randevu iptal kaldi) "
                f"apt={apt_id}: {send_err}"
            )


def _phone_display_for_message(phone):
    if is_placeholder_phone(phone):
        return 'Müşterimiz'
    return display_phone(phone) or 'Müşterimiz'


def _gcal_notify_moved_from_google(moved):
    """Google Takvim'de sürüklenerek saati değişen randevular için müşteri
    ve sanatçıya WhatsApp bildirimi.

    poll_inbound_changes commit ettikten SONRA arka plan thread'inden
    çağrılır; buradaki hata senkronu etkilemez. moved: [(apt_id, old_date,
    old_time_str), ...] — eski saat taşıma anında yakalanmış değerlerdir,
    yeni saat/müşteri/sanatçı bilgisi burada DB'den taze okunur.
    """
    if not moved:
        return
    old_by_id = {int(apt_id): (old_date, old_time) for apt_id, old_date, old_time in moved}

    conn = None
    rows = []
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT a.id, a.appointment_date, a.appointment_time, a.duration_minutes,
                   a.staff_id, c.phone, COALESCE(c.name, ''), COALESCE(c.surname, ''),
                   s.name, s.phone
              FROM appointments a
              JOIN customers c ON c.id = a.customer_id
              JOIN artists s ON s.id = a.staff_id
             WHERE a.id = ANY(%s) AND a.status NOT IN ('cancelled', 'completed')
            """,
            (list(old_by_id.keys()),),
        )
        rows = cursor.fetchall() or []
        cursor.close()
        conn.commit()
    except Exception as e:
        if conn:
            try:
                conn.rollback()
            except Exception:
                pass
        logger.warning(f"Google tasima bildirimi icin randevu okunamadi: {e}")
        return
    finally:
        release_db_connection(conn)

    for apt_id, new_date, new_time, duration_minutes, staff_id, phone, name, surname, staff_name, staff_phone in rows:
        old_date, old_time = old_by_id.get(int(apt_id), (None, None))
        if old_date is None:
            continue
        new_date_str = new_date.strftime('%d.%m.%Y')
        new_time_str = str(new_time)[:5]
        old_date_str = old_date.strftime('%d.%m.%Y') if hasattr(old_date, 'strftime') else str(old_date)
        customer_name = f"{name} {surname}".strip()
        push_notif.push_to_staff(
            staff_id, 'Randevu Saati Değişti (Google Takvim)',
            f'{customer_name or _phone_display_for_message(phone)} — {old_time} → {new_time_str} ({new_date_str})',
            url=PUSH_URL_APPOINTMENTS,
        )
        try:
            if is_real_customer_phone(phone):
                send_wapio_message(
                    phone,
                    build_appointment_rescheduled_customer_message(
                        customer_name or _phone_display_for_message(phone),
                        staff_name,
                        old_date_str, old_time,
                        new_date_str, new_time_str,
                        duration_minutes,
                    ),
                )
            if staff_phone:
                send_wapio_message(
                    staff_phone,
                    build_appointment_rescheduled_staff_message(
                        customer_name or _phone_display_for_message(phone),
                        phone,
                        old_date_str, old_time,
                        new_date_str, new_time_str,
                        duration_minutes,
                    ),
                )
            logger.info(
                "Google tasima bildirimi gonderildi | apt=%s %s %s -> %s %s",
                apt_id, old_date_str, old_time, new_date_str, new_time_str,
            )
        except Exception as send_err:
            logger.warning(
                f"Google tasima bildirimi gonderilemedi apt={apt_id}: {send_err}"
            )


# Bildirime dokununca panelde açılacak sayfa (frontend: ?page=<nav data-page>).
PUSH_URL_APPOINTMENTS = '/sp-admin-x7k.html?page=appointments'


def _gcal_notify_imported_from_google(appointment_ids):
    """Google Takvim'e elle yazilip (site/admin panelden degil) sisteme
    randevu olarak alinan etkinlikler icin musteri/sanatci WhatsApp'i.

    poll_inbound_changes / refresh_external_busy commit ettikten SONRA arka
    plan thread'inden cagrilir; buradaki hata senkronu etkilemez. Admin
    panelden manuel randevuda kullanilan ayni "olusturuldu" sablonlari
    kullanilir (manual=True) — kaynagin Google Takvim olmasi, musteriye
    giden mesajin icerigini degistirmez.
    """
    if not appointment_ids:
        return

    conn = None
    rows = []
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT a.id, a.appointment_date, a.appointment_time, a.duration_minutes, a.price,
                   a.staff_id, c.phone, COALESCE(c.name, ''), COALESCE(c.surname, ''),
                   s.name, s.phone
              FROM appointments a
              JOIN customers c ON c.id = a.customer_id
              JOIN artists s ON s.id = a.staff_id
             WHERE a.id = ANY(%s) AND a.status NOT IN ('cancelled', 'completed')
            """,
            (list(int(i) for i in appointment_ids),),
        )
        rows = cursor.fetchall() or []
        cursor.close()
        conn.commit()
    except Exception as e:
        if conn:
            try:
                conn.rollback()
            except Exception:
                pass
        logger.warning(f"Google manuel randevu bildirimi icin randevu okunamadi: {e}")
        return
    finally:
        release_db_connection(conn)

    studio_now = _studio_now()
    for apt_id, apt_date, apt_time, duration_minutes, price, staff_id, phone, name, surname, staff_name, staff_phone in rows:
        date_str = apt_date.strftime('%d.%m.%Y')
        time_str = str(apt_time)[:5]
        # Sanatci gecmis bir randevuyu sonradan takvime yazdiysa "randevunuz
        # olusturuldu" mesaji anlamsiz olur: musteriye/sanatciya bildirim yok.
        if datetime.combine(apt_date, apt_time) < studio_now:
            logger.info(
                "Google gecmis tarihli randevu icin bildirim gonderilmedi | apt=%s %s %s",
                apt_id, date_str, time_str,
            )
            continue
        customer_name = f"{name} {surname}".strip()
        push_notif.push_to_staff(
            staff_id, 'Yeni Randevu (Google Takvim)',
            f'{customer_name or _phone_display_for_message(phone)} — {date_str} {time_str}',
            url=PUSH_URL_APPOINTMENTS,
        )
        try:
            # Takvimden aktarilan randevuda musteriye otomatik mesaj GONDERILMEZ
            # (musteri randevuyu zaten sanatciyla konusarak aldi). Yalnizca
            # sanatciya WhatsApp + push bildirimi gider.
            if staff_phone:
                send_wapio_message(
                    staff_phone,
                    build_appointment_created_staff_message(
                        phone, date_str, time_str, duration_minutes, price,
                        customer_name=customer_name or _phone_display_for_message(phone),
                        manual=True,
                    ),
                )
            logger.info(
                "Google manuel randevu bildirimi gonderildi | apt=%s %s %s",
                apt_id, date_str, time_str,
            )
        except Exception as send_err:
            logger.warning(
                f"Google manuel randevu bildirimi gonderilemedi apt={apt_id}: {send_err}"
            )


def _gcal_notify_push_events(events):
    """set_push_notifier icin: events=[(staff_id, title, message), ...].

    Su an gcal_move_reverted (cakisma nedeniyle geri alinan surukleme) ve
    gcal_import_conflict (cakisma nedeniyle alinamayan etkinlik) bunu
    kullaniyor — panel-ici bell kaydi zaten transaction icinde yazildi,
    burada sadece PWA push'u tetikliyoruz.
    """
    for staff_id, title, message in (events or []):
        push_notif.push_to_staff(staff_id, title, message, url=PUSH_URL_APPOINTMENTS)


set_gcal_cancel_notifier(_gcal_notify_cancelled_from_google)
set_gcal_reschedule_notifier(_gcal_notify_moved_from_google)
set_gcal_import_notifier(_gcal_notify_imported_from_google)
set_gcal_push_notifier(_gcal_notify_push_events)


def _time_str_from_minutes(m):
    return f"{m // 60:02d}:{m % 60:02d}"


def is_wapio_demo_mode():
    """Demo modu kapali — OTP artik gercek WhatsApp dogrulamasindan geciyor."""
    return False


def verify_phone_code_from_db(phone, code):
    """DB'deki doğrulama kodunu kontrol et; başarılıysa kodu siler.

    Kod iki satir olarak saklaniyor (orijinal + normalize telefon). Cift gonderim /
    OTP otomatik doldurma ayni anda iki dogrulama istegi uretince satir kilitleri
    ters sirayla alinip deadlock oluyor, FOR UPDATE SKIP LOCKED ise ikinci istege
    sahte "kod bulunamadi" (404) donduruyordu. Cozum: ayni telefon icin istekleri
    advisory lock ile sirala, satir kilidi kullanma.
    """
    phone = str(phone).strip()
    normalized_phone = normalize_phone_for_storage(phone)
    code = str(code).strip()
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        # Transaction sonunda (commit/rollback) otomatik birakilir.
        cursor.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (normalized_phone,))
        cursor.execute("""
            SELECT code, expires_at FROM verification_codes
            WHERE phone IN (%s, %s) AND expires_at > NOW()
            ORDER BY created_at DESC LIMIT 1
        """, (phone, normalized_phone))
        row = cursor.fetchone()
        if not row:
            return False, 'Doğrulama kodu bulunamadı. Lütfen kod isteyiniz', 404
        stored_code, expires_at = row
        if str(stored_code) != code:
            return False, 'Doğrulama kodu yanlış', 401
        if datetime.now() > expires_at:
            cursor.execute(
                "DELETE FROM verification_codes WHERE phone IN (%s, %s) AND expires_at <= NOW()",
                (phone, normalized_phone),
            )
            conn.commit()
            return False, 'Doğrulama kodu süresi dolmuş', 401
        cursor.execute(
            "DELETE FROM verification_codes WHERE phone IN (%s, %s) AND code = %s",
            (phone, normalized_phone, code),
        )
        conn.commit()
        cursor.close()
        return True, 'Doğrulama başarılı', 200
    except Exception as e:
        if conn:
            conn.rollback()
        logger.error(f"verify_phone_code_from_db hatası: {e}")
        return False, 'Doğrulama hatası', 500
    finally:
        release_db_connection(conn)


def format_verification_whatsapp_message(code):
    return build_verification_code_message(code)


def send_whatsapp_code(phone):
    """Evolution API ile doğrulama kodu gönder."""
    code = generate_code()
    message = format_verification_whatsapp_message(code)

    original_phone = str(phone).strip()
    evo_cfg = get_evolution_config()
    configured = bool((evo_cfg.get('api_key') or '').strip() and (evo_cfg.get('instance_name') or '').strip())

    message_sent = False
    if not configured:
        log_warning(logger, E_WA_003, "Evolution yapilandirmasi eksik, kod terminale yazildi", phone=original_phone)
        print(f"\n{'='*50}\nDOGRULAMA KODU (TEST MODU)\nTelefon: {original_phone}\nKod: {code}\n{'='*50}\n")
    else:
        # OTP 2 dk gecerli — bir kac dakika sonra retry kuyrugundan tekrar
        # gonderilmesinin anlami yok, kuyruklama devre disi.
        message_sent = send_wapio_message(original_phone, message, queue_on_failure=False)

    if message_sent:
        logger.info("Dogrulama kodu WhatsApp ile gonderildi | phone=%s", original_phone)
    elif configured:
        log_error(logger, E_WA_004, "Dogrulama kodu WhatsApp ile gonderilemedi", phone=original_phone)
    
    # Database tabanlı kod kaydetme (mesaj gönderilse de gönderilmese de)
    # Worker'lar arasında paylaşımlı olması için database'e kaydet
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        # Expire zamanını hesapla
        expires_at = datetime.now() + timedelta(seconds=CODE_EXPIRATION_SECONDS)
        
        # Frontend'den gelen orijinal formatı kaydet
        cursor.execute("""
            INSERT INTO verification_codes (phone, code, expires_at)
            VALUES (%s, %s, %s)
            ON CONFLICT DO NOTHING
        """, (original_phone, str(code), expires_at))
        
        # Normalize formatı da kaydet (normal numaralar için)
        if '@' not in original_phone:  # WhatsApp ID formatı değilse
            normalized_phone = normalize_phone_for_storage(original_phone)
            if normalized_phone != original_phone:
                cursor.execute("""
                    INSERT INTO verification_codes (phone, code, expires_at)
                    VALUES (%s, %s, %s)
                    ON CONFLICT DO NOTHING
                """, (normalized_phone, str(code), expires_at))
                logger.debug(f"Kod hem orijinal ({original_phone}) hem normalize ({normalized_phone}) formatında kaydedildi")
        
        conn.commit()
        cursor.close()
        logger.debug(f"Verification code kaydedildi (database): {original_phone}")
    except Exception as e:
        logger.error(f"Verification code kaydetme hatası: {e}")
        if conn:
            conn.rollback()
    finally:
        release_db_connection(conn)
    
    # İstatistik kaydet (monitoring için)
    current_time = time.time()
    with verification_stats_lock:
        verification_stats.append({
            'timestamp': current_time,
            'success': message_sent
        })
        # Eski kayıtları temizle (10 dakikadan eski)
        cutoff_time = current_time - VERIFICATION_STATS_MAX_AGE
        verification_stats[:] = [stat for stat in verification_stats if stat['timestamp'] > cutoff_time]
    
    return (message_sent, code)

WHATSAPP_UNAVAILABLE_MESSAGE = 'Geçici olarak hizmet veremiyoruz. Lütfen daha sonra tekrar deneyin.'
_WA_AVAILABLE_CACHE_SECONDS = 15
_wa_available_cache = {'ts': 0.0, 'value': True}


def whatsapp_available_for_otp():
    """OTP gonderiminden once WhatsApp oturumu ayakta mi (15 sn onbellekli).

    Evolution yapilandirilmamissa (test modu) ya da demo modda True doner;
    saglik kontrolunun kendisi hata verirse de kullaniciyi bloklamamak icin
    True doner (gonderim denenir, gercek hata send-code'da yakalanir).
    """
    if is_wapio_demo_mode():
        return True
    evo_cfg = get_evolution_config()
    if not ((evo_cfg.get('api_key') or '').strip() and (evo_cfg.get('instance_name') or '').strip()):
        return True
    now = time.time()
    if now - _wa_available_cache['ts'] < _WA_AVAILABLE_CACHE_SECONDS:
        return _wa_available_cache['value']
    try:
        value = bool(check_whatsapp_health().get('healthy'))
    except Exception as e:
        logger.warning(f"WhatsApp uygunluk kontrolu basarisiz, gonderim denenecek: {e}")
        return True
    _wa_available_cache.update(ts=now, value=value)
    return value


@app.route('/api/whatsapp/available', methods=['GET'])
@limiter.exempt
def whatsapp_available():
    """Frontend: "Kodunuz gonderiliyor" penceresini acmadan once oturum var mi."""
    return jsonify({'available': whatsapp_available_for_otp()}), 200


# Doğrulama kodu gönder
@app.route('/api/send-code', methods=['POST'])
@limiter.limit("5 per minute")  # Dakikada max 5 kod
def send_code():
    # Input validation
    schema = SendCodeSchema()
    try:
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return jsonify({'success': False, 'message': 'Geçersiz JSON formatı'}), 400
        data = schema.load(payload)
    except ValidationError as err:
        logger.warning(f"Validation error in send_code: {err.messages}")
        return jsonify({
            'success': False, 
            'message': 'Geçersiz telefon numarası',
            'errors': err.messages
        }), 400
    except Exception as e:
        logger.error(f"Unexpected error in send_code validation: {e}")
        return jsonify({'success': False, 'message': ERROR_MESSAGES['validation']}), 400

    phone = data['phone']
    parsed = parse_mobile_number(phone)
    if not parsed:
        return jsonify({'success': False, 'message': MOBILE_ERROR}), 400
    phone = parsed

    try:
        if is_wapio_demo_mode():
            demo_code = "123456"
            conn = None
            try:
                conn = get_db_connection()
                cursor = conn.cursor()
                expires_at = datetime.now() + timedelta(seconds=CODE_EXPIRATION_SECONDS)
                original_phone = str(phone).strip()
                normalized_phone = normalize_phone_for_storage(original_phone)
                cursor.execute(
                    "INSERT INTO verification_codes (phone, code, expires_at) VALUES (%s, %s, %s)",
                    (original_phone, demo_code, expires_at),
                )
                if normalized_phone != original_phone:
                    cursor.execute(
                        "INSERT INTO verification_codes (phone, code, expires_at) VALUES (%s, %s, %s)",
                        (normalized_phone, demo_code, expires_at),
                    )
                conn.commit()
                cursor.close()
            except Exception as e:
                logger.warning(f"Demo verification code insert failed: {e}")
                if conn:
                    conn.rollback()
            finally:
                release_db_connection(conn)
            logger.info(f"DEMO doğrulama kodu: {phone} -> {demo_code}")
            return jsonify({'success': True, 'message': 'Demo doğrulama kodu: 123456'})

        if not whatsapp_available_for_otp():
            return jsonify({
                'success': False,
                'code': 'whatsapp_unavailable',
                'message': WHATSAPP_UNAVAILABLE_MESSAGE,
            }), 503

        message_sent, _code = send_whatsapp_code(phone)
        if not message_sent:
            return jsonify({
                'success': False,
                'code': 'whatsapp_unavailable',
                'message': WHATSAPP_UNAVAILABLE_MESSAGE,
            }), 503
        return jsonify({'success': True, 'message': 'Doğrulama kodu WhatsApp ile gönderildi'})
    except Exception as e:
        log_error(logger, E_WA_004, "Dogrulama kodu gonderilirken hata", exc=e)
        return jsonify({
            'success': False,
            'message': 'Kod gönderilirken bir hata oluştu'
        }), 500


@app.route('/api/verify-code', methods=['POST'])
@limiter.limit("10 per minute")  # Dakikada max 10 deneme
def verify_code():
    data = request.get_json()
    phone = data.get('phone')
    code = data.get('code')
    
    if not phone or not code:
        return jsonify({'success': False, 'message': 'Telefon numarası ve doğrulama kodu gereklidir'}), 400

    # send-code kodu normallestirilmis numarayla saklar; ayni bicimle aranmali.
    phone = parse_mobile_number(phone) or str(phone).strip()
    if is_wapio_demo_mode():
        if str(code).strip() != "123456":
            return jsonify({'success': False, 'message': 'Demo doğrulama kodu yanlış (123456 olmalı)'}), 401
    else:
        ok, msg, status = verify_phone_code_from_db(phone, code)
        if not ok:
            return jsonify({'success': False, 'message': msg}), status

    # Müşteri var mı kontrol et
    conn = None
    conn_bad = False
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        customer = find_customer_by_phone(cursor, phone)
        cursor.close()
        
        if customer:
            # Mevcut müşteri - bilgilerini döndür
            return jsonify({
                'success': True, 
                'message': 'Doğrulama başarılı',
                'is_new_customer': False,
                'customer': {
                    'id': customer[0],
                    'name': customer[1],
                    'surname': customer[2]
                }
            })
        else:
            # Yeni müşteri
            return jsonify({
                'success': True, 
                'message': 'Doğrulama başarılı',
                'is_new_customer': True
            })
    except Exception as e:
        conn_bad = True
        logger.error(f"verify_code hatası: {e}")
        return jsonify({'success': False, 'message': ERROR_MESSAGES['database']}), 503
    finally:
        release_db_connection(conn, close=conn_bad)

@app.route('/api/register-customer', methods=['POST'])
@limiter.limit("3 per minute")  # Dakikada max 3 kayıt
def register_customer():
    data = request.get_json(silent=True) or {}
    phone = data.get('phone')
    name = data.get('name')
    surname = data.get('surname')

    # Tattoo flow: phone verification only, name/surname optional
    if not phone:
        return jsonify({'success': False, 'message': 'Telefon numarası gereklidir'}), 400
    parsed = parse_mobile_number(phone)
    if not parsed:
        return jsonify({'success': False, 'message': MOBILE_ERROR}), 400
    phone = parsed

    name = format_person_name(name)
    surname = format_person_name(surname)

    conn = None
    conn_bad = False
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        existing = find_customer_by_phone(cursor, phone)
        if existing:
            cursor.execute("""
                UPDATE customers SET
                  name = COALESCE(%s, name),
                  surname = COALESCE(%s, surname)
                WHERE id = %s
                RETURNING id, phone, name, surname
            """, (name, surname, existing[0]))
        else:
            cursor.execute("""
                INSERT INTO customers (phone, name, surname)
                VALUES (%s, %s, %s)
                RETURNING id, phone, name, surname
            """, (phone, name, surname))
        row = cursor.fetchone()
        conn.commit()
        cursor.close()
        logger.info(f"Müşteri kaydedildi/güncellendi: {phone}")
        return jsonify({
            'success': True,
            'message': 'Müşteri kaydı başarılı',
            'customer': {
                'id': row[0],
                'phone': row[1],
                'name': row[2],
                'surname': row[3]
            } if row else None
        })
    except Exception as e:
        conn_bad = True
        if conn:
            try:
                conn.rollback()
            except Exception:
                pass
        logger.error(f"register_customer hatası: {e}")
        return jsonify({'success': False, 'message': ERROR_MESSAGES['database']}), 500
    finally:
        release_db_connection(conn, close=conn_bad)

def normalize_instagram_url(raw_value):
    """Kullanıcı adı, @handle veya Instagram URL → https://www.instagram.com/username/"""
    if raw_value is None:
        return None
    value = str(raw_value).strip()
    if not value:
        return None

    value = value.rstrip('/')
    if value.startswith('@'):
        value = value[1:].strip()

    username = None
    if value.startswith('http://') or value.startswith('https://'):
        parsed = urlparse(value)
        host = (parsed.netloc or '').lower().lstrip('www.')
        if host != 'instagram.com':
            return None
        parts = [p for p in (parsed.path or '').split('/') if p]
        if not parts:
            return None
        username = parts[0]
    elif 'instagram.com' in value:
        parsed = urlparse('https://' + value.lstrip('/'))
        host = (parsed.netloc or '').lower().lstrip('www.')
        if host != 'instagram.com':
            return None
        parts = [p for p in (parsed.path or '').split('/') if p]
        if not parts:
            return None
        username = parts[0]
    else:
        username = value.split('/')[0].split('?')[0].strip()

    if not username or not re.match(r'^[a-zA-Z0-9._]{1,30}$', username):
        return None

    return f'https://www.instagram.com/{username}/'


def ensure_artist_instagram_column():
    """Mevcut kurulumlarda artists.instagram_url kolonunu oluşturur."""
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT 1 FROM information_schema.columns
            WHERE table_schema = 'public'
              AND table_name = 'artists'
              AND column_name = 'instagram_url'
            """
        )
        if not cursor.fetchone():
            cursor.execute('ALTER TABLE artists ADD COLUMN instagram_url VARCHAR(255)')
            conn.commit()
            logger.info('artists.instagram_url kolonu eklendi')
        cursor.close()
    except Exception as e:
        if conn:
            conn.rollback()
        logger.warning('ensure_artist_instagram_column: %s', e)
    finally:
        release_db_connection(conn)


def ensure_artist_is_active_column():
    """Mevcut kurulumlarda artists.is_active kolonunu oluşturur.

    Personel silme artık gecmis randevusu olan bir hesabi hard-delete etmek
    yerine bu bayragi FALSE yapiyor (bkz. delete_staff) — gecmis gelir
    raporlari ve randevu kayitlari bozulmasin diye.
    """
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT 1 FROM information_schema.columns
            WHERE table_schema = 'public'
              AND table_name = 'artists'
              AND column_name = 'is_active'
            """
        )
        if not cursor.fetchone():
            cursor.execute('ALTER TABLE artists ADD COLUMN is_active BOOLEAN NOT NULL DEFAULT TRUE')
            conn.commit()
            logger.info('artists.is_active kolonu eklendi')
        cursor.close()
    except Exception as e:
        if conn:
            conn.rollback()
        logger.warning('ensure_artist_is_active_column: %s', e)
    finally:
        release_db_connection(conn)


def ensure_staff_color_and_commission_columns():
    """Personel takvim rengi / kazanç yüzdesi sütunları (idempotent).

    - artists.calendar_color_id: Google Takvim etkinlik rengi (colorId 1-11, Grafit hariç).
      İlk kurulumda mevcut personelin eski (koda gömülü) renkleri aynen aktarılır.
    - artists.commission_percent: personel kazanç yüzdesi (30 / 50 / 70, varsayılan 50).
    - appointments.staff_share_percent: randevu "tamamlandı" yapıldığı andaki yüzde
      (yüzdeyi sonradan değiştirmek geçmiş ayların hesabını oynatmasın diye).
    """
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute('SELECT pg_advisory_xact_lock(7426003)')
        cursor.execute('ALTER TABLE artists ADD COLUMN IF NOT EXISTS calendar_color_id VARCHAR(2)')
        cursor.execute('ALTER TABLE artists ADD COLUMN IF NOT EXISTS commission_percent SMALLINT NOT NULL DEFAULT 50')
        cursor.execute('ALTER TABLE appointments ADD COLUMN IF NOT EXISTS staff_share_percent SMALLINT')
        cursor.execute('ALTER TABLE artists DROP CONSTRAINT IF EXISTS artists_calendar_color_id_check')
        cursor.execute(
            "ALTER TABLE artists ADD CONSTRAINT artists_calendar_color_id_check "
            "CHECK (calendar_color_id IS NULL OR calendar_color_id IN ('1','2','3','4','5','6','7','9','10','11'))"
        )
        cursor.execute('ALTER TABLE artists DROP CONSTRAINT IF EXISTS artists_commission_percent_check')
        cursor.execute(
            'ALTER TABLE artists ADD CONSTRAINT artists_commission_percent_check '
            'CHECK (commission_percent IN (30, 50, 70))'
        )
        # Roof production: Berke=Mandalina, Tuncer=Domates, Ibrahim=Muz, Mert=Adaçayı.
        cursor.execute(
            """
            UPDATE artists
               SET calendar_color_id = CASE id WHEN 1 THEN '6' WHEN 2 THEN '11' WHEN 3 THEN '5' WHEN 4 THEN '2' END
             WHERE calendar_color_id IS NULL AND id IN (1, 2, 3, 4)
            """
        )
        conn.commit()
        cursor.close()
    except Exception as e:
        if conn:
            conn.rollback()
        logger.warning('ensure_staff_color_and_commission_columns: %s', e)
    finally:
        release_db_connection(conn)


def ensure_artist_token_version_column():
    """artists.token_version: admin JWT'lerini gecersiz kilmak icin.

    Token'lar stateless JWT oldugundan (imza+sure disinda sunucu tarafinda
    hicbir kayit tutulmuyordu) sifre degistirmek/personel deaktivasyonu eski
    token'i asla gecersiz kilmiyordu. Cozum: JWT'ye olusturuldugu andaki
    token_version damgalanir, her istekte guncel DB degeriyle karsilastirilir;
    deger artinca o kisinin butun eski token'lari tek seferde gecersiz olur
    (bkz. token_required, change_password, update_staff, delete_staff).
    Normal "Cikis Yap" butonu BILEREK bunu artirmaz — sadece bu cihazdaki
    oturumu kapatir, baska cihazdaki "Beni Hatirla" oturumunu etkilemez.
    """
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT 1 FROM information_schema.columns
            WHERE table_schema = 'public'
              AND table_name = 'artists'
              AND column_name = 'token_version'
            """
        )
        if not cursor.fetchone():
            cursor.execute('ALTER TABLE artists ADD COLUMN token_version INTEGER NOT NULL DEFAULT 1')
            conn.commit()
            logger.info('artists.token_version kolonu eklendi')
        cursor.close()
    except Exception as e:
        if conn:
            conn.rollback()
        logger.warning('ensure_artist_token_version_column: %s', e)
    finally:
        release_db_connection(conn)


def ensure_customer_instagram_column():
    """Telefonu olmayan musteriyi Instagram adiyla tanimak icin customers.instagram."""
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("ALTER TABLE customers ADD COLUMN IF NOT EXISTS instagram VARCHAR(40)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_customers_instagram ON customers (instagram) WHERE instagram IS NOT NULL")
        conn.commit()
        cursor.close()
    except Exception as e:
        if conn:
            conn.rollback()
        logger.warning('ensure_customer_instagram_column: %s', e)
    finally:
        release_db_connection(conn)


def _new_placeholder_phone(cursor):
    """Telefonu olmayan musteri icin benzersiz yer tutucu numara (asla gosterilmez/mesaj gitmez)."""
    for _ in range(20):
        candidate = make_placeholder_phone()
        cursor.execute("SELECT 1 FROM customers WHERE phone = %s", (candidate,))
        if not cursor.fetchone():
            return candidate
    raise RuntimeError('Yer tutucu numara uretilemedi')


def ensure_customer_phone_length():
    """customers.phone eskiden VARCHAR(10) idi (yalniz Turk numaralari
    icin yetiyordu) — yurt disi musteri numaralari (ulke kodu dahil,
    12+ hane) sigmiyordu. VARCHAR(20)'ye genisletir; zaten genisse no-op.
    """
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("ALTER TABLE customers ALTER COLUMN phone TYPE VARCHAR(20)")
        conn.commit()
        cursor.close()
    except Exception as e:
        if conn:
            conn.rollback()
        logger.warning('ensure_customer_phone_length: %s', e)
    finally:
        release_db_connection(conn)


# profile_photo alanlari base64 metin olarak saklaniyor (sanatci basina
# ~45KB) — bu, herkese acik ve sik cagrilan (her anasayfa acilisinda) bir
# endpoint oldugundan, yuk testinde diger endpoint'lere gore belirgin
# yavaslik olarak cikti. Sanatci listesi/fotograflari çok nadir degistigi
# icin kisa sureli bir bellek onbellegi yeterli — DB sorgusunu ve ~135KB+
# payload'un tekrar tekrar olusturulmasini onler.
_artists_cache = {'data': None, 'ts': 0}
_ARTISTS_CACHE_TTL_SECONDS = 60


@app.route('/api/artists', methods=['GET'])
def get_artists():
    now = time.time()
    if _artists_cache['data'] is not None and (now - _artists_cache['ts']) < _ARTISTS_CACHE_TTL_SECONDS:
        return jsonify(_artists_cache['data'])

    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT id, name, profile_photo, phone, instagram_url
            FROM artists
            WHERE role IS DISTINCT FROM 'tech_support'
              AND is_active IS DISTINCT FROM FALSE
            ORDER BY display_order ASC, id ASC
            """
        )
        rows = cursor.fetchall()
        cursor.close()

        artist_list = []
        for satir in rows:
            artist = {
                "id": satir[0],
                "name": satir[1],
                "profile_photo": satir[2],
                "phone": satir[3],
                "instagram_url": satir[4] or '',
            }
            artist_list.append(artist)

        _artists_cache['data'] = artist_list
        _artists_cache['ts'] = now
        return jsonify(artist_list)
    except Exception as e:
        logger.error(f"get_artists hatası: {e}")
        return jsonify({"success": False, "message": "Bir problem oluştu"}), 500
    finally:
        release_db_connection(conn)

# =============================================
# TATTOO CONFIG (body region — no auto pricing)
# =============================================

BODY_REGIONS = {
    'head': {'label': 'Baş / ense'},
    'neck': {'label': 'Boyun'},
    'chest': {'label': 'Göğüs'},
    'ribs': {'label': 'Kaburga'},
    'stomach': {'label': 'Karın'},
    'back_upper': {'label': 'Üst sırt'},
    'back_lower': {'label': 'Alt sırt / bel'},
    'shoulder': {'label': 'Omuz'},
    'upper_arm': {'label': 'Üst kol'},
    'forearm': {'label': 'Ön kol'},
    'wrist': {'label': 'Bilek'},
    'hand': {'label': 'El / parmak'},
    'thigh': {'label': 'Uyluk'},
    'knee': {'label': 'Diz'},
    'calf': {'label': 'Baldır'},
    'ankle': {'label': 'Ayak bileği'},
    'foot': {'label': 'Ayak üstü'},
}


@app.route('/api/tattoo-config', methods=['GET'])
def get_tattoo_config():
    """Vücut bölgesi meta verisi."""
    return jsonify({
        'success': True,
        'regions': [
            {'id': k, 'label': v['label']}
            for k, v in BODY_REGIONS.items()
        ],
    })


# =============================================
# TATTOO REQUEST REFERENCE NUMBER (RN2323)
# =============================================

def generate_tattoo_reference_number(cursor, max_attempts=30):
    """Benzersiz kısa referans: RN + 4 rakam (örn. RN2323)."""
    for _ in range(max_attempts):
        ref = f"RN{random.randint(1000, 9999)}"
        cursor.execute(
            "SELECT 1 FROM tattoo_requests WHERE reference_number = %s LIMIT 1",
            (ref,)
        )
        if not cursor.fetchone():
            return ref
    raise RuntimeError("Referans numarası üretilemedi")


# =============================================
# TATTOO REQUEST FLOW (CUSTOMER)
# =============================================

@app.route('/api/loyalty/validate-code', methods=['POST'])
@limiter.limit("20 per minute")
def validate_loyalty_code():
    """Randevu talebi öncesi indirim kodu doğrulama (telefon + kod)."""
    data = request.get_json() or {}
    phone = (data.get('phone') or '').strip()
    code = (data.get('loyalty_code') or '').strip()
    if not phone or not code:
        return jsonify({'success': False, 'message': 'Telefon ve indirim kodu gerekli'}), 400
    parsed = parse_mobile_number(phone)
    if not parsed:
        return jsonify({'success': False, 'message': MOBILE_ERROR}), 400
    phone = parsed

    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        phone_stored = customer_phone_for_db(phone)
        existing = find_customer_by_phone(cursor, phone_stored)
        if not existing:
            cursor.close()
            return jsonify({'success': False, 'message': 'Önce telefon doğrulaması yapın'}), 404
        info = validate_loyalty_code_for_customer(cursor, existing[0], code)
        cursor.close()
        return jsonify({'success': True, 'loyalty_discount': info})
    except LoyaltyCodeError as loyalty_err:
        return jsonify({'success': False, 'message': str(loyalty_err)}), 400
    except Exception as e:
        logger.error(f"validate_loyalty_code hatası: {e}")
        return jsonify({'success': False, 'message': 'Kod doğrulanamadı'}), 500
    finally:
        release_db_connection(conn)


def _notify_tattoo_request_whatsapp(
    *,
    reference_number,
    staff_name,
    staff_phone,
    phone_stored,
    customer_name,
    body_area,
    size,
    description,
    pre_consultation,
    config_undecided,
    loyalty_attached,
    has_reference_image,
):
    """WhatsApp bildirimi HTTP yanıtını bekletmesin diye arka planda çalışır."""
    try:
        wa_msg = build_tattoo_request_received_message(
            reference_number,
            staff_name,
            body_area=body_area,
            size=size,
            pre_consultation=pre_consultation,
            config_undecided=config_undecided,
            loyalty_attached=loyalty_attached,
        )
        if send_wapio_message(phone_stored, wa_msg):
            logger.info(f"Talep alındı WhatsApp mesajı gönderildi: {phone_stored} — {reference_number}")
        else:
            logger.warning(f"Talep alındı WhatsApp mesajı gönderilemedi: {phone_stored}")
    except Exception as wa_err:
        logger.warning(f"Talep alındı WhatsApp bildirimi atlandı: {wa_err}")

    if not staff_phone:
        return
    try:
        staff_msg = build_tattoo_request_staff_message(
            reference_number,
            phone_stored,
            customer_name=customer_name,
            body_area=body_area,
            size=size,
            description=description,
            pre_consultation=pre_consultation,
            config_undecided=config_undecided,
            loyalty_attached=loyalty_attached,
            has_reference_image=has_reference_image,
        )
        if send_wapio_message(staff_phone, staff_msg):
            logger.info(f"Sanatçı talep bildirimi gönderildi: {staff_phone} — {reference_number}")
        else:
            logger.warning(f"Sanatçı talep bildirimi gönderilemedi: {staff_phone}")
    except Exception as staff_wa_err:
        logger.warning(f"Sanatçı talep WhatsApp bildirimi atlandı: {staff_wa_err}")


@app.route('/api/tattoo-requests', methods=['POST'])
@limiter.limit("10 per minute")
def create_tattoo_request():
    data = request.get_json() or {}

    phone = (data.get('phone') or '').strip()
    staff_id = data.get('staff_id')
    size = (data.get('size') or '').strip()
    body_area = (data.get('body_area') or '').strip()
    body_region = (data.get('body_region') or '').strip()
    description = (data.get('description') or '').strip()
    reference_image = (data.get('reference_image') or '').strip()

    config_undecided = data.get('config_undecided') in (True, 'true', 1, '1')
    pre_consultation = data.get('pre_consultation') in (True, 'true', 1, '1')
    age_confirmed = data.get('age_confirmed') in (True, 'true', 1, '1')
    kvkk_accepted = data.get('kvkk_accepted') in (True, 'true', 1, '1')
    marketing_consent = data.get('marketing_consent') in (True, 'true', 1, '1')

    if not age_confirmed:
        return jsonify({'success': False, 'message': '18 yaşından büyük olduğunuzu onaylamanız gerekiyor'}), 400
    if not kvkk_accepted:
        return jsonify({'success': False, 'message': 'Kişisel Verilerin Korunması metnini onaylamanız gerekiyor'}), 400

    if not phone or not staff_id:
        return jsonify({'success': False, 'message': 'phone ve staff_id gerekli'}), 400
    parsed = parse_mobile_number(phone)
    if not parsed:
        return jsonify({'success': False, 'message': MOBILE_ERROR}), 400
    phone = parsed

    if config_undecided or pre_consultation:
        if pre_consultation:
            style_label = 'Ön görüşme'
            body_area = body_area or 'Ön görüşme'
            description = description or 'Müşteri ön görüşme talep ediyor.'
        else:
            style_label = 'Karar verilmedi'
            body_area = body_area or 'Henüz belirlenmedi'
        size = size or None
    else:
        if body_region and body_region in BODY_REGIONS:
            body_area = BODY_REGIONS[body_region]['label']
        elif not body_area:
            return jsonify({'success': False, 'message': 'Vücut bölgesi seçin'}), 400

        if not size:
            return jsonify({'success': False, 'message': 'Lütfen dövme büyüklüğünü seçin'}), 400

        style_label = None

    estimated_price = None

    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()

        cursor.execute('SELECT name, phone FROM artists WHERE id = %s', (staff_id,))
        staff_row = cursor.fetchone()
        if not staff_row:
            cursor.close()
            return jsonify({'success': False, 'message': 'Sanatçı bulunamadı'}), 404

        staff_name, staff_phone = staff_row[0], staff_row[1]

        # Ensure customer exists (phone verified earlier in UI)
        phone_stored = customer_phone_for_db(phone)
        existing = find_customer_by_phone(cursor, phone_stored)
        customer_name = None
        if existing:
            customer_id = existing[0]
            customer_name = ' '.join(filter(None, [existing[1], existing[2]])).strip() or None
        else:
            cursor.execute(
                "INSERT INTO customers (phone, name, surname) VALUES (%s, %s, %s) RETURNING id",
                (phone_stored, None, None)
            )
            customer_id = cursor.fetchone()[0]

        # KVKK onayi zorunlu (yukarida dogrulandi) — her talepte tazelenir.
        # Pazarlama onayi (elektronik ileti) sadece verildiginde zaman
        # damgasi guncellenir; geri cekilmis olabilecegi icin False
        # gonderildiginde eski onay tarihi silinmez, sadece bayrak kapatilir.
        cursor.execute(
            """
            UPDATE customers
               SET kvkk_accepted_at = NOW(),
                   age_confirmed_at = NOW(),
                   marketing_consent = %s,
                   marketing_consent_at = CASE WHEN %s THEN NOW() ELSE marketing_consent_at END
             WHERE id = %s
            """,
            (marketing_consent, marketing_consent, customer_id),
        )

        reference_number = generate_tattoo_reference_number(cursor)

        stored_body_region = None
        if body_region and body_region in BODY_REGIONS:
            stored_body_region = body_region
        elif body_area:
            stored_body_region = resolve_body_region_id(body_area=body_area)

        cursor.execute("""
            INSERT INTO tattoo_requests (
                customer_id, staff_id, size, body_area, body_region, tattoo_style, estimated_price,
                reference_number, description, reference_image, status
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'new')
            RETURNING id
        """, (
            customer_id, staff_id, size or None, body_area or None, stored_body_region,
            style_label, estimated_price, reference_number, description or None, reference_image or None
        ))

        request_id = cursor.fetchone()[0]

        loyalty_code = (data.get('loyalty_code') or '').strip()
        loyalty_attached = None
        if loyalty_code:
            try:
                _, code, discount_pct = attach_loyalty_code_to_request(
                    cursor, customer_id, request_id, loyalty_code
                )
                loyalty_attached = {
                    'code': code,
                    'discount_percent': discount_pct,
                }
            except LoyaltyCodeError as loyalty_err:
                conn.rollback()
                return jsonify({'success': False, 'message': str(loyalty_err)}), 400

        conn.commit()
        cursor.close()

        Thread(
            target=_notify_tattoo_request_whatsapp,
            name='tattoo-request-wa',
            daemon=True,
            kwargs={
                'reference_number': reference_number,
                'staff_name': staff_name,
                'staff_phone': staff_phone,
                'phone_stored': phone_stored,
                'customer_name': customer_name,
                'body_area': body_area or None,
                'size': size or None,
                'description': description or None,
                'pre_consultation': pre_consultation,
                'config_undecided': config_undecided,
                'loyalty_attached': loyalty_attached,
                'has_reference_image': bool(reference_image),
            },
        ).start()

        base_message = (
            f'Talebiniz alındı. Referans numaranız: {reference_number}. '
            'Sanatçı talebinizi inceleyip size geri dönüş sağlayacaktır.'
        )
        if loyalty_attached:
            base_message += (
                f" Sadakat indirim kodunuz ({loyalty_attached['code']}) talebe eklendi; "
                f"randevu ücretinize %{loyalty_attached['discount_percent']} indirim uygulanacak."
            )

        return jsonify({
            'success': True,
            'tattoo_request_id': request_id,
            'reference_number': reference_number,
            'loyalty_discount': loyalty_attached,
            'message': base_message,
        })
    except Exception as e:
        if conn:
            conn.rollback()
        log_error(logger, E_REQ_001, "Dovme talebi olusturulamadi", exc=e)
        return jsonify({'success': False, 'message': ERROR_MESSAGES.get('database', 'Bir problem oluştu')}), 500
    finally:
        release_db_connection(conn)


# =============================================
# ADMIN PANEL ENDPOINTS
# =============================================

@app.route('/api/admin/login', methods=['POST'])
@limiter.limit("5 per minute")  # Brute force koruması
def admin_login():
    """Admin/Staff login endpoint"""
    data = request.get_json()
    phone = data.get('phone')
    password = data.get('password')
    
    if not phone or not password:
        return jsonify({'success': False, 'message': 'Telefon ve şifre gerekli'}), 400
    parsed_login = parse_tr_mobile(phone)
    if parsed_login:
        phone = parsed_login
    
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("""
            SELECT id, name, password, role, profile_photo, token_version, is_active
            FROM artists WHERE phone = %s
        """, (phone,))
        staff = cursor.fetchone()
        cursor.close()

        if not staff:
            return jsonify({'success': False, 'message': 'Kullanıcı bulunamadı'}), 401

        if staff[6] is False:
            return jsonify({'success': False, 'message': 'Bu hesap devre dışı bırakılmış'}), 401

        stored_password = staff[2]
        # Check password using verify_password (supports bcrypt and legacy)
        if not verify_password(password, stored_password):
            return jsonify({'success': False, 'message': 'Şifre yanlış'}), 401

        # Eski (SHA256/plaintext) hash ile giriş başarılıysa sessizce bcrypt'e
        # yükselt — zayıf hash'in DB'de süresiz kalmasını önler.
        if not stored_password.startswith('$2'):
            try:
                upgrade_conn = get_db_connection()
                upgrade_cursor = upgrade_conn.cursor()
                upgrade_cursor.execute(
                    'UPDATE artists SET password = %s WHERE id = %s',
                    (hash_password_bcrypt(password), staff[0]),
                )
                upgrade_conn.commit()
                upgrade_cursor.close()
                release_db_connection(upgrade_conn)
                logger.info(f"Personel #{staff[0]} icin zayif parola hash'i bcrypt'e yukseltildi")
            except Exception as upgrade_err:
                logger.warning(f"Parola hash yukseltme basarisiz: {upgrade_err}")

        # Generate JWT token (remember_me: 30 gün, aksi halde 8 saat)
        remember_me = bool(data.get('remember_me'))
        token_hours = 24 * 30 if remember_me else 8
        token = jwt.encode({
            'staff_id': staff[0],
            'name': staff[1],
            'role': staff[3],
            'remember': remember_me,
            'token_version': int(staff[5] or 1),
            'exp': datetime.utcnow() + timedelta(hours=token_hours)
        }, JWT_SECRET, algorithm='HS256')
        
        logger.info(f"Admin girişi başarılı: {phone}")
        
        return jsonify({
            'success': True,
            'message': 'Giriş başarılı',
            'token': token,
            'staff': {
                'id': staff[0],
                'name': staff[1],
                'role': staff[3],
                'profile_photo': staff[4]
            }
        })
    except Exception as e:
        log_error(logger, E_AUTH_001, "Admin girisi sirasinda beklenmeyen hata", exc=e)
        return jsonify({'success': False, 'message': 'Giriş sırasında hata oluştu'}), 500
    finally:
        release_db_connection(conn)


@app.route('/api/admin/tattoo-requests', methods=['GET'])
@limiter.exempt
@token_required
def admin_list_tattoo_requests():
    """List tattoo requests for admin panel."""
    if not can_access_tattoo_requests():
        return jsonify({'success': False, 'message': 'Bu sayfaya erişim yetkiniz yok'}), 403

    status_filter = request.args.get('status')  # optional
    staff_id_filter = request.args.get('staff_id')  # super_admin optional
    reference_filter = (request.args.get('reference') or '').strip().upper()

    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()

        query = """
            SELECT
                tr.id,
                tr.reference_number,
                tr.created_at,
                tr.status,
                tr.size,
                tr.body_area,
                tr.tattoo_style,
                tr.estimated_price,
                tr.description,
                tr.reference_image,
                c.id as customer_id,
                c.phone as customer_phone,
                COALESCE(c.name, '') as customer_name,
                COALESCE(c.surname, '') as customer_surname,
                s.id as staff_id,
                s.name as staff_name,
                tr.loyalty_discount_code,
                tr.loyalty_discount_percent,
                lr.redemption_code,
                lr.discount_percent,
                lr.used_at,
                tr.body_region
            FROM tattoo_requests tr
            JOIN customers c ON tr.customer_id = c.id
            JOIN artists s ON tr.staff_id = s.id
            LEFT JOIN loyalty_redemptions lr ON tr.loyalty_redemption_id = lr.id
            WHERE 1=1
        """
        params = []

        if is_studio_admin():
            scope = (request.args.get('scope') or '').strip().lower()
            if scope == 'mine':
                query += " AND tr.staff_id = %s"
                params.append(request.staff_id)
            elif staff_id_filter:
                query += " AND tr.staff_id = %s"
                params.append(staff_id_filter)
        else:
            query += " AND tr.staff_id = %s"
            params.append(request.staff_id)

        if status_filter:
            query += " AND tr.status = %s"
            params.append(status_filter)

        kind_filter = (request.args.get('kind') or '').strip().lower()
        undecided_clause = """(
            COALESCE(tr.tattoo_style, '') IN ('undecided', 'Karar verilmedi')
            OR COALESCE(tr.body_area, '') IN ('Henüz belirlenmedi')
        )"""
        preconsult_clause = """(
            COALESCE(tr.tattoo_style, '') IN ('pre_consultation', 'Ön görüşme')
            OR COALESCE(tr.body_area, '') IN ('Ön görüşme')
        )"""
        if kind_filter in ('undecided', 'karar'):
            query += f" AND {undecided_clause} AND NOT {preconsult_clause}"
        elif kind_filter in ('pre_consultation', 'pre-consultation', 'consultation'):
            query += f" AND {preconsult_clause}"
        elif kind_filter in ('standard', 'normal', 'tattoo'):
            query += f" AND NOT {undecided_clause} AND NOT {preconsult_clause}"

        if reference_filter:
            query += " AND UPPER(tr.reference_number) LIKE %s"
            params.append(f"%{reference_filter}%")

        query += " ORDER BY tr.created_at DESC"

        cursor.execute(query, params)
        rows = cursor.fetchall()
        cursor.close()

        items = []
        for r in rows:
            item = {
                'id': r[0],
                'reference_number': r[1],
                'created_at': r[2].strftime('%d.%m.%Y %H:%M') if r[2] else None,
                'status': r[3],
                'size': r[4],
                'body_area': r[5],
                'tattoo_style': r[6],
                'estimated_price': float(r[7]) if r[7] is not None else None,
                'description': r[8],
                'reference_image': r[9],
                'customer': {
                    'id': r[10],
                    'phone': r[11],
                    'name': r[12].strip() or None,
                    'surname': r[13].strip() or None,
                    'full_name': (f"{r[12]} {r[13]}").strip() or None
                },
                'staff': {'id': r[14], 'name': r[15]},
                'body_region': r[21],
            }
            discount_code = r[16] or r[18]
            if discount_code:
                item['loyalty_discount'] = {
                    'code': discount_code,
                    'discount_percent': int(r[17] or r[19] or 10),
                    'used': r[20] is not None,
                }
            items.append(item)

        return jsonify({'success': True, 'tattoo_requests': items})
    except Exception as e:
        logger.error(f"admin_list_tattoo_requests hatası: {e}")
        return jsonify({'success': False, 'message': 'Talepler alınırken hata oluştu'}), 500
    finally:
        release_db_connection(conn)


def _admin_tattoo_request_row(cursor, tattoo_request_id):
    """Talep satırı + yetki. (row, None) veya (None, (json, status))."""
    cursor.execute(
        """
        SELECT id, staff_id, status, size, body_area, body_region, tattoo_style, description
        FROM tattoo_requests
        WHERE id = %s
        """,
        (tattoo_request_id,),
    )
    row = cursor.fetchone()
    if not row:
        return None, (jsonify({'success': False, 'message': 'Talep bulunamadı'}), 404)
    rec = {
        'id': row[0],
        'staff_id': row[1],
        'status': row[2],
        'size': row[3],
        'body_area': row[4],
        'body_region': row[5],
        'tattoo_style': row[6],
        'description': row[7],
    }
    if not is_studio_admin() and int(rec['staff_id']) != int(request.staff_id):
        return None, (jsonify({'success': False, 'message': 'Bu talep için yetkiniz yok'}), 403)
    return rec, None


@app.route('/api/admin/tattoo-requests/<int:tattoo_request_id>', methods=['PUT'])
@token_required
def admin_update_tattoo_request(tattoo_request_id):
    """Bölge, boyut ve açıklamayı güncelle."""
    if not can_access_tattoo_requests():
        return jsonify({'success': False, 'message': 'Bu işlem için yetkiniz yok'}), 403

    data = request.get_json() or {}
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        rec, err = _admin_tattoo_request_row(cursor, tattoo_request_id)
        if err:
            cursor.close()
            return err

        if rec['status'] != 'new':
            cursor.close()
            return jsonify({
                'success': False,
                'message': 'Randevuya dönüşmüş talep düzenlenemez',
            }), 409

        size = rec['size']
        if 'size' in data:
            size = (data.get('size') or '').strip() or None

        description = rec['description']
        if 'description' in data:
            description = (data.get('description') or '').strip() or None

        body_area = rec['body_area']
        body_region = rec['body_region']
        tattoo_style = rec['tattoo_style']
        region_in = 'body_region' in data or 'body_area' in data
        if region_in:
            requested_region = (data.get('body_region') or '').strip()
            requested_area = (data.get('body_area') or '').strip()
            if requested_region and requested_region in BODY_REGIONS:
                body_region = requested_region
                body_area = BODY_REGIONS[requested_region]['label']
                if (tattoo_style or '') in (
                    'undecided', 'Karar verilmedi', 'pre_consultation', 'Ön görüşme',
                ):
                    tattoo_style = None
            elif requested_area:
                body_area = requested_area
                body_region = resolve_body_region_id(body_area=requested_area)
            else:
                body_area = None
                body_region = None

        cursor.execute(
            """
            UPDATE tattoo_requests
            SET size = %s, body_area = %s, body_region = %s, description = %s, tattoo_style = %s
            WHERE id = %s
            """,
            (size, body_area, body_region, description, tattoo_style, tattoo_request_id),
        )
        conn.commit()
        cursor.close()
        return jsonify({'success': True, 'message': 'Talep güncellendi'})
    except Exception as e:
        logger.error(f"admin_update_tattoo_request hatası: {e}")
        return jsonify({'success': False, 'message': 'Talep güncellenemedi'}), 500
    finally:
        release_db_connection(conn)


@app.route('/api/admin/tattoo-requests/<int:tattoo_request_id>', methods=['DELETE'])
@token_required
def admin_delete_tattoo_request(tattoo_request_id):
    """Yeni (henüz randevuya dönüşmemiş) talebi sil."""
    if not can_access_tattoo_requests():
        return jsonify({'success': False, 'message': 'Bu işlem için yetkiniz yok'}), 403

    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        rec, err = _admin_tattoo_request_row(cursor, tattoo_request_id)
        if err:
            cursor.close()
            return err

        if rec['status'] != 'new':
            cursor.close()
            return jsonify({
                'success': False,
                'message': 'Randevuya dönüşmüş talep silinemez',
            }), 409

        cursor.execute(
            """
            SELECT id FROM appointments
            WHERE tattoo_request_id = %s AND status NOT IN ('cancelled')
            LIMIT 1
            """,
            (tattoo_request_id,),
        )
        if cursor.fetchone():
            cursor.close()
            return jsonify({
                'success': False,
                'message': 'Bu talebe bağlı aktif randevu var, silinemez',
            }), 409

        cursor.execute(
            """
            UPDATE loyalty_redemptions
            SET tattoo_request_id = NULL
            WHERE tattoo_request_id = %s AND used_at IS NULL
            """,
            (tattoo_request_id,),
        )
        cursor.execute("DELETE FROM tattoo_requests WHERE id = %s", (tattoo_request_id,))
        conn.commit()
        cursor.close()
        return jsonify({'success': True, 'message': 'Talep silindi'})
    except Exception as e:
        logger.error(f"admin_delete_tattoo_request hatası: {e}")
        return jsonify({'success': False, 'message': 'Talep silinemedi'}), 500
    finally:
        release_db_connection(conn)


@app.route('/api/admin/appointments', methods=['GET'])
@limiter.exempt
@token_required
def get_admin_appointments():
    """Get appointments list for admin panel"""
    status_filter = request.args.get('status')  # pending, confirmed, etc.
    date_filter = request.args.get('date')  # Format: "16.12.2025"
    exclude_pending = request.args.get('exclude_pending')  # Bekleyenleri hariç tut
    exclude_completed = request.args.get('exclude_completed')  # Tamamlanmış/iptal/gelmedi hariç tut
    staff_id_filter = request.args.get('staff_id')  # Super admin için personel filtresi
    scope = request.args.get('scope')  # 'all' => Tüm/Geçmiş Randevular (yalnızca super_admin)
    start_date = request.args.get('start_date')  # Format: "2025-12-16"
    end_date = request.args.get('end_date')  # Format: "2025-12-16"
    
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        query = """
            SELECT
                a.id,
                a.appointment_date,
                a.appointment_time,
                a.status,
                a.created_at,
                a.duration_minutes,
                c.id as customer_id,
                COALESCE(c.name, '') as customer_name,
                COALESCE(c.surname, '') as customer_surname,
                c.phone as customer_phone,
                s.id as staff_id,
                s.name as staff_name,
                tr.id as tattoo_request_id,
                tr.size,
                tr.body_area,
                tr.description,
                tr.reference_image,
                COALESCE(a.price, 0) as price,
                a.source,
                c.instagram as customer_instagram,
                s.calendar_color_id as staff_color_id
            FROM appointments a
            JOIN customers c ON a.customer_id = c.id
            JOIN artists s ON a.staff_id = s.id
            LEFT JOIN tattoo_requests tr ON a.tattoo_request_id = tr.id
            WHERE 1=1
        """
        params = []
        
        # Yetki kontrolü:
        # - Diğer personelin randevuları YALNIZCA super_admin VE scope='all' olduğunda görünür.
        #   (Sadece "Tüm Randevular" ve "Geçmiş Randevular" sekmeleri scope=all gönderir.)
        # - Normal "Randevular" sekmesinde (scope yok) super admin dahil herkes
        #   yalnızca KENDİ randevularını görür.
        is_all_scope = (is_studio_admin() and scope == 'all')
        if is_all_scope and staff_id_filter:
            # Super admin belirli bir personeli filtreledi
            query += " AND a.staff_id = %s"
            params.append(staff_id_filter)
        elif is_all_scope:
            # Super admin tüm personelin randevularını görüyor - personel filtresi yok
            pass
        else:
            # Sadece kendi randevuları (normal personel veya super admin kendi sekmesinde)
            query += " AND a.staff_id = %s"
            params.append(request.staff_id)
        
        if status_filter:
            query += " AND a.status = %s"
            params.append(status_filter)
        
        # Bekleyenleri hariç tut (exclude_pending=true ise)
        if exclude_pending == 'true':
            query += " AND a.status != 'pending'"
        
        # Tamamlanmış/iptal/gelmedi olanları hariç tut (exclude_completed=true ise)
        # Sadece pending ve confirmed olanları göster
        if exclude_completed == 'true':
            query += " AND a.status NOT IN ('completed', 'cancelled', 'no_show')"
        
        if date_filter:
            formatted_date = parse_tr_date(date_filter)
            if not formatted_date:
                cursor.close()
                return jsonify({'success': False, 'message': TR_DATE_ERROR}), 400
            query += " AND a.appointment_date = %s"
            params.append(formatted_date)
        
        # Tarih aralığı filtresi (Tüm Randevular sekmesi için)
        if start_date:
            query += " AND a.appointment_date >= %s"
            params.append(start_date)
        
        if end_date:
            query += " AND a.appointment_date <= %s"
            params.append(end_date)
        
        # Guvenlik siniri: tarih araligi verilmeden "Tum Randevular" scope'u
        # yillar biriktikce sinirsiz buyuyebilirdi (sayfalama yok). Gercek
        # kullanimda binlerce satira asla ulasilmaz, bu sadece kotu senaryoya
        # karsi bir tavan.
        query += " ORDER BY a.appointment_date DESC, a.appointment_time ASC LIMIT 3000"

        cursor.execute(query, params)
        rows = cursor.fetchall()

        to_query = """
            SELECT t.id, t.off_date, t.start_time, t.end_time, t.reason, t.created_at,
                   t.staff_id, s.name
              FROM time_off t
              JOIN artists s ON s.id = t.staff_id
             WHERE 1=1
        """
        to_params = []
        if is_all_scope and staff_id_filter:
            to_query += " AND t.staff_id = %s"
            to_params.append(staff_id_filter)
        elif not is_all_scope:
            to_query += " AND t.staff_id = %s"
            to_params.append(request.staff_id)
        if date_filter:
            # Yukarıda doğrulandı; aynı değer yeniden kullanılıyor.
            to_query += " AND t.off_date = %s"
            to_params.append(formatted_date)
        if start_date:
            to_query += " AND t.off_date >= %s"
            to_params.append(start_date)
        if end_date:
            to_query += " AND t.off_date <= %s"
            to_params.append(end_date)
        to_query += " ORDER BY t.off_date DESC, t.start_time"
        cursor.execute(to_query, to_params)
        time_off_rows = cursor.fetchall()
        cursor.close()
        
        appointments = []
        for row in rows:
            customer_full = (f"{row[7]} {row[8]}").strip()
            appointments.append({
                'id': row[0],
                'date': row[1].strftime('%d.%m.%Y'),
                'time': str(row[2])[:5],
                'status': row[3],
                'created_at': row[4].strftime('%d.%m.%Y %H:%M') if row[4] else None,
                'duration_minutes': int(row[5] or 30),
                'can_complete': _appointment_has_started(row[1], row[2]),
                'customer': {
                    'id': row[6],
                    'name': row[7] or None,
                    'surname': row[8] or None,
                    'phone': '' if is_placeholder_phone(row[9]) else row[9],
                    'instagram': row[19] or None,
                    'full_name': customer_full or None
                },
                'staff': {
                    'id': row[10],
                    'name': row[11],
                    # Google Takvim'deki sanatci rengiyle ayni (yoksa ayni yedek renk).
                    'color_hex': staff_settings.COLOR_BY_ID[
                        row[20] if row[20] in staff_settings.SELECTABLE_COLOR_IDS
                        else staff_settings.fallback_color_id(row[10])
                    ]['hex'],
                },
                'tattoo_request': {
                    'id': row[12],
                    'size': row[13],
                    'body_area': row[14],
                    'description': row[15],
                    'reference_image': row[16]
                },
                'price': float(row[17] or 0),
                'source': row[18] or 'admin'
            })

        time_offs = []
        for row in time_off_rows:
            item = _serialize_time_off_row(row, include_staff=True)
            item['staff'] = {'id': row[6], 'name': row[7]}
            time_offs.append(item)
        
        return jsonify({'success': True, 'appointments': appointments, 'time_offs': time_offs})
    except Exception as e:
        logger.error(f"get_admin_appointments hatası: {e}")
        return jsonify({'success': False, 'message': 'Randevular alınırken hata oluştu'}), 500
    finally:
        release_db_connection(conn)


@app.route('/api/admin/manual-appointment/available-slots', methods=['GET'])
@token_required
def admin_manual_appointment_available_slots():
    """Manuel randevu formu — çakışmaya göre uygun başlangıç saatleri."""
    staff_id = request.args.get('staff_id', type=int)
    date_str = (request.args.get('date') or '').strip()
    duration_minutes = request.args.get('duration_minutes', type=int)
    exclude_appointment_id = request.args.get('exclude_appointment_id', type=int)

    if not staff_id or not date_str:
        return jsonify({'success': False, 'message': 'staff_id ve date gerekli'}), 400

    if not is_studio_admin() and int(staff_id) != int(request.staff_id):
        return jsonify({'success': False, 'message': 'Bu personel için yetkiniz yok'}), 403

    formatted_date = parse_tr_date(date_str)
    if not formatted_date:
        return jsonify({'success': False, 'message': TR_DATE_ERROR}), 400

    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        available_start_slots, busy_start_slots, is_day_closed = compute_start_slot_status(
            cursor,
            int(staff_id),
            formatted_date,
            duration_minutes,
            exclude_appointment_id=exclude_appointment_id,
        )
        cursor.close()
        return jsonify({
            'success': True,
            'available_start_slots': available_start_slots,
            'busy_start_slots': busy_start_slots,
            'is_day_closed': is_day_closed,
        })
    except Exception as e:
        logger.error(f"admin_manual_appointment_available_slots hatası: {e}")
        return jsonify({'success': False, 'message': 'Saatler alınamadı'}), 500
    finally:
        release_db_connection(conn)


@app.route('/api/admin/customers/lookup', methods=['GET'])
@limiter.exempt
@token_required
def admin_lookup_customers():
    """Manuel randevu: telefon veya ada göre kayıtlı müşteri önerisi."""
    raw = (request.args.get('q') or request.args.get('phone') or '').strip()
    by = (request.args.get('by') or '').strip().lower()
    digits = ''.join(c for c in raw if c.isdigit())
    if digits.startswith('90') and len(digits) > 10:
        digits = digits[2:]
    if digits.startswith('0'):
        digits = digits.lstrip('0')

    insta_q = raw.lstrip('@').strip().lower()
    by_instagram = by == 'instagram' or raw.startswith('@')
    name_q = raw
    use_phone = (
        not by_instagram
        and (by == 'phone' or (by != 'name' and len(digits) >= 3 and not any(ch.isalpha() for ch in raw)))
    )

    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        if by_instagram:
            cursor.execute(
                """
                SELECT id, phone, name, surname, instagram
                  FROM customers
                 WHERE instagram ILIKE %s
                 ORDER BY instagram, id DESC
                 LIMIT 20
                """,
                (f'{insta_q}%',),
            )
        elif use_phone:
            like_prefix = f'{digits}%'
            like_suffix = f'%{digits}'
            like_cc = f'90{digits}%'
            cursor.execute(
                """
                SELECT id, phone, name, surname, instagram
                  FROM customers
                 WHERE (phone LIKE %s
                    OR phone LIKE %s
                    OR phone LIKE %s)
                   AND phone !~ '^1[0-9]{9}$'
                 ORDER BY
                    CASE WHEN COALESCE(name, '') <> '' THEN 0 ELSE 1 END,
                    CASE WHEN phone = %s THEN 0 ELSE 1 END,
                    name NULLS LAST,
                    id DESC
                 LIMIT 8
                """,
                (like_prefix, like_suffix, like_cc, digits),
            )
        else:
            needle = f"%{name_q}%" if name_q else None
            if needle:
                cursor.execute(
                    """
                    SELECT id, phone, name, surname, instagram
                      FROM customers
                     WHERE COALESCE(TRIM(name), '') <> ''
                       AND (
                            name ILIKE %s
                         OR surname ILIKE %s
                         OR CONCAT_WS(' ', name, surname) ILIKE %s
                       )
                     ORDER BY name, surname, id DESC
                     LIMIT 40
                    """,
                    (needle, needle, needle),
                )
            else:
                cursor.execute(
                    """
                    SELECT id, phone, name, surname, instagram
                      FROM customers
                     WHERE COALESCE(TRIM(name), '') <> ''
                     ORDER BY name, surname, id DESC
                     LIMIT 50
                    """
                )
        rows = cursor.fetchall()
        cursor.close()
        items = []
        for row in rows:
            name = (row[2] or '').strip()
            surname = (row[3] or '').strip()
            full_name = ' '.join(p for p in (name, surname) if p)
            items.append({
                'id': row[0],
                'phone': '' if is_placeholder_phone(row[1]) else row[1],
                'instagram': row[4] or None,
                'name': name or None,
                'surname': surname or None,
                'full_name': full_name or None,
            })
        return jsonify({'success': True, 'customers': items})
    except Exception as e:
        logger.error(f"admin_lookup_customers hatası: {e}")
        return jsonify({'success': False, 'message': 'Müşteriler alınamadı'}), 500
    finally:
        release_db_connection(conn)


def _resolve_manual_appt_customer(cursor, phone, instagram, selected_id=None):
    """Manuel randevunun yazılacağı mevcut müşteriyi bulur.

    Dönüş: (müşteri_id | None, telefon_eklensin_mi, çakışma_mesajı | None).
    Telefonsuz (yer tutucu numaralı) müşteriye numara girilirse yeni kayıt açılmaz,
    numara aynı kayda eklenir: geçmiş randevular ve puanlar bölünmez. Bilgiler iki
    ayrı müşteriye işaret ediyorsa tahmin edilmez, personele bildirilir.
    """
    def label(row):
        full = f"{row[1] or ''} {row[2] or ''}".strip() or 'adsız müşteri'
        return full if is_placeholder_phone(row[3]) else f'{full} ({display_phone(row[3])})'

    by_phone = find_customer_by_phone(cursor, phone) if phone else None

    by_instagram = None
    if instagram:
        cursor.execute(
            "SELECT id, name, surname, phone FROM customers WHERE instagram = %s ORDER BY id LIMIT 1",
            (instagram,),
        )
        by_instagram = cursor.fetchone()

    # Yalnızca telefonsuz müşteride seçim belirleyicidir; diğerlerini telefon tanımlar.
    selected = None
    if selected_id:
        cursor.execute(
            "SELECT id, name, surname, phone FROM customers WHERE id = %s", (selected_id,)
        )
        selected = cursor.fetchone()
        if selected and not is_placeholder_phone(selected[3]):
            selected = None

    if by_phone:
        target = by_phone
        if selected and selected[0] != by_phone[0]:
            return None, False, (
                f'Bu telefon başka bir müşteride kayıtlı: {label(by_phone)}. '
                'Listeden o müşteriyi seçin veya numarayı kontrol edin.'
            )
    else:
        target = selected or by_instagram
        if phone and target and not is_placeholder_phone(target[3]):
            return None, False, (
                f'Bu Instagram adı başka bir müşteride kayıtlı: {label(target)}. '
                'Numarayı veya Instagram adını kontrol edin.'
            )

    if by_instagram and target and by_instagram[0] != target[0]:
        return None, False, (
            f'Bu Instagram adı başka bir müşteride kayıtlı: {label(by_instagram)}. '
            'Instagram adını kontrol edin.'
        )
    if not target:
        return None, False, None
    return target[0], bool(phone and not by_phone), None


@app.route('/api/admin/appointments/manual', methods=['POST'])
@limiter.exempt
@token_required
def admin_create_manual_appointment():
    """Stüdyo / telefon vb. için admin panelden manuel randevu oluştur."""
    data = request.get_json() or {}
    phone_raw = (data.get('phone') or '').strip()
    name = format_person_name(data.get('name'))
    surname = format_person_name(data.get('surname'))
    date_str = (data.get('date') or '').strip()  # dd.mm.yyyy
    time_str = (data.get('time') or '').strip()[:5]
    status = (data.get('status') or 'confirmed').strip()
    send_whatsapp = data.get('send_whatsapp', True) not in (False, 'false', 0, '0')
    staff_id_raw = data.get('staff_id')
    tattoo_request_id_raw = data.get('tattoo_request_id')
    # None: kayıttaki ad farklıysa sor (409 name_mismatch); True: güncelle;
    # False: kayıttaki adı koru.
    update_name_raw = data.get('update_name')
    update_name = None if update_name_raw is None else (
        update_name_raw not in (False, 'false', 0, '0')
    )
    # Aynı kural kayıtlı Instagram adı için (409 instagram_mismatch).
    update_instagram_raw = data.get('update_instagram')
    update_instagram = None if update_instagram_raw is None else (
        update_instagram_raw not in (False, 'false', 0, '0')
    )
    # Öneri listesinden seçilen kayıtlı müşteri (telefonsuz müşteriye numara eklenebilsin).
    try:
        selected_customer_id = int(data.get('customer_id') or 0) or None
    except (TypeError, ValueError):
        selected_customer_id = None

    try:
        duration_minutes = int(data.get('duration_minutes') or 0)
    except (TypeError, ValueError):
        return jsonify({'success': False, 'message': 'Süre geçersiz (dakika olarak sayı girin)'}), 400
    try:
        # "1.500" / "1500,50" gibi Türkçe yazımları da kabul et.
        price_raw = str(data.get('price') or '0').strip().replace(' ', '')
        if ',' in price_raw:
            price_raw = price_raw.replace('.', '').replace(',', '.')
        elif price_raw.count('.') == 1 and len(price_raw.split('.')[1]) == 3:
            price_raw = price_raw.replace('.', '')
        price = float(price_raw)
    except (TypeError, ValueError):
        return jsonify({'success': False, 'message': 'Ücret geçersiz (sadece sayı girin)'}), 400
    try:
        staff_id_override = int(staff_id_raw) if staff_id_raw not in (None, '') else None
    except (TypeError, ValueError):
        return jsonify({'success': False, 'message': 'Personel seçimi geçersiz'}), 400

    try:
        instagram = normalize_instagram(data.get('instagram'))
    except ValueError as e:
        return jsonify({'success': False, 'message': str(e)}), 400

    if not name or not surname:
        return jsonify({'success': False, 'message': 'Ad ve soyad zorunludur'}), 400
    if not phone_raw and not instagram:
        return jsonify({'success': False, 'message': 'Telefon veya Instagram kullanıcı adı zorunludur'}), 400
    if not date_str or not time_str:
        return jsonify({'success': False, 'message': 'Tarih ve saat zorunludur'}), 400
    if duration_minutes < 60 or duration_minutes % 60 != 0:
        return jsonify({'success': False, 'message': 'Süre 60 dakikanın katı olmalı (örn. 60, 120, 180)'}), 400
    if status not in ('pending', 'confirmed'):
        status = 'confirmed'
    if not math.isfinite(price) or price <= 0:
        return jsonify({'success': False, 'message': 'Ücret zorunludur (0’dan büyük bir tutar girin)'}), 400

    phone = None
    if phone_raw:
        phone = parse_mobile_number(phone_raw)
        if not phone:
            return jsonify({'success': False, 'message': MOBILE_ERROR}), 400

    formatted_date = parse_tr_date(date_str)
    if not formatted_date:
        return jsonify({'success': False, 'message': TR_DATE_ERROR}), 400

    if is_studio_admin() and staff_id_override:
        staff_id = staff_id_override
    else:
        staff_id = int(request.staff_id)

    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()

        cursor.execute("SELECT id, name, phone FROM artists WHERE id = %s", (staff_id,))
        staff_row = cursor.fetchone()
        if not staff_row:
            cursor.close()
            return jsonify({'success': False, 'message': 'Personel bulunamadı'}), 404

        if not is_studio_admin() and staff_id != int(request.staff_id):
            cursor.close()
            return jsonify({'success': False, 'message': 'Bu personel için randevu oluşturamazsınız'}), 403

        # Kilitle ve çakışma kontrolü (aynı takvim kuralları).
        # FOR UPDATE tek başına yetmez: yalnızca var olan satırları kilitler,
        # boş bir güne eşzamanlı iki INSERT'i engellemez.
        lock_staff_day(cursor, staff_id, formatted_date)
        cursor.execute("""
            SELECT id FROM appointments
            WHERE staff_id = %s AND appointment_date = %s AND status != 'cancelled'
            FOR UPDATE
        """, (staff_id, formatted_date))

        if appointment_slot_conflicts(cursor, staff_id, formatted_date, time_str, duration_minutes):
            conn.rollback()
            return jsonify({
                'success': False,
                'message': 'Bu saat aralığında başka randevu var. Süreyi veya saati değiştirin.'
            }), 409

        available_starts_locked, is_day_closed_locked = compute_available_start_slots(
            cursor, staff_id, formatted_date, duration_minutes
        )
        if is_day_closed_locked:
            conn.rollback()
            return jsonify({'success': False, 'message': 'Seçilen gün kapalı (izin / kapalı gün)'}), 400
        if time_str not in available_starts_locked:
            conn.rollback()
            return jsonify({
                'success': False,
                'message': 'Seçilen saat takvimde uygun değil veya dolu. Lütfen listeden başka saat seçin.'
            }), 409

        target_id, attach_phone, conflict_message = _resolve_manual_appt_customer(
            cursor, phone, instagram, selected_customer_id
        )
        if conflict_message:
            conn.rollback()
            return jsonify({
                'success': False,
                'code': 'customer_conflict',
                'message': conflict_message,
            }), 409
        if target_id:
            cursor.execute(
                "SELECT name, surname, instagram FROM customers WHERE id = %s FOR UPDATE",
                (target_id,),
            )
            old_name, old_surname, old_instagram = cursor.fetchone()
            old_name = (old_name or '').strip()
            old_surname = (old_surname or '').strip()
            name_differs = bool(old_name or old_surname) and (
                old_name.casefold() != name.casefold()
                or old_surname.casefold() != surname.casefold()
            )
            # Kayıttaki dolu ad, personel açıkça onaylamadan ezilmez
            # (yanlış girilen numara başka müşterinin adını değiştirmesin).
            if name_differs and update_name is None:
                conn.rollback()
                return jsonify({
                    'success': False,
                    'code': 'name_mismatch',
                    'message': 'Bu numara/Instagram başka bir adla kayıtlı',
                    'existing_name': old_name,
                    'existing_surname': old_surname,
                }), 409
            if (
                instagram and old_instagram and instagram != old_instagram
                and update_instagram is None
            ):
                conn.rollback()
                return jsonify({
                    'success': False,
                    'code': 'instagram_mismatch',
                    'message': f'Bu müşterinin kayıtlı Instagram adı farklı: @{old_instagram}',
                    'existing_instagram': old_instagram,
                }), 409
            overwrite = bool(update_name) or not (old_name or old_surname)
            new_instagram = old_instagram
            if instagram and (update_instagram or not old_instagram):
                new_instagram = instagram
            cursor.execute("""
                UPDATE customers
                   SET name = CASE WHEN %s THEN %s ELSE name END,
                       surname = CASE WHEN %s THEN %s ELSE surname END,
                       instagram = %s,
                       phone = CASE WHEN %s THEN %s ELSE phone END
                WHERE id = %s
                RETURNING id, phone, name, surname, instagram
            """, (
                overwrite, name, overwrite, surname, new_instagram,
                attach_phone, phone, target_id,
            ))
        else:
            cursor.execute("""
                INSERT INTO customers (phone, name, surname, instagram)
                VALUES (%s, %s, %s, %s)
                RETURNING id, phone, name, surname, instagram
            """, (phone or _new_placeholder_phone(cursor), name, surname, instagram))
        cust = cursor.fetchone()
        customer_id = cust[0]

        cursor.execute("""
            INSERT INTO appointments (
                customer_id, staff_id, tattoo_request_id,
                appointment_date, appointment_time, status,
                duration_minutes, price, source
            )
            VALUES (%s, %s, NULL, %s, %s, %s, %s, %s, 'admin')
            RETURNING id
        """, (
            customer_id, staff_id, formatted_date, time_str,
            status, duration_minutes, price
        ))
        appointment_id = cursor.fetchone()[0]
        try:
            explicit_request_id = int(tattoo_request_id_raw) if tattoo_request_id_raw else None
        except (TypeError, ValueError):
            explicit_request_id = None
        linked_request_id = link_open_tattoo_request(
            cursor, appointment_id, customer_id, staff_id, explicit_request_id
        )

        # Müşteri talep oluştururken sadakat kodu girdiyse, sanatçının girdiği
        # liste fiyatından indirim otomatik düşülür ve kod tek kullanımlık kapanır
        # Ücret 0 ise kod harcanmaz.
        discount_info = None
        if linked_request_id:
            loyalty_discount = get_request_loyalty_discount(cursor, linked_request_id)
            if (
                loyalty_discount
                and loyalty_discount.get('used_at') is None
                and price > 0
            ):
                original_price = price
                price, _, discount_percent = apply_percent_discount(
                    original_price, loyalty_discount['discount_percent']
                )
                if loyalty_discount.get('redemption_id'):
                    mark_redemption_used(
                        cursor, loyalty_discount['redemption_id'], linked_request_id
                    )
                cursor.execute(
                    'UPDATE appointments SET price = %s WHERE id = %s',
                    (price, appointment_id),
                )
                discount_info = {
                    'code': loyalty_discount['code'],
                    'percent': discount_percent,
                    'original_price': original_price,
                    'final_price': price,
                }
        enqueue_appointment_sync(cursor, appointment_id)
        conn.commit()
        kick_gcal_queue()

        staff_name, staff_phone = staff_row[1], staff_row[2]
        customer_phone_display = cust[1]
        customer_has_phone = not is_placeholder_phone(customer_phone_display)

        # Kayıttaki gerçek ad (ad korunduysa formdaki değil, kayıttaki).
        saved_full_name = f"{cust[2] or ''} {cust[3] or ''}".strip()

        if send_whatsapp:
            def _send_manual_appt_notifications():
                # Randevu zaten kaydedildi; WhatsApp yavaş/kapalıysa panel beklemesin.
                try:
                    if customer_has_phone:
                        customer_msg = build_appointment_created_customer_message(
                            date_str,
                            time_str,
                            duration_minutes,
                            price,
                            staff_name=staff_name,
                            customer_name=saved_full_name or None,
                            discount_info=discount_info,
                        )
                        send_wapio_message(customer_phone_display, customer_msg)
                    if staff_phone:
                        staff_msg = build_appointment_created_staff_message(
                            customer_phone_display,
                            date_str,
                            time_str,
                            duration_minutes,
                            price,
                            customer_name=saved_full_name,
                            manual=True,
                            customer_instagram=cust[4],
                        )
                        send_wapio_message(staff_phone, staff_msg)
                except Exception as wa_err:
                    logger.warning(
                        f"Manuel randevu WhatsApp bildirimi gönderilemedi apt={appointment_id}: {wa_err}"
                    )

            Thread(
                target=_send_manual_appt_notifications,
                name='manual-appt-notify',
                daemon=True,
            ).start()

        # "Randevu Ver" ile belirli bir talep için açıldı ama o talep bağlanamadıysa
        # (ör. telefon değiştirildi, başka müşteriye yazıldı) kullanıcı uyarılır.
        request_link_warning = None
        if explicit_request_id and linked_request_id != explicit_request_id:
            request_link_warning = (
                'Randevu oluşturuldu ancak açılan talebe bağlanamadı: talep başka bir '
                'müşteriye ait ya da artık açık değil. Telefon numarasını kontrol edin.'
            )

        cursor.close()
        logger.info(
            f"Manuel randevu oluşturuldu: apt={appointment_id}, customer={customer_id}, "
            f"staff={staff_id}, tattoo_request={linked_request_id}"
        )

        return jsonify({
            'success': True,
            'message': 'Randevu oluşturuldu ve müşteri kaydedildi',
            'appointment': {
                'id': appointment_id,
                'date': date_str,
                'time': time_str,
                'status': status,
                'duration_minutes': duration_minutes,
                'price': price,
                'source': 'admin',
                'tattoo_request_id': linked_request_id,
            },
            'loyalty_discount': discount_info,
            'request_link_warning': request_link_warning,
            'customer': {
                'id': cust[0],
                'phone': cust[1] if customer_has_phone else '',
                'instagram': cust[4],
                'name': cust[2],
                'surname': cust[3],
            },
        })
    except psycopg2.IntegrityError as e:
        if conn:
            conn.rollback()
        logger.warning(f"admin_create_manual_appointment IntegrityError: {e}")
        constraint = (getattr(getattr(e, 'diag', None), 'constraint_name', None) or '').lower()
        if 'appointments_no_overlap' in constraint or 'appointments_staff_date_time' in constraint:
            message = 'Bu saat takvimde dolu. Lütfen başka saat seçin.'
        elif 'phone' in constraint:
            message = 'Bu telefon numarası başka bir müşteri kaydında kullanılıyor.'
        elif 'instagram' in constraint:
            message = 'Bu Instagram kullanıcı adı başka bir müşteri kaydında kullanılıyor.'
        else:
            message = 'Kayıt veritabanı kuralına takıldı. Bilgileri kontrol edip tekrar deneyin.'
        return jsonify({'success': False, 'message': message}), 409
    except Exception as e:
        if conn:
            conn.rollback()
        logger.error(f"admin_create_manual_appointment hatası: {e}", exc_info=True)
        err_msg = str(e).lower()
        if 'value too long' in err_msg or 'varchar' in err_msg:
            return jsonify({'success': False, 'message': 'Telefon veya alan uzunluğu geçersiz'}), 400
        return jsonify({'success': False, 'message': 'Randevu oluşturulamadı'}), 500
    finally:
        release_db_connection(conn)


@app.route('/api/admin/appointments/<int:appointment_id>', methods=['PUT'])
@limiter.exempt
@token_required
def admin_edit_appointment(appointment_id):
    """Var olan randevuyu duzenle: saat/tarih, sanatci, musteri adi/telefonu,
    sure, ucret. Degisiklik Google Calendar'a enqueue_appointment_sync ile
    otomatik yansir (mevcut kuyruk mekanizmasi, ayrica bir sey gerekmez).
    """
    data = request.get_json() or {}
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()

        cursor.execute("""
            SELECT a.staff_id, a.appointment_date, a.appointment_time, a.duration_minutes,
                   a.status, a.customer_id, c.phone
              FROM appointments a
              JOIN customers c ON c.id = a.customer_id
             WHERE a.id = %s
        """, (appointment_id,))
        row = cursor.fetchone()
        if not row:
            cursor.close()
            return jsonify({'success': False, 'message': 'Randevu bulunamadı'}), 404

        (current_staff_id, current_date, current_time, current_duration,
         current_status, current_customer_id, current_phone) = row

        if not is_studio_admin() and current_staff_id != int(request.staff_id):
            cursor.close()
            return jsonify({'success': False, 'message': 'Bu randevu için yetkiniz yok'}), 403

        if current_status in ('completed', 'cancelled'):
            cursor.close()
            return jsonify({
                'success': False,
                'message': 'Tamamlanmış veya iptal edilmiş randevu düzenlenemez',
            }), 400

        # Sadece gonderilen alanlar degisir; gonderilmeyenler mevcut degerinde kalir.
        staff_id = current_staff_id
        if 'staff_id' in data and data.get('staff_id') is not None:
            if not is_studio_admin():
                cursor.close()
                return jsonify({'success': False, 'message': 'Sanatçıyı yalnızca yönetici değiştirebilir'}), 403
            staff_id = int(data['staff_id'])

        formatted_date = current_date.strftime('%Y-%m-%d')
        if data.get('date'):
            formatted_date = parse_tr_date(data['date'])
            if not formatted_date:
                cursor.close()
                return jsonify({'success': False, 'message': TR_DATE_ERROR}), 400

        time_str = str(current_time)[:5]
        if data.get('time'):
            time_str = data['time'].strip()[:5]

        duration_minutes = int(current_duration or 60)
        if data.get('duration_minutes'):
            duration_minutes = int(data['duration_minutes'])
            # Google'dan gelen 45/90 dk gibi randevular süresi değişmeden kaydedilebilir.
            if duration_minutes != int(current_duration or 0) and (
                duration_minutes < 60 or duration_minutes % 60 != 0
            ):
                cursor.close()
                return jsonify({'success': False, 'message': 'Süre 60 dakikanın katı olmalı (örn. 60, 120, 180)'}), 400

        price = None
        if 'price' in data and data.get('price') is not None:
            price = float(data['price'])
            if price < 0:
                price = 0

        cursor.execute("SELECT id, name FROM artists WHERE id = %s", (staff_id,))
        staff_row = cursor.fetchone()
        if not staff_row:
            cursor.close()
            return jsonify({'success': False, 'message': 'Personel bulunamadı'}), 404

        slot_changed = (
            staff_id != current_staff_id
            or formatted_date != current_date.strftime('%Y-%m-%d')
            or time_str != str(current_time)[:5]
            or duration_minutes != int(current_duration or 60)
        )

        same_start = (
            staff_id == current_staff_id
            and formatted_date == current_date.strftime('%Y-%m-%d')
            and time_str == str(current_time)[:5]
        )

        if slot_changed and same_start:
            # Yalnızca süre değişti. Başlangıç dakikası saat listesinde olmayabilir
            # (ör. Google'dan gelen 12:20), bu yüzden dakika bazlı çakışma kontrolü.
            lock_staff_day(cursor, staff_id, formatted_date)
            if not _gcal_inbound_time_free(
                cursor, staff_id, formatted_date, time_str, duration_minutes,
                exclude_appointment_id=appointment_id,
            ):
                conn.rollback()
                return jsonify({
                    'success': False,
                    'message': 'Bu süre başka bir randevu veya izinle çakışıyor. Süreyi değiştirin.',
                }), 409
        elif slot_changed:
            available_starts, is_day_closed = compute_available_start_slots(
                cursor, staff_id, formatted_date, duration_minutes,
                exclude_appointment_id=appointment_id,
            )
            if is_day_closed:
                cursor.close()
                return jsonify({'success': False, 'message': 'Seçilen gün kapalı (izin / kapalı gün)'}), 400
            if time_str not in available_starts:
                cursor.close()
                return jsonify({
                    'success': False,
                    'message': 'Seçilen saat takvimde uygun değil veya dolu. Lütfen başka saat seçin.',
                }), 409

            lock_staff_day(cursor, staff_id, formatted_date)
            if appointment_slot_conflicts(
                cursor, staff_id, formatted_date, time_str, duration_minutes,
                exclude_appointment_id=appointment_id,
            ):
                conn.rollback()
                return jsonify({
                    'success': False,
                    'message': 'Bu saat aralığında başka randevu var. Süreyi veya saati değiştirin.',
                }), 409

        # Musteri adi/soyadi/telefonu — telefon degistiyse baska bir musteriye
        # (var olan ya da yeni olusturulan) baglanir; degismediyse ayni
        # musteri kaydi guncellenir (bu musterinin TUM randevularina yansir,
        # bilerek boyle — bkz. konusma).
        customer_id = current_customer_id
        name = data.get('name')
        surname = data.get('surname')
        phone_raw = (data.get('phone') or '').strip() if data.get('phone') is not None else None
        instagram_provided = 'instagram' in data
        instagram = None
        if instagram_provided:
            try:
                instagram = normalize_instagram(data.get('instagram'))
            except ValueError as e:
                cursor.close()
                return jsonify({'success': False, 'message': str(e)}), 400
        current_is_placeholder = is_placeholder_phone(current_phone)
        if current_is_placeholder and not phone_raw and instagram_provided and not instagram:
            cursor.close()
            return jsonify({'success': False, 'message': 'Telefon veya Instagram kullanıcı adı gerekli'}), 400

        if phone_raw:
            phone = parse_mobile_number(phone_raw)
            if not phone:
                cursor.close()
                return jsonify({'success': False, 'message': MOBILE_ERROR}), 400
            if phone != current_phone:
                existing = find_customer_by_phone(cursor, phone)
                if existing:
                    customer_id = existing[0]
                    if current_is_placeholder:
                        # Telefonsuz kaydin Instagram adi, numarasi olan kayda tasinir.
                        cursor.execute(
                            "UPDATE customers SET instagram = COALESCE(instagram, (SELECT instagram FROM customers WHERE id = %s)) WHERE id = %s",
                            (current_customer_id, customer_id),
                        )
                    if name or surname:
                        cursor.execute(
                            "UPDATE customers SET name = COALESCE(%s, name), surname = COALESCE(%s, surname) WHERE id = %s",
                            (format_person_name(name) if name else None, format_person_name(surname) if surname else None, customer_id),
                        )
                elif current_is_placeholder:
                    # Numara sonradan ogrenildi: ayni musteri kaydi (gecmis randevular,
                    # Instagram adi) korunur, yer tutucu numara gercek numarayla degisir.
                    cursor.execute(
                        "UPDATE customers SET phone = %s WHERE id = %s",
                        (phone, current_customer_id),
                    )
                    if name or surname:
                        cursor.execute(
                            "UPDATE customers SET name = COALESCE(%s, name), surname = COALESCE(%s, surname) WHERE id = %s",
                            (format_person_name(name) if name else None, format_person_name(surname) if surname else None, customer_id),
                        )
                else:
                    cursor.execute(
                        "INSERT INTO customers (phone, name, surname) VALUES (%s, %s, %s) RETURNING id",
                        (phone, format_person_name(name) or '', format_person_name(surname) or ''),
                    )
                    customer_id = cursor.fetchone()[0]
            elif name or surname:
                cursor.execute(
                    "UPDATE customers SET name = COALESCE(%s, name), surname = COALESCE(%s, surname) WHERE id = %s",
                    (format_person_name(name) if name else None, format_person_name(surname) if surname else None, customer_id),
                )
        elif name or surname:
            cursor.execute(
                "UPDATE customers SET name = COALESCE(%s, name), surname = COALESCE(%s, surname) WHERE id = %s",
                (format_person_name(name) if name else None, format_person_name(surname) if surname else None, customer_id),
            )

        if instagram_provided:
            cursor.execute(
                "UPDATE customers SET instagram = %s WHERE id = %s",
                (instagram, customer_id),
            )

        update_fields = [
            "staff_id = %s", "customer_id = %s", "appointment_date = %s",
            "appointment_time = %s", "duration_minutes = %s",
        ]
        params = [staff_id, customer_id, formatted_date, time_str, duration_minutes]
        if price is not None:
            update_fields.append("price = %s")
            params.append(price)
        params.append(appointment_id)

        cursor.execute(
            f"UPDATE appointments SET {', '.join(update_fields)} WHERE id = %s",
            params,
        )
        enqueue_appointment_sync(cursor, appointment_id)
        conn.commit()
        kick_gcal_queue()
        cursor.close()

        logger.info(f"Randevu düzenlendi: apt={appointment_id} by staff_id={request.staff_id}")
        return jsonify({'success': True, 'message': 'Randevu güncellendi'})
    except psycopg2.IntegrityError as e:
        if conn:
            conn.rollback()
        logger.warning(f"admin_edit_appointment IntegrityError: {e}")
        return jsonify({'success': False, 'message': 'Bu saat takvimde dolu. Lütfen başka saat seçin.'}), 409
    except Exception as e:
        if conn:
            conn.rollback()
        logger.error(f"admin_edit_appointment hatası: {e}", exc_info=True)
        return jsonify({'success': False, 'message': 'Randevu güncellenemedi'}), 500
    finally:
        release_db_connection(conn)


def _try_record_completed_appointment_income(cursor, appointment_id, apt_price, apt_date, apt_staff, desc_txt):
    """Tamamlanan randevu gelir kaydı — tablo/şema uyumsuzluğunda durum güncellemesini bozmaz."""
    if apt_price <= 0:
        return
    try:
        cursor.execute(
            "SELECT 1 FROM income_adjustments WHERE description LIKE %s LIMIT 1",
            (f'Randevu #{appointment_id}%',),
        )
        if cursor.fetchone():
            logger.info(f"Gelir kaydı zaten var: randevu #{appointment_id}")
            return
    except Exception:
        pass  # tablo yoksa insert denemelerine devam

    attempts = [
        (
            """
            INSERT INTO income_adjustments (amount, type, description, adjustment_date, created_by)
            VALUES (%s, 'income', %s, %s, %s)
            """,
            (apt_price, desc_txt, apt_date, apt_staff),
        ),
        (
            """
            INSERT INTO income_adjustments (amount, description, adjustment_date, created_by)
            VALUES (%s, %s, %s, %s)
            """,
            (apt_price, desc_txt, apt_date, apt_staff),
        ),
        (
            """
            INSERT INTO income_adjustments (amount, description, adjustment_date)
            VALUES (%s, %s, %s)
            """,
            (apt_price, desc_txt, apt_date),
        ),
    ]
    last_err = None
    for sql, params in attempts:
        try:
            cursor.execute(sql, params)
            logger.info(f"Gelir kaydı eklendi: randevu #{appointment_id}, tutar={apt_price}")
            return
        except Exception as err:
            last_err = err
            err_s = str(err).lower()
            if 'income_adjustments' in err_s and 'does not exist' in err_s:
                logger.warning(
                    f"income_adjustments tablosu yok — gelir atlandı (randevu #{appointment_id}). "
                    "Migration: backend/migrations/ensure_income_adjustments_table.sql"
                )
                return
    logger.warning(
        f"Gelir kaydı eklenemedi (randevu #{appointment_id} yine de tamamlandı): {last_err}"
    )


def _appointment_has_started(apt_date, apt_time):
    """Randevu başlangıcı (İstanbul) geldiyse True."""
    try:
        from zoneinfo import ZoneInfo
        tz = ZoneInfo('Europe/Istanbul')
    except Exception:
        tz = None
    if isinstance(apt_date, datetime):
        apt_date = apt_date.date()
    t = apt_time
    if t is None:
        t = dt_time(0, 0)
    elif isinstance(t, datetime):
        t = t.time()
    elif not isinstance(t, dt_time):
        parts = str(t).split(':')
        t = dt_time(int(parts[0]), int(parts[1]) if len(parts) > 1 else 0)
    start = datetime.combine(apt_date, t.replace(tzinfo=None) if getattr(t, 'tzinfo', None) else t)
    if tz:
        start = start.replace(tzinfo=tz)
        now = datetime.now(tz)
    else:
        now = datetime.now()
    return now >= start


@app.route('/api/admin/appointments/<int:appointment_id>/status', methods=['PUT'])
@token_required
def update_appointment_status(appointment_id):
    """Update appointment status and send WhatsApp notification"""
    data = request.get_json(silent=True) or {}
    new_status = data.get('status')
    
    valid_statuses = ['pending', 'confirmed', 'completed', 'cancelled']
    if new_status not in valid_statuses:
        return jsonify({'success': False, 'message': 'Geçersiz durum'}), 400
    
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        # Get appointment details for notification (mevcut status'u da al)
        cursor.execute("""
            SELECT 
                a.appointment_date, a.appointment_time,
                a.status,
                a.duration_minutes,
                c.phone, COALESCE(c.name, ''), COALESCE(c.surname, ''),
                s.name as staff_name,
                tr.size, tr.body_area,
                a.google_event_id,
                a.customer_id,
                COALESCE(a.price, 0),
                COALESCE(a.source, 'admin'),
                a.staff_id
            FROM appointments a
            JOIN customers c ON a.customer_id = c.id
            JOIN artists s ON a.staff_id = s.id
            LEFT JOIN tattoo_requests tr ON a.tattoo_request_id = tr.id
            WHERE a.id = %s
        """, (appointment_id,))
        
        appointment = cursor.fetchone()
        if not appointment:
            cursor.close()
            return jsonify({'success': False, 'message': 'Randevu bulunamadı'}), 404
        
        # Mevcut durumu al
        old_status = appointment[2]  # appointment[2] = a.status
        google_event_id = appointment[10]
        apt_price = float(appointment[12] or 0)
        apt_source = (appointment[13] or 'admin').lower()
        apt_staff = appointment[14]

        if not is_studio_admin() and int(apt_staff or 0) != int(request.staff_id):
            cursor.close()
            return jsonify({'success': False, 'message': 'Bu randevu için yetkiniz yok'}), 403

        if old_status != new_status and new_status == 'completed':
            if not _appointment_has_started(appointment[0], appointment[1]):
                cursor.close()
                return jsonify({
                    'success': False,
                    'message': 'Randevu saati gelmeden tamamlandı olarak işaretlenemez',
                }), 400
            if apt_source == 'google':
                raw_price = data.get('price', None)
                if raw_price is not None and raw_price != '':
                    try:
                        incoming_price = float(raw_price)
                    except (TypeError, ValueError):
                        cursor.close()
                        return jsonify({
                            'success': False,
                            'message': 'Geçerli bir ücret girin',
                        }), 400
                    if incoming_price <= 0:
                        cursor.close()
                        return jsonify({
                            'success': False,
                            'message': 'Ücret 0 olamaz',
                        }), 400
                    cursor.execute(
                        'UPDATE appointments SET price = %s WHERE id = %s',
                        (incoming_price, appointment_id),
                    )
                    apt_price = incoming_price
                if apt_price <= 0:
                    cursor.close()
                    return jsonify({
                        'success': False,
                        'message': 'Google randevusu ücret girilmeden tamamlandı işaretlenemez',
                    }), 400

        # Update status (sadece durum değişiyorsa güncelle)
        if old_status != new_status:
            if new_status == 'cancelled':
                # İptal edilen randevular silinmez, status='cancelled' ile korunur.
                # Takvim silme işi satır gitmeden kuyruğa yazılmalı: aksi halde
                # Google hata verirse event_id'yi bir daha bulamayız.
                enqueue_event_delete(cursor, google_event_id)
                cursor.execute(
                    """
                    UPDATE appointments
                       SET status = 'cancelled', cancelled_at = COALESCE(cancelled_at, NOW())
                     WHERE id = %s
                    """,
                    (appointment_id,),
                )
                conn.commit()
                logger.info(f"Randevu {appointment_id} iptal edildi: {old_status} -> {new_status}")
                kick_gcal_queue()
            else:
                if new_status == 'completed':
                    cursor.execute("""
                        UPDATE appointments
                        SET status = %s, completed_at = CURRENT_TIMESTAMP,
                            completed_by_staff_id = %s,
                            staff_share_percent = (
                                SELECT commission_percent FROM artists WHERE id = appointments.staff_id
                            )
                        WHERE id = %s
                    """, (new_status, request.staff_id, appointment_id))
                else:
                    cursor.execute("""
                        UPDATE appointments SET status = %s WHERE id = %s
                    """, (new_status, appointment_id))

                # Tamamlandı → fiyat varsa gelir kaydı ekle
                if new_status == 'completed':
                    apt_date = appointment[0]
                    size_str = appointment[8] or ''
                    area_str = appointment[9] or ''
                    desc_txt = f"Randevu #{appointment_id}" + (f" · {area_str}" if area_str else '') + (f" · {size_str}" if size_str else '')
                    _try_record_completed_appointment_income(
                        cursor, appointment_id, apt_price, apt_date, apt_staff, desc_txt
                    )
                    try:
                        award_loyalty_on_completion(
                            cursor, appointment[11], appointment_id
                        )
                    except Exception as loyalty_err:
                        logger.warning(
                            f"Sadakat puanı atlandı (apt #{appointment_id}): {loyalty_err}"
                        )

                enqueue_appointment_sync(cursor, appointment_id)
                conn.commit()
                logger.info(f"Randevu {appointment_id} durumu güncellendi: {old_status} -> {new_status}")
                kick_gcal_queue()
        else:
            conn.commit()
            logger.info(f"Randevu {appointment_id} durumu zaten {new_status}, güncelleme yapılmadı")
        
        cursor.close()
        
        # Prepare WhatsApp notification
        duration_minutes = int(appointment[3] or 30)
        customer_phone = appointment[4]  # c.phone
        date_str = appointment[0].strftime('%d.%m.%Y')  # appointment_date
        time_str = str(appointment[1])[:5]  # appointment_time
        customer_name = (f"{appointment[5]} {appointment[6]}").strip() or _phone_display_for_message(customer_phone)
        staff_name = appointment[7]  # staff_name
        tattoo_size = appointment[8]
        tattoo_area = appointment[9]
        
        business_name = SITE_CONFIG['business_name']
        
        if new_status == 'confirmed':
            message = build_appointment_confirmed_message(
                customer_name, staff_name, date_str, time_str, duration_minutes,
                tattoo_area, tattoo_size,
            )
        
        elif new_status == 'cancelled':
            message = build_appointment_cancelled_message(customer_name, date_str, time_str)
        
        elif new_status == 'completed':
            message = f"""✨ *Teşekkür Ederiz!*

Sayın {customer_name},

Bugünkü randevunuz tamamlandı.
Bizi tercih ettiğiniz için teşekkür ederiz!

⭐ Memnun kaldıysanız, bizi arkadaşlarınıza tavsiye edin!

Tekrar görüşmek üzere,
{business_name}"""
        else:
            message = None
        
        # Send WhatsApp message if applicable (sadece durum değiştiyse)
        # Eğer aynı duruma tekrar güncelleniyorsa mesaj gönderme
        # Google kaynaklı randevularda inbound kararı: WhatsApp yok
        if message and old_status != new_status and apt_source != 'google':
            # Durum zaten kaydedildi; WhatsApp gönderimi cevabı geciktirmesin
            # (mobilde uzun bekleme bağlantı kopmasına ve "network" hatasına yol açıyordu).
            def _send_status_notification():
                try:
                    send_wapio_message(customer_phone, message)
                    logger.info(f"Durum değişikliği mesajı gönderildi: {customer_phone} - {old_status} -> {new_status}")
                except Exception as wapio_err:
                    logger.warning(f"WhatsApp mesajı gönderilemedi (durum kaydedildi): {wapio_err}")

            Thread(target=_send_status_notification, name='status-change-notify', daemon=True).start()
        elif old_status == new_status:
            logger.info(
                "Durum degismedi, mesaj gonderilmedi | phone=%s status=%s",
                customer_phone,
                new_status,
            )
        
        return jsonify({
            'success': True, 
            'message': f'Randevu durumu güncellendi: {new_status}'
        })
    except Exception as e:
        if conn:
            conn.rollback()
        log_error(logger, E_UNK_001, "Randevu durumu guncellenemedi", exc=e)
        return jsonify({'success': False, 'message': 'Durum güncellenirken hata oluştu'}), 500
    finally:
        release_db_connection(conn)


@app.route('/api/admin/dashboard', methods=['GET'])
@limiter.exempt
@token_required
def get_admin_dashboard():
    """Get dashboard summary for admin panel"""
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        today = datetime.now().strftime('%Y-%m-%d')

        # Personel kendi istatistiklerini görür; super admin ve teknik destek stüdyo genelini görür.
        studio_wide = is_studio_admin()
        staff_filter = "" if studio_wide else "AND staff_id = %s"
        params = [today] if studio_wide else [today, request.staff_id]
        
        # Today's active appointments (pending + confirmed; tamamlananlar ayrı kartta)
        cursor.execute(f"""
            SELECT COUNT(*) FROM appointments 
            WHERE appointment_date = %s
              AND status IN ('pending', 'confirmed')
              {staff_filter}
        """, params)
        today_total = cursor.fetchone()[0]
        
        # Pending appointments count
        params_pending = [today] if studio_wide else [today, request.staff_id]
        cursor.execute(f"""
            SELECT COUNT(*) FROM appointments 
            WHERE appointment_date = %s AND status = 'pending' {staff_filter}
        """, params_pending)
        today_pending = cursor.fetchone()[0]
        
        # Confirmed appointments count for today
        params_confirmed = [today] if studio_wide else [today, request.staff_id]
        cursor.execute(f"""
            SELECT COUNT(*) FROM appointments 
            WHERE appointment_date = %s AND status = 'confirmed' {staff_filter}
        """, params_confirmed)
        today_confirmed = cursor.fetchone()[0]
        
        # Completed appointments count for today
        params_completed = [today] if studio_wide else [today, request.staff_id]
        cursor.execute(f"""
            SELECT COUNT(*) FROM appointments 
            WHERE appointment_date = %s AND status = 'completed' {staff_filter}
        """, params_completed)
        today_completed = cursor.fetchone()[0]
        
        # All pending appointments (tüm zamanlar) - pending ve confirmed ama tamamlanmamış olanlar
        staff_filter_simple = "" if studio_wide else "AND staff_id = %s"
        params_all_pending = [] if studio_wide else [request.staff_id]
        cursor.execute(f"""
            SELECT COUNT(*) FROM appointments 
            WHERE status NOT IN ('completed', 'cancelled', 'no_show') {staff_filter_simple}
        """, params_all_pending)
        all_pending = cursor.fetchone()[0]
        
        cursor.close()
        
        return jsonify({
            'success': True,
            'dashboard': {
                'today': {
                    'total': today_total,
                    'pending': today_pending,
                    'confirmed': today_confirmed,
                    'completed': today_completed
                },
                'all_pending': all_pending,
                'date': datetime.now().strftime('%d.%m.%Y')
            }
        })
    except Exception as e:
        logger.error(f"get_admin_dashboard hatası: {e}")
        return jsonify({'success': False, 'message': 'Dashboard verileri alınamadı'}), 500
    finally:
        release_db_connection(conn)


# =============================================
# PERSONEL YÖNETİMİ
# =============================================

@app.route('/api/admin/staff', methods=['GET'])
@token_required
def get_staff_list():
    """Personel listesi - sadece super_admin"""
    if not is_studio_admin():
        return jsonify({'success': False, 'message': 'Bu sayfaya erişim yetkiniz yok'}), 403

    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()

        cursor.execute("""
            SELECT id, name, phone, role, profile_photo, COALESCE(display_order, 0) as display_order,
                   instagram_url, COALESCE(calendar_aliases, '{}'::text[]), COALESCE(is_active, TRUE),
                   calendar_color_id, commission_percent
            FROM artists
            ORDER BY display_order ASC, name
        """)

        rows = cursor.fetchall()
        cursor.close()

        show_commission = can_access_income()
        staff_list = []
        for row in rows:
            item = {
                'id': row[0],
                'name': row[1],
                'phone': row[2],
                'role': row[3],
                'profile_photo': row[4],
                'display_order': row[5],
                'instagram_url': row[6] or '',
                'calendar_aliases': list(row[7] or []),
                'is_active': bool(row[8]),
                'calendar_color_id': row[9],
            }
            # Kazanç yüzdesi gelir bilgisidir: yalnızca süper admin görür.
            if show_commission:
                item['commission_percent'] = int(row[10] or staff_settings.DEFAULT_COMMISSION_PERCENT)
            staff_list.append(item)
        
        return jsonify({
            'success': True,
            'staff': staff_list,
            # Liste ve formda renk adı + örnek renk göstermek için (personele atanamayan Grafit dahil).
            'colors': [
                {k: c[k] for k in ('id', 'name_tr', 'name_en', 'hex')}
                for c in staff_settings.CALENDAR_COLORS
            ],
        })
    except Exception as e:
        logger.error(f"get_staff_list hatası: {e}")
        return jsonify({'success': False, 'message': 'Personel listesi alınamadı'}), 500
    finally:
        release_db_connection(conn)

@app.route('/api/admin/calendar-colors', methods=['GET'])
@token_required
def get_calendar_colors():
    """Personel formundaki renk seçici: seçilebilir Google Takvim renkleri (ad + örnek renk)
    ve her rengi şu an kullanan aktif personel."""
    if not is_studio_admin():
        return jsonify({'success': False, 'message': 'Bu sayfaya erişim yetkiniz yok'}), 403

    exclude_staff_id = request.args.get('exclude_staff_id', type=int)
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        used = staff_settings.colors_in_use(cursor, exclude_staff_id)
        cursor.close()
        colors = [
            {
                'id': c['id'],
                'name_tr': c['name_tr'],
                'name_en': c['name_en'],
                'hex': c['hex'],
                'in_use_by': used.get(c['id'], []),
            }
            for c in staff_settings.SELECTABLE_COLORS
        ]
        return jsonify({'success': True, 'colors': colors})
    except Exception as e:
        logger.error(f"get_calendar_colors hatası: {e}")
        return jsonify({'success': False, 'message': 'Renkler alınamadı'}), 500
    finally:
        release_db_connection(conn)


@app.route('/api/admin/staff/<int:staff_id>/display-order', methods=['PATCH'])
@token_required
def update_staff_display_order(staff_id):
    """Personelin sıralama değerini güncelle - SADECE SUPER_ADMIN"""
    if not is_studio_admin():
        return jsonify({'success': False, 'message': 'Yetkiniz yok'}), 403
    
    data = request.get_json()
    display_order = data.get('display_order', 0)
    
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        cursor.execute("UPDATE artists SET display_order = %s WHERE id = %s", (display_order, staff_id))
        conn.commit()
        cursor.close()
        
        logger.info(f"Personel sıralaması güncellendi: id={staff_id}, order={display_order}")
        return jsonify({'success': True, 'message': 'Sıralama güncellendi'})
    except Exception as e:
        if conn:
            conn.rollback()
        logger.error(f"update_staff_display_order hatası: {e}")
        return jsonify({'success': False, 'message': 'Sıralama güncellenemedi'}), 500
    finally:
        release_db_connection(conn)


@app.route('/api/admin/staff', methods=['POST'])
@token_required
def add_staff():
    """Yeni personel ekle - SADECE SUPER_ADMIN"""
    if not is_studio_admin():
        return jsonify({'success': False, 'message': 'Yetkiniz yok'}), 403
    
    data = request.get_json()
    name = data.get('name')
    phone = data.get('phone')
    password = data.get('password')
    role = data.get('role', 'staff')
    role_err = _role_assignment_error(desired_role=role)
    if role_err:
        return role_err
    profile_photo = data.get('profile_photo')  # Base64 encoded image
    instagram_raw = data.get('instagram_url', '')
    
    if not name or not phone or not password:
        return jsonify({'success': False, 'message': 'Ad, telefon ve şifre gerekli'}), 400

    phone = parse_tr_mobile(phone)
    if not phone:
        return jsonify({'success': False, 'message': TR_MOBILE_ERROR}), 400
    
    # Şifre en az 6 karakter
    if len(password) < 6:
        return jsonify({'success': False, 'message': 'Şifre en az 6 karakter olmalı'}), 400
    
    # Profil fotoğrafı boyut kontrolü (max 2MB base64 encoded)
    if profile_photo and len(profile_photo) > 2 * 1024 * 1024:
        return jsonify({'success': False, 'message': 'Profil fotoğrafı çok büyük (max 2MB)'}), 400

    instagram_url = None
    if instagram_raw is not None and str(instagram_raw).strip():
        instagram_url = normalize_instagram_url(instagram_raw)
        if not instagram_url:
            return jsonify({'success': False, 'message': 'Geçerli bir Instagram kullanıcı adı veya linki girin'}), 400

    # Takvim rengi (panelden seçilir; boşsa kullanılmayan ilk renk atanır) ve kazanç yüzdesi.
    try:
        color_id = staff_settings.normalize_color_id(data.get('calendar_color_id'))
    except ValueError as err:
        return jsonify({'success': False, 'message': str(err)}), 400
    commission_percent = staff_settings.DEFAULT_COMMISSION_PERCENT
    raw_commission = data.get('commission_percent')
    if raw_commission not in (None, '') and role == 'staff':
        # Kazanç yüzdesini yalnızca süper admin belirler; diğerleri için varsayılan uygulanır.
        if not can_access_income():
            return jsonify({'success': False, 'message': 'Kazanç yüzdesini yalnızca süper admin belirleyebilir'}), 403
        try:
            commission_percent = staff_settings.normalize_commission_percent(raw_commission)
        except ValueError as err:
            return jsonify({'success': False, 'message': str(err)}), 400
    
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        # Telefon numarası zaten var mı kontrol et
        cursor.execute("SELECT id FROM artists WHERE phone = %s", (phone,))
        if cursor.fetchone():
            cursor.close()
            return jsonify({'success': False, 'message': 'Bu telefon numarası zaten kayıtlı'}), 400

        if role != 'tech_support':
            if color_id is None:
                color_id = staff_settings.first_free_color_id(cursor)
            else:
                used = staff_settings.colors_in_use(cursor).get(color_id)
                if used and not data.get('allow_duplicate_color'):
                    cursor.close()
                    return jsonify({
                        'success': False,
                        'code': 'color_in_use',
                        'message': f"Bu renk {', '.join(used)} tarafından kullanılıyor.",
                        'used_by': used,
                    }), 409
        else:
            color_id = None
        
        # Şifreyi hashle
        hashed_password = hash_password_bcrypt(password)
        aliases = parse_calendar_aliases(data.get('calendar_aliases'))
        
        cursor.execute("""
            INSERT INTO artists (name, phone, password, role, profile_photo, instagram_url, calendar_aliases,
                                 calendar_color_id, commission_percent)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING id
        """, (name, phone, hashed_password, role, profile_photo, instagram_url, aliases,
              color_id, commission_percent))
        
        new_id = cursor.fetchone()[0]
        conn.commit()
        cursor.close()
        reset_gcal_artists_cache()
        
        logger.info(f"Yeni personel eklendi: {name} (id={new_id})")
        
        return jsonify({
            'success': True,
            'message': 'Personel eklendi',
            'staff_id': new_id
        })
    except Exception as e:
        if conn:
            conn.rollback()
        logger.error(f"add_staff hatası: {e}")
        return jsonify({'success': False, 'message': 'Personel eklenemedi'}), 500
    finally:
        release_db_connection(conn)


@app.route('/api/admin/staff/<int:staff_id>', methods=['PUT'])
@token_required
def update_staff(staff_id):
    """Personel güncelle - SADECE SUPER_ADMIN"""
    if not is_studio_admin():
        return jsonify({'success': False, 'message': 'Yetkiniz yok'}), 403
    
    data = request.get_json()
    name = data.get('name')
    phone = data.get('phone')
    password = data.get('password')
    role = data.get('role')
    profile_photo = data.get('profile_photo')  # Base64 encoded image veya null (silmek için)
    
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()

        cursor.execute(
            """
            SELECT role, name, COALESCE(calendar_aliases, '{}'::text[]),
                   calendar_color_id, commission_percent
              FROM artists WHERE id = %s
            """,
            (staff_id,),
        )
        existing = cursor.fetchone()
        if not existing:
            cursor.close()
            return jsonify({'success': False, 'message': 'Personel bulunamadı'}), 404
        role_err = _role_assignment_error(desired_role=role, existing_role=existing[0])
        if role_err:
            cursor.close()
            return role_err
        current_name = existing[1] or ''
        current_aliases = list(existing[2] or [])
        current_color_id = existing[3]
        current_commission = int(existing[4] or staff_settings.DEFAULT_COMMISSION_PERCENT)
        effective_role = role or existing[0]
        color_changed = False
        
        # Dinamik güncelleme
        updates = []
        params = []

        # Takvim rengi: boş değer mevcut rengi korur. Başka personelde kullanılıyorsa
        # onay (allow_duplicate_color) istenir.
        raw_color = data.get('calendar_color_id')
        if raw_color not in (None, '') and effective_role != 'tech_support':
            try:
                new_color_id = staff_settings.normalize_color_id(raw_color)
            except ValueError as err:
                cursor.close()
                return jsonify({'success': False, 'message': str(err)}), 400
            if new_color_id and new_color_id != current_color_id:
                used = staff_settings.colors_in_use(cursor, exclude_staff_id=staff_id).get(new_color_id)
                if used and not data.get('allow_duplicate_color'):
                    cursor.close()
                    return jsonify({
                        'success': False,
                        'code': 'color_in_use',
                        'message': f"Bu renk {', '.join(used)} tarafından kullanılıyor.",
                        'used_by': used,
                    }), 409
                updates.append("calendar_color_id = %s")
                params.append(new_color_id)
                color_changed = True

        # Kazanç yüzdesi (yalnızca personel rolü için geçerli; süper admin'e uygulanmaz).
        raw_commission = data.get('commission_percent')
        if raw_commission not in (None, '') and effective_role == 'staff':
            try:
                new_commission = staff_settings.normalize_commission_percent(raw_commission)
            except ValueError as err:
                cursor.close()
                return jsonify({'success': False, 'message': str(err)}), 400
            if new_commission != current_commission:
                if not can_access_income():
                    cursor.close()
                    return jsonify({'success': False, 'message': 'Kazanç yüzdesini yalnızca süper admin değiştirebilir'}), 403
                updates.append("commission_percent = %s")
                params.append(new_commission)
        
        if name:
            updates.append("name = %s")
            params.append(name)
        if phone:
            parsed_phone = parse_tr_mobile(phone)
            if not parsed_phone:
                cursor.close()
                return jsonify({'success': False, 'message': TR_MOBILE_ERROR}), 400
            phone = parsed_phone
            cursor.execute("SELECT id FROM artists WHERE phone = %s AND id != %s", (phone, staff_id))
            if cursor.fetchone():
                cursor.close()
                return jsonify({'success': False, 'message': 'Bu telefon numarası başka personelde kayıtlı'}), 400
            updates.append("phone = %s")
            params.append(phone)
        if password:
            if len(password) < 6:
                cursor.close()
                return jsonify({'success': False, 'message': 'Şifre en az 6 karakter olmalı'}), 400
            updates.append("password = %s")
            params.append(hash_password_bcrypt(password))
            # Admin baska bir personelin sifresini sifirlarsa o kisinin eski
            # token'lari (calinmis/sizmis olabilir) aninda gecersiz olsun.
            updates.append("token_version = token_version + 1")
        if role:
            updates.append("role = %s")
            params.append(role)
        if 'profile_photo' in data:  # Key var mı kontrol et (null olabilir)
            # Profil fotoğrafı boyut kontrolü
            if profile_photo and len(profile_photo) > 2 * 1024 * 1024:
                cursor.close()
                return jsonify({'success': False, 'message': 'Profil fotoğrafı çok büyük (max 2MB)'}), 400
            updates.append("profile_photo = %s")
            params.append(profile_photo)
        if 'instagram_url' in data:
            raw_ig = data.get('instagram_url')
            if raw_ig is None or not str(raw_ig).strip():
                updates.append("instagram_url = %s")
                params.append(None)
            else:
                normalized_ig = normalize_instagram_url(raw_ig)
                if not normalized_ig:
                    cursor.close()
                    return jsonify({'success': False, 'message': 'Geçerli bir Instagram kullanıcı adı veya linki girin'}), 400
                updates.append("instagram_url = %s")
                params.append(normalized_ig)
        aliases_update = None
        if 'calendar_aliases' in data:
            aliases_update = parse_calendar_aliases(data.get('calendar_aliases'))
        if name and current_name.strip() and name.strip() != current_name.strip():
            aliases_update = merge_calendar_aliases(
                aliases_update if aliases_update is not None else current_aliases,
                [current_name],
            )
        if aliases_update is not None:
            updates.append("calendar_aliases = %s")
            params.append(aliases_update)
        
        if not updates:
            return jsonify({'success': False, 'message': 'Güncellenecek alan yok'}), 400
        
        params.append(staff_id)
        query = f"UPDATE artists SET {', '.join(updates)} WHERE id = %s"
        
        cursor.execute(query, params)
        conn.commit()
        cursor.close()
        reset_gcal_artists_cache()
        if color_changed:
            # Takvimdeki mevcut etkinlikler (son 30 gün + gelecek) yeni renge boyanır.
            recolor_staff_events_async(staff_id)
        
        logger.info(f"Personel güncellendi: id={staff_id}")
        
        return jsonify({'success': True, 'message': 'Personel güncellendi'})
    except Exception as e:
        if conn:
            conn.rollback()
        logger.error(f"update_staff hatası: {e}")
        return jsonify({'success': False, 'message': 'Personel güncellenemedi'}), 500
    finally:
        release_db_connection(conn)


@app.route('/api/admin/staff/<int:staff_id>', methods=['DELETE'])
@token_required
def delete_staff(staff_id):
    """Personel sil - SADECE SUPER_ADMIN"""
    if not is_studio_admin():
        return jsonify({'success': False, 'message': 'Yetkiniz yok'}), 403
    
    # Kendini silemez
    if request.staff_id == staff_id:
        return jsonify({'success': False, 'message': 'Kendinizi silemezsiniz'}), 400
    
    # Zorla silme parametresi
    force = request.args.get('force', 'false').lower() == 'true'
    
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()

        cursor.execute("SELECT role FROM artists WHERE id = %s", (staff_id,))
        existing = cursor.fetchone()
        if not existing:
            cursor.close()
            return jsonify({'success': False, 'message': 'Personel bulunamadı'}), 404
        role_err = _role_assignment_error(existing_role=existing[0])
        if role_err:
            cursor.close()
            return role_err
        
        # Personelin aktif randevusu var mı kontrol et
        cursor.execute("""
            SELECT COUNT(*) FROM appointments 
            WHERE staff_id = %s AND status IN ('pending', 'confirmed')
        """, (staff_id,))
        active_appointments = cursor.fetchone()[0]
        
        if active_appointments > 0 and not force:
            cursor.close()
            return jsonify({
                'success': False,
                'message': f'Bu personelin {active_appointments} aktif randevusu var. Yine de silmek için onay verin.',
                'has_active_appointments': True,
                'active_count': active_appointments
            }), 400

        # Gecmis (tamamlanmis dahil) randevusu / dovme talebi / eklemis
        # oldugu gelir ayarlamasi var mi? Varsa hard-delete gelir
        # raporlarini/randevu gecmisini geriye donuk bozar — bunun yerine
        # personeli deaktive ediyoruz (is_active=FALSE), tum kayitlar
        # OLDUGU GIBI kalir.
        # income_adjustments.created_by -> artists.id FK'i CASCADE DEGIL
        # (NO ACTION): bu kontrol olmadan, hic randevusu olmayan ama daha
        # once gelir ayarlamasi eklemis bir personeli silmeye calismak
        # asagidaki DELETE FROM artists'i FK ihlaliyle patlatirdi.
        cursor.execute(
            """
            SELECT
                EXISTS(SELECT 1 FROM appointments WHERE staff_id = %s)
                OR EXISTS(SELECT 1 FROM tattoo_requests WHERE staff_id = %s)
                OR EXISTS(SELECT 1 FROM income_adjustments WHERE created_by = %s)
            """,
            (staff_id, staff_id, staff_id),
        )
        any_appointments = bool(cursor.fetchone()[0])

        # Aktif (pending/confirmed) randevular varsa force ile devam
        # edilirken bunlari SILMEK yerine iptal ediyoruz — kayit kalir,
        # takvimden de kaldirilir.
        cursor.execute(
            """
            UPDATE appointments SET status = 'cancelled'
            WHERE staff_id = %s AND status IN ('pending', 'confirmed')
            RETURNING google_event_id
            """,
            (staff_id,),
        )
        enqueue_event_deletes(cursor, [row[0] for row in cursor.fetchall() if row[0]])

        cursor.execute(
            "SELECT google_event_id FROM time_off WHERE staff_id = %s",
            (staff_id,),
        )
        enqueue_event_deletes(cursor, [row[0] for row in cursor.fetchall() if row[0]])
        cursor.execute("DELETE FROM time_off WHERE staff_id = %s", (staff_id,))

        if any_appointments:
            cursor.execute(
                "UPDATE artists SET is_active = FALSE, token_version = token_version + 1 WHERE id = %s",
                (staff_id,),
            )
            conn.commit()
            cursor.close()
            reset_gcal_artists_cache()
            kick_gcal_queue()
            logger.info(f"Personel deaktive edildi (gecmis randevusu var): id={staff_id}, force={force}")
            return jsonify({
                'success': True,
                'message': 'Personelin geçmiş randevu/gelir kayıtları olduğu için hesap deaktive edildi (silinmedi). Artık yeni randevu alamaz.',
                'deactivated': True,
            })

        # Hic randevusu olmamis personel: kaybedilecek veri yok, güvenle sil.
        cursor.execute("DELETE FROM artists WHERE id = %s", (staff_id,))
        conn.commit()
        cursor.close()
        reset_gcal_artists_cache()
        kick_gcal_queue()

        logger.info(f"Personel silindi: id={staff_id}, force={force}")

        return jsonify({'success': True, 'message': 'Personel silindi'})
    except Exception as e:
        if conn:
            conn.rollback()
        logger.error(f"delete_staff hatası: {e}")
        return jsonify({'success': False, 'message': 'Personel silinemedi'}), 500
    finally:
        release_db_connection(conn)

# =============================================
# ÇALIŞMA SAATLERİ VE İZİN / OFF DAY YÖNETİMİ
# =============================================


def _normalize_time_off_hours(start_time, end_time):
    start_time = (start_time or '').strip() or None
    end_time = (end_time or '').strip() or None
    if start_time and not end_time:
        return None, 'Bitiş saati gerekli'
    if end_time and not start_time:
        return None, 'Başlangıç saati gerekli'
    return (start_time, end_time), None


def _serialize_time_off_row(row, include_staff=False, staff_id=None, staff_name=None):
    payload = {
        'id': row[0],
        'date': row[1].strftime('%d.%m.%Y'),
        'date_raw': row[1].strftime('%Y-%m-%d'),
        'start_time': str(row[2])[:5] if row[2] else None,
        'end_time': str(row[3])[:5] if row[3] else None,
        'is_full_day': row[2] is None,
        'reason': row[4] or '',
        'kind': 'off_day',
        'source': 'off_day',
    }
    if len(row) > 5 and row[5]:
        payload['created_at'] = row[5].strftime('%d.%m.%Y %H:%M')
    if include_staff or staff_id is not None:
        payload['staff'] = {
            'id': staff_id if staff_id is not None else (row[6] if len(row) > 6 else None),
            'name': staff_name if staff_name is not None else (row[7] if len(row) > 7 else None),
        }
    return payload


def _time_off_overlap_count(cursor, staff_id, off_date, start_time, end_time):
    cursor.execute(
        """
        SELECT appointment_time, duration_minutes
          FROM appointments
         WHERE staff_id = %s AND appointment_date = %s AND status != 'cancelled'
        """,
        (staff_id, off_date),
    )
    rows = cursor.fetchall() or []
    if start_time is None:
        return len(rows)
    start_m = _time_str_to_minutes(str(start_time)[:5])
    end_str = str(end_time)[:5] if end_time else '00:00'
    end_m = 24 * 60 if end_str in ('00:00', '24:00') else _time_str_to_minutes(end_str)
    if end_m <= start_m:
        end_m = 24 * 60
    count = 0
    for appt_time, dur in rows:
        apt_s = _time_str_to_minutes(str(appt_time)[:5])
        apt_e = apt_s + int(dur or SLOT_STEP_MINUTES)
        if apt_s < end_m and start_m < apt_e:
            count += 1
    return count


def _insert_time_off(cursor, staff_id, off_date, start_time, end_time, reason):
    cursor.execute(
        """
        INSERT INTO time_off (staff_id, off_date, start_time, end_time, reason)
        VALUES (%s, %s, %s, %s, %s)
        RETURNING id
        """,
        (staff_id, off_date, start_time, end_time, reason or ''),
    )
    new_id = cursor.fetchone()[0]
    enqueue_time_off_sync(cursor, new_id)
    overlap = _time_off_overlap_count(cursor, staff_id, off_date, start_time, end_time)
    return new_id, overlap

@app.route('/api/admin/time-off', methods=['GET'])
@token_required
def get_time_off():
    """Off Day kayıtlarını listele"""
    staff_id = request.args.get('staff_id', request.staff_id)
    start_date = request.args.get('start_date')  # Format: YYYY-MM-DD
    end_date = request.args.get('end_date')      # Format: YYYY-MM-DD
    
    # Yetki kontrolü
    if not is_studio_admin() and int(staff_id) != request.staff_id:
        return jsonify({'success': False, 'message': 'Yetkiniz yok'}), 403
    
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        query = """
            SELECT id, off_date, start_time, end_time, reason, created_at
            FROM time_off
            WHERE staff_id = %s
        """
        params = [staff_id]
        
        if start_date:
            query += " AND off_date >= %s"
            params.append(start_date)
        if end_date:
            query += " AND off_date <= %s"
            params.append(end_date)
        
        query += " ORDER BY off_date DESC, start_time"
        
        cursor.execute(query, params)
        rows = cursor.fetchall()
        cursor.close()
        
        time_offs = []
        for row in rows:
            time_offs.append(_serialize_time_off_row(row))
        
        return jsonify({'success': True, 'time_offs': time_offs})
    except Exception as e:
        logger.error(f"get_time_off hatası: {e}")
        return jsonify({'success': False, 'message': 'Off Day listesi alınamadı'}), 500
    finally:
        release_db_connection(conn)


@app.route('/api/admin/time-off', methods=['POST'])
@token_required
def add_time_off():
    """Yeni izin ekle"""
    data = request.get_json()
    staff_id = data.get('staff_id', request.staff_id)
    off_date = data.get('date')  # Format: YYYY-MM-DD
    start_time = data.get('start_time')  # Format: HH:MM veya None (tüm gün)
    end_time = data.get('end_time')
    reason = data.get('reason', '')
    
    # Yetki kontrolü
    if not is_studio_admin() and int(staff_id) != request.staff_id:
        return jsonify({'success': False, 'message': 'Yetkiniz yok'}), 403
    
    if not off_date:
        return jsonify({'success': False, 'message': 'Tarih gerekli'}), 400
    
    conn = None
    try:
        hours, hour_err = _normalize_time_off_hours(start_time, end_time)
        if hour_err:
            return jsonify({'success': False, 'message': hour_err}), 400
        start_time, end_time = hours

        conn = get_db_connection()
        cursor = conn.cursor()
        
        new_id, overlap = _insert_time_off(
            cursor, staff_id, off_date, start_time, end_time, reason
        )
        
        conn.commit()
        cursor.close()
        kick_gcal_queue()
        
        logger.info(f"Off Day eklendi: staff_id={staff_id}, date={off_date}")
        message = 'Off Day eklendi'
        if overlap:
            message = (
                f'Off Day eklendi. Bu aralıkta {overlap} mevcut randevu var; '
                'randevular iptal edilmedi.'
            )
        return jsonify({'success': True, 'message': message, 'id': new_id, 'overlap_count': overlap})
    except Exception as e:
        if conn:
            conn.rollback()
        logger.error(f"add_time_off hatası: {e}")
        return jsonify({'success': False, 'message': 'Off Day eklenemedi'}), 500
    finally:
        release_db_connection(conn)


@app.route('/api/admin/time-off/<int:time_off_id>', methods=['DELETE'])
@token_required
def delete_time_off(time_off_id):
    """Off Day iptal et"""
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        # İznin sahibini kontrol et
        cursor.execute(
            "SELECT staff_id, google_event_id FROM time_off WHERE id = %s",
            (time_off_id,),
        )
        row = cursor.fetchone()
        
        if not row:
            cursor.close()
            return jsonify({'success': False, 'message': 'Off Day bulunamadı'}), 404
        
        # Yetki kontrolü
        if not is_studio_admin() and row[0] != request.staff_id:
            cursor.close()
            return jsonify({'success': False, 'message': 'Yetkiniz yok'}), 403
        
        enqueue_event_delete(cursor, row[1])
        cursor.execute("DELETE FROM time_off WHERE id = %s", (time_off_id,))
        conn.commit()
        cursor.close()
        kick_gcal_queue()
        
        logger.info(f"Off Day silindi: id={time_off_id}")
        
        return jsonify({'success': True, 'message': 'Off Day silindi'})
    except Exception as e:
        if conn:
            conn.rollback()
        logger.error(f"delete_time_off hatası: {e}")
        return jsonify({'success': False, 'message': 'Off Day silinemedi'}), 500
    finally:
        release_db_connection(conn)


def _staff_share_amount(full_price, percent=staff_settings.DEFAULT_COMMISSION_PERCENT):
    """Personelin net kazancı — yapılan işin %percent'i (Decimal, kuruş hassasiyetinde)."""
    return staff_settings.staff_share_amount(full_price, percent)


@app.route('/api/admin/staff/<int:staff_id>/stats', methods=['GET'])
@token_required
def get_staff_stats(staff_id):
    """Personel istatistikleri - aylık gelir, müşteri sayısı, tamamlanan randevu gelirleri (super_admin)"""

    if not can_access_income():
        return jsonify({'success': False, 'message': 'Bu bilgilere erişim yetkiniz yok'}), 403
    
    month = request.args.get('month')
    year = request.args.get('year')
    
    if not month:
        month = datetime.now().month
    if not year:
        year = datetime.now().year
    
    month = int(month)
    year = int(year)
    
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        # 1. Personel bilgilerini al
        cursor.execute(
            "SELECT name, role, profile_photo, commission_percent FROM artists WHERE id = %s",
            (staff_id,),
        )
        staff_info = cursor.fetchone()
        
        if not staff_info:
            cursor.close()
            return jsonify({'success': False, 'message': 'Personel bulunamadı'}), 404

        # Stüdyo sahibi (super_admin) için personel payı uygulanmaz.
        apply_commission = (staff_info[1] or '') != 'super_admin'
        staff_percent = int(staff_info[3] or staff_settings.DEFAULT_COMMISSION_PERCENT)
        
        # 2. Aylık istatistikler (dövme randevuları: appointments.price)
        cursor.execute("""
            SELECT
                COUNT(DISTINCT a.customer_id) as customer_count,
                COUNT(*) as appointment_count,
                COALESCE(SUM(a.price), 0) as total_income,
                COALESCE(SUM(a.duration_minutes), 0) as total_minutes
            FROM appointments a
            WHERE a.staff_id = %s
              AND a.status = 'completed'
              AND EXTRACT(MONTH FROM a.appointment_date) = %s
              AND EXTRACT(YEAR FROM a.appointment_date) = %s
        """, (staff_id, month, year))

        stats = cursor.fetchone()
        customer_count = int(stats[0] or 0)
        appointment_count = int(stats[1] or 0)
        total_income = Decimal(stats[2] or 0)
        total_minutes = int(stats[3] or 0)

        # 3. Tamamlanan randevu gelir kalemleri
        cursor.execute("""
            SELECT
                a.id,
                a.appointment_date,
                a.appointment_time,
                a.price,
                COALESCE(c.name, ''),
                COALESCE(c.surname, ''),
                a.staff_share_percent
            FROM appointments a
            JOIN customers c ON a.customer_id = c.id
            WHERE a.staff_id = %s
              AND a.status = 'completed'
              AND EXTRACT(MONTH FROM a.appointment_date) = %s
              AND EXTRACT(YEAR FROM a.appointment_date) = %s
            ORDER BY a.appointment_date DESC, a.appointment_time DESC
        """, (staff_id, month, year))

        completed_revenue_items = []
        staff_share_total = Decimal('0.00') if apply_commission else None
        for row in cursor.fetchall():
            cust = f"{row[4]} {row[5]}".strip() or 'Müşteri'
            full_amount = Decimal(row[3] or 0)
            item = {
                'appointment_id': row[0],
                'date': row[1].strftime('%d.%m.%Y'),
                'time': str(row[2])[:5],
                'amount': float(full_amount),
                'customer_name': cust,
            }
            if apply_commission:
                # Randevunun tamamlandığı andaki yüzde; yoksa personelin şimdiki yüzdesi.
                item_percent = int(row[6]) if row[6] else staff_percent
                item_share = _staff_share_amount(full_amount, item_percent)
                item['share_percent'] = item_percent
                item['staff_share'] = float(item_share)
                staff_share_total += item_share
            completed_revenue_items.append(item)
        
        cursor.close()
        
        logger.info(f"Personel istatistikleri alındı: staff_id={staff_id}, {month}/{year}")
        
        return jsonify({
            'success': True,
            'staff': {
                'id': staff_id,
                'name': staff_info[0],
                'role': staff_info[1],
                'profile_photo': staff_info[2]
            },
            'month': month,
            'year': year,
            'stats': {
                'customer_count': customer_count,
                'appointment_count': appointment_count,
                'total_income': float(total_income),
                'staff_share_total': float(staff_share_total) if staff_share_total is not None else None,
                'commission_percent': staff_percent if apply_commission else 0,
                'total_duration_minutes': total_minutes,
                'completed_revenue_items': completed_revenue_items,
            }
        })
    except Exception as e:
        logger.error(f"get_staff_stats hatası: {e}")
        return jsonify({'success': False, 'message': 'İstatistikler alınamadı'}), 500
    finally:
        release_db_connection(conn)



@app.route('/api/admin/reports/income', methods=['GET'])
@token_required
def get_income_reports():
    """Aylık gelir raporu endpoint'i"""
    
    month = request.args.get('month')
    year = request.args.get('year')

    if not month:
        month = datetime.now().month 

    if not year: 
        year = datetime.now().year

    month = int(month)
    year = int(year)

    if not can_view_income_report():
        return jsonify({'success': False, 'message': 'Bu rapora erişim yetkiniz yok'}), 403
    # Teknik destek raporu görür ama tutarlar sunucudan hiç gönderilmez (None).
    masked = not can_access_income()

    query_params = [month, year]

    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()

        # Tattoo demo build: no services/pricing model in DB.
        # We keep the income report active via:
        # - completed appointment count
        # - total booked minutes (duration_minutes)
        # - manual income adjustments (super_admin)

        query = """
            SELECT
                COUNT(*) as appointment_count,
                COALESCE(SUM(a.duration_minutes), 0) as total_minutes,
                COALESCE(SUM(a.price), 0) as appointment_income
            FROM appointments a
            WHERE a.status = 'completed'
              AND EXTRACT(MONTH FROM a.appointment_date) = %s
              AND EXTRACT(YEAR FROM a.appointment_date) = %s
        """
        cursor.execute(query, query_params)
        appointment_count, total_minutes, appointment_income = cursor.fetchone()
        appointment_count = int(appointment_count or 0)
        total_minutes = int(total_minutes or 0)
        # appointments.price NUMERIC(10,2) oldugundan psycopg2 bunu zaten
        # Decimal olarak dondurur — erken float()'a cevirip ardindan
        # toplamlar uzerinde float aritmetigi yapmak (kucuk de olsa) yuvarlama
        # sapmasi biriktirebilir. Decimal, yanit olusturulurken en sonda
        # tek seferde float'a cevrilir.
        appointment_income = Decimal(appointment_income or 0)

        service_breakdown = []

        # Günlük trend: tamamlanan randevu sayısı + günlük gelir (₺)
        query = """
            SELECT
                a.appointment_date,
                COUNT(*) as cnt,
                COALESCE(SUM(a.price), 0) as daily_revenue
            FROM appointments a
            WHERE a.status = 'completed'
              AND EXTRACT(MONTH FROM a.appointment_date) = %s
              AND EXTRACT(YEAR FROM a.appointment_date) = %s
            GROUP BY a.appointment_date
            ORDER BY a.appointment_date
        """
        cursor.execute(query, query_params)
        rows = cursor.fetchall()
        daily_trend = [
            {
                'date': r[0].strftime('%d.%m.%Y'),
                'count': int(r[1] or 0),
                'income': float(Decimal(r[2] or 0)),
                'minutes': 0,
            }
            for r in rows
        ]

        # Tamamlanan randevu gelir kalemleri (liste)
        query = """
            SELECT
                a.id,
                a.appointment_date,
                a.appointment_time,
                a.price,
                COALESCE(c.name, ''),
                COALESCE(c.surname, ''),
                s.name as staff_name
            FROM appointments a
            JOIN customers c ON a.customer_id = c.id
            JOIN artists s ON a.staff_id = s.id
            WHERE a.status = 'completed'
              AND EXTRACT(MONTH FROM a.appointment_date) = %s
              AND EXTRACT(YEAR FROM a.appointment_date) = %s
            ORDER BY a.appointment_date DESC, a.appointment_time DESC
        """
        cursor.execute(query, query_params)
        completed_revenue_items = []
        for row in cursor.fetchall():
            cust = f"{row[4]} {row[5]}".strip() or 'Müşteri'
            completed_revenue_items.append({
                'appointment_id': row[0],
                'date': row[1].strftime('%d.%m.%Y'),
                'time': str(row[2])[:5],
                'amount': float(row[3] or 0),
                'customer_name': cust,
                'staff_name': row[6] or '',
            })

        # Personel bazlı döküm: brüt gelir, toplam içindeki payı, personel kazancı, stüdyo payı.
        # Yüzde, randevunun tamamlandığı andaki staff_share_percent; yoksa personelin şimdiki yüzdesi.
        # Super admin (stüdyo sahibi) için personel payı uygulanmaz (personel kartıyla aynı kural).
        cursor.execute("""
            SELECT
                s.id, s.name, s.role, s.commission_percent,
                a.price, a.staff_share_percent, a.duration_minutes
            FROM appointments a
            JOIN artists s ON a.staff_id = s.id
            WHERE a.status = 'completed'
              AND EXTRACT(MONTH FROM a.appointment_date) = %s
              AND EXTRACT(YEAR FROM a.appointment_date) = %s
        """, query_params)
        staff_map = {}
        for sid, sname, srole, scomm, price, share_pct, minutes in cursor.fetchall():
            apply_commission = (srole or '') != 'super_admin'
            entry = staff_map.setdefault(sid, {
                'staff_id': sid,
                'name': sname,
                'role': srole,
                'commission_percent': int(scomm or staff_settings.DEFAULT_COMMISSION_PERCENT) if apply_commission else None,
                'appointment_count': 0,
                'total_minutes': 0,
                'income': Decimal('0'),
                'staff_share': Decimal('0') if apply_commission else None,
                'applied_percents': set(),
            })
            full_amount = Decimal(price or 0)
            entry['appointment_count'] += 1
            entry['total_minutes'] += int(minutes or 0)
            entry['income'] += full_amount
            if apply_commission:
                pct = int(share_pct) if share_pct else entry['commission_percent']
                entry['staff_share'] += _staff_share_amount(full_amount, pct)
                entry['applied_percents'].add(pct)

        staff_breakdown = []
        staff_payout_total = Decimal('0')
        for entry in sorted(staff_map.values(), key=lambda e: e['income'], reverse=True):
            share = entry['staff_share']
            staff_payout_total += share or 0
            entry['studio_share'] = entry['income'] - (share or 0)
            entry['income_ratio'] = (
                round(float(entry['income'] / appointment_income * 100), 1) if appointment_income else 0.0
            )
            # Tabloda gösterilen yüzde: o ay randevulara gerçekten uygulanan oran(lar)
            entry['applied_percents'] = sorted(entry['applied_percents'])
            staff_breakdown.append(entry)

        # Manuel ayarlamalar (Randevu # ile otomatik eklenenler hariç — çift sayım olmasın)
        manual_adjustments = []
        manual_adjustments_total = Decimal('0')

        if is_studio_admin():
            try:
                cursor.execute("""
                    SELECT 
                        ia.id,
                        ia.amount,
                        ia.type,
                        ia.description,
                        ia.adjustment_date,
                        s.name as created_by_name
                    FROM income_adjustments ia
                    LEFT JOIN artists s ON ia.created_by = s.id
                    WHERE EXTRACT(MONTH FROM ia.adjustment_date) = %s
                      AND EXTRACT(YEAR FROM ia.adjustment_date) = %s
                      AND (ia.description IS NULL OR ia.description NOT LIKE 'Randevu #%%')
                    ORDER BY ia.adjustment_date DESC
                """, (month, year))
            except Exception:
                cursor.execute("""
                    SELECT 
                        ia.id,
                        ia.amount,
                        NULL as adj_type,
                        ia.description,
                        ia.adjustment_date,
                        s.name as created_by_name
                    FROM income_adjustments ia
                    LEFT JOIN artists s ON ia.created_by = s.id
                    WHERE EXTRACT(MONTH FROM ia.adjustment_date) = %s
                      AND EXTRACT(YEAR FROM ia.adjustment_date) = %s
                      AND (ia.description IS NULL OR ia.description NOT LIKE 'Randevu #%%')
                    ORDER BY ia.adjustment_date DESC
                """, (month, year))

            for row in cursor.fetchall():
                sign = 1 if (row[2] or 'income') == 'income' else -1
                adjustment_amount = Decimal(row[1])
                manual_adjustments.append({
                    'id': row[0],
                    'amount': float(adjustment_amount),
                    'type': row[2] or 'income',
                    'description': row[3],
                    'date': row[4].strftime('%d.%m.%Y'),
                    'created_by_name': row[5] or 'Bilinmiyor',
                })
                manual_adjustments_total += adjustment_amount * sign

        cursor.close()

        total_income = appointment_income + manual_adjustments_total

        logger.info(f"Gelir raporu alındı: {month}/{year}" + (" (sansürlü)" if masked else ""))

        if masked:
            for r in daily_trend:
                r['income'] = None
            for item in completed_revenue_items:
                item['amount'] = None
            for adj in manual_adjustments:
                adj['amount'] = None

        def _money(v):
            return None if masked or v is None else float(v)

        # Teknik destek: personel adı ve randevu sayısı görünür; tutar, oran ve yüzdeler gizli.
        for entry in staff_breakdown:
            for key in ('income', 'staff_share', 'studio_share'):
                entry[key] = _money(entry[key])
            if masked:
                entry['income_ratio'] = None
                entry['commission_percent'] = None
                entry['applied_percents'] = []

        return jsonify({
            'success': True,
            'masked': masked,
            'month': month,
            'year': year,
            'total_income': _money(total_income),
            'appointment_income': _money(appointment_income),
            'total_duration_minutes': total_minutes,
            'manual_adjustments_total': _money(manual_adjustments_total),
            'appointment_count': appointment_count,
            'total_minutes': total_minutes,
            'service_breakdown': service_breakdown,
            'daily_trend': daily_trend,
            'manual_adjustments': manual_adjustments,
            'completed_revenue_items': completed_revenue_items,
            'staff_breakdown': staff_breakdown,
            'staff_payout_total': _money(staff_payout_total),
            'studio_net_income': _money(appointment_income - staff_payout_total),
        })

    except Exception as e:
        logger.error(f"get_income_reports hatası: {e}")
        return jsonify({'success': False, 'message': 'Rapor alınamadı'}), 500
    finally:
        release_db_connection(conn)


# =============================================
# MANUEL GELİR AYARLAMALARI - INCOME ADJUSTMENTS
# =============================================

@app.route('/api/admin/income-adjustments', methods=['POST'])
@token_required
def add_income_adjustment():
    """Manuel gelir ayarlaması ekle - SADECE SUPER_ADMIN"""
    
    # Sadece super_admin ekleyebilir
    if not can_access_income():
        return jsonify({'success': False, 'message': 'Bu işlem için yetkiniz yok'}), 403
    
    data = request.get_json()
    amount          = data.get('amount')
    description     = data.get('description')
    adjustment_date = data.get('date') or data.get('adjustment_date')
    adj_type        = (data.get('type') or 'income').strip().lower()

    # Validasyon
    if not all([amount, description]):
        return jsonify({'success': False, 'message': 'Tutar ve açıklama zorunlu'}), 400

    # get_income_reports/get_income_adjustments 'income' disindaki HER
    # degeri gider (negatif) sayiyor — burada whitelist yapilmazsa bir yazim
    # hatasi (orn. "Income", "gelir") sessizce gelir raporunu eksik
    # gosterirdi.
    if adj_type not in ('income', 'expense'):
        return jsonify({'success': False, 'message': "Tip 'income' veya 'expense' olmalı"}), 400
    
    try:
        # str() ara adimi: Decimal(float) ikili kayan nokta hatasini miras
        # alir (orn. Decimal(150.1) -> 150.09999999999999431...); Decimal(str(...))
        # kullanicinin yazdigi ondalik degeri aynen korur.
        amount = Decimal(str(amount))
    except Exception:
        return jsonify({'success': False, 'message': 'Geçersiz miktar'}), 400

    if not description.strip():
        return jsonify({'success': False, 'message': 'Açıklama boş olamaz'}), 400

    if not adjustment_date:
        from datetime import date as _date
        adjustment_date = str(_date.today())
    
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        cursor.execute("""
            INSERT INTO income_adjustments (amount, type, description, adjustment_date, created_by)
            VALUES (%s, %s, %s, %s, %s)
            RETURNING id, amount, description, adjustment_date, created_at
        """, (amount, adj_type, description, adjustment_date, request.staff_id))
        
        result = cursor.fetchone()
        conn.commit()
        cursor.close()
        
        adjustment = {
            'id': result[0],
            'amount': float(result[1]),
            'description': result[2],
            'adjustment_date': result[3].strftime('%Y-%m-%d'),
            'created_at': result[4].isoformat()
        }
        
        logger.info(f"Gelir ayarlaması eklendi: {result[0]} by staff {request.staff_id}")
        
        return jsonify({
            'success': True,
            'message': 'Gelir ayarlaması başarıyla eklendi',
            'adjustment': adjustment
        })
        
    except Exception as e:
        if conn:
            conn.rollback()
        logger.error(f"add_income_adjustment hatası: {e}")
        return jsonify({'success': False, 'message': 'Ayarlama eklenemedi'}), 500
    finally:
        release_db_connection(conn)


@app.route('/api/admin/income-adjustments', methods=['GET'])
@token_required
def get_income_adjustments():
    """Belirli bir ay/yıldaki gelir ayarlamalarını listele - SADECE SUPER_ADMIN"""
    
    # Sadece super_admin görebilir
    if not can_access_income():
        return jsonify({'success': False, 'message': 'Bu rapora erişim yetkiniz yok'}), 403
    
    month = request.args.get('month')
    year = request.args.get('year')
    
    if not month:
        month = datetime.now().month
    if not year:
        year = datetime.now().year
    
    month = int(month)
    year = int(year)
    
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        cursor.execute("""
            SELECT 
                ia.id,
                ia.amount,
                ia.description,
                ia.adjustment_date,
                s.name as created_by_name,
                ia.created_at
            FROM income_adjustments ia
            LEFT JOIN artists s ON ia.created_by = s.id
            WHERE EXTRACT(MONTH FROM ia.adjustment_date) = %s
              AND EXTRACT(YEAR FROM ia.adjustment_date) = %s
            ORDER BY ia.adjustment_date DESC, ia.created_at DESC
        """, (month, year))
        
        rows = cursor.fetchall()
        adjustments = []
        total_adjustments = Decimal('0')

        for row in rows:
            row_amount = Decimal(row[1])
            adjustment = {
                'id': row[0],
                'amount': float(row_amount),
                'description': row[2],
                'adjustment_date': row[3].strftime('%d.%m.%Y'),
                'created_by_name': row[4] or 'Bilinmiyor',
                'created_at': row[5].isoformat()
            }
            adjustments.append(adjustment)
            total_adjustments += row_amount
        
        cursor.close()
        
        logger.info(f"Gelir ayarlamaları listelendi: {month}/{year}")
        
        return jsonify({
            'success': True,
            'adjustments': adjustments,
            'total_adjustments': float(total_adjustments),
            'month': month,
            'year': year
        })
        
    except Exception as e:
        logger.error(f"get_income_adjustments hatası: {e}")
        return jsonify({'success': False, 'message': 'Ayarlamalar alınamadı'}), 500
    finally:
        release_db_connection(conn)


@app.route('/api/admin/income-adjustments/<int:adjustment_id>', methods=['DELETE'])
@token_required
def delete_income_adjustment(adjustment_id):
    """Gelir ayarlamasını sil - SADECE SUPER_ADMIN"""
    
    # Sadece super_admin silebilir
    if not can_access_income():
        return jsonify({'success': False, 'message': 'Bu işlem için yetkiniz yok'}), 403
    
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        # Önce kayıt var mı kontrol et
        cursor.execute("SELECT id FROM income_adjustments WHERE id = %s", (adjustment_id,))
        if not cursor.fetchone():
            cursor.close()
            return jsonify({'success': False, 'message': 'Ayarlama bulunamadı'}), 404
        
        cursor.execute("DELETE FROM income_adjustments WHERE id = %s", (adjustment_id,))
        conn.commit()
        cursor.close()
        
        logger.info(f"Gelir ayarlaması silindi: {adjustment_id} by staff {request.staff_id}")
        
        return jsonify({
            'success': True,
            'message': 'Gelir ayarlaması başarıyla silindi'
        })
        
    except Exception as e:
        if conn:
            conn.rollback()
        logger.error(f"delete_income_adjustment hatası: {e}")
        return jsonify({'success': False, 'message': 'Ayarlama silinemedi'}), 500
    finally:
        release_db_connection(conn)



@app.route('/api/admin/notifications', methods=['GET'])
@limiter.exempt
@token_required
def get_admin_notifications():
    """Panel ici bildirimler. Studio admin (super_admin/tech_support) tum
    personelin bildirimlerini gorur, diger personel sadece kendininkileri.
    """
    limit = request.args.get('limit', type=int) or 30
    limit = max(1, min(limit, 100))
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        if is_studio_admin():
            cursor.execute(
                """
                SELECT n.id, n.staff_id, a.name, n.type, n.title, n.message,
                       n.appointment_id, n.created_at, n.read_at
                  FROM notifications n
                  JOIN artists a ON a.id = n.staff_id
                 ORDER BY n.created_at DESC
                 LIMIT %s
                """,
                (limit,),
            )
            unread_query = "SELECT COUNT(*) FROM notifications WHERE read_at IS NULL"
            unread_params = ()
        else:
            cursor.execute(
                """
                SELECT n.id, n.staff_id, a.name, n.type, n.title, n.message,
                       n.appointment_id, n.created_at, n.read_at
                  FROM notifications n
                  JOIN artists a ON a.id = n.staff_id
                 WHERE n.staff_id = %s
                 ORDER BY n.created_at DESC
                 LIMIT %s
                """,
                (request.staff_id, limit),
            )
            unread_query = "SELECT COUNT(*) FROM notifications WHERE read_at IS NULL AND staff_id = %s"
            unread_params = (request.staff_id,)

        rows = cursor.fetchall()
        cursor.execute(unread_query, unread_params)
        unread_count = cursor.fetchone()[0]
        cursor.close()

        notifications = [{
            'id': r[0],
            'staff_id': r[1],
            'staff_name': r[2],
            'type': r[3],
            'title': r[4],
            'message': r[5],
            'appointment_id': r[6],
            'created_at': r[7].isoformat() if r[7] else None,
            'read': r[8] is not None,
        } for r in rows]

        return jsonify({
            'success': True,
            'notifications': notifications,
            'unread_count': unread_count,
        })
    except Exception as e:
        logger.error(f"get_admin_notifications hatası: {e}")
        return jsonify({'success': False, 'message': 'Bildirimler alınamadı'}), 500
    finally:
        release_db_connection(conn)


@app.route('/api/admin/notifications/<int:notification_id>/read', methods=['POST'])
@limiter.exempt
@token_required
def mark_admin_notification_read(notification_id):
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        if is_studio_admin():
            cursor.execute(
                "UPDATE notifications SET read_at = NOW() WHERE id = %s AND read_at IS NULL RETURNING id",
                (notification_id,),
            )
        else:
            cursor.execute(
                """
                UPDATE notifications SET read_at = NOW()
                 WHERE id = %s AND staff_id = %s AND read_at IS NULL
                RETURNING id
                """,
                (notification_id, request.staff_id),
            )
        updated = cursor.fetchone() is not None
        conn.commit()
        cursor.close()
        return jsonify({'success': True, 'updated': updated})
    except Exception as e:
        if conn:
            conn.rollback()
        logger.error(f"mark_admin_notification_read hatası: {e}")
        return jsonify({'success': False, 'message': 'Bildirim güncellenemedi'}), 500
    finally:
        release_db_connection(conn)


@app.route('/api/admin/notifications/read-all', methods=['POST'])
@limiter.exempt
@token_required
def mark_all_admin_notifications_read():
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        if is_studio_admin():
            cursor.execute("UPDATE notifications SET read_at = NOW() WHERE read_at IS NULL")
        else:
            cursor.execute(
                "UPDATE notifications SET read_at = NOW() WHERE staff_id = %s AND read_at IS NULL",
                (request.staff_id,),
            )
        conn.commit()
        cursor.close()
        return jsonify({'success': True})
    except Exception as e:
        if conn:
            conn.rollback()
        logger.error(f"mark_all_admin_notifications_read hatası: {e}")
        return jsonify({'success': False, 'message': 'Bildirimler güncellenemedi'}), 500
    finally:
        release_db_connection(conn)


@app.route('/api/admin/push/vapid-public-key', methods=['GET'])
@limiter.exempt
@token_required
def get_push_vapid_public_key():
    """PWA push aboneligi baslatmak icin gereken genel anahtar."""
    key = push_notif.get_vapid_public_key()
    if not key:
        return jsonify({'success': False, 'message': 'Push bildirimleri sunucuda ayarlanmamış'}), 503
    return jsonify({'success': True, 'public_key': key})


@app.route('/api/admin/push/subscribe', methods=['POST'])
@limiter.exempt
@token_required
def subscribe_push():
    """Tarayicidan alinan Web Push aboneligini kaydeder/gunceller."""
    data = request.get_json() or {}
    endpoint = (data.get('endpoint') or '').strip()
    keys = data.get('keys') or {}
    p256dh = (keys.get('p256dh') or '').strip()
    auth = (keys.get('auth') or '').strip()
    if not endpoint or not p256dh or not auth:
        return jsonify({'success': False, 'message': 'Eksik abonelik bilgisi'}), 400

    user_agent = request.headers.get('User-Agent', '')[:255]
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        push_notif.save_subscription(cursor, request.staff_id, endpoint, p256dh, auth, user_agent)
        conn.commit()
        cursor.close()
        return jsonify({'success': True})
    except Exception as e:
        if conn:
            conn.rollback()
        logger.error(f"subscribe_push hatası: {e}")
        return jsonify({'success': False, 'message': 'Abonelik kaydedilemedi'}), 500
    finally:
        release_db_connection(conn)


@app.route('/api/admin/push/unsubscribe', methods=['POST'])
@limiter.exempt
@token_required
def unsubscribe_push():
    """Push aboneligini siler (ör. personel bildirimleri kapattiginda)."""
    data = request.get_json() or {}
    endpoint = (data.get('endpoint') or '').strip()
    if not endpoint:
        return jsonify({'success': False, 'message': 'endpoint gerekli'}), 400

    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        push_notif.remove_subscription(cursor, endpoint)
        conn.commit()
        cursor.close()
        return jsonify({'success': True})
    except Exception as e:
        if conn:
            conn.rollback()
        logger.error(f"unsubscribe_push hatası: {e}")
        return jsonify({'success': False, 'message': 'Abonelik silinemedi'}), 500
    finally:
        release_db_connection(conn)


@app.route('/api/admin/me', methods=['GET'])
@token_required
def get_admin_me():
    """Giriş yapmış personelin profil bilgileri."""
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT id, name, phone, role, profile_photo, instagram_url
            FROM artists WHERE id = %s
            """,
            (request.staff_id,),
        )
        row = cursor.fetchone()
        cursor.close()
        if not row:
            return jsonify({'success': False, 'message': 'Kullanıcı bulunamadı'}), 404
        return jsonify({
            'success': True,
            'staff': {
                'id': row[0],
                'name': row[1],
                'phone': row[2],
                'role': row[3],
                'profile_photo': row[4],
                'instagram_url': row[5] or '',
            },
        })
    except Exception as e:
        logger.error(f"get_admin_me hatası: {e}")
        return jsonify({'success': False, 'message': 'Profil alınamadı'}), 500
    finally:
        release_db_connection(conn)


@app.route('/api/admin/my-profile', methods=['PATCH'])
@token_required
def update_my_profile():
    """Personel kendi profil alanlarını günceller (Instagram linki vb.)."""
    data = request.get_json() or {}
    if 'instagram_url' not in data:
        return jsonify({'success': False, 'message': 'Güncellenecek alan yok'}), 400

    raw_ig = data.get('instagram_url')
    instagram_url = None
    if raw_ig is not None and str(raw_ig).strip():
        instagram_url = normalize_instagram_url(raw_ig)
        if not instagram_url:
            return jsonify({'success': False, 'message': 'Geçerli bir Instagram kullanıcı adı veya linki girin'}), 400

    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(
            "UPDATE artists SET instagram_url = %s WHERE id = %s",
            (instagram_url, request.staff_id),
        )
        conn.commit()
        cursor.close()
        logger.info(f"Profil güncellendi: staff_id={request.staff_id}, instagram_url={instagram_url}")
        return jsonify({
            'success': True,
            'message': 'Instagram linki kaydedildi',
            'instagram_url': instagram_url or '',
        })
    except Exception as e:
        if conn:
            conn.rollback()
        logger.error(f"update_my_profile hatası: {e}")
        return jsonify({'success': False, 'message': 'Profil güncellenemedi'}), 500
    finally:
        release_db_connection(conn)


@app.route('/api/admin/change-password', methods=['POST'])
@token_required
def change_password():
    data = request.get_json() or {}
    eski_sifre = (data.get('old_password') or '').strip()
    yeni_sifre = (data.get('new_password') or '').strip()
    confirm_password = (data.get('confirm_password') or '').strip()

    if not eski_sifre or not yeni_sifre or not confirm_password:
        return jsonify({'success': False, 'message': 'Tüm alanlar gerekli'}), 400

    if yeni_sifre != confirm_password:
        return jsonify({'success': False, 'message': 'Yeni şifreler eşleşmiyor'}), 400

    if len(yeni_sifre) < 6:
        return jsonify({'success': False, 'message': 'Şifre en az 6 karakter olmalı'}), 400

    if passwords_too_similar(eski_sifre, yeni_sifre):
        return jsonify({'success': False, 'message': 'Yeni şifre mevcut şifre ile aynı veya çok benzer olamaz'}), 400

    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT password FROM artists WHERE id = %s", (request.staff_id,))
        staff = cursor.fetchone()

        # Kullanıcı bulunamadı kontrolü
        if not staff: 
            cursor.close()
            return jsonify({'success': False, 'message': 'Kullanıcı bulunamadı'}), 400
        
        stored_hash = staff[0]

        # Eski şifre doğru mu?
        if not verify_password(eski_sifre, stored_hash):
            cursor.close()
            return jsonify({'success': False, 'message': 'Mevcut şifre yanlış'}), 400

        # Yeni şifreyi hash'le ve güncelle. token_version da artırılır ki
        # şifre sızmışsa/başka bir cihazda açık kalmışsa eski token'lar
        # aninda geçersiz olsun — bu isteğin kendi oturumu kopmasın diye
        # güncel version ile imzalanmış taze bir token da geri döndürülür.
        new_hash = hash_password_bcrypt(yeni_sifre)
        cursor.execute(
            "UPDATE artists SET password = %s, token_version = token_version + 1 WHERE id = %s RETURNING token_version, name, role",
            (new_hash, request.staff_id),
        )
        new_token_version, staff_name, staff_role = cursor.fetchone()
        conn.commit()
        cursor.close()

        new_token = jwt.encode({
            'staff_id': request.staff_id,
            'name': staff_name,
            'role': staff_role,
            'remember': False,
            'token_version': int(new_token_version),
            'exp': datetime.utcnow() + timedelta(hours=8),
        }, JWT_SECRET, algorithm='HS256')

        logger.info(f"Şifre değiştirildi: staff_id={request.staff_id}")
        return jsonify({'success': True, 'message': 'Şifre başarıyla değiştirildi', 'token': new_token})
    except Exception as e:
        if conn:
            conn.rollback()
        logger.error(f"change_password hatası: {e}")
        return jsonify({'success': False, 'message': 'Şifre değiştirilemedi'}), 500
    finally:
        release_db_connection(conn)


# =============================================
# WAPIO API AYARLARI (Super Admin Only)
# =============================================

@app.route('/api/admin/wapio-settings', methods=['GET'])
@token_required
def get_wapio_settings():
    if not is_studio_admin():
        return jsonify({'success': False, 'message': 'Bu işlem için yetkiniz yok'}), 403
    # Wapio gercek mantigi kaldirildi (Evolution kullaniliyor); bu route'lar
    # sadece uyumluluk icin duruyor. WAPIO_INTEGRATION_ENABLED tekrar True
    # yapilsa bile burada calisacak baska kod yok, o yuzden kosula bagli
    # olmadan hep disabled json donuyoruz (aksi halde Flask "View function
    # did not return a valid response" ile 500 verirdi).
    return _wapio_disabled_json()


@app.route('/api/admin/wapio-settings', methods=['PUT'])
@token_required
def update_wapio_settings():
    if not is_studio_admin():
        return jsonify({'success': False, 'message': 'Bu işlem için yetkiniz yok'}), 403
    # Wapio gercek mantigi kaldirildi (Evolution kullaniliyor); bu route'lar
    # sadece uyumluluk icin duruyor. WAPIO_INTEGRATION_ENABLED tekrar True
    # yapilsa bile burada calisacak baska kod yok, o yuzden kosula bagli
    # olmadan hep disabled json donuyoruz (aksi halde Flask "View function
    # did not return a valid response" ile 500 verirdi).
    return _wapio_disabled_json()


@app.route('/api/admin/wapio/create-device', methods=['POST'])
@token_required
def admin_wapio_create_device():
    if not is_studio_admin():
        return jsonify({'success': False, 'message': 'Bu işlem için yetkiniz yok'}), 403
    # Wapio gercek mantigi kaldirildi (Evolution kullaniliyor); bu route'lar
    # sadece uyumluluk icin duruyor. WAPIO_INTEGRATION_ENABLED tekrar True
    # yapilsa bile burada calisacak baska kod yok, o yuzden kosula bagli
    # olmadan hep disabled json donuyoruz (aksi halde Flask "View function
    # did not return a valid response" ile 500 verirdi).
    return _wapio_disabled_json()


@app.route('/api/admin/wapio/qr', methods=['POST'])
@token_required
def admin_wapio_qr():
    if not is_studio_admin():
        return jsonify({'success': False, 'message': 'Bu işlem için yetkiniz yok'}), 403
    # Wapio gercek mantigi kaldirildi (Evolution kullaniliyor); bu route'lar
    # sadece uyumluluk icin duruyor. WAPIO_INTEGRATION_ENABLED tekrar True
    # yapilsa bile burada calisacak baska kod yok, o yuzden kosula bagli
    # olmadan hep disabled json donuyoruz (aksi halde Flask "View function
    # did not return a valid response" ile 500 verirdi).
    return _wapio_disabled_json()


@app.route('/api/admin/wapio/session-status', methods=['GET'])
@token_required
def admin_wapio_session_status():
    if not is_studio_admin():
        return jsonify({'success': False, 'message': 'Bu işlem için yetkiniz yok'}), 403
    # Wapio gercek mantigi kaldirildi (Evolution kullaniliyor); bu route'lar
    # sadece uyumluluk icin duruyor. WAPIO_INTEGRATION_ENABLED tekrar True
    # yapilsa bile burada calisacak baska kod yok, o yuzden kosula bagli
    # olmadan hep disabled json donuyoruz (aksi halde Flask "View function
    # did not return a valid response" ile 500 verirdi).
    return _wapio_disabled_json()


@app.route('/api/admin/wapio/update-webhook', methods=['POST'])
@token_required
def admin_wapio_update_webhook():
    if not is_studio_admin():
        return jsonify({'success': False, 'message': 'Bu işlem için yetkiniz yok'}), 403
    # Wapio gercek mantigi kaldirildi (Evolution kullaniliyor); bu route'lar
    # sadece uyumluluk icin duruyor. WAPIO_INTEGRATION_ENABLED tekrar True
    # yapilsa bile burada calisacak baska kod yok, o yuzden kosula bagli
    # olmadan hep disabled json donuyoruz (aksi halde Flask "View function
    # did not return a valid response" ile 500 verirdi).
    return _wapio_disabled_json()


@app.route('/api/admin/wapio-compat-check', methods=['GET'])
@token_required
def admin_wapio_compat_check():
    if not is_studio_admin():
        return jsonify({'success': False, 'message': 'Bu işlem için yetkiniz yok'}), 403
    # Wapio gercek mantigi kaldirildi (Evolution kullaniliyor); bu route'lar
    # sadece uyumluluk icin duruyor. WAPIO_INTEGRATION_ENABLED tekrar True
    # yapilsa bile burada calisacak baska kod yok, o yuzden kosula bagli
    # olmadan hep disabled json donuyoruz (aksi halde Flask "View function
    # did not return a valid response" ile 500 verirdi).
    return _wapio_disabled_json()


@app.route('/api/admin/wapio-contract', methods=['GET'])
@token_required
def admin_wapio_contract():
    if not is_studio_admin():
        return jsonify({'success': False, 'message': 'Bu işlem için yetkiniz yok'}), 403
    # Wapio gercek mantigi kaldirildi (Evolution kullaniliyor); bu route'lar
    # sadece uyumluluk icin duruyor. WAPIO_INTEGRATION_ENABLED tekrar True
    # yapilsa bile burada calisacak baska kod yok, o yuzden kosula bagli
    # olmadan hep disabled json donuyoruz (aksi halde Flask "View function
    # did not return a valid response" ile 500 verirdi).
    return _wapio_disabled_json()


# =============================================
# WHATSAPP SAĞLAYICI + EVOLUTION API (Super Admin)
# =============================================

@app.route('/api/admin/whatsapp/provider', methods=['GET'])
@token_required
def admin_whatsapp_provider():
    if not is_studio_admin():
        return jsonify({'success': False, 'message': 'Bu işlem için yetkiniz yok'}), 403
    provider = get_whatsapp_provider()
    return jsonify({
        'success': True,
        'provider': provider,
        'wapio_active': provider == 'wapio',
        'evolution_active': provider == 'evolution',
    })


@app.route('/api/admin/evolution-settings', methods=['GET'])
@token_required
def get_evolution_settings():
    if not is_studio_admin():
        return jsonify({'success': False, 'message': 'Bu işlem için yetkiniz yok'}), 403
    cfg = get_evolution_config()
    return jsonify({
        'success': True,
        'settings': {
            'api_url': cfg.get('api_url', ''),
            'api_key': cfg.get('api_key', ''),
            'instance_name': cfg.get('instance_name', ''),
            'welcome_message_enabled': bool(cfg.get('welcome_message_enabled', True)),
            'otp_keyboard_hint_enabled': bool(cfg.get('otp_keyboard_hint_enabled', True)),
        },
    })


@app.route('/api/admin/evolution-settings', methods=['PUT'])
@token_required
def update_evolution_settings():
    if not is_studio_admin():
        return jsonify({'success': False, 'message': 'Bu işlem için yetkiniz yok'}), 403
    data = request.get_json() or {}
    cfg = get_evolution_config()
    api_key = (data.get('api_key') or '').strip() or (cfg.get('api_key') or '').strip()
    instance_name = (
        (data.get('instance_name') or data.get('session_id') or '').strip()
        or (cfg.get('instance_name') or '').strip()
    )
    api_url = (data.get('api_url') or '').strip() or cfg.get('api_url') or None
    welcome_message_enabled = data.get('welcome_message_enabled')
    if welcome_message_enabled is not None:
        welcome_message_enabled = bool(welcome_message_enabled)
    otp_keyboard_hint_enabled = data.get('otp_keyboard_hint_enabled')
    if otp_keyboard_hint_enabled is not None:
        otp_keyboard_hint_enabled = bool(otp_keyboard_hint_enabled)
    if not api_key:
        return jsonify({'success': False, 'message': 'Evolution API Key gereklidir (.env veya panel)'}), 400
    if not instance_name:
        return jsonify({'success': False, 'message': 'Instance name gereklidir (.env veya panel)'}), 400
    try:
        save_evolution_config(
            api_key,
            instance_name,
            api_url=api_url,
            welcome_message_enabled=welcome_message_enabled,
            otp_keyboard_hint_enabled=otp_keyboard_hint_enabled,
        )
        saved = get_evolution_config()
        return jsonify({
            'success': True,
            'message': 'Evolution API ayarları kaydedildi',
            'settings': {
                'welcome_message_enabled': bool(saved.get('welcome_message_enabled', True)),
                'otp_keyboard_hint_enabled': bool(saved.get('otp_keyboard_hint_enabled', True)),
            },
        })
    except Exception as e:
        logger.error(f"update_evolution_settings hatası: {e}")
        return jsonify({'success': False, 'message': 'Ayarlar kaydedilemedi'}), 500


@app.route('/api/admin/evolution/create-instance', methods=['POST'])
@token_required
def admin_evolution_create_instance():
    if not is_studio_admin():
        return jsonify({'success': False, 'message': 'Bu işlem için yetkiniz yok'}), 403
    data = request.get_json() or {}
    cfg = get_evolution_config()
    instance_name = (data.get('instance_name') or data.get('device_name') or cfg.get('instance_name') or '').strip()
    if not instance_name:
        return jsonify({'success': False, 'message': 'Instance name gerekli'}), 400
    status, body, raw = evolution_create_instance(instance_name, cfg)
    saved_name = extract_instance_name_from_response(body if isinstance(body, dict) else None) or instance_name
    if saved_name and cfg.get('api_key'):
        save_evolution_config(
            cfg.get('api_key', ''),
            saved_name,
            api_url=cfg.get('api_url'),
            welcome_message_enabled=cfg.get('welcome_message_enabled', True),
        )
    qr_image = evolution_extract_qr_image(body if isinstance(body, dict) else None, raw)
    return jsonify({
        'success': 200 <= status < 300,
        'http_status': status,
        'instance_name': saved_name,
        'session_id': saved_name,
        'qr_image': qr_image,
        'response': body,
    }), (200 if 200 <= status < 300 else 502)


@app.route('/api/admin/evolution/connect', methods=['POST'])
@token_required
def admin_evolution_connect():
    if not is_studio_admin():
        return jsonify({'success': False, 'message': 'Bu işlem için yetkiniz yok'}), 403
    data = request.get_json() or {}
    cfg = get_evolution_config()
    instance_name = (data.get('instance_name') or data.get('session_id') or cfg.get('instance_name') or '').strip()
    if not instance_name:
        return jsonify({'success': False, 'message': 'Instance name gerekli'}), 400
    status, body, raw = evolution_connect_instance(instance_name, cfg)
    qr_image = evolution_extract_qr_image(body if isinstance(body, dict) else None, raw)
    return jsonify({
        'success': 200 <= status < 300,
        'http_status': status,
        'qr_image': qr_image,
        'response': body,
    }), (200 if 200 <= status < 300 else 502)


@app.route('/api/admin/evolution/session-status', methods=['GET'])
@token_required
def admin_evolution_session_status():
    if not is_studio_admin():
        return jsonify({'success': False, 'message': 'Bu işlem için yetkiniz yok'}), 403
    cfg = get_evolution_config()
    instance_name = (cfg.get('instance_name') or '').strip()
    api_key = (cfg.get('api_key') or '').strip()
    if not api_key or not instance_name:
        info = evolution_interpret_connection_status(0, None, '')
        return jsonify({'success': True, 'http_status': 0, 'connected': False, 'connection': info})
    info = resolve_evolution_connection(cfg, instance_name)
    return jsonify({
        'success': True,
        'http_status': 200,
        'connected': info.get('connected', False),
        'connection': info,
    })


@app.route('/api/admin/evolution/update-webhook', methods=['POST'])
@token_required
def admin_evolution_update_webhook():
    if not is_studio_admin():
        return jsonify({'success': False, 'message': 'Bu işlem için yetkiniz yok'}), 403
    data = request.get_json() or {}
    cfg = get_evolution_config()
    instance_name = (data.get('instance_name') or data.get('session_id') or cfg.get('instance_name') or '').strip()
    webhook = (data.get('webhook') or '').strip() or get_webhook_url()
    if not instance_name or not webhook:
        return jsonify({'success': False, 'message': 'instance_name ve webhook gerekli'}), 400
    status, body, raw = evolution_set_webhook(instance_name, webhook, cfg)
    return jsonify({
        'success': 200 <= status < 300,
        'http_status': status,
        'response': body,
        'webhook': webhook,
    })


def _message_settings_payload(template):
    default_template = default_welcome_message_template()
    return {
        'welcome_message': template,
        'default_welcome_message': default_template,
        'preview': render_welcome_message(template),
        'is_custom': template.strip() != default_template.strip(),
        'max_length': WELCOME_MESSAGE_MAX_LEN,
        'placeholders': list(WELCOME_PLACEHOLDERS),
        'placeholder_values': welcome_placeholder_values(),
    }


@app.route('/api/admin/message-settings', methods=['GET'])
@token_required
def get_admin_message_settings():
    if not is_studio_admin():
        return jsonify({'success': False, 'message': 'Bu işlem için yetkiniz yok'}), 403
    return jsonify({
        'success': True,
        **_message_settings_payload(get_welcome_message_template()),
    })


@app.route('/api/admin/message-settings', methods=['PUT'])
@token_required
def update_admin_message_settings():
    if not is_studio_admin():
        return jsonify({'success': False, 'message': 'Bu işlem için yetkiniz yok'}), 403
    data = request.get_json() or {}
    try:
        if data.get('reset'):
            template = save_welcome_message_template(default_welcome_message_template())
        else:
            raw = data.get('welcome_message')
            if not isinstance(raw, str) or not raw.strip():
                return jsonify({'success': False, 'message': 'Karşılama mesajı boş olamaz'}), 400
            template = save_welcome_message_template(raw)
        logger.info('Karşılama mesajı güncellendi by staff_id=%s', request.staff_id)
        return jsonify({
            'success': True,
            'message': 'Karşılama mesajı kaydedildi',
            **_message_settings_payload(template),
        })
    except Exception as e:
        logger.error(f"update_admin_message_settings hatası: {e}")
        return jsonify({'success': False, 'message': 'Mesaj kaydedilemedi'}), 500


def _google_calendar_settings_payload():
    """Admin sayfası: senkron backend scheduler'da çalışır, oturuma bağlı değildir."""
    cfg = get_google_calendar_config()
    creds_ok = credentials_file_ok()
    outbound_ok = google_api_reachable() if creds_ok else False
    sync_active = is_google_calendar_enabled()
    health = gcal_inbound_sync_health(cfg.get('calendar_id')) if creds_ok else {}
    last_sync_at = health.get('last_sync_at')
    stale = health.get('stale')
    connected = bool(sync_active and outbound_ok)
    if not creds_ok:
        probe_message = 'Sunucuda Google kimlik dosyası yok.'
    elif not outbound_ok:
        probe_message = (
            'Kimlik dosyası duruyor. Sunucu Google’a bağlanamıyor '
            '(ağ / güvenlik duvarı). Senkron bu sürede durur.'
        )
    elif sync_active and stale:
        probe_message = (
            'Google ağı açık ama son yoklama gecikmiş. '
            'Arka plan senkronu kontrol edin.'
        )
    else:
        probe_message = ''
    return {
        'enabled': bool(cfg.get('enabled')),
        'calendar_id': cfg.get('calendar_id') or '',
        'timezone': cfg.get('timezone') or 'Europe/Istanbul',
        'credentials_ok': creds_ok,
        'service_account_email': get_service_account_email() or '',
        'sync_active': sync_active,
        'calendar_summary': '',
        'connected': connected,
        'outbound_ok': outbound_ok,
        'probe_message': probe_message,
        'last_sync_at': last_sync_at,
        'last_events_at': health.get('last_events_at'),
        'last_busy_at': health.get('last_busy_at'),
        'sync_stale': stale,
        'sync_age_seconds': health.get('age_seconds'),
    }


@app.route('/api/admin/google-calendar-settings', methods=['GET'])
@token_required
def get_google_calendar_settings():
    if not is_studio_admin():
        return jsonify({'success': False, 'message': 'Bu işlem için yetkiniz yok'}), 403
    return jsonify({
        'success': True,
        'settings': _google_calendar_settings_payload(),
        'queue': gcal_queue_stats(),
        'calendars': [],
    })


@app.route('/api/admin/google-calendar-settings', methods=['PUT'])
@token_required
def update_google_calendar_settings():
    if not is_studio_admin():
        return jsonify({'success': False, 'message': 'Bu işlem için yetkiniz yok'}), 403
    data = request.get_json() or {}
    calendar_id = data.get('calendar_id')
    enabled = data.get('enabled')
    timezone = data.get('timezone')
    try:
        previous = get_google_calendar_config()
        previous_calendar_id = (previous.get('calendar_id') or '').strip()
        save_google_calendar_config(
            calendar_id=calendar_id if calendar_id is not None else None,
            enabled=enabled if enabled is not None else None,
            timezone=timezone if timezone is not None else None,
        )
        # Cache'lenmiş Google servisi eski ayarla kalmasın
        reset_gcal_service()
        cfg = get_google_calendar_config()
        new_calendar_id = (cfg.get('calendar_id') or '').strip()
        if previous_calendar_id and previous_calendar_id != new_calendar_id:
            reset_gcal_inbound_state(previous_calendar_id)
        logger.info(
            'Google Calendar ayarları güncellendi by staff_id=%s calendar_id=%s enabled=%s',
            request.staff_id,
            cfg.get('calendar_id'),
            cfg.get('enabled'),
        )
        return jsonify({
            'success': True,
            'message': 'Google Takvim ayarları kaydedildi',
            'settings': _google_calendar_settings_payload(),
        })
    except Exception as e:
        logger.error(f"update_google_calendar_settings hatası: {e}")
        return jsonify({'success': False, 'message': 'Ayarlar kaydedilemedi'}), 500


@app.route('/api/admin/google-calendar-settings/test', methods=['POST'])
@token_required
def test_google_calendar_settings():
    if not is_studio_admin():
        return jsonify({'success': False, 'message': 'Bu işlem için yetkiniz yok'}), 403
    data = request.get_json() or {}
    calendar_id = (data.get('calendar_id') or '').strip() or None
    result = probe_google_calendar(calendar_id)
    return jsonify({
        'success': bool(result.get('ok')),
        'message': result.get('message') or ('Bağlantı başarılı' if result.get('ok') else 'Bağlantı başarısız'),
        'calendar': {
            'id': result.get('calendar_id') or '',
            'summary': result.get('summary') or '',
            'time_zone': result.get('time_zone') or '',
        } if result.get('ok') else None,
    }), (200 if result.get('ok') else 400)


# =============================================
# RANDEVU HATIRLATMA SİSTEMİ
# =============================================

def _studio_now():
    """Suanki zaman, İstanbul saatiyle (naive) — sunucunun OS TZ'sine
    guvenmez. appointment_date/time DB'de naive İstanbul yerel saati olarak
    tutuluyor, bu yuzden karsilastirma icin ayni saat diliminde, tzinfo'suz
    bir datetime dondurulur."""
    try:
        from zoneinfo import ZoneInfo
        return datetime.now(ZoneInfo('Europe/Istanbul')).replace(tzinfo=None)
    except Exception:
        return datetime.now()


def _reset_reminder_flag(apt_id):
    """reminder_sent bayragini geri alir (WhatsApp gonderimi basarisizsa).

    Ayri, kisa omurlu bir baglanti kullanir — gonderim asamasi artik
    orijinal SELECT FOR UPDATE transaction'inin disinda calisiyor.
    """
    conn2 = None
    try:
        conn2 = get_db_connection()
        cur2 = conn2.cursor()
        cur2.execute("UPDATE appointments SET reminder_sent = FALSE WHERE id = %s", (apt_id,))
        conn2.commit()
        cur2.close()
    except Exception as e:
        if conn2:
            conn2.rollback()
        logger.warning(f"reminder_sent flag geri alinamadi (id={apt_id}): {e}")
    finally:
        release_db_connection(conn2)


def send_appointment_reminders():
    """1 saat içinde başlayacak randevulara hatırlatma mesajı gönder

    Race condition önleme:
    - SELECT FOR UPDATE ile atomic işlem
    - Mesaj göndermeden ÖNCE reminder_sent flag'ini güncelle
    - Her randevu için sadece 1 kez mesaj gönderilmesini garanti eder

    Iki asamali calisir: once flag guncellemeleri tek, kisa bir transaction'da
    commit edilip DB kilitleri hemen birakilir; WhatsApp gonderimleri (ve
    aralarindaki ban-riski azaltma gecikmesi, bkz. _bulk_send_delay) kilit
    disinda, ikinci asamada yapilir. Aksi halde onlarca saniye surebilen
    gecikmeler boyunca randevu satirlari kilitli kalir (iptal/degisiklik
    islemlerini bloke eder).
    """
    if not _whatsapp_session_ready_for_bulk_send():
        return

    conn = None
    to_send = []
    try:
        conn = get_db_connection()
        conn.autocommit = False
        cursor = conn.cursor()

        reminder_hours = get_reminder_hours_before()
        now = _studio_now()
        reminder_until = now + timedelta(hours=reminder_hours)

        today = now.date()
        current_time = now.strftime('%H:%M')
        reminder_until_time = reminder_until.strftime('%H:%M')

        # X saat içinde başlayacak, onaylanmış ve henüz hatırlatma gönderilmemiş randevular
        # SELECT FOR UPDATE: Aynı anda birden fazla worker aynı randevuyu işlemesin
        cursor.execute("""
            SELECT
                a.id, a.appointment_date, a.appointment_time,
                c.phone, c.name, c.surname,
                COALESCE(tr.body_area, '-') as body_area,
                COALESCE(tr.size, '-') as tattoo_size,
                st.name as staff_name
            FROM appointments a
            JOIN customers c ON a.customer_id = c.id
            LEFT JOIN tattoo_requests tr ON a.tattoo_request_id = tr.id
            JOIN artists st ON a.staff_id = st.id
            WHERE a.status = 'confirmed'
              AND a.appointment_date = %s
              AND a.appointment_time > %s
              AND a.appointment_time <= %s
              AND (a.reminder_sent IS NULL OR a.reminder_sent = FALSE)
              AND c.phone !~ '^1[0-9]{9}$'
            FOR UPDATE OF a SKIP LOCKED
        """, (today, current_time, reminder_until_time))

        appointments = cursor.fetchall()

        for apt in appointments:
            apt_id, apt_date, apt_time, phone, name, surname, body_area, tattoo_size, staff_name = apt
            # ÖNCE reminder_sent flag'ini güncelle (race condition önleme)
            # Bu sayede başka bir worker aynı randevuyu işlemez
            cursor.execute("UPDATE appointments SET reminder_sent = TRUE WHERE id = %s AND (reminder_sent IS NULL OR reminder_sent = FALSE)", (apt_id,))
            if cursor.rowcount > 0:
                to_send.append((apt_id, apt_date, apt_time, phone, name, surname, body_area, tattoo_size, staff_name))
            else:
                # Başka bir worker zaten bu randevuyu işlemiş
                logger.info(
                    "Hatirlatma atlandi (zaten gonderilmis) | phone=%s date=%s time=%s",
                    phone,
                    apt_date,
                    apt_time,
                )

        # Flag guncellemelerini hemen commit et — kilitler burada birakilir.
        conn.commit()
        cursor.close()
        release_db_connection(conn)
        conn = None

        sent_count = 0
        for idx, (apt_id, apt_date, apt_time, phone, name, surname, body_area, tattoo_size, staff_name) in enumerate(to_send):
            if idx > 0:
                _bulk_send_delay()
            try:
                message = build_appointment_reminder_message(
                    f'{name} {surname}'.strip(),
                    apt_date.strftime('%d.%m.%Y'),
                    str(apt_time)[:5],
                    body_area,
                    tattoo_size,
                    staff_name,
                    hours_before=reminder_hours,
                )

                # Bu job zaten reminder_sent bayragiyla her 5 dk'da bir
                # kendi retry'ini yapiyor (bkz. _reset_reminder_flag) —
                # ayrica kuyruga da eklemek cift gonderime yol acar.
                # count_for_cap=True: toplu gonderim tavanina dahil (ban riski).
                ok = send_wapio_message(phone, message, queue_on_failure=False, count_for_cap=True)
                if not ok:
                    # send_wapio_message basarisizlikta False doner, exception
                    # firlatmaz — flag'i geri almazsak hatirlatma bir daha
                    # asla denenmez ve musteri sessizce hic mesaj almaz.
                    _reset_reminder_flag(apt_id)
                    logger.warning(f"Hatirlatma gonderilemedi (tekrar denenecek): {phone} - {apt_date} {apt_time}")
                else:
                    sent_count += 1
                    logger.info(f"Hatırlatma gönderildi: {phone} - {apt_date} {apt_time}")

            except Exception as e:
                log_error(logger, E_WA_004, "Randevu hatirlatmasi gonderilemedi", exc=e, phone=phone)
                _reset_reminder_flag(apt_id)

        if sent_count > 0:
            logger.info(f"{sent_count} randevu hatırlatması gönderildi")
        elif to_send:
            logger.info("%s randevu icin gonderim denendi ama hicbiri basarili olmadi", len(to_send))

    except Exception as e:
        if conn:
            conn.rollback()
        log_error(logger, E_WA_004, "Randevu hatirlatmalari calistirilamadi", exc=e)
    finally:
        if conn:
            conn.autocommit = True
        release_db_connection(conn)


AFTERCARE_REMINDER_MINUTES = float(os.getenv('AFTERCARE_REMINDER_MINUTES', '10'))


def _reset_aftercare_flag(apt_id):
    """aftercare_reminder_sent bayragini geri alir (WhatsApp gonderimi basarisizsa).

    Ayri, kisa omurlu bir baglanti kullanir — gonderim asamasi artik
    orijinal SELECT FOR UPDATE transaction'inin disinda calisiyor.
    """
    conn2 = None
    try:
        conn2 = get_db_connection()
        cur2 = conn2.cursor()
        cur2.execute("UPDATE appointments SET aftercare_reminder_sent = FALSE WHERE id = %s", (apt_id,))
        conn2.commit()
        cur2.close()
    except Exception as e:
        if conn2:
            conn2.rollback()
        logger.warning(f"aftercare_reminder_sent flag geri alinamadi (id={apt_id}): {e}")
    finally:
        release_db_connection(conn2)


def send_aftercare_cream_reminders():
    """Randevu "tamamlandı" yapıldıktan AFTERCARE_REMINDER_MINUTES (varsayılan 10) dk sonra
    krem bakım hatırlatması (WhatsApp).

    Iki asamali calisir (bkz. send_appointment_reminders): flag guncellemeleri
    hemen commit edilip kilitler birakilir, WhatsApp gonderimleri (ve
    aralarindaki ban-riski azaltma gecikmesi) kilit disinda yapilir.
    """
    if not _whatsapp_session_ready_for_bulk_send():
        return

    conn = None
    to_send = []
    try:
        conn = get_db_connection()
        conn.autocommit = False
        cursor = conn.cursor()

        delay_minutes = max(1.0, AFTERCARE_REMINDER_MINUTES)
        cutoff = _studio_now() - timedelta(minutes=delay_minutes)

        cursor.execute("""
            SELECT
                a.id,
                c.phone,
                COALESCE(c.name, ''),
                COALESCE(c.surname, ''),
                CASE WHEN cb.role::text IN ('super_admin', 'staff') THEN cb.name ELSE s.name END as staff_name,
                a.completed_at,
                CASE WHEN cb.role::text IN ('super_admin', 'staff') THEN cb.phone ELSE s.phone END as contact_phone
            FROM appointments a
            JOIN customers c ON a.customer_id = c.id
            JOIN artists s ON a.staff_id = s.id
            LEFT JOIN artists cb ON a.completed_by_staff_id = cb.id
            WHERE a.status = 'completed'
              AND a.completed_at IS NOT NULL
              AND a.completed_at <= %s
              AND (a.aftercare_reminder_sent IS NULL OR a.aftercare_reminder_sent = FALSE)
              AND c.phone !~ '^1[0-9]{9}$'
            FOR UPDATE OF a SKIP LOCKED
        """, (cutoff,))

        rows = cursor.fetchall()

        for apt_id, phone, name, surname, staff_name, completed_at, contact_phone in rows:
            cursor.execute(
                """
                UPDATE appointments
                SET aftercare_reminder_sent = TRUE
                WHERE id = %s
                  AND (aftercare_reminder_sent IS NULL OR aftercare_reminder_sent = FALSE)
                """,
                (apt_id,),
            )
            if cursor.rowcount > 0:
                to_send.append((apt_id, phone, name, surname, staff_name, completed_at, contact_phone))

        conn.commit()
        cursor.close()
        release_db_connection(conn)
        conn = None

        sent_count = 0
        for idx, (apt_id, phone, name, surname, staff_name, completed_at, contact_phone) in enumerate(to_send):
            if idx > 0:
                _bulk_send_delay()
            try:
                customer_name = f"{name} {surname}".strip() or 'Müşterimiz'
                message = build_aftercare_reminder_message(customer_name, staff_name, contact_phone)

                # aftercare_reminder_sent bayragiyla kendi retry'i var, kuyruk gerekmez.
                # count_for_cap=True: toplu gonderim tavanina dahil (ban riski).
                ok = send_wapio_message(phone, message, queue_on_failure=False, count_for_cap=True)
                if not ok:
                    _reset_aftercare_flag(apt_id)
                    logger.warning(
                        "Krem bakim hatirlatmasi gonderilemedi (tekrar denenecek) | phone=%s appointment_id=%s",
                        phone, apt_id,
                    )
                    continue

                sent_count += 1
                logger.info(
                    "Krem bakim hatirlatmasi gonderildi | phone=%s appointment_id=%s completed_at=%s",
                    phone,
                    apt_id,
                    completed_at,
                )
            except Exception as send_err:
                log_error(
                    logger,
                    E_WA_004,
                    "Krem bakim hatirlatmasi gonderilemedi",
                    exc=send_err,
                    appointment_id=apt_id,
                )
                _reset_aftercare_flag(apt_id)

        if sent_count > 0:
            logger.info(f"{sent_count} krem bakım hatırlatması gönderildi")
    except Exception as e:
        if conn:
            conn.rollback()
        log_error(logger, E_WA_004, "Krem bakim hatirlatmalari calistirilamadi", exc=e)
    finally:
        if conn:
            conn.autocommit = True
        release_db_connection(conn)


def create_database_backup():
    """PostgreSQL veritabanını yedekler (scheduler için)"""
    import subprocess

    # Backup klasörü
    BACKUP_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'backups')
    KEEP_DAYS = 7  # Kaç günlük yedek tutulsun
    
    # Backup klasörünü oluştur
    if not os.path.exists(BACKUP_DIR):
        os.makedirs(BACKUP_DIR)
        logger.info(f"Backup klasörü oluşturuldu: {BACKUP_DIR}")
    
    # Dosya adı: roof_tattoo_backup_2024-12-28_02-00-00.sql
    timestamp = datetime.now().strftime('%Y-%m-%d_%H-%M-%S')
    backup_filename = f"roof_tattoo_backup_{timestamp}.sql"
    backup_path = os.path.join(BACKUP_DIR, backup_filename)
    
    # Veritabanı bilgileri
    db_config = DATABASE_CONFIG
    db_host = db_config['host']
    db_port = db_config['port']
    db_name = db_config['database']
    db_user = db_config['user']
    db_password = db_config['password']
    
    # pg_dump yolunu bul (PATH'te olmayabilir, common path'lerde ara)
    import shutil
    pg_dump_path = shutil.which('pg_dump')
    
    if not pg_dump_path:
        # Common PostgreSQL bin path'lerini dene
        common_paths = [
            '/usr/bin/pg_dump',
            '/usr/local/bin/pg_dump',
            '/usr/lib/postgresql/14/bin/pg_dump',
            '/usr/lib/postgresql/13/bin/pg_dump',
            '/usr/lib/postgresql/12/bin/pg_dump',
            '/usr/lib/postgresql/15/bin/pg_dump',
            '/opt/PostgreSQL/14/bin/pg_dump',
            '/opt/PostgreSQL/15/bin/pg_dump',
        ]
        
        for path in common_paths:
            if os.path.exists(path) and os.access(path, os.X_OK):
                pg_dump_path = path
                logger.info(f"pg_dump bulundu: {pg_dump_path}")
                break
    
    if not pg_dump_path:
        log_error(logger, E_BKP_001, "pg_dump bulunamadi; PostgreSQL client tools yuklu olmali")
        return False
    
    # pg_dump komutu
    pg_dump_cmd = [
        pg_dump_path,
        '-h', db_host,
        '-p', str(db_port),
        '-U', db_user,
        '-d', db_name,
        '-f', backup_path,
        '--no-password'
    ]
    
    # PGPASSWORD ortam değişkeni ile şifre geç
    env = os.environ.copy()
    env['PGPASSWORD'] = db_password
    
    try:
        logger.info(f"Veritabanı yedekleme başlıyor: {db_name}")
        logger.info(f"   pg_dump: {pg_dump_path}")
        result = subprocess.run(
            pg_dump_cmd,
            env=env,
            capture_output=True,
            text=True
        )
        
        if result.returncode == 0:
            file_size = os.path.getsize(backup_path) / (1024 * 1024)  # MB
            logger.info("Veritabanı yedekleme tamamlandı!")
            logger.info(f"Dosya: {backup_filename}")
            logger.info(f"Boyut: {file_size:.2f} MB")
            
            # Google Drive'a yükle (rclone ile)
            upload_to_google_drive(backup_path, backup_filename)

            # Eski yedekleri temizle
            cleanup_old_database_backups(BACKUP_DIR, KEEP_DAYS)

            # .env ve Google Calendar kimlik dosyasini da yedekle — bunlar
            # olmadan bir DB yedeği geri yüklense bile sistem çalışmaz
            # (DB şifresi, JWT_SECRET, WhatsApp/Evolution API anahtarı vb.
            # sadece .env'de duruyor). Sabit dosya adiyla yukleniyor, her
            # gece uzerine yazilir — gecmis versiyonlarin Drive'da birikmesi
            # istenmiyor (aktif sirlarin eski kopyalarinin cogalmasi risk).
            backup_secrets_to_drive()

            return True
        else:
            log_error(logger, E_BKP_001, "Veritabani yedekleme basarisiz", stderr=result.stderr)
            if result.stdout:
                logger.error("pg_dump ciktisi | stdout=%s", result.stdout[:500])
            return False
            
    except FileNotFoundError:
        log_error(logger, E_BKP_001, "pg_dump bulunamadi", path=pg_dump_path)
        return False
    except Exception as e:
        log_error(logger, E_BKP_001, "Veritabani yedekleme hatasi", exc=e)
        return False


def backup_secrets_to_drive():
    """.env ve Google Calendar kimlik dosyasını Google Drive'a yedekler.

    Bir DB dump'ı tek başına sistemi geri ayağa kaldırmaya yetmez — DB
    şifresi, JWT_SECRET, Evolution/WhatsApp API anahtarı, e-posta şifresi
    gibi tüm sırlar sadece .env'de; Google Takvim entegrasyonu da ayrı bir
    kimlik dosyasına (credentials/google-calendar.json) bağlı. Bu iki
    dosya olmadan bir felaket senaryosunda sistemi yeniden ayağa kaldırmak
    saatler sürebilir (her sırrı tek tek yeniden üretmek/bulmak gerekir).

    Sabit dosya adlarıyla yüklenir (tarih damgasız) — her gece üzerine
    yazılır, Drive'da eski sır kopyalarının çoğalmasını önlemek için.
    Hata durumunda (rclone yoksa, .env taşınmışsa vb.) sadece loglanır,
    asıl DB yedekleme akışını asla düşürmez.
    """
    backend_dir = os.path.dirname(os.path.abspath(__file__))
    env_path = os.path.join(backend_dir, '.env')
    try:
        gcal_creds_path = get_google_calendar_config().get('credentials_path') or ''
    except Exception:
        gcal_creds_path = ''

    if os.path.exists(env_path):
        try:
            upload_to_google_drive(env_path, 'roof_tattoo_env_backup.txt')
        except Exception as e:
            log_error(logger, E_BKP_001, ".env Google Drive'a yedeklenemedi", exc=e)
    else:
        logger.warning(".env dosyasi bulunamadi, sir yedegi atlandi")

    if gcal_creds_path and os.path.exists(gcal_creds_path):
        try:
            upload_to_google_drive(gcal_creds_path, 'roof_tattoo_google_calendar_credentials_backup.json')
        except Exception as e:
            log_error(logger, E_BKP_001, "Google Calendar kimlik dosyasi yedeklenemedi", exc=e)


def upload_to_google_drive(backup_path, backup_filename):
    """Backup dosyasını Google Drive'a yükle (rclone ile)"""
    import subprocess
    
    # Rclone remote adı ve Google Drive klasörü
    # .env'den al, yoksa 'rooftattoo' varsayılan (rclone remote adı)
    RCLONE_REMOTE = os.getenv('RCLONE_REMOTE', 'rooftattoo')
    GDRIVE_FOLDER = (os.getenv('RCLONE_FOLDER') or 'RoofTattoo_Yedekleri').strip()
    
    try:
        # Önce rclone'un kurulu olup olmadığını kontrol et (PATH'te olmayabilir)
        import shutil
        rclone_path = shutil.which('rclone')
        
        if not rclone_path:
            # Common rclone path'lerini dene
            common_paths = [
                '/usr/bin/rclone',
                '/usr/local/bin/rclone',
                '/usr/sbin/rclone',
                '/opt/rclone/rclone',
            ]
            
            for path in common_paths:
                if os.path.exists(path) and os.access(path, os.X_OK):
                    rclone_path = path
                    logger.info(f"Rclone bulundu (common path): {rclone_path}")
                    break
        
        if not rclone_path:
            logger.warning("Rclone bulunamadı, Google Drive'a yükleme atlandı")
            logger.warning("   Rclone kurulumu: https://rclone.org/install/")
            logger.warning("   Veya: which rclone ile konumunu bulup PATH'e ekleyin")
            return False
        
        logger.info(f"Rclone bulundu: {rclone_path}")
        
        # Backup dosyasının var olduğunu kontrol et
        if not os.path.exists(backup_path):
            log_error(logger, E_BKP_001, "Yedek dosyasi bulunamadi", path=backup_path)
            return False
        
        file_size_mb = os.path.getsize(backup_path) / (1024 * 1024)
        logger.info(f"Backup dosyası boyutu: {file_size_mb:.2f} MB")
        
        # Rclone remote'u kontrol et (ilk Google çağrısı token yenilemede 30s'yi aşabiliyor)
        remote_check = subprocess.run(
            [rclone_path, 'lsd', f'{RCLONE_REMOTE}:'],
            capture_output=True,
            text=True,
            timeout=120
        )
        
        if remote_check.returncode != 0:
            log_error(
                logger,
                E_BKP_001,
                "Rclone remote erisilemiyor",
                remote=RCLONE_REMOTE,
                stderr=remote_check.stderr,
            )
            return False
        
        logger.info(f"Rclone remote '{RCLONE_REMOTE}' erişilebilir")
        
        # Klasörün var olup olmadığını kontrol et, yoksa oluştur
        folder_check = subprocess.run(
            [rclone_path, 'lsd', f'{RCLONE_REMOTE}:{GDRIVE_FOLDER}'],
            capture_output=True,
            text=True,
            timeout=120
        )
        
        if folder_check.returncode != 0:
            logger.info(f"Klasör '{GDRIVE_FOLDER}' bulunamadı, oluşturuluyor...")
            mkdir_result = subprocess.run(
                [rclone_path, 'mkdir', f'{RCLONE_REMOTE}:{GDRIVE_FOLDER}'],
                capture_output=True,
                text=True,
                timeout=120
            )
            if mkdir_result.returncode != 0:
                logger.warning(f"Klasör oluşturulamadı (zaten var olabilir): {mkdir_result.stderr}")
        else:
            logger.info(f"Klasör '{GDRIVE_FOLDER}' mevcut")
        
        # Rclone ile Google Drive'a yükle (tam path ile)
        remote_path = f"{RCLONE_REMOTE}:{GDRIVE_FOLDER}/{backup_filename}"
        rclone_cmd = [
            rclone_path,
            'copyto',
            backup_path,
            remote_path,
            '--progress',
            '--stats=10s'
        ]
        
        logger.info("Google Drive'a yükleniyor...")
        logger.info(f"   Kaynak: {backup_path}")
        logger.info(f"   Hedef: {remote_path}")
        
        result = subprocess.run(
            rclone_cmd,
            capture_output=True,
            text=True,
            timeout=600  # 10 dakika timeout (büyük dosyalar için)
        )
        
        if result.returncode == 0:
            logger.info("Backup Google Drive'a başarıyla yüklendi!")
            logger.info(f"Konum: {remote_path}")
            if result.stdout:
                logger.info(f"Rclone çıktısı: {result.stdout[-500:]}") # Son 500 karakter
            return True
        else:
            log_error(
                logger,
                E_BKP_001,
                "Google Drive yedek yukleme basarisiz",
                exit_code=result.returncode,
                stderr=result.stderr,
            )
            return False
            
    except subprocess.TimeoutExpired as timeout_err:
        log_error(
            logger,
            E_BKP_001,
            "Google Drive rclone komutu timeout",
            timeout_sec=getattr(timeout_err, 'timeout', None),
            cmd=(timeout_err.cmd[1] if getattr(timeout_err, 'cmd', None) else None),
        )
        return False
    except FileNotFoundError:
        logger.warning("Rclone bulunamadı, Google Drive'a yükleme atlandı")
        logger.warning("   Rclone kurulumu: https://rclone.org/install/")
        return False
    except Exception as e:
        log_error(logger, E_BKP_001, "Google Drive yedek yukleme hatasi", exc=e)
        return False


def cleanup_old_database_backups(backup_dir, keep_days):
    """Eski yedekleri temizler"""
    import glob
    
    cutoff_date = datetime.now() - timedelta(days=keep_days)
    backup_files = glob.glob(os.path.join(backup_dir, 'roof_tattoo_backup_*.sql'))
    backup_files += glob.glob(os.path.join(backup_dir, 'backup_*.sql'))
    
    deleted_count = 0
    
    for backup_file in backup_files:
        file_time = datetime.fromtimestamp(os.path.getmtime(backup_file))
        
        if file_time < cutoff_date:
            try:
                os.remove(backup_file)
                logger.info(f"Eski yedek silindi: {os.path.basename(backup_file)}")
                deleted_count += 1
            except Exception as e:
                logger.warning(f"Dosya silinemedi: {backup_file} - {e}")
    
    if deleted_count > 0:
        logger.info(f"Toplam {deleted_count} eski yedek temizlendi")


# Scheduler'ı başlat (sadece master process'te)
# --preload ile Gunicorn master process'te başlatılır
# File lock ile birden fazla instance'ın scheduler'ı başlatmasını önle
# Timezone acikca pinlenir: sunucunun OS saat dilimine sessizce guvenmek
# (varsayilan davranis) bir sonraki deploy'da farkli TZ'li bir sunucuya
# tasinirsa gunluk yedekleme (CronTrigger, saat/dakika bazli) ve randevu
# hatirlatmalari saatlerce kayabilir.
scheduler = BackgroundScheduler(timezone=os.getenv('SCHEDULER_TIMEZONE', 'Europe/Istanbul'))

# Scheduler lock file path
SCHEDULER_LOCK_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), '.scheduler.lock')

_scheduler_lock_conn = None  # dedicated, never-pooled connection holding the advisory lock


def start_scheduler_if_master():
    """Scheduler'ı sadece bir process'te başlat (PostgreSQL advisory lock ile)

    PostgreSQL advisory lock kullanarak worker'lar arasında scheduler'ın
    sadece bir kez başlatılmasını garanti eder. File lock yerine database
    lock kullanılması daha güvenilirdir çünkü:
    - Worker'lar farklı process'lerde çalışır
    - Database lock tüm worker'lar için merkezi kontrol sağlar

    ÖNEMLİ: pg_try_advisory_lock SESSION seviyesinde bir kilittir — yalnızca
    onu alan bağlantı açık kaldığı sürece geçerlidir. Bu yüzden kilidi tutan
    bağlantı asla connection pool'a iade edilmez/kapatılmaz (aksi halde pool
    başka bir isteğe verir veya boşta kalınca kapatır, kilit sessizce düşer
    ve bir sonraki worker restart'ında ikinci bir scheduler başlayıp
    randevu hatırlatmalarının/temizlik job'larının duplike çalışmasına yol
    açar). Bunun yerine pool dışında, process ömrü boyunca açık kalan ayrı
    bir bağlantı kullanılır (bkz. _scheduler_lock_conn).
    """
    import fcntl
    global _scheduler_lock_conn

    # Önce file lock dene (hızlı kontrol için)
    file_lock_acquired = False
    lock_file = None
    try:
        lock_file = open(SCHEDULER_LOCK_FILE, 'w')
        fcntl.flock(lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        file_lock_acquired = True
    except (IOError, OSError):
        # File lock alınamadı - başka bir process scheduler'ı başlatmış olabilir
        # Ama yine de database lock kontrolü yapacağız (daha güvenilir)
        logger.info("File lock alinamadi, database lock kontrolu yapiliyor")
        if lock_file:
            try:
                lock_file.close()
            except:
                pass

    # Database advisory lock ile kesin kontrol — pool DIŞINDA, kalıcı bağlantı
    conn = None
    advisory_lock_id = 123456  # Scheduler için unique lock ID
    db_lock_acquired = False

    try:
        conn = psycopg2.connect(**DATABASE_CONFIG)
        conn.autocommit = True
        cursor = conn.cursor()

        # PostgreSQL advisory lock al (non-blocking)
        # pg_try_advisory_lock: lock alınamazsa False döner, beklemez
        cursor.execute("SELECT pg_try_advisory_lock(%s)", (advisory_lock_id,))
        db_lock_acquired = cursor.fetchone()[0]
        cursor.close()

        if not db_lock_acquired:
            logger.info("Scheduler baska bir process tarafindan baslatilmis (database lock), atlaniyor")
            if lock_file and file_lock_acquired:
                try:
                    fcntl.flock(lock_file, fcntl.LOCK_UN)
                    lock_file.close()
                except:
                    pass
            try:
                conn.close()
            except Exception:
                pass
            return False

        # Lock alındı, scheduler'ı başlat
        if not scheduler.running:
            scheduler.add_job(func=send_appointment_reminders, trigger="interval", minutes=5, id='send_reminders', replace_existing=True, max_instances=1)
            scheduler.add_job(func=send_aftercare_cream_reminders, trigger="interval", minutes=2, id='send_aftercare_reminders', replace_existing=True, max_instances=1)
            scheduler.add_job(func=cleanup_expired_verification_codes, trigger="interval", minutes=5, id='cleanup_verification_codes', replace_existing=True, max_instances=1)
            scheduler.add_job(func=cleanup_expired_webhook_messages, trigger="interval", hours=1, id='cleanup_webhook_messages', replace_existing=True, max_instances=1)
            scheduler.add_job(func=cleanup_old_cancelled_appointments, trigger="interval", days=7, id='cleanup_cancelled_appointments', replace_existing=True, max_instances=1)
            # WhatsApp kuyruğu: Evolution gecici kapaliyken kaybolan mesajlari tekrar dener
            scheduler.add_job(func=drain_whatsapp_queue, trigger="interval", minutes=2, id='whatsapp_queue_drain', replace_existing=True, max_instances=1)
            # Takvim kuyruğu: anlık tetikleme kaçırırsa/başarısız olursa telafi eder
            scheduler.add_job(func=drain_gcal_queue, trigger="interval", minutes=2, id='gcal_queue_drain', replace_existing=True, max_instances=1)
            scheduler.add_job(func=run_gcal_inbound_tick, trigger="interval", minutes=2, id='gcal_inbound_tick', replace_existing=True, max_instances=1)
            scheduler.add_job(func=ping_uptimerobot_heartbeat, trigger="interval", minutes=2, id='uptimerobot_heartbeat', replace_existing=True, max_instances=1)
            # Google Takvim baglanti kontrolu: WhatsApp'takiyle ayni amac —
            # kopuklugu erken yakalayip super_admin'e push+e-posta gonderir
            scheduler.add_job(func=check_google_calendar_connection, trigger="interval", minutes=5, id='gcal_connection_check', replace_existing=True, max_instances=1)
            # Günlük veritabanı yedekleme: Her gün saat 00:30'da
            backup_hour = 0
            backup_minute = 30
            scheduler.add_job(func=create_database_backup, trigger=CronTrigger(hour=backup_hour, minute=backup_minute), id='daily_database_backup', replace_existing=True, max_instances=1)
            
            scheduler.start()
            import os
            logger.info(f"Scheduler başlatıldı (PID: {os.getpid()}, Advisory Lock ID: {advisory_lock_id})")
            logger.info("   - Randevu hatırlatma: her 5 dakikada bir (max_instances=1)")
            logger.info(f"   - Krem bakım hatırlatması: her 2 dk (tamamlandıktan {AFTERCARE_REMINDER_MINUTES:g} dk sonra)")
            logger.info("   - Verification codes cleanup: her 5 dakikada bir")
            logger.info("   - Webhook messages cleanup: her 1 saatte bir")
            logger.info("   - Cancelled appointments cleanup: her 7 günde bir")
            logger.info("   - WhatsApp retry kuyrugu: her 2 dakikada bir")
            logger.info("   - UptimeRobot heartbeat: her 2 dakikada bir (URL varsa)")
            logger.info(f"   - Database backup: Her gün saat {backup_hour:02d}:{backup_minute:02d}'da (max_instances=1)")
            if is_google_calendar_enabled():
                logger.info("   - Google Calendar: aktif (kuyruklu push + yerel meşguliyet + inbound)")
                logger.info("   - Takvim kuyruğu tahliyesi: her 2 dakikada bir")
                logger.info("   - Takvim inbound/mesguliyet: her 2 dakikada bir")
                logger.info("   - Takvim bağlantı kontrolü: her 5 dakikada bir")
                def _startup_gcal_inbound():
                    try:
                        run_gcal_inbound_tick()
                    except Exception as inbound_err:
                        logger.warning(f"Takvim inbound baslangic atlandi: {inbound_err}")
                Thread(
                    target=_startup_gcal_inbound, name='gcal-inbound-start', daemon=True
                ).start()
            else:
                logger.info("   - Google Calendar: kapalı (GOOGLE_CALENDAR_ENABLED veya credentials)")
            
            # Lock dosyasını açık tut (process sonlanınca otomatik kapanır)
            if lock_file and file_lock_acquired:
                # Lock dosyasını açık bırak (process sonlanınca otomatik kapanır)
                pass

            # Kilidi tutan bağlantıyı process ömrü boyunca açık tut — pool'a
            # asla iade edilmez, aksi halde advisory lock sessizce düşer.
            _scheduler_lock_conn = conn
            return True
        else:
            logger.info("Scheduler zaten calisiyor")
            # Lock'u bırak (scheduler zaten çalışıyorsa başka bir process başlatmıştır)
            if conn:
                try:
                    cursor = conn.cursor()
                    cursor.execute("SELECT pg_advisory_unlock(%s)", (advisory_lock_id,))
                    cursor.close()
                    conn.close()
                except Exception:
                    pass
            if lock_file and file_lock_acquired:
                try:
                    fcntl.flock(lock_file, fcntl.LOCK_UN)
                    lock_file.close()
                except:
                    pass
            return False

    except Exception as e:
        log_error(logger, E_SCH_001, "Scheduler baslatilamadi", exc=e)
        # Lock'u bırak
        if conn:
            try:
                if db_lock_acquired:
                    cursor = conn.cursor()
                    cursor.execute("SELECT pg_advisory_unlock(%s)", (advisory_lock_id,))
                    cursor.close()
                conn.close()
            except:
                pass
        if lock_file and file_lock_acquired:
            try:
                fcntl.flock(lock_file, fcntl.LOCK_UN)
                lock_file.close()
            except:
                pass
        return False

ensure_whatsapp_queue_table()
ensure_whatsapp_bulk_send_log_table()
ensure_notifications_table()
ensure_push_subscriptions_table()
push_notif.set_db_accessors(get_db_connection, release_db_connection)

# Scheduler'ı başlat (sadece bir process başlatacak)
start_scheduler_if_master()
ensure_artist_instagram_column()
ensure_artist_is_active_column()
ensure_artist_token_version_column()
ensure_staff_color_and_commission_columns()
ensure_customer_phone_length()
ensure_customer_instagram_column()

def _shutdown_scheduler_and_lock():
    if scheduler.running:
        scheduler.shutdown()
    if _scheduler_lock_conn is not None:
        try:
            _scheduler_lock_conn.close()
        except Exception:
            pass


# Uygulama kapandığında scheduler'ı ve advisory lock bağlantısını kapat
atexit.register(_shutdown_scheduler_and_lock)


# =============================================
# STAFF-SPECIFIC SCHEDULE ENDPOINTS (Super Admin)
# =============================================

@app.route('/api/admin/staff/<int:staff_id>/time-off', methods=['GET'])
@token_required
def get_staff_time_off(staff_id):
    """Super admin gets time-off for a specific staff member"""
    if not is_studio_admin():
        return jsonify({'success': False, 'message': 'Yetkisiz erişim'}), 403
    
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        cursor.execute("""
            SELECT id, off_date, start_time, end_time, reason
            FROM time_off
            WHERE staff_id = %s
            ORDER BY off_date DESC
        """, (staff_id,))
        
        rows = cursor.fetchall()
        cursor.close()
        
        time_offs = []
        for row in rows:
            item = _serialize_time_off_row(row)
            time_offs.append(item)
        
        return jsonify({'success': True, 'time_offs': time_offs})
    except Exception as e:
        logger.error(f"get_staff_time_off hatası: {e}")
        return jsonify({'success': False, 'message': 'Off Day listesi alınamadı'}), 500
    finally:
        release_db_connection(conn)


@app.route('/api/admin/staff/<int:staff_id>/time-off', methods=['POST'])
@token_required
def add_staff_time_off(staff_id):
    """Super admin adds time-off for a specific staff member"""
    if not is_studio_admin():
        return jsonify({'success': False, 'message': 'Yetkisiz erişim'}), 403
    
    data = request.get_json()
    off_date = data.get('date')  # Format: YYYY-MM-DD
    start_time = data.get('start_time')  # Format: HH:MM veya None (tüm gün)
    end_time = data.get('end_time')
    reason = data.get('reason', '')
    
    if not off_date:
        return jsonify({'success': False, 'message': 'Tarih gerekli'}), 400
    
    conn = None
    try:
        hours, hour_err = _normalize_time_off_hours(start_time, end_time)
        if hour_err:
            return jsonify({'success': False, 'message': hour_err}), 400
        start_time, end_time = hours

        conn = get_db_connection()
        cursor = conn.cursor()
        
        new_id, overlap = _insert_time_off(
            cursor, staff_id, off_date, start_time, end_time, reason
        )
        
        conn.commit()
        cursor.close()
        kick_gcal_queue()
        
        logger.info(f"Personel Off Day eklendi: staff_id={staff_id}, date={off_date}")
        message = 'Off Day eklendi'
        if overlap:
            message = (
                f'Off Day eklendi. Bu aralıkta {overlap} mevcut randevu var; '
                'randevular iptal edilmedi.'
            )
        return jsonify({'success': True, 'message': message, 'id': new_id, 'overlap_count': overlap})
    except Exception as e:
        if conn:
            conn.rollback()
        logger.error(f"add_staff_time_off hatası: {e}")
        return jsonify({'success': False, 'message': 'Off Day eklenemedi'}), 500
    finally:
        release_db_connection(conn)


@app.route('/api/admin/staff/<int:staff_id>/time-off/<int:time_off_id>', methods=['DELETE'])
@token_required
def delete_staff_time_off(staff_id, time_off_id):
    """Super admin deletes time-off for a specific staff member"""
    if not is_studio_admin():
        return jsonify({'success': False, 'message': 'Yetkisiz erişim'}), 403
    
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        # Verify time-off belongs to this staff
        cursor.execute(
            "SELECT staff_id, google_event_id FROM time_off WHERE id = %s",
            (time_off_id,),
        )
        row = cursor.fetchone()
        
        if not row:
            cursor.close()
            return jsonify({'success': False, 'message': 'Off Day bulunamadı'}), 404
        
        if row[0] != staff_id:
            cursor.close()
            return jsonify({'success': False, 'message': 'Bu Off Day bu personele ait değil'}), 400
        
        enqueue_event_delete(cursor, row[1])
        cursor.execute("DELETE FROM time_off WHERE id = %s", (time_off_id,))
        conn.commit()
        cursor.close()
        kick_gcal_queue()
        
        logger.info(f"Personel Off Day silindi: staff_id={staff_id}, time_off_id={time_off_id}")
        
        return jsonify({'success': True, 'message': 'Off Day silindi'})
    except Exception as e:
        if conn:
            conn.rollback()
        logger.error(f"delete_staff_time_off hatası: {e}")
        return jsonify({'success': False, 'message': 'Off Day silinemedi'}), 500
    finally:
        release_db_connection(conn)


# =============================================
# CUSTOMER PANEL ENDPOINTS
# =============================================

@app.route('/api/customer/login', methods=['POST'])
@limiter.limit("10 per minute")  # OTP brute-force korumasi (once hicbir limit yoktu)
def customer_login():
    """Customer login with phone verification - returns JWT token"""
    data = request.get_json()
    phone = data.get('phone')
    code = data.get('code')
    
    if not phone or not code:
        return jsonify({'success': False, 'message': 'Telefon numarası ve doğrulama kodu gerekli'}), 400
    
    # Verify code - Database tabanlı (worker'lar arası paylaşımlı)
    # send-code kodu normallestirilmis numarayla saklar; ayni bicimle aranmali.
    phone = parse_mobile_number(phone) or str(phone).strip()
    normalized_phone = normalize_phone_for_storage(phone)
    
    # Demo bypass kaldirildi — dogrulama kodu her zaman DB'den kontrol edilir.
    if True:
        conn_verify = None
        try:
            conn_verify = get_db_connection()
            cursor_verify = conn_verify.cursor()
            
            # Önce orijinal formatı kontrol et
            cursor_verify.execute("""
                SELECT code, expires_at 
                FROM verification_codes 
                WHERE phone = %s 
                AND expires_at > NOW()
                ORDER BY created_at DESC
                LIMIT 1
                FOR UPDATE SKIP LOCKED
            """, (phone,))
            
            row = cursor_verify.fetchone()
            
            # Bulunamazsa normalize formatı kontrol et
            if not row and normalized_phone != phone:
                cursor_verify.execute("""
                    SELECT code, expires_at 
                    FROM verification_codes 
                    WHERE phone = %s 
                    AND expires_at > NOW()
                    ORDER BY created_at DESC
                    LIMIT 1
                    FOR UPDATE SKIP LOCKED
                """, (normalized_phone,))
                row = cursor_verify.fetchone()
            
            # Hala bulunamadıysa hata
            if not row:
                logger.warning(f"Customer login - Doğrulama kodu bulunamadı: phone={phone}, normalized={normalized_phone}")
                cursor_verify.close()
                return jsonify({'success': False, 'message': 'Doğrulama kodu bulunamadı. Lütfen kod isteyiniz'}), 404
            
            stored_code, expires_at = row
            
            # Kod kontrolü
            if str(stored_code) != str(code):
                cursor_verify.close()
                return jsonify({'success': False, 'message': 'Doğrulama kodu yanlış'}), 401
            
            # Süre kontrolü (ekstra güvenlik)
            if datetime.now() > expires_at:
                # Expire olan kodu temizle
                cursor_verify.execute("DELETE FROM verification_codes WHERE phone IN (%s, %s) AND expires_at <= NOW()", (phone, normalized_phone))
                conn_verify.commit()
                cursor_verify.close()
                return jsonify({'success': False, 'message': 'Doğrulama kodu süresi dolmuş'}), 401
            
            # Başarılı doğrulama - kodu sil (kullanıldığı için)
            cursor_verify.execute("DELETE FROM verification_codes WHERE phone IN (%s, %s) AND code = %s", (phone, normalized_phone, str(code)))
            conn_verify.commit()
            cursor_verify.close()
            
        except Exception as e:
            logger.error(f"Customer login - Verification code kontrolü hatası: {e}")
            if conn_verify:
                conn_verify.rollback()
                cursor_verify.close()
            return jsonify({'success': False, 'message': 'Doğrulama hatası'}), 500
        finally:
            release_db_connection(conn_verify)
    
    # Get customer info
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        customer = find_customer_by_phone(cursor, phone)
        cursor.close()
        
        if not customer:
            return jsonify({'success': False, 'message': 'Müşteri bulunamadı. Lütfen önce randevu oluşturun'}), 404
        
        stored_phone = customer[3]
        # Generate customer JWT token
        token = jwt.encode({
            'customer_id': customer[0],
            'phone': stored_phone,
            'type': 'customer',
            'exp': datetime.utcnow() + timedelta(days=30)  # 30 gün geçerli
        }, JWT_SECRET, algorithm='HS256')
        
        logger.info(f"Müşteri girişi başarılı: {phone}")
        
        return jsonify({
            'success': True,
            'message': 'Giriş başarılı',
            'token': token,
            'customer': {
                'id': customer[0],
                'name': customer[1],
                'surname': customer[2],
                'phone': stored_phone
            }
        })
    except Exception as e:
        logger.error(f"customer_login hatası: {e}")
        return jsonify({'success': False, 'message': 'Giriş sırasında hata oluştu'}), 500
    finally:
        release_db_connection(conn)


@app.route('/api/customer/loyalty', methods=['GET'])
@customer_token_required
def get_customer_loyalty():
    """Müşteri sadakat puanı özeti ve işlem geçmişi."""
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        summary = build_loyalty_summary(cursor, request.customer_id)
        conn.commit()
        cursor.close()
        return jsonify({'success': True, 'loyalty': summary})
    except Exception as e:
        if conn:
            conn.rollback()
        logger.error(f"get_customer_loyalty hatası: {e}")
        return jsonify({'success': False, 'message': 'Sadakat bilgisi alınamadı'}), 500
    finally:
        release_db_connection(conn)


@app.route('/api/customer/loyalty/redeem', methods=['POST'])
@customer_token_required
def post_customer_loyalty_redeem():
    """5. dövme milestone + yeterli puan ile indirim kodu oluştur."""
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        redemption, err = redeem_loyalty_discount(cursor, request.customer_id)
        if err:
            conn.rollback()
            return jsonify({'success': False, 'message': err}), 400
        summary = build_loyalty_summary(cursor, request.customer_id)
        conn.commit()
        cursor.close()
        return jsonify({
            'success': True,
            'message': f"%{redemption['discount_percent']} indirim kodunuz oluşturuldu",
            'redemption': redemption,
            'loyalty': summary,
        })
    except Exception as e:
        if conn:
            conn.rollback()
        logger.error(f"post_customer_loyalty_redeem hatası: {e}")
        return jsonify({'success': False, 'message': 'İndirim kodu oluşturulamadı'}), 500
    finally:
        release_db_connection(conn)


@app.route('/api/customer/tattoo-requests', methods=['GET'])
@customer_token_required
def get_customer_tattoo_requests():
    """Sanatçı onayı bekleyen dövme randevu talepleri."""
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("""
            SELECT
                tr.id,
                tr.reference_number,
                tr.status,
                tr.size,
                tr.body_area,
                tr.tattoo_style,
                tr.estimated_price,
                tr.description,
                tr.created_at,
                s.id,
                s.name
            FROM tattoo_requests tr
            JOIN artists s ON tr.staff_id = s.id
            WHERE tr.customer_id = %s AND tr.status = 'new'
            ORDER BY tr.created_at DESC
        """, (request.customer_id,))
        rows = cursor.fetchall()
        requests_list = []
        for row in rows:
            (tr_id, ref_num, status, size, body_area, tattoo_style, estimated_price,
             description, created_at, staff_id, staff_name) = row
            requests_list.append({
                'id': tr_id,
                'reference_number': ref_num,
                'status': status,
                'status_label': 'Onay bekleniyor',
                'created_at': created_at.strftime('%d.%m.%Y %H:%M') if created_at else None,
                'staff': {'id': staff_id, 'name': staff_name},
                'size': size,
                'body_area': body_area,
                'tattoo_style': tattoo_style,
                'estimated_price': float(estimated_price) if estimated_price is not None else None,
                'description': description,
            })
        cursor.close()
        return jsonify({'success': True, 'requests': requests_list})
    except Exception as e:
        logger.error(f"get_customer_tattoo_requests hatası: {e}")
        return jsonify({'success': False, 'message': 'Talepler alınırken hata oluştu'}), 500
    finally:
        release_db_connection(conn)


@app.route('/api/customer/appointments', methods=['GET'])
@customer_token_required
def get_customer_appointments():
    """Get customer's appointments with optional filter"""
    filter_type = request.args.get('filter', 'all')  # all, upcoming, past, completed
    
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        query = """
            SELECT 
                a.id,
                a.appointment_date,
                a.appointment_time,
                a.status,
                a.payment_method,
                a.created_at,
                a.duration_minutes,
                a.price,
                ar.id   AS staff_id,
                ar.name AS staff_name,
                tr.id   AS tattoo_request_id,
                tr.size,
                tr.body_area,
                tr.description,
                a.source
            FROM appointments a
            JOIN artists ar ON a.staff_id = ar.id
            LEFT JOIN tattoo_requests tr ON a.tattoo_request_id = tr.id
            WHERE a.customer_id = %s
        """
        params = [request.customer_id]

        today = datetime.now().date()
        if filter_type == 'upcoming':
            query += " AND (a.appointment_date > %s OR (a.appointment_date = %s AND a.appointment_time >= %s)) AND a.status IN ('pending', 'confirmed')"
            params.extend([today, today, datetime.now().time()])
        elif filter_type == 'past':
            query += " AND (a.appointment_date < %s OR (a.appointment_date = %s AND a.appointment_time < %s) OR a.status IN ('completed', 'cancelled', 'no_show'))"
            params.extend([today, today, datetime.now().time()])
        elif filter_type == 'completed':
            query += " AND a.status = 'completed'"

        query += " ORDER BY a.appointment_date DESC, a.appointment_time DESC"

        cursor.execute(query, params)
        rows = cursor.fetchall()

        appointments = []
        for row in rows:
            appointments.append({
                'type': 'appointment',
                'id': row[0],
                'date': row[1].strftime('%d.%m.%Y'),
                'time': str(row[2])[:5],
                'status': row[3],
                'payment_method': row[4],
                'created_at': row[5].strftime('%d.%m.%Y %H:%M'),
                'duration_minutes': row[6],
                'price': float(row[7] or 0),
                'staff': {
                    'id': row[8],
                    'name': row[9]
                },
                'tattoo': {
                    'request_id': row[10],
                    'size': row[11],
                    'body_area': row[12],
                    'description': row[13]
                } if row[10] else None,
                'source': row[14] or 'admin',
            })

        cursor.close()
        
        return jsonify({'success': True, 'appointments': appointments})
    except Exception as e:
        logger.error(f"get_customer_appointments hatası: {e}")
        return jsonify({'success': False, 'message': 'Randevular alınırken hata oluştu'}), 500
    finally:
        release_db_connection(conn)


@app.route('/api/customer/appointments/<int:appointment_id>/cancel', methods=['PUT'])
@customer_token_required
def cancel_customer_appointment(appointment_id):
    """Cancel an appointment - with validations"""
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        # Get appointment details (tattoo flow compatible)
        cursor.execute("""
            SELECT a.customer_id, a.status, a.appointment_date, a.appointment_time,
                   c.name, c.surname, c.phone,
                   s.name, s.phone,
                   a.duration_minutes, a.price,
                   tr.size, tr.body_area,
                   a.google_event_id
            FROM appointments a
            JOIN customers c ON a.customer_id = c.id
            JOIN artists s ON a.staff_id = s.id
            LEFT JOIN tattoo_requests tr ON a.tattoo_request_id = tr.id
            WHERE a.id = %s
        """, (appointment_id,))
        
        appointment = cursor.fetchone()
        
        if not appointment:
            cursor.close()
            return jsonify({'success': False, 'message': 'Randevu bulunamadı'}), 404
        
        # Validation 1: Check ownership
        if appointment[0] != request.customer_id:
            cursor.close()
            return jsonify({'success': False, 'message': 'Bu randevuyu iptal etme yetkiniz yok'}), 403
        
        # Validation 2: Check status
        if appointment[1] not in ['pending', 'confirmed']:
            cursor.close()
            return jsonify({'success': False, 'message': f'Bu randevu iptal edilemez. Durum: {appointment[1]}'}), 400
        
        # Validation 3: Check time (at least 2 hours before)
        appt_datetime = datetime.combine(appointment[2], appointment[3])
        now = datetime.now()
        time_diff = (appt_datetime - now).total_seconds() / 3600  # hours
        
        if time_diff < 2:
            cursor.close()
            return jsonify({
                'success': False,
                'message': 'Randevuya 2 saatten az kaldı. İptal edilemez. Lütfen bizimle iletişime geçin.'
            }), 400
        
        # Cancel appointment - DELETE (hemen sil)
        customer_name = f"{appointment[4]} {appointment[5]}"
        google_event_id = appointment[13]
        enqueue_event_delete(cursor, google_event_id)
        cursor.execute(
            """
            UPDATE appointments
               SET status = 'cancelled', cancelled_at = COALESCE(cancelled_at, NOW())
             WHERE id = %s
            """,
            (appointment_id,),
        )
        conn.commit()
        kick_gcal_queue()
        staff_name = appointment[7]
        staff_phone = appointment[8]
        duration_minutes = int(appointment[9] or 30)
        price_value = float(appointment[10] or 0)
        tattoo_size = appointment[11]
        tattoo_body_area = appointment[12]
        date_str = appointment[2].strftime('%d.%m.%Y')
        time_str = str(appointment[3])[:5]
        tattoo_info = []
        if tattoo_body_area:
            tattoo_info.append(f"Bölge: {tattoo_body_area}")
        if tattoo_size:
            tattoo_info.append(f"Boyut: {tattoo_size}")
        tattoo_line = f"\n🖋️ Detay: {' | '.join(tattoo_info)}" if tattoo_info else ""
        price_line = f"\n💰 Ücret: {format_try(price_value)} ₺" if price_value > 0 else ""
        
        staff_message = build_staff_cancel_notification_message(
            customer_name,
            appointment[6],
            date_str,
            time_str,
            duration_minutes,
            tattoo_line,
            price_line,
        )
        
        # Send WhatsApp notification to customer
        customer_phone = appointment[6]
        customer_message = build_customer_cancel_confirmation_message(
            customer_name,
            staff_name,
            date_str,
            time_str,
            duration_minutes,
            tattoo_line,
            price_line,
        )

        def _send_cancel_notifications():
            # İptal zaten kaydedildi; WhatsApp gönderimi (birkaç sn) müşteriyi
            # bekletmesin — bekleme, butona tekrar basılmasına yol açıyordu.
            for phone, msg in ((staff_phone, staff_message), (customer_phone, customer_message)):
                if not phone:
                    continue
                try:
                    send_wapio_message(phone, msg)
                except Exception as wa_err:
                    logger.warning(
                        f"İptal WhatsApp bildirimi gönderilemedi apt={appointment_id}: {wa_err}"
                    )

        Thread(target=_send_cancel_notifications, name='customer-cancel-notify', daemon=True).start()

        cursor.close()
        logger.info(f"Randevu iptal edildi: {appointment_id} by customer {request.customer_id}")
        
        return jsonify({'success': True, 'message': 'Randevunuz başarıyla iptal edildi'})
    except Exception as e:
        if conn:
            conn.rollback()
        logger.error(f"cancel_customer_appointment hatası: {e}")
        return jsonify({'success': False, 'message': 'İptal işlemi sırasında hata oluştu'}), 500
    finally:
        release_db_connection(conn)


# =============================================
# APP RUN
# =============================================

if __name__ == '__main__':
    # Flask'in kendi request loglarını kapat (sadece WARNING ve üstü)
    import logging as log
    log.getLogger('werkzeug').setLevel(log.WARNING)
    
    # Local / standalone ayarları (production'da gunicorn önerilir)
    app_host = os.getenv('APP_HOST', '0.0.0.0')
    app_port = int(os.getenv('APP_PORT', '3000'))
    app_debug = os.getenv('APP_DEBUG', 'false').strip().lower() == 'true'
    app.run(
        host=app_host,
        port=app_port,
        debug=app_debug,
        threaded=True       # Multi-threading aktif (50-100 kullanıcı)
    )
