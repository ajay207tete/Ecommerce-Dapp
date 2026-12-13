require("dotenv").config();
const crypto = require("node:crypto");
const express = require("express");
const { MongoClient } = require("mongodb");
const { Address, beginCell, internal, toNano } = require("@ton/core");
const { mnemonicToPrivateKey } = require("@ton/crypto");
const { TonClient, WalletContractV4 } = require("@ton/ton");

const app = express();
app.use(express.json({ limit: "1mb" }));

function requireEnv(name) {
  const value = process.env[name];
  if (!value) throw new Error(`${name} is not configured`);
  return value;
}

function getClient() {
  const network = (process.env.TON_NETWORK || "testnet").toLowerCase();
  if (!["testnet", "mainnet"].includes(network)) {
    throw new Error("TON_NETWORK must be testnet or mainnet");
  }
  const endpoint = process.env.TON_ENDPOINT || (
    network === "mainnet"
      ? "https://toncenter.com/api/v2/jsonRPC"
      : "https://testnet.toncenter.com/api/v2/jsonRPC"
  );
  return new TonClient({
    endpoint,
    apiKey: process.env.TON_API_KEY || undefined
  });
}

async function getWallet() {
  const words = requireEnv("MINTER_MNEMONIC").trim().split(/\s+/);
  if (words.length !== 24) throw new Error("MINTER_MNEMONIC must contain 24 words");
  const keyPair = await mnemonicToPrivateKey(words);
  return {
    keyPair,
    wallet: WalletContractV4.create({
      workchain: 0,
      publicKey: keyPair.publicKey
    })
  };
}

function metadataContent(uri) {
  if (!uri.startsWith("ipfs://") && !uri.startsWith("https://")) {
    throw new Error("NFT metadata URI must use ipfs:// or https://");
  }
  return beginCell().storeStringTail(uri).endCell();
}

let mongo;
let jobs;
let mintQueue = Promise.resolve();

function serializeMint(task) {
  const queued = mintQueue.then(task, task);
  mintQueue = queued.catch(() => {});
  return queued;
}

async function notifyBackend(job, status, transactionHash) {
  const url = process.env.NFT_WEBHOOK_URL;
  const secret = process.env.NFT_WEBHOOK_SECRET;
  if (!url || !secret) return;

  const payload = {
    nftId: job.nftId,
    mintStatus: status,
    nftItemAddress: job.expectedItemAddress,
    nftIndex: job.nftIndex,
    transactionHash: transactionHash || undefined,
    collectionAddress: job.collectionAddress
  };
  const body = JSON.stringify(payload);
  const signature = crypto.createHmac("sha256", secret).update(body).digest("hex");
  const response = await fetch(url, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "x-thruster-signature": signature
    },
    body
  });
  if (!response.ok) {
    throw new Error(`NFT status callback failed with HTTP ${response.status}`);
  }
}

async function getMintResult(client, job) {
  const address = Address.parse(job.expectedItemAddress);
  if (!(await client.isContractDeployed(address))) return null;

  let transactionHash;
  const transactions = await client.getTransactions(address, { limit: 1 });
  if (transactions.length > 0) {
    transactionHash = transactions[0].hash().toString("hex");
  }
  return { status: "MINTED", transactionHash };
}

async function monitorJob(job) {
  const client = getClient();
  for (let attempt = 0; attempt < 60; attempt += 1) {
    try {
      const result = await getMintResult(client, job);
      if (result) {
        await jobs.updateOne(
          { idempotencyKey: job.idempotencyKey },
          {
            $set: {
              status: result.status,
              transactionHash: result.transactionHash || null,
              updatedAt: new Date()
            }
          }
        );
        await notifyBackend(job, result.status, result.transactionHash);
        return;
      }
    } catch (error) {
      console.error("Mint confirmation check failed:", error.message);
    }
    await new Promise((resolve) => setTimeout(resolve, 3000));
  }
}

async function submitMint(job) {
  const client = getClient();
  const collectionAddress = Address.parse(job.collectionAddress);
  const destination = Address.parse(job.ownerWallet);
  const content = metadataContent(job.metadataUri);
  const { keyPair, wallet } = await getWallet();
  const openedWallet = client.open(wallet);

  const preexisting = await getMintResult(client, job);
  if (preexisting) {
    await jobs.updateOne(
      { idempotencyKey: job.idempotencyKey },
      {
        $set: {
          status: "MINTED",
          transactionHash: preexisting.transactionHash || null,
          updatedAt: new Date()
        }
      }
    );
    return {
      minted: true,
      collectionAddress: job.collectionAddress,
      nftItemAddress: job.expectedItemAddress,
      nftIndex: job.nftIndex,
      transactionHash: preexisting.transactionHash || null,
      status: "MINTED",
      idempotencyKey: job.idempotencyKey
    };
  }

  const body = beginCell()
    .storeUint(1, 32)
    .storeUint(0, 64);
  if (job.kind === "GENESIS_SBT") {
    body
      .storeAddress(destination)
      .storeCoins(toNano("0.05"))
      .storeRef(content);
  } else {
    const itemData = beginCell()
      .storeAddress(destination)
      .storeRef(content)
      .endCell();
    body
      .storeUint(job.nftIndex, 64)
      .storeCoins(toNano("0.05"))
      .storeRef(itemData);
  }

  const seqno = await openedWallet.getSeqno();
  await openedWallet.sendTransfer({
    seqno,
    secretKey: keyPair.secretKey,
    messages: [
      internal({
        to: collectionAddress,
        value: toNano("0.2"),
        body: body.endCell(),
        bounce: true
      })
    ]
  });

  const nextJob = {
    ...job,
    status: "PENDING",
    updatedAt: new Date()
  };
  await jobs.updateOne(
    { idempotencyKey: job.idempotencyKey },
    { $set: { status: "PENDING", updatedAt: nextJob.updatedAt } }
  );
  void monitorJob(nextJob);
  return {
    minted: false,
    collectionAddress: job.collectionAddress,
    nftItemAddress: job.expectedItemAddress,
    nftIndex: job.nftIndex,
    transactionHash: null,
    status: "PENDING",
    idempotencyKey: job.idempotencyKey
  };
}

async function createOrReadJob(input) {
  const existing = await jobs.findOne({ idempotencyKey: input.idempotencyKey });
  if (existing && ["MINTED", "PENDING", "PROCESSING"].includes(existing.status)) {
    return { job: existing, shouldSubmit: false };
  }
  if (existing?.status === "FAILED") {
    const claimed = await jobs.findOneAndUpdate(
      { idempotencyKey: input.idempotencyKey, status: "FAILED" },
      { $set: { status: "PROCESSING", error: null, updatedAt: new Date() } },
      { returnDocument: "after" }
    );
    return claimed ? { job: claimed, shouldSubmit: true } : {
      job: await jobs.findOne({ idempotencyKey: input.idempotencyKey }),
      shouldSubmit: false
    };
  }

  const job = {
    ...input,
    status: "PROCESSING",
    createdAt: new Date(),
    updatedAt: new Date()
  };
  try {
    await jobs.insertOne(job);
    return { job, shouldSubmit: true };
  } catch (error) {
    if (error.code !== 11000) throw error;
    return {
      job: await jobs.findOne({ idempotencyKey: input.idempotencyKey }),
      shouldSubmit: false
    };
  }
}

app.post("/mint", async (req, res) => {
  try {
    const token = (req.headers.authorization || "").replace(/^Bearer\s+/i, "");
    if (!process.env.NFT_MINTER_TOKEN || token !== process.env.NFT_MINTER_TOKEN) {
      return res.status(401).json({ error: "Unauthorized" });
    }

    const { kind, ownerWallet, metadataUri, idempotencyKey, nftId } = req.body;
    if (!["GENESIS_SBT", "PRODUCT_NFT", "HOTEL_BOOKING_NFT"].includes(kind)
        || !ownerWallet || !metadataUri || !idempotencyKey || !nftId) {
      return res.status(400).json({ error: "Invalid mint payload" });
    }
    const collectionAddress = kind === "GENESIS_SBT"
      ? requireEnv("SBT_COLLECTION_ADDRESS")
      : requireEnv("NFT_COLLECTION_ADDRESS");

    const result = await serializeMint(async () => {
      const client = getClient();
      const collection = Address.parse(collectionAddress);
      const destination = Address.parse(ownerWallet);
      const isGenesis = kind === "GENESIS_SBT";
      let nftIndex;
      let expectedItemAddress;

      if (isGenesis) {
        const ownerResult = await client.runMethod(
          collection,
          "get_nft_address_by_owner",
          [{ type: "slice", cell: beginCell().storeAddress(destination).endCell() }]
        );
        expectedItemAddress = ownerResult.stack.readAddress().toString();
        nftIndex = null;
      } else {
        const existingJob = await jobs.findOne({ idempotencyKey });
        if (existingJob?.nftIndex !== undefined && existingJob?.expectedItemAddress) {
          nftIndex = existingJob.nftIndex;
          expectedItemAddress = existingJob.expectedItemAddress;
        } else {
          const collectionData = await client.runMethod(collection, "get_collection_data");
          nftIndex = Number(collectionData.stack.readBigNumber());
          const itemResult = await client.runMethod(
            collection,
            "get_nft_address_by_index",
            [{ type: "int", value: BigInt(nftIndex) }]
          );
          expectedItemAddress = itemResult.stack.readAddress().toString();
        }
      }

      const input = {
        kind,
        ownerWallet,
        metadataUri,
        idempotencyKey,
        nftId,
        collectionAddress,
        nftIndex,
        expectedItemAddress
      };
      const { job, shouldSubmit } = await createOrReadJob(input);
      if (!job) throw new Error("Unable to load idempotent mint job");
      if (!shouldSubmit) {
        return {
          minted: job.status === "MINTED",
          collectionAddress: job.collectionAddress,
          nftItemAddress: job.expectedItemAddress,
          nftIndex: job.nftIndex,
          transactionHash: job.transactionHash || null,
          status: job.status,
          idempotencyKey
        };
      }

      await jobs.updateOne(
        { idempotencyKey },
        { $set: { ...input, updatedAt: new Date() } }
      );
      return await submitMint({ ...job, ...input });
    });
    return res.status(result.status === "PENDING" ? 202 : 200).json(result);
  } catch (error) {
    console.error(error);
    const { idempotencyKey } = req.body || {};
    if (idempotencyKey && jobs) {
      await jobs.updateOne(
        { idempotencyKey, status: "PROCESSING" },
        { $set: { status: "FAILED", error: error.message, updatedAt: new Date() } }
      );
    }
    return res.status(500).json({ error: "Mint job submission failed" });
  }
});

app.get("/status/:nftId", async (req, res) => {
  try {
    const token = (req.headers.authorization || "").replace(/^Bearer\s+/i, "");
    if (!process.env.NFT_MINTER_TOKEN || token !== process.env.NFT_MINTER_TOKEN) {
      return res.status(401).json({ error: "Unauthorized" });
    }
    const job = await jobs.findOne({ nftId: req.params.nftId });
    if (!job) return res.status(404).json({ error: "Mint job not found" });
    if (job.expectedItemAddress) {
      const result = await getMintResult(getClient(), job);
      if (result && job.status !== "MINTED") {
        await jobs.updateOne(
          { idempotencyKey: job.idempotencyKey },
          {
            $set: {
              status: "MINTED",
              transactionHash: result.transactionHash || null,
              updatedAt: new Date()
            }
          }
        );
        await notifyBackend(job, "MINTED", result.transactionHash);
        return res.json({ ...job, status: "MINTED", transactionHash: result.transactionHash || null });
      }
    }
    return res.json(job);
  } catch (error) {
    console.error(error);
    return res.status(500).json({ error: "Unable to query mint status" });
  }
});

app.get("/health", (_req, res) => res.json({ ok: true }));

async function start() {
  mongo = new MongoClient(requireEnv("MONGO_URL"));
  await mongo.connect();
  jobs = mongo.db(requireEnv("DB_NAME")).collection("nft_mint_jobs");
  await jobs.createIndex({ idempotencyKey: 1 }, { unique: true });
  await jobs.createIndex({ nftId: 1 }, { unique: true });
  const port = Number(process.env.PORT || 3100);
  app.listen(port, () => console.log(`NFT minter listening on ${port}`));

  const pending = await jobs.find({ status: "PENDING" }).toArray();
  for (const job of pending) void monitorJob(job);
}

start().catch((error) => {
  console.error("Unable to start NFT minter:", error);
  process.exit(1);
});
