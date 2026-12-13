# Thruster TON NFT Deployment

## Testnet

1. Configure `smart-contract/.env` from `.env.example`.
2. Create a testnet wallet and set `MNEMONIC` locally. Never commit it.
3. Run:
   - `cd smart-contract`
   - `npm install`
   - `npm run compile`
   - `npm run build`
   - `npm run deploy`
   - `npm run deploy:sbt`
4. Record the deployed collection addresses.
5. Configure the backend and minter environment files with those addresses.
6. Start the minter with testnet configuration and run real testnet mint operations.
7. Verify collection/item addresses and transaction hashes on TON Testnet Explorer.

## Mainnet checklist

- Use a dedicated audited minter wallet.
- Fund the collection/minter with sufficient TON.
- Confirm testnet transfers and SBT rejection behavior.
- Rotate all API, webhook, JWT, and Pinata secrets.
- Set `TON_NETWORK=mainnet`.
- Deploy collection contracts manually only after sign-off.
- Do not enable mainnet deployment through automated CI.
- Monitor mint jobs, failed transactions, wallet bounces, and collection balances.

## Required environment variables

- `MNEMONIC`: 24-word TON deployer/minter wallet mnemonic.
- `TON_NETWORK`: `testnet` or `mainnet`.
- `PINATA_JWT`: Pinata JWT.
- `NFT_MINTER_URL`: trusted backend-to-minter URL.
- `NFT_MINTER_TOKEN`: shared bearer secret.
- `NFT_WEBHOOK_SECRET`: HMAC secret for mint status webhooks.
- `NFT_COLLECTION_ADDRESS`: transferable NFT collection address.
- `SBT_COLLECTION_ADDRESS`: Genesis SBT collection address.
