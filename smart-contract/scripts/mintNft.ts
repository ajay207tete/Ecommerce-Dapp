#!/usr/bin/env node
import { Address, beginCell, internal, toNano } from '@ton/core';
import { getClient, getMinter, sleep } from './lib';

async function main() {
  const [collectionArg, ownerArg, metadataUri] = process.argv.slice(2);
  if (!collectionArg || !ownerArg || !metadataUri) {
    throw new Error('Usage: npm run mint:product -- <collection_address> <owner_address> <metadata_uri>');
  }
  if (!metadataUri.startsWith('ipfs://') && !metadataUri.startsWith('https://')) {
    throw new Error('Metadata URI must use ipfs:// or https://');
  }

  const collectionAddress = Address.parse(collectionArg);
  const ownerAddress = Address.parse(ownerArg);
  const client = getClient();
  const { wallet, key } = await getMinter();
  const openedWallet = client.open(wallet);

  const collectionData = await client.runMethod(collectionAddress, 'get_collection_data');
  const itemIndex = collectionData.stack.readBigNumber();
  const itemAddressResult = await client.runMethod(
    collectionAddress,
    'get_nft_address_by_index',
    [{ type: 'int', value: itemIndex }]
  );
  const itemAddress = itemAddressResult.stack.readAddress();
  if (await client.isContractDeployed(itemAddress)) {
    throw new Error(`NFT item already exists at ${itemAddress.toString()}`);
  }

  const metadata = beginCell().storeStringTail(metadataUri).endCell();
  const initialItemData = beginCell()
    .storeAddress(ownerAddress)
    .storeRef(metadata)
    .endCell();
  const body = beginCell()
    .storeUint(1, 32)
    .storeUint(0, 64)
    .storeUint(itemIndex, 64)
    .storeCoins(toNano('0.05'))
    .storeRef(initialItemData)
    .endCell();

  const seqno = await openedWallet.getSeqno();
  await openedWallet.sendTransfer({
    seqno,
    secretKey: key.secretKey,
    messages: [
      internal({
        to: collectionAddress,
        value: toNano('0.2'),
        body,
        bounce: true
      })
    ]
  });

  for (let attempt = 0; attempt < 20; attempt += 1) {
    await sleep(3000);
    if (await client.isContractDeployed(itemAddress)) {
      console.log('NFT item deployed:', itemAddress.toString());
      return;
    }
  }
  throw new Error(`Mint not confirmed. Check item address ${itemAddress.toString()} on the selected network.`);
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});
