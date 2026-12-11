import 'dotenv/config';
import fs from 'fs';
import path from 'path';
import { compileFunc } from '@ton-community/func-js';
import { Address, Cell, beginCell } from '@ton/core';
import { TonClient, WalletContractV4 } from '@ton/ton';
import { mnemonicToPrivateKey } from '@ton/crypto';

// run scripts from the sbt/ folder
const dir = path.join(process.cwd(), 'contracts');

export async function compile(name: string): Promise<Cell> {
  const result = await compileFunc({
    targets: [`${name}.fc`],
    sources: {
      'stdlib.fc': fs.readFileSync(path.join(dir, 'stdlib.fc'), 'utf8'),
      [`${name}.fc`]: fs.readFileSync(path.join(dir, `${name}.fc`), 'utf8'),
    },
  });
  if (result.status === 'error') throw new Error(result.message);
  return Cell.fromBase64(result.codeBoc);
}

export function getClient() {
  return new TonClient({
    endpoint: process.env.TON_ENDPOINT as string,
    apiKey: process.env.TON_API_KEY || undefined,
  });
}

export async function getMinter() {
  const key = await mnemonicToPrivateKey((process.env.MINTER_MNEMONIC as string).trim().split(/\s+/));
  const wallet = WalletContractV4.create({ workchain: 0, publicKey: key.publicKey });
  return { wallet, key };
}

// SBT collection storage: owner, next_item_index, content ref, item code ref
export function collectionData(owner: Address, itemCode: Cell): Cell {
  const collectionContent = beginCell()
    .storeUint(1, 8) // off-chain
    .storeStringTail('https://www.thruster.in/sbt/collection.json')
    .endCell();
  const commonContent = beginCell().storeStringTail('https://www.thruster.in/sbt/').endCell();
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
  const collectionContent = beginCell()
    .storeUint(1, 8) // off-chain
    .storeStringTail(process.env.ORDER_COLLECTION_JSON_URL || 'https://www.thruster.in/nft/collection.json')
    .endCell();
  // each NFT's file name is added to this base address, e.g. <base>ORDERID.json
  const commonContent = beginCell()
    .storeStringTail(process.env.ORDER_META_BASE_URL || 'https://www.thruster.in/api/nft-meta/')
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