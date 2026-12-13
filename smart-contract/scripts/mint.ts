import { Address, beginCell, internal, toNano } from '@ton/core';
import { getClient, getMinter } from './lib';

async function main() {
  const target = process.argv[2];
  if (!target) throw new Error('Usage: npm run mint -- <wallet address>');

  const owner = Address.parse(target);
  const collectionAddress = process.env.SBT_COLLECTION_ADDRESS;
  if (!collectionAddress) throw new Error('SBT_COLLECTION_ADDRESS is not configured');
  const collection = Address.parse(collectionAddress);
  const client = getClient();
  const { wallet, key } = await getMinter();
  const opened = client.open(wallet);

  // one SBT per wallet: check if it already exists
  const res = await client.runMethod(collection, 'get_nft_address_by_owner', [
    { type: 'slice', cell: beginCell().storeAddress(owner).endCell() },
  ]);
  const sbtAddress = res.stack.readAddress();
  if (await client.isContractDeployed(sbtAddress)) {
    console.log('This wallet already has an SBT:', sbtAddress.toString());
    return;
  }

  const body = beginCell()
    .storeUint(1, 32) // op: mint
    .storeUint(0, 64) // query id
    .storeAddress(owner)
    .storeCoins(toNano('0.05')) // value sent to the new SBT
    .storeRef(beginCell().storeStringTail('sbt.json').endCell()) // item metadata file name
    .endCell();

  const seqno = await opened.getSeqno();
  await opened.sendTransfer({
    seqno,
    secretKey: key.secretKey,
    messages: [internal({ to: collection, value: toNano('0.1'), body })],
  });

  console.log('Mint sent. The SBT will be at:', sbtAddress.toString());
}

main().catch((e) => {
  console.error(e);
  process.exit(1);
});