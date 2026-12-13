import { compileFunc } from '@ton-community/func-js';
import { readFile, mkdir, writeFile } from 'node:fs/promises';
import path from 'node:path';

const root = process.cwd();

async function compile(name: string) {
  const [stdlib, source] = await Promise.all([
    readFile(path.join(root, 'contracts', 'stdlib.fc'), 'utf8'),
    readFile(path.join(root, 'contracts', name), 'utf8')
  ]);
  const result = await compileFunc({
    targets: [`contracts/${name}`],
    sources: {
      'stdlib.fc': stdlib,
      'contracts/stdlib.fc': stdlib,
      [`contracts/${name}`]: source
    }
  });
  if (result.status !== 'ok') {
    throw new Error(result.message);
  }
  return result.codeBoc;
}

async function main() {
  await mkdir(path.join(root, 'build'), { recursive: true });
  const contracts = {
    nftCollection: await compile('nft-collection.fc'),
    nftItem: await compile('nft-item.fc'),
    sbtCollection: await compile('sbt_collection.fc'),
    sbtItem: await compile('sbt_item.fc')
  };
  await writeFile(
    path.join(root, 'build', 'contracts.json'),
    JSON.stringify(contracts, null, 2)
  );
  console.log('Compiled NFT and SBT contracts.');
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});
