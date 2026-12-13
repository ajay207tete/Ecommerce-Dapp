import base64
import hashlib
import struct

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from backend.nft_security import verify_ton_proof


def signed_proof(address, private_key, domain, payload, timestamp):
    account_hash = bytes.fromhex(address.split(":", 1)[1])
    domain_bytes = domain.encode()
    message = (
        b"ton-proof-item-v2/"
        + struct.pack("<i", 0)
        + account_hash
        + struct.pack("<I", len(domain_bytes))
        + domain_bytes
        + struct.pack("<Q", timestamp)
        + payload.encode()
    )
    signature = private_key.sign(hashlib.sha256(b"\xff\xffton-connect" + hashlib.sha256(message).digest()).digest())
    public_key = private_key.public_key().public_bytes(
        serialization.Encoding.Raw,
        serialization.PublicFormat.Raw
    )
    return {
        "signature": base64.b64encode(signature).decode(),
        "timestamp": timestamp,
        "domain": {"lengthBytes": len(domain_bytes), "value": domain},
        "payload": payload,
        "public_key": public_key.hex()
    }


def test_rejects_missing_ton_proof():
    assert verify_ton_proof(
        "EQAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAM9c",
        {}
    ) is False


def test_rejects_malformed_public_key():
    assert verify_ton_proof(
        "EQAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAM9c",
        {
            "signature": "AAAA",
            "timestamp": 1,
            "domain": "thruster.in",
            "public_key": "not-hex"
        }
    ) is False


def test_accepts_valid_ton_connect_proof_bound_to_address_and_domain():
    private_key = Ed25519PrivateKey.generate()
    address = "0:" + ("12" * 32)
    proof = signed_proof(address, private_key, "www.thruster.in", "user challenge", 1000)
    expected_key = proof["public_key"]

    assert verify_ton_proof(
        address,
        proof,
        expected_public_key=expected_key,
        expected_domain="www.thruster.in",
        now=1100
    )


def test_rejects_wrong_domain_stale_proof_and_other_wallet():
    private_key = Ed25519PrivateKey.generate()
    address = "0:" + ("12" * 32)
    proof = signed_proof(address, private_key, "www.thruster.in", "user challenge", 1000)

    assert not verify_ton_proof(address, proof, expected_domain="attacker.example", now=1000)
    assert not verify_ton_proof(address, proof, expected_domain="www.thruster.in", now=1400)
    assert not verify_ton_proof(
        "0:" + ("34" * 32),
        proof,
        expected_domain="www.thruster.in",
        now=1000
    )
