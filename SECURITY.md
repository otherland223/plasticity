# Security

## Report a problem

Please do not open a public issue. Use [Report a vulnerability](../../security/advisories/new) on GitHub. Only the maintainer sees it. One person maintains this, so a reply can take a few days.

Say which version you use, what happens, and how to repeat it. Leave out keys and your own data.

## Supported versions

Only the newest version gets repairs.

## What it is built for

One person on their own computer, or a few people in one local network. **Do not put the player on the open internet:** everybody who reaches it asks questions at your cost.

- The player listens only on your own computer unless you start it with `--host`. Then every request needs a secret from the address it prints. The connection is not encrypted.
- A scene file is a program. `render` runs it with your rights, so render only files that you trust. `serve` and `validate` do not run any code from a bundle.
- Text from a bundle, a model or the web is shown as text, never as part of the page. A strict content security policy blocks foreign scripts.
- Someone who writes a bundle can hide instructions for the model in its texts. The worst result should be a wrong answer. While it answers viewers, the model cannot run anything or open an address. It can only write text, ask for checked drawings, checked changes of the picture and moments of the video, and search the web if the viewer ticks this. Its search words then go to the search service. Our tests with a real model try hidden instructions without web search. We start them by hand. They cannot rule out every trick.
- The fact check is different: there the model may open web pages, and with the Anthropic API it may run code on the servers of Anthropic. Run it on your own videos.
