# Chatterino7 with close to tray

A personal, unofficial build of [Chatterino7](https://github.com/SevenTV/chatterino7)
for Windows. It adds one setting: **Settings → General → Close button behavior →
Minimize to tray**. It's off by default.

While Chatterino is in the tray, chats stay connected. Click the icon (or start
Chatterino again) to bring the window back. Right-click the icon to quit.

Not affiliated with Chatterino or 7TV. Please don't report problems with this
build to them.

## How it stays up to date

This repository only has the [patch](patches), not the source code.
[A workflow](.github/workflows/update.yml) runs every day. When there's a new
stable Chatterino7 release, it

1. applies the patch, merging it if the code around it changed,
2. builds Chatterino and [tests](scripts/test_tray.py) closing to the tray,
3. publishes a release, which the installed application offers as an update.

If any step fails, nothing is published, the installed version keeps working,
and an issue labeled `update-failed` is opened. [FIXING.md](FIXING.md) describes
how to resolve it.

## License

The patch is under the [same MIT license](https://github.com/SevenTV/chatterino7/blob/chatterino7/LICENSE)
as Chatterino.
