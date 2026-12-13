import {
  Address,
  beginCell,
  Cell,
  Contract,
  ContractProvider,
  Sender,
  contractAddress
} from '@ton/core';

export type NftMintArgs = {
  itemIndex: bigint;
  amount: bigint;
  content: Cell;
};

export class NftCollection implements Contract {
  constructor(readonly address: Address) {}

  static createFromAddress(address: Address) {
    return new NftCollection(address);
  }

  static createFromConfig(config: NftCollectionConfig, code: Cell, workchain = 0) {
    const data = packData(config);
    return new NftCollection(contractAddress(workchain, { code, data }));
  }

  async sendDeploy(provider: ContractProvider, via: Sender, value = 300000000n) {
    await provider.internal(via, {
      value,
      body: beginCell().endCell()
    });
  }

  async sendMint(provider: ContractProvider, via: Sender, args: NftMintArgs, value = 200000000n) {
    await provider.internal(via, {
      value,
      body: beginCell()
        .storeUint(1, 32)
        .storeUint(0, 64)
        .storeUint(args.itemIndex, 64)
        .storeCoins(args.amount)
        .storeRef(args.content)
        .endCell()
    });
  }

  async getCollectionData(provider: ContractProvider) {
    const res = await provider.get('get_collection_data', []);
    return {
      nextItemIndex: res.stack.readBigNumber(),
      content: res.stack.readCell(),
      owner: res.stack.readAddress()
    };
  }
}

export type NftCollectionConfig = {
  owner: Address;
  nft_item_code: Cell;
  collection_content: Cell;
  royalty_params: Cell;
};

function packData(config: NftCollectionConfig): Cell {
  return beginCell()
    .storeAddress(config.owner)
    .storeUint(0, 64)
    .storeRef(config.collection_content)
    .storeRef(config.nft_item_code)
    .storeRef(config.royalty_params)
    .endCell();
}