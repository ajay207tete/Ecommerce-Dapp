#!/usr/bin/env node
import { getTonClient, getSender } from '../utils/helpers';
import { Cell, beginCell, toNano } from '@ton/core';
import { SbtCollection, SbtCollectionConfig } from '../wrappers/SbtCollection';
import { readFileSync } from 'node:fs';
import path from 'node:path';

async function main() {
  const build = JSON.parse(readFileSync(path.join(process.cwd(), 'build', 'contracts.json'), 'utf8'));
  const itemCode = process.env.SBT_ITEM_CODE
    ? Cell.fromBase64(process.env.SBT_ITEM_CODE)
    : Cell.fromBase64(build.sbtItem);
  const collectionCode = process.env.SBT_COLLECTION_CODE
    ? Cell.fromBase64(process.env.SBT_COLLECTION_CODE)
    : Cell.fromBase64(build.sbtCollection);
  const metadataUrl = process.argv[2] || 'ipfs://YOUR_SBT_COLLECTION_METADATA';
  const client = await getTonClient();
  const { wallet, sender } = await getSender();
  const collectionContent = beginCell()
    .storeUint(0, 8)
    .storeStringTail(metadataUrl)
    .endCell();
  const config: SbtCollectionConfig = {
    owner: wallet.address,
    sbt_item_code: itemCode,
    collection_content: collectionContent
  };
  const collection = client.open(SbtCollection.createFromConfig(config, collectionCode));
  await collection.sendDeploy(sender, toNano('0.3'));
  console.log('SBT collection deployed');
  console.log('Address:', collection.address.toString());
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});
