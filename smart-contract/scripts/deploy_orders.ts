import { contractAddress, internal, toNano } from '@ton/core';
import { compile, collectionData, getClient, getMinter, sleep } from './lib';

async function main() {
  const client = getClient();
  const { wallet, key } = await getMinter();
  const opened = client.open(wallet);

  const itemCode = await compile('sbt_item');
  const collectionCode = await compile('sbt_collection');

  const init = { code: collectionCode, data: collectionData(wallet.address, itemCode) };
  const address = contractAddress(0, init);

  console.log('Minter wallet:    ', wallet.address.toString());
  console.log('Collection address:', address.toString());

  const seqno = await opened.getSeqno();
  await opened.sendTransfer({
    seqno,
    secretKey: key.secretKey,
    messages: [internal({ to: address, value: toNano('0.2'), init, bounce: false })],
  });

  console.log('Sent. Waiting for it to be deployed...');
  for (let i = 0; i < 20; i++) {
    await sleep(3000);
    if (await client.isContractDeployed(address)) {
      console.log('Deployed. Put this in .env as COLLECTION_ADDRESS:', address.toString());
      return;
    }
  }
  console.log('Not deployed yet. Check the address in an explorer.');
}

main().catch((e) => {
  console.error(e);
  process.exit(1);
});