require("dotenv").config();
const express = require("express");
const { TonClient4, WalletContractV4 } = require("@ton/ton");
const { mnemonicToPrivateKey } = require("@ton/crypto");
const { Address, beginCell, toNano, internal, contractAddress } = require("@ton/core");

const app = express();
app.use(express.json({ limit: "1mb" }));

function requireEnv(name) {
  const value = process.env[name];
  if (!value) throw new Error(`${name} is not configured`);
  return value;
}

async function createSender() {
  const mnemonic = requireEnv("MNEMONIC").trim().split(/\s+/);
  const network = (process.env.TON_NETWORK || "testnet").toLowerCase();
  if (!["testnet", "mainnet"].includes(network)) throw new Error("TON_NETWORK must be testnet or mainnet");
  const keyPair = await mnemonicToPrivateKey(mnemonic);
  const client = new TonClient4({
    endpoint: network === "mainnet"
      ? "https://mainnet-v4.tonhubapi.com"
      : "https://testnet-v4.tonhubapi.com"
  });
  const wallet = client.open(WalletContractV4.create({
    workchain: 0,
    publicKey: keyPair.publicKey
  }));
  return { client, wallet, keyPair };
}

function offchainContent(metadataUri) {
  return beginCell().storeUint(0, 8).storeStringTail(metadataUri).endCell();
}

app.post("/mint", async (req, res) => {
  try {
    const token = (req.headers.authorization || "").replace(/^Bearer\s+/i, "");
    if (!process.env.NFT_MINTER_TOKEN || token !== process.env.NFT_MINTER_TOKEN) {
      return res.status(401).json({ error: "Unauthorized" });
    }
    const { kind, ownerWallet, metadataUri, idempotencyKey, nftId } = req.body;
    if (!kind || !ownerWallet || !metadataUri || !idempotencyKey || !nftId) {
      return res.status(400).json({ error: "Invalid mint payload" });
    }

    const { client, wallet, keyPair } = await createSender();
    const isGenesis = kind === "GENESIS_SBT";
    const collectionAddress = isGenesis
      ? Address.parse(requireEnv("SBT_COLLECTION_ADDRESS"))
      : Address.parse(requireEnv("NFT_COLLECTION_ADDRESS"));
    const destination = Address.parse(ownerWallet);
    const op = isGenesis ? 0x73746d69 : 1;
    const body = beginCell()
      .storeUint(op, 32)
      .storeAddress(destination)
      .storeRef(offchainContent(metadataUri))
      .endCell();
    const seqno = await wallet.getSeqno();
    await wallet.sendTransfer({
      seqno,
      secretKey: keyPair.secretKey,
      messages: [internal({
        to: collectionAddress,
        value: toNano(isGenesis ? "0.6" : "0.2"),
        body,
        bounce: true
      })]
    });

    res.json({
      minted: false,
      collectionAddress: collectionAddress.toString(),
      nftItemAddress: null,
      nftIndex: null,
      transactionHash: null,
      status: "PENDING",
      idempotencyKey
    });
  } catch (error) {
    console.error(error);
    res.status(500).json({ error: "Mint job submission failed" });
  }
});

app.get("/health", (_req, res) => res.json({ ok: true }));

const port = Number(process.env.PORT || 3100);
app.listen(port, () => console.log(`NFT minter listening on ${port}`));
