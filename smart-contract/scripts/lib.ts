import 'dotenv/config';
import fs from 'fs';
import path from 'path';
import { compileFunc } from '@ton-community/func-js';
import { Address, Cell, beginCell } from '@ton/core';
import { TonClient, WalletContractV4 } from '@ton/ton';
import { mnemonicToPrivateKey } from '@ton/crypto';

// run scripts from the sbt/ folder
const dir = path.join(process.cwd(), 'contracts');
const contractFiles: Record<string, string> = {
  nft_collection: 'nft-collection.fc',
  nft_item: 'nft-item.fc',
  sbt_collection: 'sbt_collection.fc',
  sbt_item: 'sbt_item.fc',
};

export async function compile(name: string): Promise<Cell> {
  const file = contractFiles[name] || `${name}.fc`;
  const result = await compileFunc({
    targets: [file],
    sources: {
      'stdlib.fc': fs.readFileSync(path.join(dir, 'stdlib.fc'), 'utf8'),
      [file]: fs.readFileSync(path.join(dir, file), 'utf8'),
    },
  });
  if (result.status === 'error') throw new Error(result.message);
  return Cell.fromBase64(result.codeBoc);
}

export function getClient() {
  const network = (process.env.TON_NETWORK || 'testnet').toLowerCase();
  if (network !== 'testnet' && network !== 'mainnet') {
    throw new Error('TON_NETWORK must be testnet or mainnet');
  }
  const endpoint = process.env.TON_ENDPOINT || (
    network === 'mainnet'
      ? 'https://toncenter.com/api/v2/jsonRPC'
      : 'https://testnet.toncenter.com/api/v2/jsonRPC'
  );
  return new TonClient({
    endpoint,
    apiKey: process.env.TON_API_KEY || undefined,
  });
}

export async function getMinter() {
  const mnemonic = process.env.MINTER_MNEMONIC;
  if (!mnemonic) throw new Error('MINTER_MNEMONIC is not configured');
  const words = mnemonic.trim().split(/\s+/);
  if (words.length !== 24) throw new Error('MINTER_MNEMONIC must contain 24 words');
  const key = await mnemonicToPrivateKey(words);
  const wallet = WalletContractV4.create({ workchain: 0, publicKey: key.publicKey });
  return { wallet, key };
}

// SBT collection storage: owner, next_item_index, content ref, item code ref
export function collectionData(owner: Address, itemCode: Cell): Cell {
  const collectionMetadataUrl = process.env.SBT_COLLECTION_JSON_URL;
  if (!collectionMetadataUrl) throw new Error('SBT_COLLECTION_JSON_URL is required');
  const collectionContent = beginCell()
    .storeUint(1, 8) // off-chain
    .storeStringTail(collectionMetadataUrl)
    .endCell();
  const commonContent = beginCell().storeStringTail('').endCell();
  const content = beginCell().storeRef(collectionContent).storeRef(commonContent).endCell();
  return beginCell()
    .storeAddress(owner)
    .storeUint(0, 64)
    .storeRef(content)
    .storeRef(itemCode)
    .endCell();
}

// Order NFT collection storage: owner, next_item_index, content, item code, royalty
export function orderCollectionData(owner: Address, itemCode: Cell): Cell {
  const collectionMetadataUrl = process.env.ORDER_COLLECTION_JSON_URL;
  if (!collectionMetadataUrl) throw new Error('ORDER_COLLECTION_JSON_URL is required');
  const collectionContent = beginCell()
    .storeUint(1, 8) // off-chain
    .storeStringTail(collectionMetadataUrl)
    .endCell();
  // Individual item metadata stores a complete ipfs:// or https:// URI.
  const commonContent = beginCell()
    .storeStringTail('')
    .endCell();
  const content = beginCell().storeRef(collectionContent).storeRef(commonContent).endCell();
  // royalty: factor / base = 0 / 1000 = 0%. Change the first number to set a royalty (50 = 5%).
  const royalty = beginCell().storeUint(0, 16).storeUint(1000, 16).storeAddress(owner).endCell();
  return beginCell()
    .storeAddress(owner)
    .storeUint(0, 64)
    .storeRef(content)
    .storeRef(itemCode)
    .storeRef(royalty)
    .endCell();
}

export const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));