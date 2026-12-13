import { Address, beginCell, Cell, Contract, ContractProvider, Sender, contractAddress } from '@ton/core';

export type SbtCollectionConfig = {
  owner: Address;
  sbt_item_code: Cell;
  collection_content: Cell;
};

export class SbtCollection implements Contract {
  constructor(readonly address: Address) {}

  static createFromAddress(address: Address) {
    return new SbtCollection(address);
  }

  static createFromConfig(config: SbtCollectionConfig, code: Cell, workchain = 0) {
    const data = beginCell()
      .storeAddress(config.owner)
      .storeUint(0, 64)
      .storeRef(config.collection_content)
      .storeRef(config.sbt_item_code)
      .endCell();
    return new SbtCollection(contractAddress(workchain, { code, data }));
  }

  async sendDeploy(provider: ContractProvider, via: Sender, value = 300000000n) {
    await provider.internal(via, { value, body: beginCell().endCell() });
  }

  async sendMint(provider: ContractProvider, via: Sender, to: Address, content: Cell, value = 500000000n) {
    await provider.internal(via, {
      value,
      body: beginCell()
        .storeUint(1, 32)
        .storeUint(0, 64)
        .storeAddress(to)
        .storeCoins(50000000n)
        .storeRef(content)
        .endCell()
    });
  }
}
