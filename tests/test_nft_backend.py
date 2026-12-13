def test_rejects_missing_ton_proof():
    from backend.nft_security import verify_ton_proof

    assert verify_ton_proof(
        "EQAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAM9c",
        {}
    ) is False


def test_rejects_malformed_public_key():
    from backend.nft_security import verify_ton_proof

    assert verify_ton_proof(
        "EQAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAM9c",
        {
            "signature": "AAAA",
            "timestamp": 1,
            "domain": "thruster.in",
            "public_key": "not-hex"
        }
    ) is False
