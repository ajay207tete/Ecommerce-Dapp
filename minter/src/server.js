require('dotenv').config();
const crypto = require('crypto');
const fs = require('fs');
const express = require('express');
const { Address, beginCell, internal, toNano } = require('@ton/core');
const { TonClient, WalletContractV4 } = require('@ton/ton');
const { mnemonicToPrivateKey } = require('@ton/crypto');

// ---- settings -------------------------------------------------------------
const need = [
  'MINTER_SECRET',
  'TON_ENDPOINT',
  'MINTER_MNEMONIC',
  'SBT_COLLECTION_ADDRESS',
  'ORDER_NFT_COLLECTION_ADDRESS',
];
for (const k of need) {
  if (!process.env[k]) {
    console.error(`Missing setting: ${k}`);
    process.exit(1);
  }
}

const PORT = process.env.PORT || 8080;
const SECRET = Buffer.from(process.env.MINTER_SECRET);
const LEDGER_PATH = process.env.LEDGER_PATH || './ledger.json';
const SBT = Address.parse(process.env.SBT_COLLECTION_ADDRESS);
const ORDERS = Address.parse(process.env.ORDER_NFT_COLLECTION_ADDRESS);

const client = new TonClient({
  endpoint: process.env.TON_ENDPOINT,
  apiKey: process.env.TON_API_KEY || undefined,
});

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const fail = (status, message) => Object.assign(new Error(message), { status });

// ---- ledger: remembers what was sent, so a restart can never mint twice ---
let ledger = { orders: {}, sbt: {} };
try {
  ledger = JSON.parse(fs.readFileSync(LEDGER_PATH, 'utf8'));
  ledger.orders = ledger.orders || {};
  ledger.sbt = ledger.sbt || {};
} catch (e) {
  // first run: start empty
}
const saveLedger = () => fs.writeFileSync(LEDGER_PATH, JSON.stringify(ledger, null, 2));

// ---- wallet ---------------------------------------------------------------
let wallet;
let key;
let opened;

// ---- one mint at a time ---------------------------------------------------
let chain = Promise.resolve();
function enqueue(job) {
  const run = chain.then(job);
  chain = run.catch(() => {});
  return run;
}

async function sendFromWallet(to, value, body) {
  const balance = await client.getBalance(wallet.address);
  if (balance < toNano('0.3')) throw fail(503, 'minter wallet balance is low');

  const seqno = await opened.getSeqno();
  await opened.sendTransfer({
    seqno,
    secretKey: key.secretKey,
    messages: [internal({ to, value, body })],
  });
  // wait until the wallet's counter moves on, so the next send uses a fresh number
  for (let i = 0; i < 30; i++) {
    await sleep(2000);
    if ((await opened.getSeqno()) > seqno) return;
  }
  throw fail(504, 'the wallet transaction was not confirmed in time');
}

function parseAddress(text) {
  try {
    return Address.parse(String(text));
  } catch (e) {
    throw fail(400, 'invalid wallet address');
  }
}

// ---- Member SBT -----------------------------------------------------------
async function mintSbt(owner) {
  const res = await client.runMethod(SBT, 'get_nft_address_by_owner', [
    { type: 'slice', cell: beginCell().storeAddress(owner).endCell() },
  ]);
  const nftAddress = res.stack.readAddress();
  const nft = nftAddress.toString();

  if (await client.isContractDeployed(nftAddress)) return { status: 'exists', nftAddress: nft };

  const key2 = owner.toRawString();
  const earlier = ledger.sbt[key2];
  if (earlier && Date.now() - earlier.at < 3 * 60 * 1000) {
    return { status: 'pending', nftAddress: nft }; // sent a moment ago, still landing
  }

  const body = beginCell()
    .storeUint(1, 32) // op: mint
    .storeUint(0, 64) // query id
    .storeAddress(owner)
    .storeCoins(toNano('0.05')) // value sent to the new SBT
    .storeRef(beginCell().storeStringTail('sbt.json').endCell())
    .endCell();

  await sendFromWallet(SBT, toNano('0.1'), body);
  ledger.sbt[key2] = { nftAddress: nft, at: Date.now() };
  saveLedger();
  return { status: 'sent', nftAddress: nft };
}

// ---- Order NFT ------------------------------------------------------------
async function nextIndex() {
  const data = await client.runMethod(ORDERS, 'get_collection_data');
  return data.stack.readNumber();
}

async function mintOrder(owner, orderId) {
  const done = ledger.orders[orderId];
  if (done) return { status: 'exists', index: done.index, nftAddress: done.nftAddress };

  const index = await nextIndex();
  const res = await client.runMethod(ORDERS, 'get_nft_address_by_index', [
    { type: 'int', value: BigInt(index) },
  ]);
  const nftAddress = res.stack.readAddress().toString();

  const nftContent = beginCell()
    .storeAddress(owner)
    .storeRef(beginCell().storeStringTail(`${orderId}.json`).endCell())
    .endCell();

  const body = beginCell()
    .storeUint(1, 32) // op: mint
    .storeUint(0, 64) // query id
    .storeUint(index, 64) // item number
    .storeCoins(toNano('0.05')) // value sent to the new NFT
    .storeRef(nftContent)
    .endCell();

  await sendFromWallet(ORDERS, toNano('0.1'), body);

  // remember it before anything else can go wrong
  ledger.orders[orderId] = { index, nftAddress, at: Date.now() };
  saveLedger();

  // wait for the collection to count this item, so the next mint gets a new number
  for (let i = 0; i < 30; i++) {
    await sleep(2000);
    if ((await nextIndex()) > index) break;
  }
  return { status: 'sent', index, nftAddress };
}

// ---- web server -----------------------------------------------------------
const app = express();
app.use(express.json({ limit: '10kb' }));

app.get('/health', (req, res) => res.json({ ok: true }));

// every other route needs the shared secret
app.use((req, res, next) => {
  const sent = Buffer.from(req.get('x-minter-secret') || '');
  if (sent.length !== SECRET.length || !crypto.timingSafeEqual(sent, SECRET)) {
    return res.status(401).json({ error: 'unauthorized' });
  }
  next();
});

const handle = (fn) => async (req, res) => {
  try {
    res.json(await fn(req));
  } catch (e) {
    console.error(e);
    res.status(e.status || 500).json({ error: e.message || 'failed' });
  }
};

// body: { "address": "<user wallet>" }
app.post('/mint/sbt', handle((req) => {
  const owner = parseAddress(req.body.address);
  return enqueue(() => mintSbt(owner));
}));

// body: { "address": "<user wallet>", "orderId": "<order id>" }
app.post('/mint/order', handle((req) => {
  const owner = parseAddress(req.body.address);
  const orderId = String(req.body.orderId || '');
  if (!/^[A-Za-z0-9_-]{6,64}$/.test(orderId)) throw fail(400, 'invalid order id');
  return enqueue(() => mintOrder(owner, orderId));
}));

// GET /status?address=<NFT address>  ->  { deployed: true/false }
app.get('/status', handle(async (req) => {
  const addr = parseAddress(req.query.address);
  return { deployed: await client.isContractDeployed(addr) };
}));

(async () => {
  key = await mnemonicToPrivateKey(process.env.MINTER_MNEMONIC.trim().split(/\s+/));
  wallet = WalletContractV4.create({ workchain: 0, publicKey: key.publicKey });
  opened = client.open(wallet);
  app.listen(PORT, () => {
    console.log(`Minter listening on ${PORT}`);
    console.log('Minter wallet:', wallet.address.toString());
  });
})().catch((e) => {
  console.error(e);
  process.exit(1);
});