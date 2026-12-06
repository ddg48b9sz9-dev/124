#!/usr/bin/env python3
"""메루카리 신규 매물 확인 (1회 실행 후 종료, GitHub Actions용)"""
import base64
import json
import os
import random
import sys
import time
import uuid
from pathlib import Path

import jwt
import requests
from cryptography.hazmat.primitives.asymmetric import ec

# ---------------- CONFIG ----------------
KEYWORDS = ["ブルーロック ちみけも", "くたくたたった コリンク"]
EXCLUDE_KEYWORDS = ""
PRICE_MIN = None
PRICE_MAX = None
# ----------------------------------------

TELEGRAM_TOKEN = os.environ["TELEGRAM_TOKEN"]
TELEGRAM_CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]

SEARCH_URL = "https://api.mercari.jp/v2/entities:search"
SEEN_FILE = Path(__file__).with_name("seen.json")
KEY = ec.generate_private_key(ec.SECP256R1())
SESSION_UUID = str(uuid.uuid4())


def b64u(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def make_dpop(url: str, method: str) -> str:
    nums = KEY.public_key().public_numbers()
    jwk = {
        "crv": "P-256",
        "kty": "EC",
        "x": b64u(nums.x.to_bytes(32, "big")),
        "y": b64u(nums.y.to_bytes(32, "big")),
    }
    payload = {
        "iat": int(time.time()),
        "jti": str(uuid.uuid4()),
        "htu": url,
        "htm": method,
        "uuid": SESSION_UUID,
    }
    return jwt.encode(
        payload, KEY, algorithm="ES256",
        headers={"typ": "dpop+jwt", "alg": "ES256", "jwk": jwk},
    )


def search(keyword: str) -> list:
    cond = {
        "keyword": keyword,
        "excludeKeyword": EXCLUDE_KEYWORDS,
        "sort": "SORT_CREATED_TIME",
        "order": "ORDER_DESC",
        "status": ["STATUS_ON_SALE"],
    }
    if PRICE_MIN is not None:
        cond["priceMin"] = PRICE_MIN
    if PRICE_MAX is not None:
        cond["priceMax"] = PRICE_MAX
    body = {
        "userId": "",
        "pageSize": 30,
        "pageToken": "",
        "searchSessionId": uuid.uuid4().hex,
        "indexRouting": "INDEX_ROUTING_UNSPECIFIED",
        "thumbnailTypes": [],
        "searchCondition": cond,
        "defaultDatasets": ["DATASET_TYPE_MERCARI", "DATASET_TYPE_BEYOND"],
        "serviceFrom": "suruga",
    }
    headers = {
        "DPoP": make_dpop(SEARCH_URL, "POST"),
        "X-Platform": "web",
        "Accept": "*/*",
        "Content-Type": "application/json",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                      "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
    }
    r = requests.post(SEARCH_URL, json=body, headers=headers, timeout=20)
    r.raise_for_status()
    return r.json().get("items", [])


def send_telegram(text: str) -> None:
    r = requests.post(
        f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage",
        data={"chat_id": TELEGRAM_CHAT_ID, "text": text},
        timeout=15,
    )
    if not r.ok:
        print(f"텔레그램 전송 실패: {r.status_code} {r.text}")


def main() -> None:
    first_run = not SEEN_FILE.exists()
    seen = set(json.loads(SEEN_FILE.read_text())) if SEEN_FILE.exists() else set()
    failed = 0
    for kw in KEYWORDS:
        try:
            items = search(kw)
        except Exception as e:
            print(f"검색 실패({kw}): {e}")
            failed += 1
            continue
        for it in items:
            iid = it.get("id")
            if not iid or iid in seen:
                continue
            seen.add(iid)
            if not first_run:
                url = f"https://jp.mercari.com/item/{iid}"
                send_telegram(f"🆕 [{kw}]\n{it.get('name')}\n¥{it.get('price')}\n{url}")
        time.sleep(random.uniform(1, 3))

    if failed < len(KEYWORDS):
        SEEN_FILE.write_text(json.dumps(sorted(seen)))
    if first_run and failed < len(KEYWORDS):
        send_telegram(f"✅ 메루카리 감시 시작 (기존 매물 {len(seen)}개 기록). 이후 새 매물만 알려드려요.")
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
