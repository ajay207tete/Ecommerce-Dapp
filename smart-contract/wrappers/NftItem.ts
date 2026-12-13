import {
  Address,
  beginCell,
  Cell,
  Contract,
  ContractProvider,
  Sender
} from '@ton/core';

export class NftItem implements Contract {
  constructor(readonly address: Address) {}

  static createFromAddress(address: Address) {
    return new NftItem(address);
  }

  async sendTransfer(
    provider: ContractProvider,
    via: Sender,
    to: Address,
    value = 50000000n
  ) {
    await provider.internal(via, {
      value,
      body: beginCell()
        .storeUint(0x5fcc3d14, 32)
        .storeUint(0, 64)
        .storeAddress(to)
        .storeAddress(via.address ?? null)
        .storeBit(0)
        .storeCoins(0)
        .storeBit(0)
        .endCell()
    });
  }

  async getNftData(provider: ContractProvider) {
    const res = await provider.get('get_nft_data', []);
    const initialized = res.stack.readNumber() !== 0;
    const id = res.stack.readBigNumber();
    const collection = res.stack.readAddress();
    const owner = res.stack.readAddress();
    const content = res.stack.readCell();
    return { initialized, id, collection, owner, content };
  }
}