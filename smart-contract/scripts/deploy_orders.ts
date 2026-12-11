import { contractAddress, internal, toNano } from '@ton/core';
import { compile, orderCollectionData, getClient, getMinter, sleep } from './lib';

async function main() {
  const client = getClient();
  const { wallet, key } = await getMinter();
  const opened = client.open(wallet);

  const itemCode = await compile('nft_item');
  const collectionCode = await compile('nft_collection');

  const init = { code: collectionCode, data: orderCollectionData(wallet.address, itemCode) };
  const address = contractAddress(0, init);

  console.log('Minter wallet:     ', wallet.address.toString());
  console.log('Order collection:  ', address.toString());

  const seqno = await opened.getSeqno();
  await opened.sendTransfer({
    seqno,
    secretKey: key.secretKey,
    // the extra TON stays in the collection to pay for future mints
    messages: [internal({ to: address, value: toNano('0.5'), init, bounce: false })],
  });

  console.log('Sent. Waiting for it to be deployed...');
  for (let i = 0; i < 20; i++) {
    await sleep(3000);
    if (await client.isContractDeployed(address)) {
      console.log('Deployed. Put this in .env as ORDER_COLLECTION_ADDRESS:', address.toString());
      return;
    }
  }
  console.log('Not deployed yet. Check the address in an explorer.');
}

main().catch((e) => {
  console.error(e);
  process.exit(1);
});