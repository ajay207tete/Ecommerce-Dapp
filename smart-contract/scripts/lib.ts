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

// Collection storage: owner, next_item_index, content ref, item code ref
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

export const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));