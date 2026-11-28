"""
Evolution API webhook payload ayrıştırma (messages.upsert / MESSAGES_UPSERT).
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import Any

logger = logging.getLogger(__name__)

SKIP_EVENTS = frozenset(
    {
        "connection.update",
        "connection_update",
        "qrcode.updated",
        "qrcode_updated",
        "messages.update",
        "messages_update",
        "send.message",
        "send_message",
        "presence.update",
        "presence_update",
    }
)


@dataclass
class EvolutionInbound:
    phone: str
    body: str
    cooldown_key: str
    is_whatsapp_id_format: bool
    message_id: str | None
    remote_jid: str | None = None
    remote_jid_alt: str | None = None
    # LID (@lid) ile yazan kisinin gercek telefonu (remoteJidAlt) — cooldown ve
    # musteri aramasi icin kullanilir; gonderim yine remote_jid'e yapilir.
    lookup_phone: str | None = None


def _event_name(payload: dict) -> str:
    return str(payload.get("event") or payload.get("type") or "").strip().lower()


def is_evolution_webhook_payload(payload: dict | None) -> bool:
    if not isinstance(payload, dict):
        return False
    ev = _event_name(payload)
    if not ev:
        return False
    if "messages" in ev and "upsert" in ev:
        return True
    return ev in ("messages.upsert", "messages_upsert")


def _extract_message_text(msg: dict | None) -> str:
    if not isinstance(msg, dict):
        return ""
    if isinstance(msg.get("conversation"), str):
        return msg["conversation"].strip()
    ext = msg.get("extendedTextMessage")
    if isinstance(ext, dict) and isinstance(ext.get("text"), str):
        return ext["text"].strip()
    for media_key in ("imageMessage", "videoMessage", "documentMessage"):
        media = msg.get(media_key)
        if isinstance(media, dict) and isinstance(media.get("caption"), str):
            cap = media["caption"].strip()
            if cap:
                return cap
    buttons = msg.get("buttonsResponseMessage")
    if isinstance(buttons, dict) and isinstance(buttons.get("selectedDisplayText"), str):
        return buttons["selectedDisplayText"].strip()
    inner = msg.get("message")
    if isinstance(inner, dict):
        return _extract_message_text(inner)
    for key in ("text", "body"):
        if isinstance(msg.get(key), str):
            return msg[key].strip()
    return ""


def _should_skip_upsert_record(record: dict) -> bool:
    """Evolution bazen aynı mesaj için READ/DELIVERY_ACK tekrar gönderir — yalnızca bunları atla."""
    status = str(record.get("status") or "").strip().upper()
    if status in ("READ", "READ_SELF", "PLAYED", "SENT"):
        return True
    return False


def _normalize_remote_jid(jid: str) -> tuple[str, bool, bool]:
    """phone, is_group, is_whatsapp_id_format"""
    s = str(jid or "").strip()
    if not s:
        return "", False, False
    if "@g.us" in s:
        return s, True, True
    # Durum yayinlari / yayin listeleri / haber kanallari musteri degildir.
    if s.endswith("@broadcast") or "@newsletter" in s:
        return s, True, True
    if "@s.whatsapp.net" in s:
        return s.split("@", 1)[0].strip(), False, False
    if "@" in s:
        return s, False, True
    return s, False, False


# Bundan eski mesajlar (yeniden baglanma / senkronizasyonla tekrar iletilen
# eski mesajlar) karsilama tetiklemez.
MAX_INBOUND_MESSAGE_AGE_SECONDS = 600


def _is_stale_message(record: dict) -> bool:
    raw = record.get("messageTimestamp")
    if isinstance(raw, dict):  # protobuf Long: {"low":..,"high":..}
        raw = raw.get("low")
    try:
        ts = float(raw)
    except (TypeError, ValueError):
        return False  # zaman damgasi yoksa/okunamazsa eskisi gibi isle
    if ts > 1e12:  # milisaniye
        ts /= 1000.0
    if ts <= 0:
        return False
    return (time.time() - ts) > MAX_INBOUND_MESSAGE_AGE_SECONDS


def _parse_message_record(record: dict) -> EvolutionInbound | None:
    if not isinstance(record, dict):
        return None
    if _should_skip_upsert_record(record):
        return None
    if _is_stale_message(record):
        logger.info("Evolution webhook: eski mesaj (>%ds), karsilama icin atlandi", MAX_INBOUND_MESSAGE_AGE_SECONDS)
        return None

    key = record.get("key") if isinstance(record.get("key"), dict) else {}
    from_me = key.get("fromMe", record.get("fromMe", False))
    if from_me:
        return None

    remote_jid = key.get("remoteJid") or record.get("remoteJid") or ""
    remote_jid_alt = key.get("remoteJidAlt") or record.get("remoteJidAlt") or ""
    phone, is_group, is_jid = _normalize_remote_jid(
        remote_jid or remote_jid_alt
    )
    if is_group or not phone:
        return None

    body = _extract_message_text(record.get("message"))
    if not body:
        body = _extract_message_text(record)

    msg_id_raw = key.get("id") or record.get("id")
    message_id = str(msg_id_raw).strip() if msg_id_raw else None

    lookup_phone = None
    alt_str = str(remote_jid_alt or "").strip()
    if str(remote_jid or "").strip().endswith("@lid") and alt_str.endswith("@s.whatsapp.net"):
        alt_phone = alt_str.split("@", 1)[0].strip()
        if alt_phone.isdigit():
            lookup_phone = alt_phone

    if lookup_phone:
        from evolution_client import normalize_phone_for_send

        cooldown_key = normalize_phone_for_send(lookup_phone)
    elif is_jid:
        cooldown_key = phone.strip()
    else:
        from evolution_client import normalize_phone_for_send

        cooldown_key = normalize_phone_for_send(phone)

    return EvolutionInbound(
        phone=phone,
        body=body.strip().lower(),
        cooldown_key=cooldown_key,
        is_whatsapp_id_format=is_jid,
        message_id=message_id,
        remote_jid=str(remote_jid).strip() if remote_jid else None,
        remote_jid_alt=str(remote_jid_alt).strip() if remote_jid_alt else None,
        lookup_phone=lookup_phone,
    )


def parse_evolution_inbound(payload: dict) -> EvolutionInbound | None:
    """Evolution webhook gövdesinden gelen müşteri mesajını çıkar; uygun değilse None."""
    if not isinstance(payload, dict):
        return None

    ev = _event_name(payload)
    if ev in SKIP_EVENTS:
        logger.info(f"Evolution webhook event atlandı: {ev}")
        return None
    if ev and not is_evolution_webhook_payload(payload):
        logger.info(f"Evolution webhook mesaj eventi değil: {ev}")
        return None

    data = payload.get("data")
    if isinstance(data, list):
        for item in data:
            parsed = _parse_message_record(item)
            if parsed and parsed.body:
                return parsed
        return None
    if isinstance(data, dict):
        parsed = _parse_message_record(data)
        if parsed:
            return parsed
    return _parse_message_record(payload)
