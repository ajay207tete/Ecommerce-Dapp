import base64
import hashlib
from typing import Any, Dict


def verify_ton_proof(wallet_address: str, proof: Dict[str, Any]) -> bool:
    try:
        payload = proof.get("payload") or proof
        signature = proof.get("signature")
        timestamp = payload.get("timestamp") or proof.get("timestamp")
        domain = payload.get("domain") or proof.get("domain")
        domain_value = domain.get("value") if isinstance(domain, dict) else domain
        message_payload = payload.get("payload") or proof.get("payload") or wallet_address
        public_key_hex = payload.get("publicKey") or payload.get("public_key") or proof.get("public_key")

        if not all([signature, timestamp, domain_value, public_key_hex]):
            return False

        signature_bytes = base64.b64decode(signature, validate=True)
        public_key_bytes = bytes.fromhex(public_key_hex)
        if len(signature_bytes) != 64 or len(public_key_bytes) != 32:
            return False

        timestamp_bytes = int(timestamp).to_bytes(8, "little", signed=False)
        message = (
            b"\xff\xff"
            + hashlib.sha256(b"ton-connect").digest()
            + hashlib.sha256(str(domain_value).encode()).digest()
            + timestamp_bytes
            + str(message_payload).encode()
        )

        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

        Ed25519PublicKey.from_public_bytes(public_key_bytes).verify(signature_bytes, message)
        return True
    except Exception:
        return False
