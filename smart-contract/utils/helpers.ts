import { TonClient4, WalletContractV4 } from '@ton/ton';
import { mnemonicToPrivateKey } from '@ton/crypto';
import { beginCell, internal, Sender, toNano } from '@ton/core';
import * as dotenv from 'dotenv';

dotenv.config();

export async function getTonClient() {
  const network = (process.env.TON_NETWORK || 'testnet').toLowerCase();
  if (network !== 'testnet' && network !== 'mainnet') {
    throw new Error('TON_NETWORK must be testnet or mainnet');
  }
  const endpoint = network === 'mainnet'
    ? 'https://mainnet-v4.tonhubapi.com'
    : 'https://testnet-v4.tonhubapi.com';
  return new TonClient4({ endpoint });
}

export async function getSender(mnemonic?: string) {
  const resolvedMnemonic = mnemonic || process.env.MNEMONIC;
  if (!resolvedMnemonic) {
    throw new Error('MNEMONIC is not set. Configure it in smart-contract/.env.');
  }
  const words = resolvedMnemonic.trim().split(/\s+/);
  if (words.length < 24) {
    throw new Error('MNEMONIC must contain 24 words.');
  }
  const client = await getTonClient();
  const keyPair = await mnemonicToPrivateKey(words);

  const wallet = WalletContractV4.create({
    workchain: 0,
    publicKey: keyPair.publicKey
  });

  const walletContract = client.open(wallet);

  // ✅ CORRECT sender
  const sender: Sender = {
    send: async (args) => {
      const seqno = await walletContract.getSeqno();

      await walletContract.sendTransfer({
        secretKey: keyPair.secretKey,
        seqno,
        messages: [
          internal({
            to: args.to!,
            value: args.value || toNano('0.1'),
            body: args.body || beginCell().endCell(),
            bounce: false
          })
        ]
      });
    }
  };

  return {
    wallet: walletContract,
    sender
  };
}