#!/usr/bin/env node
import { contractAddress, internal, toNano } from '@ton/core';
import { compile, orderCollectionData, getClient, getMinter, sleep } from './lib';

async function main() {
  const client = getClient();
  const { wallet, key } = await getMinter();
  const opened = client.open(wallet);
  const itemCode = await compile('nft_item');
  const collectionCode = await compile('nft_collection');
  const init = {
    code: collectionCode,
    data: orderCollectionData(wallet.address, itemCode)
  };
  const address = contractAddress(0, init);

  console.log('Transferable collection:', address.toString());
  const seqno = await opened.getSeqno();
  await opened.sendTransfer({
    seqno,
    secretKey: key.secretKey,
    messages: [internal({
      to: address,
      value: toNano('0.5'),
      init,
      bounce: false
    })]
  });

  for (let attempt = 0; attempt < 20; attempt += 1) {
    await sleep(3000);
    if (await client.isContractDeployed(address)) {
      console.log('Collection deployed:', address.toString());
      return;
    }
  }
  throw new Error(`Deployment not confirmed. Verify ${address.toString()} on the selected network.`);
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});
