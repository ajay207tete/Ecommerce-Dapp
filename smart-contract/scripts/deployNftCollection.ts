#!/usr/bin/env node
import { getTonClient, getSender } from '../utils/helpers';
import { Cell, toNano, beginCell } from '@ton/core';
import { NftCollection, NftCollectionConfig } from '../wrappers/NftCollection';
import { readFileSync } from 'node:fs';
import path from 'node:path';

async function main() {
  const collMetadataUrl =
    process.argv[2] ||
    'https://ipfs.io/ipfs/YOUR_COLLECTION_METADATA.json';

  const client = await getTonClient();
  const { wallet, sender } = await getSender();

  const build = JSON.parse(readFileSync(path.join(process.cwd(), 'build', 'contracts.json'), 'utf8'));
  const nftItemCode = process.env.NFT_ITEM_CODE
    ? Cell.fromBase64(process.env.NFT_ITEM_CODE)
    : Cell.fromBase64(build.nftItem);
  const nftCollectionCode = process.env.NFT_COLLECTION_CODE
    ? Cell.fromBase64(process.env.NFT_COLLECTION_CODE)
    : Cell.fromBase64(build.nftCollection);

  const collectionContent = beginCell()
    .storeUint(0, 8)
    .storeStringTail(collMetadataUrl)
    .endCell();

  const config: NftCollectionConfig = {
    owner: wallet.address,
    nft_item_code: nftItemCode,
    collection_content: collectionContent
  };

  const collection = client.open(NftCollection.createFromConfig(
    config,
    nftCollectionCode
  ));

  await collection.sendDeploy(
    sender,
    toNano('0.3')
  );

  console.log('✅ Collection deployed');
  console.log('Address:', collection.address.toString());
}

main().catch(console.error);