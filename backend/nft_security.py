import base64
import hashlib
import struct
import time
from typing import Any, Dict, Optional, Tuple


def _decode_address(address: str) -> Tuple[int, bytes]:
    if ":" in address:
        workchain, account = address.split(":", 1)
        account_hash = bytes.fromhex(account)
        if len(account_hash) != 32:
            raise ValueError("Invalid TON account hash")
        return int(workchain), account_hash

    encoded = address.replace("-", "+").replace("_", "/")
    decoded = base64.b64decode(encoded + "=" * (-len(encoded) % 4), validate=True)
    if len(decoded) != 36:
        raise ValueError("Invalid friendly TON address")

    body, crc = decoded[:34], decoded[34:]
    checksum = 0
    for byte in body:
        checksum ^= byte << 8
        for _ in range(8):
            checksum = ((checksum << 1) ^ 0x1021) & 0xFFFF if checksum & 0x8000 else (checksum << 1) & 0xFFFF
    if crc != struct.pack(">H", checksum):
        raise ValueError("Invalid TON address checksum")
    return struct.unpack("b", body[1:2])[0], body[2:34]


def verify_ton_proof(
    wallet_address: str,
    proof: Dict[str, Any],
    expected_public_key: Optional[str] = None,
    expected_domain: Optional[str] = None,
    now: Optional[int] = None,
    max_age_seconds: int = 300,
) -> bool:
    try:
        signature = base64.b64decode(proof["signature"], validate=True)
        timestamp = int(proof["timestamp"])
        domain = proof["domain"]
        domain_value = domain["value"]
        domain_bytes = domain_value.encode("utf-8")
        payload = proof["payload"]
        public_key = proof.get("public_key") or proof.get("publicKey")
        if not public_key or (expected_public_key and public_key.lower() != expected_public_key.lower()):
            return False
        public_key_bytes = bytes.fromhex(public_key)
        if len(signature) != 64 or len(public_key_bytes) != 32:
            return False
        if int(domain["lengthBytes"]) != len(domain_bytes):
            return False
        if expected_domain and domain_value.lower() != expected_domain.lower():
            return False
        current_time = int(time.time()) if now is None else now
        if timestamp > current_time + 30 or current_time - timestamp > max_age_seconds:
            return False

        workchain, account_hash = _decode_address(wallet_address)
        message = (
            b"ton-proof-item-v2/"
            + struct.pack("<i", workchain)
            + account_hash
            + struct.pack("<I", len(domain_bytes))
            + domain_bytes
            + struct.pack("<Q", timestamp)
            + payload.encode("utf-8")
        )
        message_hash = hashlib.sha256(message).digest()
        signed_hash = hashlib.sha256(b"\xff\xffton-connect" + message_hash).digest()

        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

        Ed25519PublicKey.from_public_bytes(public_key_bytes).verify(signature, signed_hash)
        return True
    except Exception:
        return False
