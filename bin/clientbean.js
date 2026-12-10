#!/usr/bin/env node
const [major] = process.versions.node.split(".").map(Number);
if (major < 18) {
  console.error(`ClientBean needs Node.js 18 or newer. You have ${process.versions.node}. Get it at https://nodejs.org`);
  process.exit(1);
}
const { main } = await import("../cli/commands.js");
await main(process.argv.slice(2));
