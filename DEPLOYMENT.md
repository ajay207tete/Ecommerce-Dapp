# Thruster TON NFT Deployment

## Testnet

1. Configure `smart-contract/.env` from `.env.example`.
2. Create a testnet wallet and set `MINTER_MNEMONIC` locally. Never commit it.
   Also configure `ORDER_COLLECTION_JSON_URL` and `SBT_COLLECTION_JSON_URL`
   to persistent collection metadata URIs.
3. Run:
   - `cd smart-contract`
   - `npm install`
   - `npm run compile`
   - `npm run build`
   - `npm run deploy`
   - `npm run deploy:sbt`
4. Record the deployed collection addresses.
5. Configure the backend and minter environment files with those addresses.
   The minter needs MongoDB access; run exactly one minter instance. Collection
   index allocation is process-local and multi-instance deployment is unsupported.
6. Start the minter with testnet configuration and run real testnet mint operations.
7. Verify collection/item addresses and transaction hashes on TON Testnet Explorer.

Hotel booking providers must POST booking events to
`/api/webhooks/hotel-booking`. Sign the exact request body with HMAC-SHA256
using `HOTEL_BOOKING_WEBHOOK_SECRET`, and send the lowercase hex digest in
`x-thruster-signature`. The JSON body must include `booking_id` and a `status`
of `confirmed`, `rejected`, or `cancelled`; an optional `provider_reference`
is stored with the booking. A hotel NFT is minted only after both payment and
provider confirmation have succeeded, regardless of which arrives first.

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

- `MINTER_MNEMONIC`: 24-word TON deployer/minter wallet mnemonic.
- `TON_NETWORK`: `testnet` or `mainnet`.
- `PINATA_JWT`: Pinata JWT.
- `NFT_MINTER_URL`: trusted backend-to-minter URL.
- `NFT_MINTER_TOKEN`: shared bearer secret.
- `NFT_WEBHOOK_SECRET`: HMAC secret for mint status webhooks.
- `TON_CONNECT_DOMAIN`: exact domain expected in TON Connect wallet proofs.
- `NFT_DEFAULT_IMAGE_URI`: public `ipfs://` or `https://` NFT image fallback.
- `HOTEL_BOOKING_WEBHOOK_SECRET`: HMAC secret for hotel provider events.
- `BACKEND_URL`: public backend origin used by payment-provider callbacks, without `/api`.
- `FRONTEND_URL`: public frontend origin used for payment return links.
- `CASHFREE_CLIENT_ID` and `CASHFREE_CLIENT_SECRET`: Cashfree PG credentials.
- `CASHFREE_ENV`: `sandbox` or `production`; the frontend uses the same mode.
- `NOWPAYMENTS_API_KEY` and `NOWPAYMENTS_IPN_SECRET`: NOWPayments API and IPN credentials.
- `GOOGLE_CLIENT_ID`: Google OAuth Web client ID used by the backend to verify Google ID tokens. Set the same ID as frontend `REACT_APP_GOOGLE_CLIENT_ID`.
- `RESEND_API_KEY`: Resend API key for account recovery emails.
- `NFT_COLLECTION_ADDRESS`: transferable NFT collection address.
- `SBT_COLLECTION_ADDRESS`: Genesis SBT collection address.

Orders are stored and displayed in INR. Crypto checkout submits that INR amount
as NOWPayments' `price_amount` with `price_currency=inr`; NOWPayments supplies
the current quoted crypto `pay_amount` for the selected `pay_currency`.

Google sign-in requires a Google OAuth Web client ID with the deployed frontend
origins authorized. Configure `GOOGLE_CLIENT_ID` in the backend and
`REACT_APP_GOOGLE_CLIENT_ID` in the frontend build environment with the same
value. Password reset uses Resend and the configured `FRONTEND_URL`; reset
links are single-use and expire after one hour. Google sign-in does not
automatically link to an existing password account with the same email.
