#!/usr/bin/env node
import { contractAddress, internal, toNano } from '@ton/core';
import { compile, collectionData, getClient, getMinter, sleep } from './lib';

async function main() {
  const client = getClient();
  const { wallet, key } = await getMinter();
  const opened = client.open(wallet);
  const itemCode = await compile('sbt_item');
  const collectionCode = await compile('sbt_collection');
  const init = {
    code: collectionCode,
    data: collectionData(wallet.address, itemCode)
  };
  const address = contractAddress(0, init);

  console.log('Genesis SBT collection:', address.toString());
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
      console.log('SBT collection deployed:', address.toString());
      return;
    }
  }
  throw new Error(`Deployment not confirmed. Verify ${address.toString()} on the selected network.`);
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});
